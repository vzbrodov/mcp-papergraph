"""Make traceable, local corrections to the checked fields of a PaperGraph draft."""

import re
from bisect import bisect_right
from collections import Counter
from difflib import unified_diff

from .article import Article, probability
from .article_bias import BiasInput
from .article_figures import number
from .latex import tex
from .literature import plain
from .meta_analysis import Analysis
from .peer_review import assess, document
from .screening import Review

# A match in a discussion, a cited result or a second analysis is not enough
# to establish that a number represents this particular synthesis.
ABSTRACT = "Abstract"
RESULTS = "Quantitative synthesis"
SENSITIVITY = "Sensitivity and small-study effects"
METHODS = "Statistical methods"
DISCUSSION = "Discussion and limitations"
CONTEXTS = {
    (ABSTRACT, "Of "): {
        "Selection counts",
        "Synthesis size and estimate",
        "Pooled 95% interval",
        "I² (%)",
    },
    (RESULTS, "The pooled estimate was "): {
        "Pooled estimate",
        "Cochran Q and degrees of freedom",
        "Q p-value",
        "I² (%)",
        "Between-study variance",
    },
    (SENSITIVITY, "We refitted the model after omitting each study in turn."): {
        "Leave-one-out range",
        "Sign reversals and refits",
    },
    (SENSITIVITY, "We regressed standardized estimates on precision "): {
        "Egger intercept",
        "Egger degrees of freedom and t",
        "Egger p-value",
    },
}
BLOCKERS = {
    "incomplete_selection",
    "study_link",
    "retracted",
    "report_id",
    "duplicate_keys",
    "unit_changed",
}
TOKEN = re.compile(
    r"[-+−]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+|\\times[ \t]*10\^\{[+-]?\d+\})?|<10\^\{-12\}"
)
SECTION = re.compile(r"\\section\*?\{([^{}]+)\}")


def fields(body):
    """Locate unique generated paragraphs, preserving source offsets."""
    section = ""
    lines = {}
    for m in re.finditer(r"[^\n]+", body):
        line = m[0].strip()
        if heading := SECTION.fullmatch(line):
            section = heading[1]
            continue
        for key in CONTEXTS:
            if key[0] == section and line.startswith(key[1]):
                lines[key] = None if key in lines else m.span()
    return [(*span, CONTEXTS[key]) for key, span in lines.items() if span]


def numeric_changes(body, candidates, report, starts):
    paragraphs = fields(body)
    mentions = Counter((row.get("line"), row["name"]) for row in report["checks"])
    for start, end, value, label in candidates:
        if not TOKEN.fullmatch(body[start:end]):
            continue
        if label == "Study weight":
            # The reviewer already matched the complete study row up to its weight.
            yield start, end, value, label
            continue
        if mentions[bisect_right(starts, start), label] != 1:
            continue
        if not any(lo <= start < end <= hi and label in labels for lo, hi, labels in paragraphs):
            continue
        if label.endswith("p-value"):
            if body[start] != "<":
                if body[start - 1] != "=":
                    continue
                start -= 1
            replacement = probability(value)
        elif label == "I² (%)":
            replacement = f"{value:.1f}"
        else:
            replacement = str(value) if isinstance(value, int) else number(value)
        yield start, end, replacement, label


def prose_changes(body, report, qualify):
    """Only modify a generated method or a supported complete standalone sentence."""
    result = report["refit"]
    issues = {(f["line"], f["code"]) for f in report["findings"]}
    phrases = {
        "causal_claim": (
            "The result proves causation.",
            "The pooled estimate alone cannot establish causation.",
        ),
        "null_claim": (
            "This proves equivalence.",
            "Equivalence requires a prespecified margin and an appropriate test.",
        ),
        "significance_claim": (
            "The pooled effect was significant.",
            r"The 95\% confidence interval for the pooled effect includes zero.",
        ),
    }
    if result["egger"]["status"] == "skipped":
        phrases["egger_claim"] = (
            "Egger's test showed no publication bias.",
            "We omitted Egger's test. Publication bias remains uncertain.",
        )
    section = ""
    for i, line in enumerate(body.split("\n"), 1):
        if heading := SECTION.fullmatch(line.strip()):
            section = heading[1]
        if section == METHODS:
            if (i, "wrong_model") in issues:
                for m in re.finditer(
                    r"^We fitted a (random-effects|fixed-effect) model for ", line
                ):
                    model = "random-effects" if result["model"] == "random" else "fixed-effect"
                    if (
                        line[m.end() :].strip()
                        == f"{tex(result['outcome'])} ({tex(result['unit'])})."
                    ):
                        yield i, m.span(1), model, "Analysis model"
            if (i, "reversed_groups") in issues:
                a, b = map(tex, result["groups"])
                prefix = "We calculated the mean difference "
                old = f"({b} minus {a})"
                if line.startswith(prefix + old + " for independent groups "):
                    yield (
                        i,
                        (len(prefix), len(prefix) + len(old)),
                        f"({a} minus {b})",
                        "Group order",
                    )
        if section != DISCUSSION or not qualify:
            continue
        for code, (old, new) in phrases.items():
            if (i, code) not in issues:
                continue
            pattern = r"(?:^|(?<=[.!?])\s+)" + "(" + re.escape(old) + r")(?=\s|\\par\b|$)"
            for match in re.finditer(pattern, line):
                yield i, match.span(1), new, "Interpretation"


def apply_edits(latex, body, candidates, report, qualify):
    starts = [0] + [m.end() for m in re.finditer("\n", body)]
    edits = list(numeric_changes(body, candidates, report, starts))
    for line, (begin, end), new, label in prose_changes(body, report, qualify):
        pos = starts[line - 1]
        edits.append((pos + begin, pos + end, new, label))
    pieces, changes = [], []
    last = 0
    for start, end, new, label in sorted(edits):
        old = latex[start:end]
        if old == new or old != body[start:end]:
            continue
        if start < last:
            raise ValueError("Overlapping corrections. Check the manuscript manually.")
        line = bisect_right(starts, start)
        changes.append(
            {
                "line": line,
                "column": start - starts[line - 1] + 1,
                "field": label,
                "old": old,
                "new": new,
            }
        )
        pieces.extend((latex[last:start], new))
        last = end
    return "".join(pieces) + latex[last:], changes


def patch(original, revised):
    lines = unified_diff(
        original.splitlines(True),
        revised.splitlines(True),
        fromfile="original.tex",
        tofile="main.tex",
    )
    return "".join(s if s.endswith("\n") else s + "\n\\ No newline at end of file\n" for s in lines)


def revise(
    latex: str,
    review: Review,
    analysis: Analysis,
    references: str | None = None,
    article: Article | None = None,
    accepted_csv: str | None = None,
    qualify_claims: bool = False,
    *,
    bias_input: BiasInput | None = None,
):
    """Return both versions, an edit log, a patch and fresh reviews. No files or TeX."""
    inputs = (review, analysis, references, article, accepted_csv)
    candidates = []
    before = assess(latex, *inputs, edits=candidates, bias_input=bias_input)
    blocked = sorted({f["code"] for f in before["findings"]} & BLOCKERS)
    if blocked:
        revised, changes = latex, []
    else:
        body, _ = document(latex)
        revised, changes = apply_edits(latex, body, candidates, before, qualify_claims)
    after = assess(revised, *inputs, bias_input=bias_input)

    def unresolved(report):
        remaining = Counter(
            (r["code"], r["line"]) for r in report["findings"] if r["level"] in ("fix", "unchecked")
        )
        remaining.update(
            (r["name"], r.get("line")) for r in report["checks"] if r["status"] != "match"
        )
        return remaining

    if unresolved(after) - unresolved(before):
        raise ValueError(
            "The revision introduced an unresolved check. Inspect the original manuscript."
        )
    result = {
        "status": "blocked" if blocked else "revised" if changes else "unchanged",
        "blocked_by": blocked,
        "changes": changes,
        "before": before,
        "after": after,
        "files": {
            "original.tex": latex,
            "main.tex": revised,
            "changes.patch": patch(latex, revised),
        },
    }
    if references is not None:
        result["files"]["references.bib"] = references
    if "bias_csv" in after:
        result["files"]["risk-of-bias.csv"] = after.pop("bias_csv")
        before.pop("bias_csv", None)
    result["markdown"] = markdown(result)
    return result


def markdown(result):
    before, after = result["before"], result["after"]
    lines = [
        "# Manuscript revision",
        "",
        *(
            ["**Fictional example.** The data are for demonstration only.", ""]
            if before["fictional"]
            else []
        ),
        f"**{len(result['changes'])} edits** · {before['summary']['fix']} fixes requested · {after['summary']['fix']} still open.",
        "",
        "Line and column numbers refer to the original LaTeX source. Review both versions and the remaining findings before using the revision.",
        "",
    ]
    if result["blocked_by"]:
        lines.append(
            "Resolve these issues before revising the manuscript. "
            + ", ".join(plain(k) for k in result["blocked_by"])
            + "."
        )
    if result["changes"]:
        lines.extend(
            ["| Line | Column | Field | Original | Revision |", "| ---: | ---: | --- | --- | --- |"]
        )
        for row in result["changes"]:
            lines.append(
                f"| {row['line']} | {row['column']} | {row['field']} | {plain(row['old'])} | {plain(row['new'])} |"
            )
    lines.extend(["", "## Remaining findings", ""])
    for item in after["findings"]:
        where = f" · line {item['line']}" if item["line"] else ""
        lines.append(f"- **{item['level'].title()}{where}** — {plain(item['message'])}")
    missing = sum(row["status"] == "not_located" for row in after["prisma"])
    lines.extend(
        [
            "",
            f"The repeat review has {missing} PRISMA locations to find by hand. Verify each checklist item and any changed interpretation.",
        ]
    )
    return "\n".join(lines)
