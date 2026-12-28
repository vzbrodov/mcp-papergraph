"""Carry reviewer judgments into a synthesis after verifying the original PDF passages."""

import csv
import io
import json
from pathlib import Path

from .bias import Plan, assess
from .extraction import PDFs
from .latex import tex
from .screening import Input, canonical, cell

LABEL = r"\label{tab:papergraph-bias}"


class BiasInput(Input):
    pdfs: PDFs
    plan: Plan


def add_bias_option(parser, *, repeat=False):
    parser.add_argument(
        "--bias",
        action="append" if repeat else "store",
        nargs=2,
        type=Path,
        metavar=("PDFS.json", "PLAN.json"),
        help="Recheck risk-of-bias judgments using the PDF map and reviewed plan."
        + (" Repeat for each batch." if repeat else ""),
    )


def read_bias(paths):
    if not paths:
        return None
    pdfs, plan = paths
    return BiasInput(
        pdfs=json.loads(pdfs.read_text(encoding="utf-8-sig")),
        plan=Plan.model_validate_json(plan.read_text(encoding="utf-8-sig")),
    )


def synthesis_files(inputs: BiasInput, result):
    plan = inputs.plan
    if (plan.outcome, plan.timepoint) != (result["outcome"], result["timepoint"] or None):
        raise ValueError("Match the bias plan's outcome and timepoint to this synthesis.")
    files = {canonical(k): v for k, v in inputs.pdfs.items()}
    for study in result["studies"]:
        source = study.get("source")
        if source and source["paper_id"] in files and files[source["paper_id"]] != source["file"]:
            raise ValueError("Use the same PDF for extraction and risk-of-bias assessment.")
    return files


def check_study_links(studies, links, files):
    if set(studies) - links.keys():
        raise ValueError("Assess only studies contributing to this synthesis.")
    if any(links[name] not in files for name in studies):
        raise ValueError("Include the report selected for each assessed study in the PDF map.")


def bias_table(inputs: BiasInput, review, result, links, keys):
    """Use the synthesis order. Missing assessments remain pending in both outputs."""
    plan = inputs.plan
    files = synthesis_files(inputs, result)
    checked = assess(review, inputs.pdfs, plan)
    check_study_links(checked["studies"], links, files)
    rows = {(r["study_id"], r["domain"]): r for r in checked["rows"]}
    total = len(links) * len(plan.domains)
    recorded = len(plan.judgments)
    pending = total - recorded
    context = f"{plan.outcome} ({plan.timepoint})" if plan.timepoint else plan.outcome
    lines = [
        r"\ifdim\dimexpr\pagegoal-\pagetotal\relax<14\baselineskip\newpage\fi",
        r"\subsection*{Risk of bias}",
        r"Table~\ref{tab:papergraph-bias} summarizes the recorded judgments for the pooled studies.",
        r"\begingroup\footnotesize\setlength{\tabcolsep}{3pt}",
        r"\begin{longtable}{@{}p{.23\linewidth}p{.23\linewidth}p{.20\linewidth}p{.26\linewidth}@{}}",
        r"\caption{Risk of bias judgments for "
        + tex(context)
        + ". "
        + f"{recorded} of {total} judgments recorded.}}"
        + LABEL
        + r"\\",
        r"\toprule Study & Domain & Judgment & Evidence \\ \midrule\endhead",
        r"\bottomrule\endfoot",
    ]
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "outcome",
            "timepoint",
            "study_id",
            "domain",
            "question",
            "rating",
            "reason",
            "source_pages",
        ]
    )
    for study in links:
        for domain, spec in plan.domains.items():
            row = rows.get((study, domain), {})
            rating = row.get("rating", "pending")
            pages = list(
                dict.fromkeys(
                    (keys[ref["paper_id"]], ref["page"]) for ref in row.get("evidence", [])
                )
            )
            refs = ", ".join(rf"\cite[PDF p.~{page}]{{{key}}}" for key, page in pages)
            label = rating.replace("_", " ").capitalize()
            lines.append(rf"{tex(study)} & {tex(domain)} & {label} & {refs or '---'} \\")
            writer.writerow(
                [
                    cell(v)
                    for v in (
                        plan.outcome,
                        plan.timepoint,
                        study,
                        domain,
                        spec.question,
                        rating,
                        row.get("reason"),
                        " | ".join(f"{key} p. {page}" for key, page in pages),
                    )
                ]
            )
    lines.append(r"\end{longtable}\endgroup")
    warnings = list(checked["warnings"])
    if pending:
        warnings.append(
            f"Complete the {pending} pending risk-of-bias judgments for this synthesis."
        )
    return {
        "latex": "\n".join(lines),
        "csv": stream.getvalue(),
        "summary": {"recorded": recorded, "pending": pending, "total": total},
        "warnings": warnings,
    }
