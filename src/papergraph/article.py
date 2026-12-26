"""Generate editable review manuscripts from screened reports and refitted estimates."""

from collections import defaultdict

from pydantic import Field

from .article_bias import BiasInput, bias_table
from .article_figures import ci, flow, forest, funnel, number
from .latex import check, tex
from .manuscript import entries, paper_id
from .meta_analysis import Analysis
from .meta_diagnostics import diagnose
from .records import identifier
from .screening import Input, Name, Review, canonical, group_records, screen
from .verify import PaperID


class Article(Input):
    title: str = Field(min_length=1, max_length=300)
    objective: str = Field(min_length=1, max_length=1200)
    authors: list[Name] = Field(default_factory=list, max_length=50)
    background: str = Field(default="", max_length=4000)
    discussion: str = Field(default="", max_length=4000)
    report_ids: dict[Name, PaperID] = Field(default_factory=dict, max_length=100)
    fictional: bool = False


METHODS = r"""@article{PRISMA2020,
  author = {Page, Matthew J. and others},
  title = {The {PRISMA} 2020 statement: an updated guideline for reporting systematic reviews},
  journal = {BMJ}, volume = {372}, pages = {n71}, year = {2021},
  doi = {10.1136/bmj.n71}, note = {doi:10.1136/bmj.n71}
}

@article{PauleMandel,
  author = {Paule, Robert C. and Mandel, John},
  title = {Consensus values and weighting factors},
  journal = {Journal of Research of the National Bureau of Standards},
  volume = {87}, pages = {377--385}, year = {1982},
  doi = {10.6028/jres.087.022}, note = {doi:10.6028/jres.087.022}
}

@article{Egger1997,
  author = {Egger, Matthias and {Davey Smith}, George and Schneider, Martin and Minder, Christoph},
  title = {Bias in meta-analysis detected by a simple, graphical test},
  journal = {BMJ}, volume = {315}, pages = {629--634}, year = {1997},
  doi = {10.1136/bmj.315.7109.629}, note = {doi:10.1136/bmj.315.7109.629}
}"""


def link_reports(report_ids, selected, result):
    by_study = defaultdict(list)
    for row in selected:
        by_study[row["study_id"]].append(row["paper_id"])
    if report_ids.keys() - {s["study_id"] for s in result["studies"]}:
        raise ValueError("Give report_ids only for studies in the analysis.")
    links = {}
    for study in result["studies"]:
        name = study["study_id"]
        choices = by_study[name]
        if not choices:
            raise ValueError(f"No included report for study {name}.")
        source = study.get("source", {}).get("paper_id")
        if name in report_ids:
            chosen = canonical(report_ids[name])
            if source and source != chosen:
                raise ValueError(f"The report for {name} conflicts with the extraction CSV.")
            source = chosen
        if not source and len(choices) > 1:
            raise ValueError(f"Choose the report for {name} in report_ids.")
        if source and source not in choices:
            raise ValueError(f"Use an included report belonging to study {name}.")
        links[name] = source or choices[0]
    return links


def bibliography(review, selected, bibtex, warnings):
    """Rebuild literal fields only. Never copy BibTeX commands or preambles."""
    groups, _, _ = group_records(review.dataset.records, review.decisions)
    by_id = defaultdict(list)
    parsed = entries(bibtex) if bibtex else {}
    for key, items in parsed.items():
        for fields in items:
            if pid := paper_id(fields):
                by_id[pid].append(key)
    keys = {}
    used = set()
    blocks = [METHODS]
    for index, row in enumerate(selected, 1):
        pid = row["paper_id"]
        key = keys[pid] = f"Report{index}"
        ids = [pid, *row["merged_ids"]]
        candidates = {k for report in ids for k in by_id[report]} | (
            set(row["bib_keys"]) & parsed.keys()
        )
        if len(candidates) > 1:
            raise ValueError(f"Ambiguous bibliography for {pid}. Keep one matching entry.")
        fields = {}
        if candidates:
            candidate = candidates.pop()
            if candidate in used:
                raise ValueError(f"Bibliography key {candidate} matches multiple reports.")
            used.add(candidate)
            items = parsed[candidate]
            if len(items) != 1:
                raise ValueError(f"Duplicate bibliography key for {pid}.")
            fields = items[0]
            if (found := paper_id(fields)) and found not in ids:
                raise ValueError(f"Bibliography ID does not match {pid}.")
        title = fields.get("title") or row["title"]
        if fields.get("title"):
            title = title.replace("{", "").replace("}", "")
        year = fields.get("year") or next((str(r.year) for r in groups[pid] if r.year), "")
        author = fields.get("author", "")
        if not title or not year or not author:
            warnings.append(f"Verify incomplete reference metadata for {pid}.")
        if {"Different years", "Different titles"} & set(row["flags"]):
            warnings.append(f"Check conflicting records merged under {pid}.")
        values = {
            "author": author,
            "title": title or pid,
            "year": year,
            "howpublished": fields.get("journal") or fields.get("booktitle"),
            "note": pid,
        }
        lines = [f"  {k} = {{{{{tex(v)}}}}}" for k, v in values.items() if v]
        if not pid.startswith("local:"):
            source, value = identifier(pid)
            field = {"crossref": "doi", "arxiv": "eprint", "ads": "bibcode", "openalex": "url"}[
                source
            ]
            if source == "openalex":
                value = "https://openalex.org/" + value
            lines.append(f"  {field} = {{{tex(value)}}}")
        blocks.append(f"@misc{{{key},\n" + ",\n".join(lines) + "\n}")
    return keys, "\n\n".join(blocks) + "\n"


PREAMBLE = r"""% Compile with pdfLaTeX, BibTeX, pdfLaTeX, pdfLaTeX.
\documentclass[11pt,a4paper]{article}
\usepackage[margin=23mm,headheight=16pt]{geometry}
\usepackage{iftex}
\ifPDFTeX
\usepackage[utf8]{inputenc}
\DeclareUnicodeCharacter{2212}{\ensuremath{-}}
\else
\usepackage{fontspec}
\IfFontExistsTF{Noto Serif}{\setmainfont{Noto Serif}}{}
\IfFontExistsTF{Noto Sans}{\setsansfont{Noto Sans}}{}
\fi
\usepackage{amsmath,booktabs,longtable,caption,tikz,fancyhdr,titlesec}
\usepackage[hidelinks]{hyperref}
\definecolor{ink}{HTML}{193449}
\definecolor{teal}{HTML}{006B62}
\definecolor{sand}{HTML}{F6EEE5}
\color{ink}
\setlength{\parindent}{0pt}
\setlength{\parskip}{5pt}
\setlength{\emergencystretch}{3em}
\setlength{\tabcolsep}{5pt}
\renewcommand{\arraystretch}{1.19}
\captionsetup{font={small,sf},labelfont={bf,color=teal},labelsep=period,hypcap=false}
\titleformat{\section}{\large\sffamily\bfseries\color{teal}}{\thesection}{.7em}{}
\titlespacing*{\section}{0pt}{11pt}{3pt}
\pagestyle{fancy}\fancyhf{}
\fancyhead[L]{\sffamily\footnotesize SYSTEMATIC REVIEW \quad / \quad META-ANALYSIS}
\fancyfoot[R]{\sffamily\footnotesize\thepage}
\raggedbottom
"""


def selection_methods(review, selection, warnings):
    sources = ", ".join(f"{tex(name)} ({n})" for name, n in selection["by_source"].items())
    lines = [r"\section{Search and selection}", f"The review drew records from {sources}."]
    if review.dataset.batches:
        warnings.append("The recorded search was capped. Check coverage and search dates.")
    for search in review.dataset.batches:
        lines.append(
            f"The recorded search on {tex(search.searched_at.isoformat())} used "
            f"“{tex(search.query)}” in {', '.join(search.sources)} "
            f"with a limit of {search.per_source} records per source."
        )
        if search.errors:
            lines.append("Searches failed for " + ", ".join(search.errors) + ".")
        if search.at_limit:
            lines.append("The search reached its limit for " + ", ".join(search.at_limit) + ".")
    if not review.dataset.batches:
        warnings.append(
            "The dataset has no search log. Supply the search dates and full strategies."
        )
        lines.append("The supplied records contain no dated search log.")
    rules = review.criteria

    def phrases(values):
        return ", ".join(f"“{tex(v)}”" for v in values)

    if rules.include:
        lines.append("Screening flagged records missing " + phrases(rules.include) + ".")
    if rules.exclude:
        lines.append("Screening flagged matches for " + phrases(rules.exclude) + ".")
    if rules.from_year:
        lines.append(f"The year filter flagged dates before {rules.from_year}.")
    if rules.to_year:
        lines.append(f"The year filter flagged dates after {rules.to_year}.")
    lines.append(
        "Recorded reviewer decisions determined inclusion. Reports sharing a study ID were counted as one study."
    )
    for action, label in [
        ("exclude_screening", "at screening"),
        ("exclude_full_text", "after full-text assessment"),
    ]:
        reasons = selection["reasons"][action]
        if reasons:
            reasons_text = ", ".join(f"“{tex(v)}” ({n})" for v, n in reasons.items())
            lines.append(f"Reviewers recorded {reasons_text} as grounds for exclusion {label}.")
    lines.append(flow(selection["counts"]))
    return "\n".join(lines)


def statistics(result, from_csv):
    model = "random-effects" if result["model"] == "random" else "fixed-effect"
    lines = [
        r"\section{Statistical methods}",
        f"We fitted a {model} model for {tex(result['outcome'])} ({tex(result['unit'])}).",
    ]
    if result["timepoint"]:
        lines.append(f"The selected time point was {tex(result['timepoint'])}.")
    lines.append(
        "Inputs came from accepted extraction rows."
        if from_csv
        else "The analysis used the supplied study summaries."
    )
    if result["measure"] == "mean_difference":
        lines.append(
            f"We calculated the mean difference ({tex(result['groups'][0])} minus {tex(result['groups'][1])}) for independent groups "
            r"and used sampling variance \(s_1^2/n_1+s_2^2/n_2\)."
        )
    elif result["measure"] == "mean":
        if result["groups"]:
            lines.append(f"We pooled means for {tex(result['groups'][0])}.")
        lines.append(r"We used sampling variance \(s^2/n\) for each mean.")
    else:
        lines.append("We squared the supplied standard errors to obtain sampling variances.")
    lines.append(
        r"We estimated between-study variance \(\tau^2\) by the Paule--Mandel method \cite{PauleMandel}."
    )
    lines.append(
        r"We used inverse-variance weights \(1/(v_i+\tau^2)\)."
        if result["model"] == "random"
        else r"We used fixed-effect weights \(1/v_i\). The estimate of \(\tau^2\) was diagnostic only."
    )
    lines.append(
        r"Intervals use the normal approximation. We calculated Cochran's \(Q\) with fixed-effect weights and derived \(I^2\) from \(Q\)."
    )
    return "\n".join(lines)


def study_table(result, links, keys):
    measure = result["measure"]
    headers = {
        "mean": "Mean (SD), n",
        "mean_difference": "First vs. second, mean (SD), n",
        "estimate": "Estimate (SE)",
    }
    lines = [
        r"\begingroup\small\setlength{\tabcolsep}{3pt}",
        r"\begin{longtable}{@{}r p{4.2cm} p{6.4cm} r@{}}",
        r"\caption{Studies contributing to the synthesis in " + tex(result["unit"]) + r".}\\",
        r"\toprule No. & Study and source & " + headers[measure] + r" & Weight \\ \midrule\endhead",
        r"\bottomrule\endfoot",
    ]

    def values(a):
        return rf"\({number(a['mean'])}\) (\({number(a['sd'])}\)), {a['n']}"

    for index, row in enumerate(result["studies"], 1):
        data = row["input"]
        name = row["study_id"]
        cited = keys[links[name]]
        pages = sorted({r["page"] for r in row.get("source", {}).get("rows", [])})
        locator = ""
        if pages:
            prefix = "p." if len(pages) == 1 else "pp."
            locator = f"[PDF {prefix}~" + ", ".join(map(str, pages)) + "]"
        ref = tex(name) + r" \cite" + locator + "{" + cited + "}"
        if measure == "estimate":
            value = rf"\({number(data['estimate'])}\) (\({number(data['se'])}\))"
        elif measure == "mean":
            value = values(data)
        else:
            value = values(data["first"]) + " vs. " + values(data["second"])
        lines.append(rf"{index} & {ref} & {value} & {row['weight_percent']:.2f}\% \\")
    return "\n".join([*lines, r"\end{longtable}\endgroup"])


def probability(p):
    return "=" + number(p) if p >= 1e-12 else r"<10^{-12}"


def sensitivity(result):
    lines = [r"\section{Sensitivity and small-study effects}"]
    summary = result["sensitivity"]
    if rows := result["leave_one_out"]:
        lines.append(
            r"We refitted the model after omitting each study in turn. The estimates ranged from "
            rf"\({number(summary['minimum'])}\) to \({number(summary['maximum'])}\) {tex(result['unit'])}. "
            rf"The estimate changed sign in {summary['sign_reversals']} of {len(rows)} refits."
        )
        lines.extend(
            [
                r"\begingroup\small\begin{longtable}{@{}p{4.2cm}rrr@{}}",
                r"\caption{Leave-one-out estimates. Change is relative to the full model.}\\",
                r"\toprule Omitted study & Estimate [95\% CI] & Change & $I^2$ \\ \midrule\endhead",
                r"\bottomrule\endfoot",
            ]
        )
        for r in rows:
            lines.append(
                rf"{tex(r['omitted'])} & {ci(r)} & \({number(r['change'])}\) & {r['i2_percent']:.1f}\% \\"
            )
        lines.append(r"\end{longtable}\endgroup")
    else:
        lines.append("With two studies, leaving one out would prevent pooling.")
    test = result["egger"]
    if test["status"] == "computed":
        lines.append(
            r"We regressed standardized estimates on precision \cite{Egger1997}. "
            rf"The intercept was \({number(test['intercept'])}\) "
            rf"(\(t_{{{test['df']}}}={number(test['t'])}\), two-sided \(p{probability(test['p_value'])}\))."
        )
    elif result["k"] < 10:
        lines.append(
            r"We omitted Egger's regression \cite{Egger1997} because the test has low power "
            "with fewer than ten studies."
        )
    else:
        lines.append(r"We omitted Egger's regression \cite{Egger1997}. " + tex(test["reason"]))
    return "\n".join([*lines, funnel(result)])


def draft(
    article: Article,
    review: Review,
    analysis: Analysis,
    accepted_csv=None,
    bibtex=None,
    *,
    bias_input: BiasInput | None = None,
):
    selection = screen(review.dataset, review.criteria, review.decisions)
    if selection["pending"]:
        raise ValueError("Complete screening and retrieval before drafting the article.")
    included = [row for row in selection["rows"] if row["action"] == "include"]
    if any("Retraction flag" in row["flags"] for row in included):
        raise ValueError("Resolve the retraction flag on an included report before drafting.")
    result = diagnose(analysis, accepted_csv)
    links = link_reports(article.report_ids, included, result)
    warnings = [
        "Verify all source records, study independence, risk of bias and reporting disclosures before submission.",
        *result["warnings"],
    ]
    keys, references = bibliography(review, included, bibtex, warnings)
    c = selection["counts"]
    pooled, h = result["pooled"], result["heterogeneity"]
    unit = tex(result["unit"])
    label = "FICTIONAL EXAMPLE" if article.fictional else "DRAFT"
    abstract = (
        rf"Of {c['identified']} records, {c['reports_included']} reports from "
        rf"{c['studies_included']} studies met the recorded criteria. "
        rf"The synthesis of {result['k']} studies yielded \({number(pooled['estimate'])}\) {unit} "
        rf"(95\% CI \({number(pooled['lower'])}\) to \({number(pooled['upper'])}\), "
        rf"\(I^2={h['i2_percent']:.1f}\%\))."
    )
    lines = [
        PREAMBLE,
        r"\fancyhead[R]{\sffamily\footnotesize\color{teal}" + label + "}",
        r"\begin{document}",
        r"{\sffamily\bfseries\LARGE " + tex(article.title) + r"\par}",
        r"\textsf{" + tex(", ".join(article.authors)) + "}" if article.authors else "",
        r"\textbf{Demonstration only.} The study records and measurements are fictional."
        if article.fictional
        else "",
        r"\section*{Abstract}",
        tex(article.objective),
        abstract,
    ]
    if article.background:
        lines.extend([r"\section{Background}", tex(article.background)])
    lines.extend(
        [
            selection_methods(review, selection, warnings),
            statistics(result, accepted_csv is not None),
            r"\clearpage",
            r"\section{Quantitative synthesis}",
            (
                rf"The pooled estimate was \({number(pooled['estimate'])}\) {unit}. "
                rf"Between-study variation gave \(Q({h['df']})={number(h['q'])}\) "
                rf"(\(p{probability(h['p_value'])}\)), \(I^2={h['i2_percent']:.1f}\%\) and "
                rf"\(\tau^2={number(h['tau2'])}\)."
            ),
            study_table(result, links, keys),
            forest(result),
        ]
    )
    extra = [r for r in included if r["paper_id"] not in links.values()]
    if extra:
        warnings.append(
            "Explain why some eligible reports did not contribute to the pooled estimates."
        )
        lines.append(r"\subsection*{Additional reports in the review}")
        for row in extra:
            lines.append(
                tex(row["study_id"])
                + r" \cite{"
                + keys[row["paper_id"]]
                + r"} did not supply a separate estimate.\par"
            )
    lines.append(sensitivity(result))
    bias = None
    if bias_input:
        bias = bias_table(bias_input, review, result, links, keys)
        lines.append(bias["latex"])
        warnings.extend(bias["warnings"])
    lines.append(r"\section{Discussion and limitations}")
    if article.discussion:
        lines.append(tex(article.discussion) + r"\par")
    else:
        warnings.append("Add the authors' interpretation and context for this outcome.")
    lines.append(
        "The analysis assumes independent studies and a common measurement scale. "
        "Normal intervals may be too narrow when few studies contribute. "
        "Funnel asymmetry alone cannot establish or exclude selective reporting."
    )
    if article.fictional:
        lines.append("These simulated results support no empirical conclusion.")
    lines.extend(
        [
            r"\begingroup\small\setlength{\parskip}{1pt}",
            r"\bibliographystyle{unsrt}",
            r"\bibliography{references}",
            r"\endgroup",
            r"\end{document}",
        ]
    )
    latex = "\n".join(lines) + "\n"
    if any(check(latex, references).values()):
        raise ValueError("Check the generated citations and bibliography for conflicting keys.")
    files = {"main.tex": latex, "references.bib": references}
    if "search_csv" in selection:
        files["search-log.csv"] = selection["search_csv"]
    if bias:
        files["risk-of-bias.csv"] = bias["csv"]
    return {
        "files": files,
        **({"risk_of_bias": bias["summary"]} if bias else {}),
        "counts": c,
        "k": result["k"],
        "pooled": pooled,
        "heterogeneity": h,
        "study_reports": links,
        "citation_keys": keys,
        "warnings": warnings,
    }
