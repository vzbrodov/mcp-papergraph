"""Compare two independent screening passes and apply explicit conflict resolutions."""

import csv
import io

from .literature import plain
from .screening import (
    EDIT_COLUMNS,
    Criteria,
    Dataset,
    Decision,
    Decisions,
    canonical,
    cell,
    edited_fields,
    group_records,
    normalize_decisions,
    read_decisions,
    screen,
)

REVIEWER_COLUMNS = tuple(f"{side}_{name}" for side in ("a", "b") for name in EDIT_COLUMNS)
FIXED = ("paper_id", "title", *REVIEWER_COLUMNS)
HEADER = (*FIXED, *EDIT_COLUMNS)


def decision_cells(decision):
    return [cell(decision.get(name)) for name in EDIT_COLUMNS]


def conflict_fields(row):
    return [
        cell(row["paper_id"]),
        cell(row["title"]),
        *decision_cells(row["a"]),
        *decision_cells(row["b"]),
    ]


def conflict_table(conflicts):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(HEADER)
    for row in conflicts.values():
        writer.writerow(conflict_fields(row) + decision_cells(row.get("resolution", {})))
    return stream.getvalue()


def read_resolutions(conflicts, text):
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")), strict=True)
    expected = {cell(key): row for key, row in conflicts.items()}
    choices = {}
    try:
        if reader.fieldnames != list(HEADER):
            raise ValueError("Keep the original conflict table header.")
        for row in reader:
            original = expected.pop(row["paper_id"], None)
            if (
                not original
                or None in row
                or None in row.values()
                or [row[k] for k in FIXED] != conflict_fields(original)
            ):
                raise ValueError("The conflict table does not match these reviewer decisions.")
            if data := edited_fields(row):
                key = original["paper_id"]
                try:
                    choices[key] = Decision.model_validate(data)
                except ValueError:
                    raise ValueError(f"Check the resolution for {key}.") from None
    except csv.Error:
        raise ValueError("Check the quotes and separators in the conflict table.") from None
    if expected:
        raise ValueError("Keep every conflict in the table, even if still unresolved.")
    return choices


def describe(decision):
    if not decision:
        return "pending"
    values = [decision["action"].replace("_", " ")]
    for key in ("duplicate_of", "reason", "study_id"):
        if key in decision:
            values.append(plain(decision[key]))
    return " · ".join(values)


def comparison_markdown(comparison):
    counts = comparison["counts"]
    lines = [
        "# Independent screening",
        "",
        (
            f"Both reviewed {counts['paired']} of {counts['unique_ids']} unique IDs. "
            f"Exact matches — {counts['agreed']}. Conflicts — {counts['conflicts']}."
        ),
        (
            f"Resolved — {counts['resolved']}. Still disputed — {counts['unresolved']}. "
            f"Missing one or both decisions — {counts['incomplete']}."
        ),
        "",
    ]
    if counts["conflicts"] or counts["incomplete"]:
        lines.extend(
            [
                "| ID and title | Reviewer A | Reviewer B | Differences | Resolution |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for row in comparison["rows"]:
            if row["status"] == "agreed":
                continue
            label = plain(row["paper_id"] + " · " + row["title"])
            differences = ", ".join(row["differences"]) or "incomplete"
            lines.append(
                f"| {label} | {describe(row['a'])} | {describe(row['b'])} | "
                f"{differences} | {describe(row.get('resolution'))} |"
            )
    return "\n".join(lines).rstrip()


def reviewer_choices(dataset, data, label):
    try:
        decisions = read_decisions(dataset, data) if isinstance(data, str) else data
        # Reject invalid duplicate chains even when the other reviewer disagrees.
        return group_records(dataset.records, decisions)[1]
    except ValueError as exc:
        raise ValueError(f"Reviewer {label} — {exc}") from None


def reconcile(
    dataset: Dataset,
    criteria: Criteria,
    reviewer_a: Decisions | str,
    reviewer_b: Decisions | str,
    resolutions: Decisions | str | None = None,
) -> dict:
    a = reviewer_choices(dataset, reviewer_a, "A")
    b = reviewer_choices(dataset, reviewer_b, "B")
    titles = {}
    for record in dataset.records:
        key = canonical(record.paper_id)
        titles[key] = titles.get(key) or record.title

    agreed = {}
    conflicts = {}
    rows = []
    for key, title in titles.items():
        left, right = a.get(key), b.get(key)
        row = {
            "paper_id": key,
            "title": title,
            "a": left.model_dump(exclude_none=True) if left else None,
            "b": right.model_dump(exclude_none=True) if right else None,
            "differences": [],
        }
        if left is None or right is None:
            row["status"] = "incomplete"
        elif left == right:
            row["status"] = "agreed"
            agreed[key] = left
        else:
            row["status"] = "conflict"
            row["differences"] = [k for k in EDIT_COLUMNS if row["a"].get(k) != row["b"].get(k)]
            conflicts[key] = row
        rows.append(row)

    if isinstance(resolutions, str):
        resolutions = read_resolutions(conflicts, resolutions)
    resolved = normalize_decisions(titles, resolutions or {})
    for key, decision in resolved.items():
        if key not in conflicts:
            raise ValueError("Only resolve conflicts between two recorded decisions.")
        conflicts[key]["status"] = "resolved"
        conflicts[key]["resolution"] = decision.model_dump(exclude_none=True)

    # Run the normal selection checks on the merged set, including cross-reviewer links.
    decisions = agreed | resolved
    report = screen(dataset, criteria, decisions)
    paired = len(agreed) + len(conflicts)
    comparison = {
        "counts": {
            "unique_ids": len(rows),
            "paired": paired,
            "incomplete": len(rows) - paired,
            "agreed": len(agreed),
            "conflicts": len(conflicts),
            "resolved": len(resolved),
            "unresolved": len(conflicts) - len(resolved),
        },
        "rows": rows,
        "conflicts_csv": conflict_table(conflicts),
        "decisions": {k: d.model_dump(exclude_none=True) for k, d in decisions.items()},
    }
    report["comparison"] = comparison
    report["markdown"] = comparison_markdown(comparison) + "\n\n" + report["markdown"]
    return report
