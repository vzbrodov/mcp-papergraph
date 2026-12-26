"""Collect candidate data from PDF text for human review before synthesis."""

import csv
import io
import re
from collections import Counter
from typing import Annotated

from pydantic import Field, model_validator

from .evidence import words
from .literature import plain
from .pdf import load_pdf
from .screening import Input, Name, Review, canonical, cell, screen
from .verify import PaperID

PDFs = Annotated[
    dict[PaperID, Annotated[str, Field(min_length=1, max_length=255)]],
    Field(min_length=1, max_length=5),
]
Outcomes = Annotated[list[Name], Field(max_length=8)]


class Request(Input):
    pdfs: PDFs
    review: Review | None = None
    outcomes: Outcomes = Field(default_factory=list)

    @model_validator(mode="after")
    def check_request(self):
        ids = {canonical(k) for k in self.pdfs}
        if len(ids) != len(self.pdfs) or len(set(self.pdfs.values())) != len(ids):
            raise ValueError("Use a different paper ID and PDF for each report.")
        phrases = [tuple(words(s)) for s in self.outcomes]
        if not all(phrases) or len(set(phrases)) != len(phrases):
            raise ValueError("Use distinct outcome phrases with words or numbers.")
        return self


# Keep values as decimal strings. Never turn a printed threshold into an equality.
NUM = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
END = r"(?!\w|[.,]\d|[-–−/]\d|\s*[×x]\s*10)"
UNIT = r"(?:%|°\s*[CF]|K|kg|mg|g|cm|mm|km|m|ms|s|hours?|days?|years?)(?!\w|/)"
SAMPLE_UNIT = r"(?:participants|subjects|observations|samples|stars|nights|sites|trials|records)\b"
SAMPLE = re.compile(
    r"(?:\b(?P<label>n\s*=|sample\s+(?:size\s*(?:of|was|=)|of)|total\s+of)\s*"
    r"|(?<![\w.,+−–/-]))"
    rf"(?P<count>[1-9]\d*){END}(?!\s*%)(?:\s+(?P<unit>{SAMPLE_UNIT}))?",
    re.IGNORECASE,
)
STAT = re.compile(
    r"\b(?P<label>(?i:mean|median|standard deviation|standard error|odds ratio|risk ratio|"
    r"hazard ratio|mean difference|estimate|SD|SE|p(?:-value)?)|OR|RR|HR|SMD|MD|r)"
    r"\s*(?P<operator><=|>=|[=<>≤≥:]|(?i:of|was|is)\b)\s*"
    rf"(?P<value>{NUM})\s*(?P<unit>{UNIT})?"
)
INTERVAL = re.compile(
    rf"\b(?P<level>\d{{1,2}}(?:\.\d+)?)\s*%\s*(?:CI|confidence interval)\s*[:=]?\s*"
    rf"[\[(]?\s*(?P<lower>{NUM})\s*(?:,|to|[–-])\s*(?P<upper>{NUM}){END}",
    re.IGNORECASE,
)
METHOD = re.compile(
    r"\bwe\s+(?:used|fitted|fit|applied|estimated|measured|analy[sz]ed)\b", re.IGNORECASE
)
RESULT = re.compile(
    r"\b(?:found|observed|reported|showed|increased|decreased|reduced)\b", re.IGNORECASE
)
LIMITS = {"method": 5, "sample_size": 6, "result": 6, "statistic": 20}
NOTE = (
    "Check the PDF, units, groups and time points before accepting any row. "
    "Reports from the same study may overlap. No estimates have been pooled."
)


def excerpts(pages):
    """Keep sentence boundaries, section boundaries and exact page-relative offsets."""
    for page in pages:
        start = 0
        for pos, heading in [*page.headings, (len(page.text), "")]:
            text = page.text[start:pos]
            if not heading:
                text = re.sub(r"\n[ \t]*(?:Page \d+ of \d+|\d+)\Z", "", text, flags=re.IGNORECASE)
            for match in re.finditer(r"\S.*?(?:[.!?](?=\s|$)|(?=\n[ \t]*\n)|\Z)", text, re.DOTALL):
                offset = start + match.start()
                location = page.location(offset)
                if re.search(
                    r"\b(?:references|bibliography)$", location["section"] or "", re.IGNORECASE
                ):
                    continue
                yield location | {"excerpt": match[0].rstrip()}
            start = page.text.find("\n", pos) + 1 if heading else pos
            if not start:
                break


def numeric(value):
    return value.strip().replace("−", "-").removeprefix("+")


def statistics(text):
    for match in STAT.finditer(text):
        end = match.end("value")
        if not match["unit"] and not re.match(END, text[end:]):
            continue
        label = " ".join(match["label"].lower().split())
        operator = match["operator"]
        yield {
            "measure": label,
            "operator": "=" if operator.lower() in {"was", "is", "of", ":"} else operator,
            "value": numeric(match["value"]),
            "unit": match["unit"] or "",
        }
    for match in INTERVAL.finditer(text):
        yield {
            "measure": "confidence interval",
            "level_percent": match["level"],
            "lower": numeric(match["lower"]),
            "upper": numeric(match["upper"]),
        }


def candidates(hit, phrases):
    text = hit["excerpt"]
    section = hit["section"] or ""
    if re.search(r"\bmethods?\b", section, re.IGNORECASE) or METHOD.search(text):
        yield {"field": "method"}
    for match in SAMPLE.finditer(text):
        if not (match["label"] or match["unit"]):
            continue
        yield {
            "field": "sample_size",
            "value": match["count"],
            "unit": match["unit"] or "",
        }
    normalized = " " + " ".join(words(text)) + " "
    mentions = [name for name, phrase in phrases.items() if phrase in normalized]
    if phrases and not mentions:
        return
    if mentions or re.search(r"\bresults?\b", section, re.IGNORECASE) or RESULT.search(text):
        yield {"field": "result", "mentions": mentions}
    for item in statistics(text):
        yield {"field": "statistic", "mentions": mentions, **item}


def inspect(pages, outcomes):
    phrases = {name: " " + " ".join(words(name)) + " " for name in outcomes}
    counts = Counter()
    rows = []
    long_text = False
    for hit in excerpts(pages):
        if len(hit["excerpt"]) > 600:
            long_text = True
            continue
        for item in candidates(hit, phrases):
            field = item["field"]
            counts[field] += 1
            if counts[field] <= LIMITS[field]:
                rows.append(hit | item)
    warnings = []
    for name in outcomes:
        if not any(name in row.get("mentions", []) for row in rows):
            warnings.append(f"No result shown for the phrase “{name}”.")
    if long_text:
        warnings.append("Skipped text blocks longer than 600 characters. Check the PDF manually.")
    for field, count in counts.items():
        if count > LIMITS[field]:
            warnings.append(f"Showing the first {LIMITS[field]} of {count} {field} candidates.")
    return rows, warnings


FIXED = (
    "row",
    "study_id",
    "paper_id",
    "file",
    "page",
    "printed_page",
    "section",
    "offset",
    "field",
    "measure",
    "operator",
    "value",
    "unit",
    "level_percent",
    "lower",
    "upper",
    "mentions",
    "excerpt",
)
EDIT = ("decision", "outcome", "group", "timepoint", "note")
COLUMNS = (*FIXED, *EDIT)


def fields(row, columns):
    result = []
    for key in columns:
        value = row.get(key)
        if key == "mentions":
            value = " | ".join(value or [])
        if key in {"operator", "value", "lower", "upper"} and value:
            result.append(value)  # Restricted operators and numeric strings, including negatives.
        else:
            result.append(cell(str(value)) if value is not None else "")
    return result


def export(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(fields(row, COLUMNS))
    return stream.getvalue()


def apply_checks(rows, text):
    expected = {str(row["row"]): row for row in rows}
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")), strict=True)
    try:
        if reader.fieldnames != list(COLUMNS):
            raise ValueError("Keep the extraction CSV header and comma separators.")
        for entry in reader:
            row = expected.pop(entry["row"], None)
            if (
                not row
                or None in entry
                or None in entry.values()
                or fields(row, FIXED) != [entry[k] for k in FIXED]
            ):
                raise ValueError("The CSV does not match the current PDF evidence.")
            if entry["decision"] not in {"pending", "accept", "reject"}:
                raise ValueError(f"Check the decision on row {row['row']}.")
            for key in EDIT:
                value = entry[key].strip().removeprefix("'")
                if len(value) > 300:
                    raise ValueError(f"Use at most 300 characters for {key}.")
                row[key] = value
    except csv.Error:
        raise ValueError("Check quotes and separators in the extraction CSV.") from None
    if expected:
        raise ValueError("Keep every row of the extraction CSV.")


def markdown(result):
    counts = result["counts"]
    lines = [
        "# Study data for review",
        "",
        NOTE,
        "",
        f"Accepted {counts['accept']} · Rejected {counts['reject']} · Pending {counts['pending']}",
    ]
    for warning in result["warnings"]:
        lines.append("- " + plain(warning))
    for paper in result["papers"]:
        lines.extend(["", "## " + plain(paper["paper_id"]) + " · " + plain(paper["file"]), ""])
        if paper.get("study_id"):
            lines.append("Study — " + plain(paper["study_id"]))
        for warning in paper["warnings"]:
            lines.append("- " + plain(warning))
        if not paper["candidates"]:
            continue
        lines.extend(
            [
                "",
                "| Row | PDF page | Field and value | Passage | Review |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for row in result["rows"]:
            if row["paper_id"] != paper["paper_id"]:
                continue
            label = row.get("measure", row["field"].replace("_", " "))
            if "lower" in row:
                label += f" {row['level_percent']}% [{row['lower']}, {row['upper']}]"
            elif "value" in row:
                label += f" {row.get('operator', '')} {row['value']} {row['unit']}"
            details = " · ".join(row[k] for k in EDIT if row.get(k))
            lines.append(
                f"| {row['row']} | {row['page']} | {plain(label)} | "
                f"{plain(row['excerpt'])} | {plain(details)} |"
            )
    return "\n".join(lines)


def extract(request: Request, checked_csv: str | None = None) -> dict:
    files = {canonical(k): v for k, v in request.pdfs.items()}
    included = {}
    warnings = []
    if review := request.review:
        selected = screen(review.dataset, review.criteria, review.decisions)
        included = {r["paper_id"]: r for r in selected["rows"] if r["action"] == "include"}
        if files.keys() - included.keys():
            raise ValueError("Map PDFs only to included, retained paper IDs from this review.")
        if selected["pending"]:
            warnings.append("Screening is still in progress.")
        if omitted := included.keys() - files.keys():
            warnings.append(f"{len(omitted)} included reports have no PDF in this batch.")
    else:
        warnings.append("No review supplied. Eligibility and shared study IDs are unknown.")
    papers = []
    rows = []
    for key, filename in files.items():
        source = included.get(key, {})
        identity = {"paper_id": key, "file": filename, "study_id": source.get("study_id")}
        paper = identity | {"candidates": 0, "warnings": []}
        papers.append(paper)
        if "Retraction flag" in source.get("flags", []):
            paper["warnings"].append("Retraction flag in review. Skipped this report.")
            continue
        try:
            pages = load_pdf(filename)
        except (OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Could not open the PDF."
            paper["warnings"].append(message)
            continue
        items, paper["warnings"] = inspect(pages, request.outcomes)
        paper["candidates"] = len(items)
        if not items:
            paper["warnings"].append("No matching data found. Check the PDF manually.")
        for item in items:
            rows.append(identity | item | {"row": len(rows) + 1, "decision": "pending"})
    if checked_csv is not None:
        apply_checks(rows, checked_csv)
    counts = Counter(r["decision"] for r in rows)
    result = {
        "papers": papers,
        "rows": rows,
        "warnings": warnings,
        "note": NOTE,
        "counts": {key: counts[key] for key in ("accept", "reject", "pending")},
        "csv": export(rows),
        "accepted_csv": export(r for r in rows if r["decision"] == "accept"),
    }
    return result | {"markdown": markdown(result)}
