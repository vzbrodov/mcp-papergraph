"""Prepare journal-specific copies of single-file PaperGraph manuscripts offline."""

import csv
import io
import re
from importlib.resources import files
from typing import Annotated, Literal

from pydantic import Field, model_validator

from . import prisma
from .article import PREAMBLE, Article
from .article_bias import BiasInput
from .latex import CITE, tex
from .literature import plain
from .manuscript import IGNORE, blank
from .meta_analysis import Analysis
from .peer_review import assess, document, prose
from .screening import Input, Name, Review
from .search_log import log_rows, search_csv

Statement = Annotated[str, Field(min_length=1, max_length=1500)]
Limit = Annotated[int, Field(ge=1, le=10000)]


class Journal(Input):
    name: Name
    title_characters: Limit | None = None
    short_title_characters: Limit | None = None
    abstract_words: Limit | None = None
    abstract_citations: bool = True
    line_numbers: bool = True
    double_spacing: bool = True
    separate_figures: bool = False
    bibliography: Literal["unsrt", "plain", "abbrv"] = "unsrt"


PLOS = Journal(
    name="PLOS ONE",
    title_characters=250,
    short_title_characters=100,
    abstract_words=300,
    abstract_citations=False,
    separate_figures=True,
)
GUIDE = "https://journals.plos.org/plosone/s/submission-guidelines"
LATEX_GUIDE = "https://journals.plos.org/plosone/s/latex"


class Author(Input):
    name: Name
    affiliation: Statement
    contributions: Statement | None = None


class Submission(Input):
    journal: Literal["plos_one"] | Journal
    authors: list[Author] = Field(min_length=1, max_length=50)
    corresponding_author: Name
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    short_title: Statement | None = None
    contribution: Statement
    prior_work: Statement | None = None
    prior_contact: Statement | None = None
    suggested_editors: Statement | None = None
    opposed_reviewers: Statement | None = None
    funding: Statement | None = None
    competing_interests: Statement | None = None
    data_availability: Statement | None = None
    acknowledgments: Statement | None = None

    @model_validator(mode="after")
    def validate_authors(self):
        names = [a.name for a in self.authors]
        if len(names) != len(set(names)) or self.corresponding_author not in names:
            raise ValueError("Give unique author names and select one of them for correspondence.")
        return self


# Match the standard PaperGraph figure wrapper. Leave arbitrary TeX alone.
PICTURE = re.compile(
    r"\\begin\{center\}\\begin\{minipage\}\{\\linewidth\}\\centering\s*"
    r"(\\begin\{tikzpicture\}.*?\\end\{tikzpicture\})\s*"
    r"(\\captionof\{figure\}\{[^\n]+\})\s*\\end\{minipage\}\\end\{center\}",
    re.DOTALL,
)
FIGURE = r"""\documentclass[11pt,border=3pt]{standalone}
\usepackage{amsmath,tikz}
\definecolor{ink}{HTML}{193449}
\definecolor{teal}{HTML}{006B62}
\definecolor{sand}{HTML}{F6EEE5}
\begin{document}
"""
PLOS_HEAD = r"""\documentclass[10pt,letterpaper]{article}
\usepackage[top=0.85in,left=2.75in,footskip=0.75in]{geometry}
\usepackage{amsmath,amssymb,changepage,textcomp,cite,nameref,hyperref}
\IfFileExists{marvosym.sty}{\usepackage{marvosym}}{}
\usepackage[right]{lineno}
\usepackage[nopatch=eqnum]{microtype}
\DisableLigatures[f]{encoding = *, family = *}
\usepackage[table]{xcolor}
\usepackage{array,booktabs,longtable,setspace,lastpage,fancyhdr,graphicx,epstopdf}
\usepackage[aboveskip=1pt,labelfont=bf,labelsep=period,justification=raggedright,singlelinecheck=off,hypcap=false]{caption}
\renewcommand{\figurename}{Fig}
\makeatletter
\renewcommand{\@biblabel}[1]{\quad#1.}
\makeatother
\raggedright
\setlength{\parindent}{0.5cm}
\setlength{\emergencystretch}{3em}
\textwidth 5.25in
\textheight 8.75in
\pagestyle{fancy}\fancyhf{}
\rfoot{\thepage/\pageref{LastPage}}
\renewcommand{\headrulewidth}{0pt}
\renewcommand{\footrulewidth}{1pt}
\fancyfootoffset[L]{2.25in}
\hypersetup{hidelinks}
\DeclareUnicodeCharacter{2212}{\ensuremath{-}}
"""


def title_page(sub, title):
    affiliations = list(dict.fromkeys(a.affiliation for a in sub.authors))
    names = []
    for author in sub.authors:
        marker = str(affiliations.index(author.affiliation) + 1)
        if author.name == sub.corresponding_author:
            marker += "*"
        names.append(tex(author.name) + r"\textsuperscript{" + marker + "}")
    lines = [
        r"\vspace*{0.2in}\begin{flushleft}",
        r"{\bfseries\LARGE " + tex(title) + r"\par}",
        r"\bigskip",
    ]
    if sub.short_title:
        lines.extend([r"\textbf{Short title}\quad " + tex(sub.short_title) + r"\par", r"\bigskip"])
    lines.extend([", ".join(names) + r"\par", r"\bigskip"])
    for idx, value in enumerate(affiliations, 1):
        lines.append(rf"\textbf{{{idx}}}\quad {tex(value)}\par")
    lines.extend(
        [r"\bigskip", r"\textbf{* Correspondence}\quad " + tex(sub.email), r"\end{flushleft}"]
    )
    return "\n".join(lines)


def cover(sub, journal, title, fictional):
    paragraphs = [
        "Dear Editors,",
        f"Please consider “{title}” for {journal.name} as a systematic review and meta-analysis.",
        sub.contribution,
    ]
    if fictional:
        paragraphs[1] = (
            f"“{title}” is a fictional systematic review and meta-analysis prepared to demonstrate the {journal.name} submission format."
        )
        paragraphs.insert(0, "FICTIONAL EXAMPLE — DO NOT SUBMIT")
    if sub.prior_work:
        paragraphs.append(sub.prior_work)
    for label, value in [
        ("Prior correspondence", sub.prior_contact),
        ("Suggested editors", sub.suggested_editors),
        ("Opposed reviewers", sub.opposed_reviewers),
    ]:
        if value:
            paragraphs.append(label + " — " + value)
    paragraphs += ["Sincerely,", sub.corresponding_author, sub.email]
    letter = (
        r"""\documentclass[11pt,letterpaper]{article}
\usepackage[margin=1in]{geometry}
\usepackage{parskip}
\setlength{\parskip}{11pt}
\linespread{1.1}
\pagestyle{empty}
\begin{document}
\begin{flushleft}
"""
        + "\n\n".join(
            (r"\textbf{" + tex(p) + r"}" if fictional and i == 0 else tex(p))
            for i, p in enumerate(paragraphs)
        )
        + "\n\\end{flushleft}\n\\end{document}\n"
    )
    return {"cover-letter.txt": "\n\n".join(paragraphs) + "\n", "cover-letter.tex": letter}


def split_figures(body, output):
    masked = IGNORE.sub(blank, body)
    matches = list(PICTURE.finditer(masked))
    if len(matches) != masked.count(r"\begin{tikzpicture}") or len(matches) < 3:
        raise ValueError("Keep each PaperGraph TikZ figure with its original caption wrapper.")
    parts = []
    pos = 0
    for i, m in enumerate(matches, 1):
        picture = body[m.start(1) : m.end(1)]
        caption = body[m.start(2) : m.end(2)]
        if picture.count(r"\begin{tikzpicture}") != 1 or picture.count(r"\end{tikzpicture}") != 1:
            raise ValueError("Check for missing figure captions or nested figures.")
        if i == 1:
            marker, subject = "Records identified", "the study selection process"
        elif i == len(matches):
            marker, subject = "Standard error", "study estimates against their standard errors"
        else:
            marker, subject = "Estimate and 95", "the individual and pooled estimates"
        if marker not in m[1]:
            raise ValueError(f"Check the type and order of Fig{i} before extracting figures.")
        output[f"Fig{i}.tex"] = FIGURE + picture + "\n\\end{document}\n"
        parts.extend(
            [body[pos : m.start()], rf"Fig~{i} shows {subject}.\par", "\n", caption, r"\par"]
        )
        pos = m.end()
    return "".join(parts) + body[pos:]


def format_manuscript(source, article, sub, journal, title, output):
    plos = sub.journal == "plos_one"
    source = source.removeprefix("\ufeff").replace("\r\n", "\n")
    label = "FICTIONAL EXAMPLE" if article.fictional else "DRAFT"
    header = r"\fancyhead[R]{\sffamily\footnotesize\color{teal}" + label + "}"
    author_line = r"\textsf{" + tex(", ".join(article.authors)) + "}" if article.authors else ""
    prefix = "\n".join(
        [
            PREAMBLE,
            header,
            r"\begin{document}",
            r"{\sffamily\bfseries\LARGE " + tex(article.title) + r"\par}",
            author_line,
            "",
        ]
    )
    if not source.startswith(prefix):
        raise ValueError(
            "Check the original PaperGraph preamble, fictional label, title and byline against article.json."
        )
    body = source[len(prefix) :]
    anchor = r"\section*{Abstract}"
    note, sep, body = body.partition(anchor)
    active = IGNORE.sub(blank, source[len(prefix) :])
    if (
        not sep
        or anchor in body
        or active.count(anchor) != 1
        or active.count(r"\end{document}") != 1
        or r"\bibliography{references}" not in active
        or not body.strip().endswith(r"\end{document}")
    ):
        raise ValueError(
            "Supply one complete PaperGraph manuscript with an abstract and references."
        )
    if re.search(
        r"\\(?:input|include|includegraphics|externaldocument)\b", IGNORE.sub(blank, body + note)
    ):
        raise ValueError(
            "Use a self-contained manuscript. Resolve external files before packaging."
        )
    if journal.separate_figures:
        body = split_figures(body, output)
    preamble = (
        PLOS_HEAD if plos else PREAMBLE + "\n" + header + "\n" + r"\usepackage{lineno,setspace}"
    )
    if plos:
        # Keep the generated tables within the narrower text column.
        for old, new in [
            (r"\section{Background}", r"\section*{Introduction}"),
            (
                r"\section{Search and selection}",
                r"\section*{Materials and methods}" + "\n" + r"\subsection*{Search and selection}",
            ),
            (r"\section{Statistical methods}", r"\subsection*{Statistical methods}"),
            ("\\clearpage\n\\section{Quantitative synthesis}", r"\section*{Results}"),
            (
                r"\section{Sensitivity and small-study effects}",
                r"\subsection*{Sensitivity and small-study effects}",
            ),
            (r"\section{Discussion and limitations}", r"\section*{Discussion}"),
            (r"p{4.2cm} p{6.4cm}", r"p{3.4cm} p{5.7cm}"),
            (
                r"\begingroup\small\setlength{\tabcolsep}",
                r"Table~1 lists the study inputs and weights.\par"
                + "\n"
                + r"\begingroup\singlespacing\small\setlength{\tabcolsep}",
            ),
            (
                r"\begingroup\small\begin{longtable}",
                r"Table~2 reports the estimates after each omission.\par"
                + "\n"
                + r"\begingroup\singlespacing\small\begin{longtable}",
            ),
        ]:
            body = body.replace(old, new)
        if article.fictional:
            preamble += r"\lfoot{\sffamily FICTIONAL EXAMPLE}"
    style = "plos2025" if plos else journal.bibliography
    if body.count(r"\bibliographystyle{unsrt}") != 1:
        raise ValueError("Check the PaperGraph bibliography style before conversion.")
    body = body.replace(r"\bibliographystyle{unsrt}", r"\bibliographystyle{" + style + "}")
    closing = r"\begingroup\small\setlength{\parskip}{1pt}"
    if body.count(closing) != 1:
        raise ValueError("Check the PaperGraph bibliography section.")
    endnotes = []
    if sub.acknowledgments:
        endnotes.extend([r"\section*{Acknowledgments}", tex(sub.acknowledgments)])
    if journal.line_numbers:
        endnotes.append(r"\nolinenumbers")
    body = body.replace(closing, "\n".join([*endnotes, closing]))
    return "\n".join(
        [
            preamble,
            r"\begin{document}",
            title_page(sub, title),
            note.rstrip(),
            r"\clearpage",
            r"\doublespacing" if journal.double_spacing else "",
            r"\linenumbers" if journal.line_numbers else "",
            anchor + body,
        ]
    )


def reporting_map(source):
    body, title = document(source)
    rows = prisma.locate(body, title)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        ["item", "reviewer_task", "candidate_source_line", "confirmed_page", "author_comment"]
    )
    for row in rows:
        writer.writerow([row["item"], row["prompt"], row["line"], "", ""])
    return stream.getvalue(), sum(r["line"] is None for r in rows)


def portal(sub, journal, title):
    lines = ["# Author worksheet", "", plain(journal.name), "", plain(title), ""]
    if sub.journal == "plos_one":
        lines.extend(
            [
                "Select Research Article in the portal and identify the systematic review and meta-analysis in the letter.",
                "",
            ]
        )
    for author in sub.authors:
        lines.append(
            f"- {plain(author.name)} — {plain(author.contributions or 'Confirm author roles')}"
        )
    for field in ["funding", "competing_interests", "data_availability"]:
        lines.extend(
            [
                "",
                "## " + field.replace("_", " ").capitalize(),
                "",
                plain(getattr(sub, field) or "Author input needed."),
            ]
        )
    lines.extend(
        [
            "",
            "Confirm authorship, permission to submit, related manuscripts and any other required disclosures with all authors.",
        ]
    )
    return "\n".join(lines) + "\n"


def prepare(
    latex: str,
    references: str,
    article: Article,
    review: Review,
    analysis: Analysis,
    submission: Submission,
    accepted_csv: str | None = None,
    *,
    bias_input: BiasInput | None = None,
):
    """Prepare text files only. Never compile, upload or contact an editor."""
    sub = submission
    plos = sub.journal == "plos_one"
    journal = PLOS if plos else sub.journal
    if article.authors and article.authors != [a.name for a in sub.authors]:
        raise ValueError("Reconcile the author names and order with article.json.")
    checked = assess(
        latex, review, analysis, references, article, accepted_csv, bias_input=bias_input
    )
    title = article.title
    if plos and not re.search(r"systematic review|meta-analysis", title, re.IGNORECASE):
        title += " — a systematic review and meta-analysis"
    output = cover(sub, journal, title, article.fictional)
    main = format_manuscript(latex, article, sub, journal, title, output)
    if plos:
        output["plos2025.bst"] = (
            files("papergraph").joinpath("plos2025.bst").read_text(encoding="ascii")
        )
        # The PLOS style already prints the DOI from its own field.
        references = re.sub(r"(doi = \{([^{}]+)\}), note = \{doi:\2\}", r"\1", references)
    output["main.tex"] = main
    output["references.bib"] = references
    output["checks/source-review.md"] = checked["markdown"] + "\n"
    output["checks/portal.md"] = portal(sub, journal, title)
    output["checks/prisma.csv"], missing = reporting_map(main)
    body, _ = document(main)
    abstract = re.split(r"\\section\*?\{", body.split(r"\section*{Abstract}", 1)[1], maxsplit=1)[0]
    words = re.findall(r"\b\w+(?:[-’'.]\w+)*\b", re.sub(r"\\[a-zA-Z]+", " ", prose(abstract)))
    counts = {
        "title_characters": len(title),
        "short_title_characters": len(sub.short_title or ""),
        "abstract_words": len(words),
        "figures": IGNORE.sub(blank, latex).count(r"\begin{tikzpicture}"),
        "tables": body.count(r"\begin{longtable}"),
        "prisma_unlocated": missing,
    }
    blockers = []
    if article.fictional or re.search(r"\bfictional example\b", latex, re.IGNORECASE):
        blockers.append("Fictional study data. Do not submit this demonstration.")
    if checked["summary"]["fix"]:
        blockers.append(
            f"Resolve {checked['summary']['fix']} required corrections in the source review."
        )
    if any(row["code"] == "block_structure" for row in checked["findings"]):
        blockers.append(
            "Reconcile the order and number of tables and figures with the source review."
        )
    if not words:
        blockers.append("Supply the abstract.")
    for field in ("title_characters", "short_title_characters", "abstract_words"):
        limit = getattr(journal, field)
        if limit and counts[field] > limit:
            blockers.append(
                f"Reduce {field.replace('_', ' ')} from {counts[field]} to at most {limit}."
            )
    if not journal.abstract_citations and CITE.search(abstract):
        blockers.append("Remove citations from the abstract.")
    required = ["funding", "competing_interests", "data_availability"]
    if journal.short_title_characters:
        required.append("short_title")
    if plos:
        required += ["prior_work", "prior_contact", "suggested_editors", "opposed_reviewers"]
        if r"\section*{Introduction}" not in body:
            blockers.append("Add an introduction to the manuscript.")
        if re.search(r"\\footnote(?:mark|text)?\b", body):
            blockers.append("Move footnote content into the manuscript or references.")
        for author in sub.authors:
            if not author.contributions:
                blockers.append(f"Confirm contributions for {author.name}.")
    for field in required:
        if not getattr(sub, field):
            blockers.append("Supply or explicitly address " + field.replace("_", " ") + ".")
    tasks = [
        f"Inspect the source review ({checked['summary']['review']} flagged, {checked['summary']['unchecked']} unchecked).",
        f"Complete the PRISMA worksheet against the final PDF. Locate {missing} items manually and verify the other candidates.",
        "Check the estimated abstract count, author order, letter, figures, citations and disclosures against the current journal instructions.",
    ]
    if rows := log_rows(review.dataset.batches):
        output["checks/search-log.csv"] = search_csv(rows)
        tasks.insert(
            0, "Verify the search strategies, coverage and limits in checks/search-log.csv."
        )
    elif review.dataset.search:
        tasks.insert(0, "Supply the original per-source search parameters and counts.")
    else:
        tasks.insert(0, "Supply the missing dated search log and complete search strategies.")
    if "risk_of_bias" in checked:
        output["checks/risk-of-bias.csv"] = checked["bias_csv"]
        pending = checked["risk_of_bias"]["pending"]
        if pending:
            tasks.append(
                f"Complete the {pending} pending risk-of-bias judgments in the source plan and regenerate the table."
            )
        tasks.append("Check the evidence and describe the assessment method and reviewer process.")
    if plos:
        tasks.extend(
            [
                "Check the corresponding author's ORCID and contribution roles in the portal.",
                "State whether a protocol exists in Methods. If applicable, supply it and include registration details in the abstract.",
                "Check the single-page letter, figure files and completed PRISMA supporting document before selecting individual uploads.",
            ]
        )
    result = {
        "limits": {name: getattr(journal, name, None) for name in counts},
        "journal": journal.name,
        "title": title,
        "counts": counts,
        "blockers": blockers,
        "tasks": tasks,
        "source_summary": checked["summary"],
        **({"risk_of_bias": checked["risk_of_bias"]} if "risk_of_bias" in checked else {}),
        "files": output,
    }
    checklist(result)
    return result


def checklist(result):
    blockers = result["blockers"]
    result["status"] = "blocked" if blockers else "author_review"
    journal = result["journal"]
    limits = result["limits"]
    lines = [
        "# Submission checks",
        "",
        f"**{plain(journal)} · {result['status'].replace('_', ' ')}**",
        "",
        plain(result["title"]),
        "",
        "## Resolve before submission",
        "",
    ]
    lines.extend(
        "- " + plain(b)
        for b in blockers or ["No automatic blockers found. Author review is still required."]
    )
    lines.extend(
        [
            "",
            "## Author review",
            "",
            *["- " + t for t in result["tasks"]],
            "",
            "## Manuscript measurements",
            "",
            "| Measure | Count | Profile limit |",
            "| --- | ---: | ---: |",
        ]
    )
    for key, count in result["counts"].items():
        lines.append(
            f"| {key.replace('_', ' ').capitalize().replace('Prisma', 'PRISMA')} | {count} | {limits[key] or '—'} |"
        )
    lines.extend(
        [
            "",
            "Source-review line numbers refer to the input manuscript. PRISMA candidates refer to the formatted main.tex. Abstract word counts are estimates.",
            "",
            "Keep checks/ for the authors. The submission system needs selected files only. Nothing has been uploaded.",
            "",
            f"PRISMA prompts adapted from [Page et al.](https://doi.org/10.1136/bmj.n71) and the [checklist]({prisma.CHECKLIST}) under [CC BY 4.0]({prisma.LICENSE}).",
        ]
    )
    if "plos2025.bst" in result["files"]:
        lines.extend(
            [
                "",
                f"Check [PLOS ONE submission guidelines]({GUIDE}) and [LaTeX instructions]({LATEX_GUIDE}). The original plos2025.bst is distributed with its LPPL notice.",
            ]
        )
    result["markdown"] = "\n".join(lines)
    result["files"]["checks/checklist.md"] = result["markdown"] + "\n"
