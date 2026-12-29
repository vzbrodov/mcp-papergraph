"""Refit a synthesis under an explicit, reviewer-defined risk-of-bias rule."""

import csv
import io
from collections import Counter
from typing import Annotated

from pydantic import Field, model_validator

from .article_bias import BiasInput, check_study_links, synthesis_files
from .bias import Rating, checked_judgments, read_batch
from .forest import forest_plot
from .literature import plain
from .meta_analysis import Analysis, fit, link_reports, pool
from .screening import Input, Name, Review, cell, screen
from .verify import PaperID

Batches = Annotated[list[BiasInput], Field(min_length=1, max_length=20)]


class BiasRule(Input):
    domains: list[Name] = Field(min_length=1, max_length=10)
    omit_ratings: list[Rating] = Field(min_length=1, max_length=4)
    min_domains: int = Field(default=1, ge=1, le=10, strict=True)
    report_ids: dict[Name, PaperID] = Field(default_factory=dict, max_length=100)

    @model_validator(mode="after")
    def distinct(self):
        if any(len(set(items)) != len(items) for items in (self.domains, self.omit_ratings)):
            raise ValueError("List each domain and rating only once.")
        if self.min_domains > len(self.domains):
            raise ValueError("min_domains cannot exceed the number of selected domains.")
        return self


def verified_rows(review, baseline, rule, assessments):
    selection = screen(review.dataset, review.criteria, review.decisions)
    if selection["pending"]:
        raise ValueError("Complete screening and retrieval before checking sensitivity.")
    included = {r["paper_id"]: r for r in selection["rows"] if r["action"] == "include"}
    links = link_reports(rule.report_ids, included.values(), baseline)
    if any("Retraction flag" in included[key]["flags"] for key in links.values()):
        raise ValueError("Resolve the retraction flag on a contributing report first.")

    definitions = assessments[0].plan.domains
    if set(rule.domains) - definitions.keys():
        raise ValueError("Choose domains defined in the assessment plan.")
    reviewers = {}
    filenames = set()
    judgments = {}
    for batch in assessments:
        files = synthesis_files(batch, baseline)
        if any(batch.plan.domains.get(d) != definitions[d] for d in rule.domains):
            raise ValueError("Use the same selected domain definitions in every batch.")
        if filenames.intersection(files.values()):
            raise ValueError("Use each PDF in only one assessment batch.")
        filenames.update(files.values())
        studies, reports, issues = read_batch(included, batch.pdfs)
        check_study_links(studies, links, files)
        if reviewers.keys() & set(studies):
            raise ValueError("Keep all reports for each study in one assessment batch.")
        if issues:
            raise ValueError("Could not verify the assessment batch. " + " ".join(issues))
        reviewers.update(dict.fromkeys(studies, batch.plan.reviewer))
        judgments.update(checked_judgments(batch.plan, studies, reports))

    rows = []
    for study, paper in links.items():
        for domain in rule.domains:
            entry = judgments.get((study, domain))
            rows.append(
                {
                    "study_id": study,
                    "report_id": paper,
                    "domain": domain,
                    "question": definitions[domain].question,
                    "reviewer": reviewers.get(study),
                    **(entry or {"rating": "pending", "reason": "", "evidence": []}),
                    "matches_rule": entry["rating"] in rule.omit_ratings if entry else None,
                }
            )
    return rows


def sensitivity(
    analysis: Analysis,
    review: Review,
    rule: BiasRule,
    assessments: Batches,
    accepted_csv: str | None = None,
) -> dict:
    if not 1 <= len(assessments) <= 20:
        raise ValueError("Use 1 to 20 assessment batches.")
    baseline, effects = fit(analysis, accepted_csv)
    rows = verified_rows(review, baseline, rule, assessments)
    counts = Counter(r["study_id"] for r in rows if r["matches_rule"])
    matches = [study for study, count in counts.items() if count >= rule.min_domains]
    for row in rows:
        row["matching_domains"] = counts[row["study_id"]]
    pending = sum(row["rating"] == "pending" for row in rows)
    reason = None
    if pending:
        reason = f"Complete {pending} pending judgments in the selected domains before refitting."
    elif not matches:
        reason = "No study meets the omission rule."
    elif baseline["k"] - len(matches) < 2:
        reason = "Fewer than two studies would remain for pooling."

    refit = change = svg = None
    warnings = list(baseline["warnings"])
    if not reason:
        retained = [
            (study, effect)
            for study, effect in zip(baseline["studies"], effects, strict=True)
            if study["study_id"] not in matches
        ]
        pooled, heterogeneity, weights = pool([effect for _, effect in retained], analysis.model)
        refit = {
            "k": len(retained),
            "pooled": pooled,
            "heterogeneity": heterogeneity,
            "studies": [
                study | {"weight_percent": weight}
                for (study, _), weight in zip(retained, weights, strict=True)
            ],
        }
        change = pooled["estimate"] - baseline["pooled"]["estimate"]
        if refit["k"] < 5 <= baseline["k"]:
            warnings.append("Few studies remain in the refit. Its interval may be too narrow.")
        description = (
            f"Risk-of-bias sensitivity · {len(matches)} omitted · {baseline['description']}"
        )
        svg = forest_plot(baseline | refit | {"description": description})

    warnings.append("Keep the main analysis. A change in the estimate does not establish bias.")
    result = {
        "status": "skipped" if reason else "computed",
        "reason": reason,
        "rule": rule.model_dump(),
        "baseline": baseline,
        "matched_studies": matches,
        "pending": pending,
        "rows": rows,
        "refit": refit,
        "change": change,
        "warnings": warnings,
        "svg": svg,
    }
    return result | {"markdown": markdown(result), "csv": export(result)}


def pages(row):
    return ", ".join(
        dict.fromkeys(f"{ref['paper_id']} p. {ref['page']}" for ref in row["evidence"])
    )


def export(result):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    base = result["baseline"]
    fields = ("study_id", "report_id", "domain", "question", "reviewer", "rating", "reason")
    writer.writerow(
        [
            "outcome",
            "timepoint",
            "status",
            *fields,
            "source_pages",
            "omit_ratings",
            "matches_rule",
            "study_action",
            "original_weight_percent",
            "refit_weight_percent",
            "matching_domains",
            "min_domains",
        ]
    )
    original = {s["study_id"]: s["weight_percent"] for s in base["studies"]}
    updated = {
        s["study_id"]: s["weight_percent"] for s in (result["refit"] or {}).get("studies", [])
    }
    for row in result["rows"]:
        study = row["study_id"]
        action = "retained" if study in updated else "omitted"
        writer.writerow(
            [
                cell(base["outcome"]),
                cell(base["timepoint"]),
                result["status"],
                *(cell(row[k]) for k in fields),
                cell(pages(row)),
                ", ".join(result["rule"]["omit_ratings"]),
                row["matches_rule"],
                action if updated else "no_refit",
                original[study],
                updated.get(study),
                row["matching_domains"],
                result["rule"]["min_domains"],
            ]
        )
    return stream.getvalue()


def markdown(result):
    base, rule = result["baseline"], result["rule"]
    domains = ", ".join(map(plain, rule["domains"]))
    ratings = ", ".join(s.replace("_", " ") for s in rule["omit_ratings"])
    unit = plain(base["unit"])
    threshold = rule["min_domains"]
    condition = f"any selected domain ({domains}) has a rating of {ratings}"
    if threshold > 1:
        condition = f"at least {threshold} selected domains ({domains}) have a rating of {ratings}"
    lines = [
        "# Risk-of-bias sensitivity analysis · " + plain(base["outcome"]),
        "",
        plain(base["description"]),
        "",
        f"Omit a study from the refit if {condition}.",
        "",
        f"| Analysis | Studies | Estimate ({unit}) | 95% CI | I² | τ² |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, fit_result in (("Main", base), ("Sensitivity", result["refit"])):
        if fit_result:
            p, h = fit_result["pooled"], fit_result["heterogeneity"]
            lines.append(
                f"| {name} | {fit_result['k']} | {p['estimate']:.5g} | "
                f"{p['lower']:.5g} to {p['upper']:.5g} | {h['i2_percent']:.1f}% | {h['tau2']:.5g} |"
            )
    if result["reason"]:
        lines.extend(["", "Refit skipped. " + result["reason"]])
    else:
        omitted = ", ".join(map(plain, result["matched_studies"]))
        lines.extend(
            [
                "",
                f"Omitted from the refit — {omitted}.",
                "",
                f"Change from the main estimate — **{result['change']:+.5g} {unit}**.",
            ]
        )
    lines.extend(
        [
            "",
            "## Reviewer judgments",
            "",
            "| Study | Domain | Rating | Rating matches | PDF evidence |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for row in result["rows"]:
        match = {True: "Yes", False: "No", None: "Pending"}[row["matches_rule"]]
        lines.append(
            f"| {plain(row['study_id'])} | {plain(row['domain'])} | "
            f"{row['rating'].replace('_', ' ')} | {match} | {plain(pages(row)) or '—'} |"
        )
    lines.extend(["", *["- " + w for w in result["warnings"]]])
    return "\n".join(lines)
