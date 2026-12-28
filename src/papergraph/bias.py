"""Result-specific risk-of-bias worksheets with reviewer-selected PDF passages."""

import csv
import io
import re
from collections import Counter, defaultdict
from typing import Literal

from pydantic import Field, model_validator

from .bias_plot import matrix
from .evidence import words
from .extraction import PDFs, Request, excerpts
from .literature import plain
from .pdf import MAX_PAGES, MAX_TEXT, load_pdf
from .screening import Input, Name, Review, canonical, cell, screen
from .verify import PaperID


class Domain(Input):
    question: str = Field(min_length=1, max_length=400)
    terms: list[Name] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def check_terms(self):
        terms = [tuple(words(term)) for term in self.terms]
        if not all(terms) or len(set(terms)) != len(terms):
            raise ValueError("Use distinct search phrases containing words or numbers.")
        return self


def defaults():
    return {
        "Selection": Domain(
            question="Could the way observations entered the sample distort this result?",
            terms=["sample", "selection", "eligibility", "recruited", "excluded"],
        ),
        "Confounding": Domain(
            question="Could other differences between groups explain the estimated effect?",
            terms=["confounding", "adjusted", "covariates", "matched", "randomized"],
        ),
        "Measurement": Domain(
            question="Could the measurement process favor one group or condition?",
            terms=["measured", "calibration", "blinded", "instruments", "measurement"],
        ),
        "Missing data": Domain(
            question="Could missing observations change the result?",
            terms=["missing", "lost to follow-up", "attrition", "imputed", "incomplete"],
        ),
        "Reporting": Domain(
            question="Could the choice of analysis or result to report depend on the findings?",
            terms=["protocol", "registered", "prespecified", "post hoc", "exploratory"],
        ),
    }


class Passage(Input):
    paper_id: PaperID
    page: int = Field(ge=1, le=MAX_PAGES, strict=True)
    quote: str = Field(min_length=1, max_length=600)
    offset: int | None = Field(default=None, ge=0, le=MAX_TEXT, strict=True)


Rating = Literal["low", "some_concerns", "high", "unclear"]


class Judgment(Input):
    study_id: Name
    domain: Name
    rating: Rating
    reason: str = Field(min_length=1, max_length=1000)
    evidence: list[Passage] = Field(min_length=1, max_length=5)


class Plan(Input):
    outcome: Name
    timepoint: Name | None = None
    reviewer: Name | None = None
    domains: dict[Name, Domain] = Field(default_factory=defaults, min_length=1, max_length=10)
    judgments: list[Judgment] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def check_judgments(self):
        if self.judgments and not self.reviewer:
            raise ValueError("Identify the reviewer before recording judgments.")
        seen = set()
        for entry in self.judgments:
            key = (entry.study_id, entry.domain)
            if entry.domain not in self.domains or key in seen:
                raise ValueError("Use each configured domain at most once per study.")
            seen.add(key)
        return self


NOTE = (
    "Reviewers assign ratings and interpret the evidence. PaperGraph checks quotations "
    "against PDF text. Pending cells have no judgment. No overall score is calculated."
)


def candidates(pages, domains):
    """Keep two relevant sentences per report and domain, with exact page offsets."""
    phrases = {
        name: [" " + " ".join(words(term)) + " " for term in domain.terms]
        for name, domain in domains.items()
    }
    found = defaultdict(list)
    for hit in excerpts(pages):
        if len(hit["excerpt"]) > 600:
            continue
        text = " " + " ".join(words(hit["excerpt"])) + " "
        for name, terms in phrases.items():
            if len(found[name]) < 2 and any(term in text for term in terms):
                found[name].append(hit)
    return found


def verify(reference, study, reports):
    key = canonical(reference.paper_id)
    if key not in reports or reports[key]["study_id"] != study:
        raise ValueError("Cite a mapped, included report from the same study.")
    report = reports[key]
    if reference.page > len(report["pages"]):
        raise ValueError(f"Cannot verify PDF page {reference.page} for {key}. Check the report.")
    page = report["pages"][reference.page - 1]
    # PDF line wrapping can differ from copied text. Keep the original PDF slice.
    phrase = r"\s+".join(map(re.escape, reference.quote.split()))
    # A shortened word or a digit inside a larger number is not an exact quote.
    if reference.quote[0].isalnum():
        phrase = r"(?<!\w)" + phrase
    if reference.quote[-1].isalnum():
        phrase += r"(?!\w)"
    pattern = re.compile(phrase)
    if reference.offset is None:
        match = pattern.search(page.text)
        if match and pattern.search(page.text, match.start() + 1):
            raise ValueError("The quotation occurs twice or more on this page. Supply its offset.")
    else:
        match = pattern.match(page.text, reference.offset)
    if not match:
        raise ValueError(f"Quotation does not match {key} on PDF page {reference.page}.")
    return {
        "paper_id": key,
        "file": report["file"],
        "quote": match[0],
        **page.location(match.start()),
    }


def load_reports(review: Review, pdfs: PDFs):
    """Read a single snapshot of the included reports for all reviewers."""
    selection = screen(review.dataset, review.criteria, review.decisions)
    included = {r["paper_id"]: r for r in selection["rows"] if r["action"] == "include"}
    studies, reports, issues = read_batch(included, pdfs)
    warnings = []
    if selection["pending"]:
        warnings.append("Screening is still in progress.")
    if omitted := included.keys() - reports.keys():
        warnings.append(f"{len(omitted)} included reports are outside this PDF batch.")
    return studies, reports, warnings + issues


def read_batch(included, pdfs):
    request = Request(pdfs=pdfs)
    files = {canonical(k): v for k, v in request.pdfs.items()}
    if files.keys() - included.keys():
        raise ValueError("Map PDFs only to included, retained reports.")
    studies = list(dict.fromkeys(included[k]["study_id"] for k in files))
    warnings = []
    reports = {}
    for key, filename in files.items():
        study = included[key]["study_id"]
        reports[key] = {"study_id": study, "file": filename, "pages": []}
        if "Retraction flag" in included[key]["flags"]:
            warnings.append(f"{key} has a retraction flag. Skipped this report.")
            continue
        try:
            pages = load_pdf(filename)
        except (OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Could not open the PDF."
            warnings.append(f"{key} — {message}")
            continue
        reports[key]["pages"] = pages
    return studies, reports, warnings


def checked_judgments(plan: Plan, studies, reports):
    checked = {}
    for entry in plan.judgments:
        if entry.study_id not in studies:
            raise ValueError("Use only study IDs represented in this batch.")
        checked[entry.study_id, entry.domain] = {
            "rating": entry.rating,
            "reason": entry.reason,
            "evidence": [verify(ref, entry.study_id, reports) for ref in entry.evidence],
        }
    return checked


def assess(review: Review, pdfs: PDFs, plan: Plan) -> dict:
    studies, reports, warnings = load_reports(review, pdfs)
    judgments = checked_judgments(plan, studies, reports)
    matches = defaultdict(list)
    for key, report in reports.items():
        study = report["study_id"]
        for name, hits in candidates(report["pages"], plan.domains).items():
            for hit in hits:
                matches[study, name].append(
                    {
                        "paper_id": key,
                        "page": hit["page"],
                        "offset": hit["offset"],
                        "quote": hit["excerpt"],
                    }
                )
    rows = []
    for study in studies:
        for name, domain in plan.domains.items():
            judgment = judgments.get((study, name))
            rows.append(
                {
                    "study_id": study,
                    "domain": name,
                    "question": domain.question,
                    **(judgment or {"rating": "pending", "reason": "", "evidence": []}),
                    "candidates": matches[study, name],
                }
            )
    counts = Counter(row["rating"] for row in rows)
    result = {
        "outcome": plan.outcome,
        "timepoint": plan.timepoint,
        "reviewer": plan.reviewer,
        "studies": studies,
        "reports": [
            {
                "paper_id": key,
                "file": r["file"],
                "study_id": r["study_id"],
                "readable": bool(r["pages"]),
            }
            for key, r in reports.items()
        ],
        "domains": list(plan.domains),
        "rows": rows,
        "counts": {k: counts[k] for k in ("pending", "low", "some_concerns", "high", "unclear")},
        "warnings": warnings,
        "note": NOTE,
    }
    return result | {"markdown": markdown(result), "csv": export(result), "svg": matrix(result)}


def export(result):
    keys = (
        "outcome",
        "timepoint",
        "reviewer",
        "study_id",
        "domain",
        "question",
        "rating",
        "reason",
        "paper_id",
        "file",
        "page",
        "printed_page",
        "section",
        "offset",
        "quote",
    )
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(keys)
    for row in result["rows"]:
        for ref in row["evidence"] or [{}]:
            fields = result | row | ref
            writer.writerow(
                [cell(str(fields[k])) if fields.get(k) is not None else "" for k in keys]
            )
    return stream.getvalue()


def markdown(result):
    title = " · ".join(v for v in (result["outcome"], result["timepoint"]) if v)
    lines = ["# Risk of bias — " + plain(title), "", NOTE]
    if result["reviewer"]:
        lines.extend(["", "Reviewer — " + plain(result["reviewer"])])
    if result["warnings"]:
        lines.append("")
        lines.extend("- " + plain(w) for w in result["warnings"])
    for row in result["rows"]:
        if row["domain"] == result["domains"][0]:
            lines.extend(["", "## " + plain(row["study_id"])])
        lines.extend(
            [
                "",
                f"**{plain(row['domain'])} · {row['rating'].replace('_', ' ')}**",
                "",
                plain(row["question"]),
                "",
            ]
        )
        if row["reason"]:
            lines.extend([plain(row["reason"]), ""])
        elif row["candidates"]:
            lines.extend(["Candidate passages for review", ""])
        else:
            lines.append("No candidate passage found. Check the full report.")
        for ref in row["evidence"] or row["candidates"]:
            lines.append(
                f"- {plain(ref['paper_id'])}, PDF p. {ref['page']}, offset {ref['offset']} — “{plain(ref['quote'])}”"
            )
    return "\n".join(lines)
