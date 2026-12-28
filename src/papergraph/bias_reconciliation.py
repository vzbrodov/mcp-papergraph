"""Compare independent risk-of-bias judgments against one set of PDF pages."""

import csv
import io
from collections import Counter

from .bias import Plan, checked_judgments, load_reports
from .bias_plot import matrix
from .extraction import PDFs
from .literature import plain
from .screening import Review, cell

NOTE = (
    "Only matching judgments and explicit resolutions enter the joint plan. "
    "Missing judgments and unresolved differences stay pending."
)


def differences(a, b):
    def passages(entry):
        return {
            (ref["paper_id"], ref["page"], ref["offset"], ref["quote"]) for ref in entry["evidence"]
        }

    fields = [name for name in ("rating", "reason") if a[name] != b[name]]
    if passages(a) != passages(b):
        fields.append("evidence")
    return fields


def plan_entry(study, domain, judgment):
    # Preserve verified positions, but omit display metadata and PDF line wrapping.
    return {
        "study_id": study,
        "domain": domain,
        **judgment,
        "evidence": [
            {
                "paper_id": ref["paper_id"],
                "page": ref["page"],
                "offset": ref["offset"],
                "quote": " ".join(ref["quote"].split()),
            }
            for ref in judgment["evidence"]
        ],
    }


def reconcile_bias(
    review: Review,
    pdfs: PDFs,
    reviewer_a: Plan,
    reviewer_b: Plan,
    resolutions: Plan | None = None,
) -> dict:
    def label(plan):
        return " ".join((plan.reviewer or "").casefold().split())

    if not label(reviewer_a) or not label(reviewer_b) or label(reviewer_a) == label(reviewer_b):
        raise ValueError("Identify two distinct reviewers.")
    for plan in (reviewer_b, resolutions):
        if plan is not None and (
            plan.outcome != reviewer_a.outcome
            or plan.timepoint != reviewer_a.timepoint
            or plan.domains != reviewer_a.domains
        ):
            raise ValueError(
                "Use the same outcome, timepoint and domain definitions in every plan."
            )

    studies, reports, warnings = load_reports(review, pdfs)

    def check(plan, source):
        try:
            return checked_judgments(plan, studies, reports)
        except ValueError as exc:
            raise ValueError(f"{source} — {exc}") from None

    left = check(reviewer_a, "Reviewer A")
    right = check(reviewer_b, "Reviewer B")
    choices = check(resolutions, "Resolutions") if resolutions else {}
    rows = []
    merged = []
    for study in studies:
        for domain, spec in reviewer_a.domains.items():
            key = (study, domain)
            a, b = left.get(key), right.get(key)
            resolution = choices.get(key)
            changed = differences(a, b) if a and b else []
            if resolution and not changed:
                raise ValueError("Only resolve differences between two recorded judgments.")
            if not a or not b:
                status = "incomplete"
            elif not changed:
                status = "agreed"
            else:
                status = "resolved" if resolution else "conflict"
            chosen = a if status == "agreed" else resolution
            if chosen:
                merged.append(plan_entry(study, domain, chosen))
            rows.append(
                {
                    "study_id": study,
                    "domain": domain,
                    "question": spec.question,
                    "a": a,
                    "b": b,
                    "differences": changed,
                    "status": status,
                    "resolution": resolution,
                    "rating": chosen["rating"] if chosen else "pending",
                }
            )

    joint = Plan(
        outcome=reviewer_a.outcome,
        timepoint=reviewer_a.timepoint,
        domains=reviewer_a.domains,
        reviewer="Joint review",
        judgments=merged,
    )
    counts = Counter(row["status"] for row in rows)
    paired = len(rows) - counts["incomplete"]
    result = {
        "outcome": joint.outcome,
        "timepoint": joint.timepoint,
        "reviewer_a": reviewer_a.reviewer,
        "reviewer_b": reviewer_b.reviewer,
        "resolver": resolutions.reviewer if resolutions else None,
        "studies": studies,
        "domains": list(joint.domains),
        "counts": {
            "total": len(rows),
            "paired": paired,
            "rating_matches": paired - sum("rating" in r["differences"] for r in rows),
            "agreed": counts["agreed"],
            "conflicts": counts["conflict"] + counts["resolved"],
            "resolved": counts["resolved"],
            "unresolved": counts["conflict"],
            "incomplete": counts["incomplete"],
            "pending": len(rows) - len(merged),
        },
        "rows": rows,
        "plan": joint.model_dump(exclude_none=True),
        "warnings": warnings,
        "note": NOTE,
    }
    return result | {"markdown": markdown(result), "csv": export(result), "svg": matrix(result)}


def export(result):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    keys = ("outcome", "timepoint", "study_id", "domain", "question", "status")
    sides = {"a": "reviewer_a", "b": "reviewer_b", "resolution": "resolver"}
    writer.writerow(
        [
            *keys,
            "differences",
            "joint_rating",
            *(
                f"{side}_{field}"
                for side in sides
                for field in ("reviewer", "rating", "reason", "pages")
            ),
        ]
    )
    for row in result["rows"]:
        data = result | row
        values = [data[key] for key in keys] + [", ".join(row["differences"]), row["rating"]]
        for side, name in sides.items():
            entry = row[side] or {}
            pages = " | ".join(
                f"{r['paper_id']} p. {r['page']} @{r['offset']}" for r in entry.get("evidence", [])
            )
            reviewer = result[name] if side != "resolution" or entry else None
            values.extend([reviewer, entry.get("rating"), entry.get("reason"), pages])
        writer.writerow(map(cell, values))
    return stream.getvalue()


def markdown(result):
    counts = result["counts"]
    title = " · ".join(v for v in (result["outcome"], result["timepoint"]) if v)
    lines = [
        "# Independent risk-of-bias assessments — " + plain(title),
        "",
        "Reviewer A — " + plain(result["reviewer_a"]),
        "",
        "Reviewer B — " + plain(result["reviewer_b"]),
    ]
    if result["resolver"]:
        lines.extend(["", "Resolutions — " + plain(result["resolver"])])
    lines.extend(
        [
            "",
            (
                f"Both reviewers assessed {counts['paired']} of {counts['total']} judgments. "
                f"Ratings matched on {counts['rating_matches']}. "
                f"Ratings, reasons and passages matched on {counts['agreed']}."
            ),
            "",
            (
                f"Resolved — {counts['resolved']}. Still disputed — {counts['unresolved']}. "
                f"Missing one or both judgments — {counts['incomplete']}."
            ),
            "",
            NOTE,
            "",
        ]
    )
    if result["warnings"]:
        lines.extend("- " + plain(w) for w in result["warnings"])
        lines.append("")
    lines.extend(
        [
            "| Study | Domain | A | B | Differences | Status | Joint rating |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in result["rows"]:
        ratings = [(row[s] or {}).get("rating", "—").replace("_", " ") for s in ("a", "b")]
        fields = [
            plain(row["study_id"]),
            plain(row["domain"]),
            *ratings,
            ", ".join(row["differences"]) or "—",
            row["status"],
            row["rating"].replace("_", " "),
        ]
        lines.append("| " + " | ".join(fields) + " |")
    for row in result["rows"]:
        if not row["differences"]:
            continue
        lines.extend(
            [
                "",
                f"## {plain(row['study_id'])} · {plain(row['domain'])}",
                "",
                plain(row["question"]),
            ]
        )
        for side, name in (("a", "A"), ("b", "B"), ("resolution", "Resolution")):
            if entry := row[side]:
                rating = entry["rating"].replace("_", " ")
                lines.extend(["", f"**{name} · {rating}** — {plain(entry['reason'])}", ""])
                for ref in entry["evidence"]:
                    lines.append(
                        f"- {plain(ref['paper_id'])}, PDF p. {ref['page']}, offset {ref['offset']} "
                        f"— “{plain(ref['quote'])}”"
                    )
    return "\n".join(lines)
