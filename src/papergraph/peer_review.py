"""Offline review of edited PaperGraph LaTeX drafts against their original inputs."""

import re
from array import array
from collections import Counter
from decimal import Decimal
from itertools import zip_longest

from . import prisma
from .article import Article, selection_methods, sensitivity, statistics, study_table
from .article_bias import LABEL, BiasInput, bias_table
from .article_figures import forest
from .latex import check, tex
from .literature import plain
from .manuscript import IGNORE, blank, entries, paper_id
from .meta_analysis import Analysis, link_reports
from .meta_diagnostics import diagnose
from .screening import Review, canonical, screen

BLOCK = re.compile(r"\\begin\{(tikzpicture|longtable)\}.*?\\end\{\1\}", re.DOTALL)
TITLE = re.compile(r"\\title\{([^{}]*)\}|\\LARGE\s+(.+?)\\par\}", re.DOTALL)
DECIMAL = r"[-+]?(?:\d{1,40}(?:\.\d{1,40})?|\.\d{1,40})(?:[Ee][+-]?\d{1,3})?(?![\dEe]|\.\d)"
NUMBER = f"({DECIMAL})"
LEVELS = ("fix", "review", "unchecked")
LIMIT = (
    "This offline review checks recognizable English PaperGraph text against supplied inputs. "
    "It cannot verify source data, study independence, causal claims or PRISMA compliance. "
    "Read the full manuscript and original reports."
)


def document(latex):
    """Keep source line numbers, ignoring comments, examples and running headers."""
    text = IGNORE.sub(blank, latex).split(r"\end{document}", 1)[0]
    title = TITLE.search(text)
    heading = "\n" * text.count("\n", 0, title.start()) + title[0] if title else ""
    if start := re.search(r"\\begin\{document\}", text):
        text = re.sub(r"[^\n]", " ", text[: start.end()]) + text[start.end() :]
    if not text.strip():
        raise ValueError("Supply the LaTeX document body.")
    return text, heading


NORMALIZE = re.compile(
    r"\\times[ \t]*10\^\{([+-]?\d+)\}|\\[()%]|\$|−|²|(?<=p)[ \t]*<[ \t]*10\^\{-12\}"
)
SYMBOLS = {r"\%": "%", "−": "-", "²": "^2"}


def prose(text, offsets=None):
    """Optionally map every normalized character back to its exact LaTeX span."""
    text = BLOCK.sub(blank, text)
    parts = []
    start = 0
    for match in NORMALIZE.finditer(text):
        replacement = "e" + match[1] if match[1] else SYMBOLS.get(match[0], "")
        if "<" in match[0]:
            replacement = "=<1e-12"
        parts.extend((text[start : match.start()], replacement))
        if offsets is not None:
            offsets[0].extend(range(start, match.start()))
            offsets[1].extend(range(start + 1, match.start() + 1))
            offsets[0].extend([match.start()] * len(replacement))
            offsets[1].extend([match.end()] * len(replacement))
        start = match.end()
    if offsets is not None:
        offsets[0].extend(range(start, len(text)))
        offsets[1].extend(range(start + 1, len(text) + 1))
    return "".join(parts) + text[start:]


def agrees(raw, expected):
    if raw == "<1e-12":
        return expected < 1e-12
    observed = Decimal(raw)
    if isinstance(expected, int) or (not observed and "." not in raw):
        return observed == expected
    # Respect the last decimal place actually printed, including scientific notation.
    half_step = Decimal("0.5").scaleb(observed.as_tuple().exponent)
    return abs(observed - Decimal(str(expected))) <= half_step


def numerical_checks(text, result, counts, add, capture=None):
    p, h = result["pooled"], result["heterogeneity"]
    checks = []

    def compare(label, pattern, expected):
        matches = list(re.finditer(pattern, text, re.IGNORECASE))
        if not matches:
            checks.append({"name": label, "status": "unchecked", "expected": expected})
            return
        for match in matches:
            line = text.count("\n", 0, match.start()) + 1
            observed = list(match.groups())
            correct = all(agrees(s, n) for s, n in zip(observed, expected, strict=True))
            checks.append(
                {
                    "name": label,
                    "status": "match" if correct else "different",
                    "line": line,
                    "observed": observed,
                    "expected": expected,
                }
            )
            if not correct:
                if capture:
                    for i, value in enumerate(expected, 1):
                        if not agrees(match[i], value):
                            capture(label, match.span(i), value)
                values = ", ".join(f"{v:.6g}" for v in expected)
                add(
                    "fix",
                    "numeric_mismatch",
                    f"{label} — the recalculation gives {values}.",
                    line,
                    match[0],
                )

    n = NUMBER
    compare(
        "Selection counts",
        r"Of (\d+) records, (\d+) reports from (\d+) studies",
        [counts[k] for k in ("identified", "reports_included", "studies_included")],
    )
    compare(
        "Synthesis size and estimate",
        rf"synthesis of (\d+) studies yielded\s+{n}",
        [result["k"], p["estimate"]],
    )
    compare("Pooled estimate", rf"pooled estimate (?:was|is|=)\s*{n}", [p["estimate"]])
    compare(
        "Pooled 95% interval",
        rf"(?:studies yielded|pooled estimate (?:was|is|=))[^%\n]{{1,160}}?95%\s*CI\s*\[?{n}\s*(?:to|,)\s*{n}",
        [p["lower"], p["upper"]],
    )
    compare("Cochran Q and degrees of freedom", rf"\bQ\((\d+)\)\s*=\s*{n}", [h["df"], h["q"]])
    compare("I² (%)", rf"\bI\^2\s*=\s*{n}\s*%", [h["i2_percent"]])
    compare("Between-study variance", rf"(?:\\tau|τ)\^2\s*=\s*{n}", [h["tau2"]])
    q_pattern = r"\bQ\(\d+\)\s*=\s*[-+.\deE]+\s*\(\s*p"
    probability = rf"\s*=\s*(<1e-12|{DECIMAL})"
    compare("Q p-value", q_pattern + probability, [h["p_value"]])
    if result["leave_one_out"]:
        s = result["sensitivity"]
        compare(
            "Leave-one-out range",
            rf"estimates ranged from\s+{n}\s+to\s+{n}",
            [s["minimum"], s["maximum"]],
        )
        compare(
            "Sign reversals and refits",
            r"estimate changed sign in (\d+) of (\d+) refits",
            [s["sign_reversals"], result["k"]],
        )
    if result["egger"]["status"] == "computed":
        test = result["egger"]
        compare("Egger intercept", rf"intercept was\s+{n}", [test["intercept"]])
        compare(
            "Egger degrees of freedom and t", rf"t_\{{(\d+)\}}\s*=\s*{n}", [test["df"], test["t"]]
        )
        compare("Egger p-value", r"two-sided\s+p" + probability, [test["p_value"]])
    missing = [row["name"] for row in checks if row["status"] == "unchecked"]
    if missing:
        add(
            "unchecked",
            "unparsed_statistics",
            "Check these values manually. " + ", ".join(missing) + ".",
        )
    return checks


WEIGHT = re.compile(r"(\\cite(?:\[[^]\n]*\])?\{(Report\d+)\}[^&\n]*&[^&\n]+&\s*)" + NUMBER + r"\\%")


def block_pairs(actual, wanted, add):
    """Match ordinary blocks by position and the risk of bias table by its unique label."""
    for left, right in zip_longest(actual, wanted):
        if (
            not left
            or not right
            or left[1] != right[1]
            or (LABEL in left[0]) != (LABEL in right[0])
        ):
            add(
                "unchecked",
                "block_structure",
                "The table or TikZ sequence changed. Compare the figures and tables manually.",
            )
            break
        if LABEL not in right[0]:
            yield left, right

    if bias := next((m for m in wanted if LABEL in m[0]), None):
        tables = [m for m in actual if m[1] == "longtable" and LABEL in m[0]]
        if len(tables) == 1:
            yield tables[0], bias
        else:
            add(
                "fix",
                "bias_table_changed",
                "Restore a single risk of bias table with its original label.",
            )


def compare_blocks(body, expected, weights, add, edits=None):
    """A layout edit can change the source too. Flag differences for inspection."""
    actual = list(BLOCK.finditer(body))
    wanted = list(BLOCK.finditer(expected))
    checked = []
    last_figure = next((m for m in reversed(wanted) if m[1] == "tikzpicture"), None)
    for left, right in block_pairs(actual, wanted, add):
        if right[1] == "tikzpicture":
            label = "Selection diagram" if right is wanted[0] else "Forest plot"
            if right is last_figure:
                label = "Funnel plot"
        elif LABEL in right[0]:
            label = "Risk of bias table"
        else:
            label = "Sensitivity table" if "Omitted study" in right[0] else "Study table"
        line = body.count("\n", 0, left.start()) + 1
        same = left[0].split() == right[0].split()
        checked.append({"name": label, "line": line, "status": "match" if same else "changed"})
        if not same and label == "Study table":

            def row_prefix(m):
                return m.string[m.string.rfind("\n", 0, m.start()) + 1 : m.start(3)].strip()

            expected_rows = {m[2]: row_prefix(m) for m in WEIGHT.finditer(right[0])}
            occurrences = Counter(m[2] for m in WEIGHT.finditer(left[0]))
            for match in WEIGHT.finditer(left[0]):
                key, observed = match[2], match[3]
                if key in weights and not agrees(observed, weights[key]):
                    if (
                        edits is not None
                        and occurrences[key] == 1
                        and row_prefix(match) == expected_rows.get(key)
                    ):
                        start, end = match.span(3)
                        edits.append(
                            (
                                left.start() + start,
                                left.start() + end,
                                f"{weights[key]:.2f}",
                                "Study weight",
                            )
                        )
                    add(
                        "fix",
                        "study_weight",
                        f"The recalculated weight for {key} is {weights[key]:.2f}%.",
                        line + left[0].count("\n", 0, match.start()),
                        observed + "%",
                    )
            if WEIGHT.sub(r"\1", left[0]).split() == WEIGHT.sub(r"\1", right[0]).split():
                continue
        if not same:
            pairs = zip_longest(left[0].splitlines(), right[0].splitlines(), fillvalue="")
            for i, (got, want) in enumerate(pairs):
                if got.split() != want.split():
                    add(
                        "fix" if label == "Risk of bias table" else "review",
                        "bias_table_changed" if label == "Risk of bias table" else "changed_block",
                        f"{label} differs from the regenerated source. Check data and formatting. Expected {want[:170]}",
                        line + i,
                        got,
                    )
                    break
    return checked


def review_prose(text, result, add):
    includes_zero = result["pooled"]["lower"] <= 0 <= result["pooled"]["upper"]
    rules = [
        (
            "causal_claim",
            r"\b(?:proves?|establishes?|demonstrates?) (?:a )?(?:causal|causation)|\b(?:causes|caused by)\b",
            "Check whether study design and confounding control justify causal language.",
        ),
        (
            "bias_claim",
            r"\b(?:no publication bias|publication bias (?:was|is) (?:absent|ruled out)|(?:proves?|confirms?|rules? out) (?:the absence of )?publication bias)\b",
            "Funnel asymmetry and Egger's test alone cannot establish or exclude publication bias.",
        ),
        (
            "null_claim",
            r"\b(?:proves?|demonstrates?|confirms?) (?:that there (?:is|was) )?no (?:effect|difference)\b|\b(?:proves?|establishes?) equivalence\b",
            "A nonsignificant result alone cannot establish equivalence or the absence of an effect.",
        ),
    ]
    estimate = result["pooled"]["estimate"]
    for match in re.finditer(
        r"\b(?:pooled|overall) (?:effect|estimate|result) (?:is|was) (positive|negative)\b",
        text,
        re.IGNORECASE,
    ):
        if not estimate or (match[1].lower() == "positive") != (estimate > 0):
            add(
                "review",
                "effect_direction",
                f"Check the stated direction against the pooled estimate of {estimate:.6g}.",
                text.count("\n", 0, match.start()) + 1,
                match[0],
            )
    if includes_zero:
        rules.append(
            (
                "significance_claim",
                r"\b(?:pooled|overall) (?:effect|estimate|result) (?:is|was) (?:statistically )?significant\b",
                "The recalculated pooled 95% interval includes zero. Check the test and threshold.",
            )
        )
    if result["egger"]["status"] != "computed":
        rules.append(
            (
                "egger_claim",
                r"\b(?:Egger['’]s (?:test|regression) (?:showed|found|was significant|yielded)|we regressed standardized estimates)",
                "This analysis skipped Egger's test. " + result["egger"]["reason"],
            )
        )
    for code, pattern, instruction in rules:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if re.search(
                r"\b(?:not|cannot|never|neither|nor|whether)\s+(?:\w+\s+)?$",
                text[max(0, match.start() - 32) : match.start()],
                re.IGNORECASE,
            ):
                continue
            add("review", code, instruction, text.count("\n", 0, match.start()) + 1, match[0])


def references_check(body, references, keys, add):
    if references is None:
        add(
            "unchecked",
            "no_bibliography",
            "Supply the current references.bib to check citation keys and report identities.",
        )
        return
    problems = check(body, references)
    for problem, names in problems.items():
        if names:
            label = "duplicate" if problem == "duplicates" else problem
            add(
                "review" if problem == "unused" else "fix",
                label + "_keys",
                f"Check {label} bibliography keys.",
                None,
                ", ".join(names),
            )
    fields = entries(references)
    for pid, key in keys.items():
        group = fields.get(key, [])
        if len(group) != 1:
            if not group and key not in problems["missing"]:
                add(
                    "unchecked",
                    "report_key",
                    f"Locate the reference for {pid}. Expected key {key}.",
                )
            continue
        item = group[0]
        found = paper_id(item)
        if not found:
            try:
                found = canonical(item.get("note", "").strip("{}"))
            except ValueError:
                pass
        if found and found != pid:
            add("fix", "report_id", f"Reference {key} should identify {pid}.", None, found)
        elif not found:
            add("unchecked", "no_identifier", f"Confirm the identity of {key} against {pid}.")
        if not all(item.get(k) for k in ("author", "title", "year")):
            add("review", "metadata", f"Complete the author, title and year for {key}.")


def check_selection(review, selection, included, add):
    if selection["pending"]:
        add(
            "fix",
            "incomplete_selection",
            f"Resolve {selection['pending']} unfinished selection decisions before interpreting the synthesis.",
        )
    for row in included:
        if "Retraction flag" in row["flags"]:
            add("fix", "retracted", f"Resolve the retraction flag for {row['paper_id']}.")
        if row["missing_terms"] or row["exclusion_terms"] or "Outside year range" in row["flags"]:
            add(
                "review",
                "eligibility",
                f"Explain the eligibility decision for {row['paper_id']}.",
                None,
                ", ".join(row["flags"]),
            )
    if not review.dataset.batches:
        add(
            "review",
            "search_log",
            "Supply dates and complete reproducible strategies for each source. The dataset has no dated search log.",
        )
    for index, search in enumerate(review.dataset.batches, 1):
        prefix = f"Batch {index} — " if review.dataset.searches else ""
        if not search.requests:
            add(
                "review",
                "search_details",
                "Supply the original per-source search parameters and counts.",
            )
        if search.errors:
            add(
                "review",
                "failed_sources",
                "Resolve or document failed searches.",
                None,
                prefix + ", ".join(search.errors),
            )
        if search.at_limit:
            add(
                "review",
                "search_limit",
                "Check for omitted results beyond the search limit.",
                None,
                prefix + ", ".join(search.at_limit),
            )


def check_methods(body, text, selection_text, result, from_csv, add):
    methods = statistics(result, from_csv).splitlines()[1:]
    methods += selection_text.split(r"\begin{center}", 1)[0].splitlines()[1:]
    collapsed = " ".join(body.split())
    changed = [s for s in methods if " ".join(s.split()) not in collapsed]
    if changed:
        add(
            "review",
            "methods_changed",
            "Compare the edited methods with these expected statements from the inputs.",
            None,
            " ".join(changed),
        )
    model = "random-effects" if result["model"] == "random" else "fixed-effect"
    for match in re.finditer(
        r"\b(?:fitted|used) a (random-effects|fixed-effect) model\b", text, re.IGNORECASE
    ):
        if match[1].lower() != model:
            add(
                "fix",
                "wrong_model",
                f"The supplied analysis uses a {model} model.",
                text.count("\n", 0, match.start()) + 1,
                match[0],
            )
    if result["measure"] == "mean_difference":
        a, b = map(tex, result["groups"])
        if (pos := text.find(f"({b} minus {a})")) >= 0:
            add(
                "fix",
                "reversed_groups",
                f"The fitted contrast is {a} minus {b}.",
                text.count("\n", 0, pos) + 1,
            )
    for match in re.finditer(
        r"(?:studies yielded|pooled estimate was)\s+"
        + NUMBER
        + r"\s+([^\n]{1,110}?)(?= \(95% CI|\. Between-study)",
        text,
    ):
        if match[2] != prose(tex(result["unit"])):
            add(
                "review",
                "unit_changed",
                f"Check the pooled estimate's unit against {result['unit']}.",
                text.count("\n", 0, match.start()) + 1,
                match[2],
            )


def assess(
    latex: str,
    review: Review,
    analysis: Analysis,
    references: str | None = None,
    article: Article | None = None,
    accepted_csv: str | None = None,
    *,
    edits=None,
    bias_input: BiasInput | None = None,
):
    body, title = document(latex)
    offsets = (array("I"), array("I")) if edits is not None else None
    text = prose(body, offsets)
    selection = screen(review.dataset, review.criteria, review.decisions)
    result = diagnose(analysis, accepted_csv)
    included = [r for r in selection["rows"] if r["action"] == "include"]
    keys = {r["paper_id"]: f"Report{i}" for i, r in enumerate(included, 1)}
    findings = []

    def add(level, code, message, line=None, evidence=None):
        row = {"level": level, "code": code, "message": message, "line": line}
        if evidence:
            row["evidence"] = evidence.strip()[:220]
        findings.append(row)

    check_selection(review, selection, included, add)
    if (
        article
        and article.fictional
        and not re.search(
            r"\b(?:fictional|simulated results|demonstration only)\b", text, re.IGNORECASE
        )
    ):
        add(
            "fix",
            "fictional_label",
            "Restore a visible statement that the study data are fictional.",
        )
    if re.search(r"\\(?:input|include)\s*\{", body):
        add(
            "unchecked",
            "external_files",
            "Supply the expanded manuscript. External files were not read.",
        )
    try:
        links = link_reports(article.report_ids if article else {}, included, result)
    except ValueError as exc:
        add("fix", "study_link", str(exc))
        links = None
    selection_text = selection_methods(review, selection, [])
    blocks = []
    bias = None
    if LABEL in body and not bias_input:
        add(
            "unchecked",
            "bias_inputs_missing",
            "Supply the original bias plan and PDF map to check the table.",
        )
    if links is not None:
        extra = [pid for pid in keys if pid not in links.values()]
        if extra:
            add(
                "review",
                "unpooled_reports",
                "Explain why these included reports supplied no separate estimate.",
                None,
                ", ".join(extra),
            )
        if bias_input:
            bias = bias_table(bias_input, review, result, links, keys)
            for warning in bias["warnings"]:
                add("review", "bias_assessment", warning)
        expected = "\n".join(
            [
                selection_text,
                study_table(result, links, keys),
                forest(result),
                sensitivity(result),
                bias["latex"] if bias else "",
            ]
        )
        weights = {keys[links[s["study_id"]]]: s["weight_percent"] for s in result["studies"]}
        blocks = compare_blocks(body, expected, weights, add, edits)
    else:
        add(
            "unchecked",
            "unlinked_analysis",
            "Statistics below use the supplied analysis only. Resolve study links before comparing tables or figures.",
        )
    check_methods(body, text, selection_text, result, accepted_csv is not None, add)

    def capture(label, span, value):
        first, last = span
        start, end = offsets[0][first], offsets[1][last - 1]
        edits.append((start, end, value, label))

    checks = numerical_checks(
        text, result, selection["counts"], add, capture if edits is not None else None
    )
    review_prose(text, result, add)
    references_check(body, references, keys, add)
    checklist = prisma.locate(body, title)
    counts = Counter(f["level"] for f in findings)
    report = {
        **({"risk_of_bias": bias["summary"], "bias_csv": bias["csv"]} if bias else {}),
        "summary": {level: counts[level] for level in LEVELS},
        "fictional": article.fictional if article else None,
        "findings": sorted(findings, key=lambda f: (LEVELS.index(f["level"]), f["line"] or 0)),
        "refit": {
            k: result[k]
            for k in (
                "k",
                "outcome",
                "unit",
                "measure",
                "model",
                "groups",
                "timepoint",
                "pooled",
                "heterogeneity",
                "sensitivity",
                "egger",
            )
        },
        "study_reports": links,
        "selection_counts": selection["counts"],
        "checks": checks,
        "blocks": blocks,
        "prisma": checklist,
        "limitations": LIMIT,
    }
    return report | {"markdown": markdown(report)}


def markdown(report):
    result = report["refit"]
    p, h = result["pooled"], result["heterogeneity"]
    model = "random-effects" if result["model"] == "random" else "fixed-effect"
    missing = sum(r["status"] == "not_located" for r in report["prisma"])
    lines = [
        "# Manuscript review",
        "",
        *(
            ["**Fictional example.** The data are for demonstration only.", ""]
            if report["fictional"]
            else []
        ),
        f"**{report['summary']['fix']} to fix · {report['summary']['review']} to review · {report['summary']['unchecked']} unchecked**",
        f"The PRISMA map also has {missing} items to locate manually.",
        "",
        LIMIT,
        "",
        "## Recalculation",
        "",
        f"{plain(result['outcome'])} across {result['k']} studies using the {model} model.",
        (
            f"The pooled estimate is **{p['estimate']:.6g} {plain(result['unit'])}** "
            f"(95% CI {p['lower']:.6g} to {p['upper']:.6g}). "
            f"I² = {h['i2_percent']:.2f}%, τ² = {h['tau2']:.6g}."
        ),
        "",
        "## Findings",
        "",
    ]
    for row in report["findings"]:
        location = f" · line {row['line']}" if row["line"] else ""
        lines.append(f"- **{row['level'].title()}{location}** — {plain(row['message'])}")
        if row.get("evidence"):
            lines.append("  > " + plain(row["evidence"]))
    if not report["findings"]:
        lines.append(
            "No discrepancies detected by the supported checks. Review the checklist below."
        )
    lines.extend(
        [
            "",
            "## Checks against source inputs",
            "",
            "| Check | Line | Result |",
            "| --- | ---: | --- |",
        ]
    )
    for row in report["checks"] + report["blocks"]:
        lines.append(f"| {row['name']} | {row.get('line', '—')} | {row['status']} |")
    lines.extend(
        [
            "",
            "## PRISMA 2020 reporting map",
            "",
            (
                f"**{missing} of {len(report['prisma'])} locations need manual lookup.** "
                "Line numbers are candidate passages only. Confirm completeness and applicability for every row."
            ),
            "",
            (
                f"Prompts adapted from [Page et al., BMJ 2021](https://doi.org/10.1136/bmj.n71) "
                f"and the [PRISMA checklist]({prisma.CHECKLIST}) under [CC BY 4.0]({prisma.LICENSE})."
            ),
            "",
            "| Item | Reviewer task | Candidate line |",
            "| --- | --- | ---: |",
        ]
    )
    for row in report["prisma"]:
        lines.append(f"| {row['item']} | {row['prompt']} | {row['line'] or '—'} |")
    return "\n".join(lines)
