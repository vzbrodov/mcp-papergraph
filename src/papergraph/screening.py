"""Collect records before deduplication and apply review decisions offline."""

import asyncio
import csv
import io
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .evidence import words
from .library import Library, LibraryError, safe
from .literature import plain, search_id
from .manuscript import entries, paper_id
from .records import Source, identifier
from .review_flow import diagrams
from .search_log import Batches, Request, Search, log_rows, parameters, search_csv
from .verify import PaperID, title_text

Name = Annotated[str, Field(min_length=1, max_length=100)]
Year = Annotated[int, Field(ge=1000, le=9999)]
Phrases = Annotated[list[Name], Field(max_length=20)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def canonical(raw: str) -> str:
    if re.fullmatch(r"local:[A-Za-z0-9_.-]{1,100}", raw):
        return raw
    return identifier(raw)[1]


class Record(Input):
    source: Name
    bib_key: str | None = Field(default=None, max_length=512)
    paper_id: PaperID
    title: str = Field(default="", max_length=2000)
    abstract: str = Field(default="", max_length=6000)
    year: Year | None = None
    retracted: bool | None = None

    @model_validator(mode="after")
    def valid_id(self):
        canonical(self.paper_id)
        return self


class Dataset(Input):
    records: list[Record] = Field(max_length=200)
    search: Search | None = None
    searches: Batches | None = None

    @property
    def batches(self) -> list[Search]:
        return [self.search] if self.search else self.searches or []

    @model_validator(mode="after")
    def check_log(self):
        if self.searches and (self.search or any(not s.requests for s in self.searches)):
            raise ValueError("Use complete search logs for combined datasets.")
        if self.searches or (self.search and self.search.requests):
            expected = [
                (source, key)
                for batch in self.batches
                for source in batch.sources
                for key in batch.requests[source].paper_ids
            ]
            if expected != [(r.source, r.paper_id) for r in self.records]:
                raise ValueError("Keep the original records in search order, including duplicates.")
        return self


def combine(datasets: list[Dataset]) -> Dataset:
    """Combine fresh searches before screening, keeping local fallback IDs distinct."""
    if not 2 <= len(datasets) <= 20:
        raise ValueError("Combine 2 to 20 saved searches.")
    if sum(len(d.records) for d in datasets) > 200:
        raise ValueError("Use up to 200 records in one review.")
    records, searches = [], []
    seen = set()
    for number, dataset in enumerate(datasets, 1):
        search = dataset.search
        if not search or not search.requests:
            raise ValueError("Use individual search_review_records results with request logs.")
        key = (search.searched_at, search.query, tuple(search.sources), search.per_source)
        if key in seen:
            raise ValueError("The same saved search was supplied twice.")
        seen.add(key)
        batch = search.model_copy(deep=True)
        for request in batch.requests.values():
            request.paper_ids.clear()
        for record in dataset.records:
            ids = batch.requests[record.source].paper_ids
            if record.paper_id.startswith("local:"):
                # A missing public ID is assigned from the rank in this search only.
                record = record.model_copy(
                    update={"paper_id": f"local:batch-{number}-{record.source}-{len(ids) + 1}"}
                )
            ids.append(record.paper_id)
            records.append(record)
        searches.append(batch)
    return Dataset(records=records, searches=searches)


class Criteria(Input):
    include: Phrases = Field(default_factory=list)
    exclude: Phrases = Field(default_factory=list)
    from_year: Year | None = None
    to_year: Year | None = None

    @model_validator(mode="after")
    def check_rules(self):
        if self.from_year and self.to_year and self.from_year > self.to_year:
            raise ValueError("Put the earlier year first.")
        phrases = [tuple(words(p)) for p in self.include + self.exclude]
        if not all(phrases) or len(phrases) != len(set(phrases)):
            raise ValueError("Use distinct phrases with words or numbers.")
        return self


class Decision(Input):
    action: Literal[
        "duplicate",
        "exclude_screening",
        "seek_full_text",
        "not_retrieved",
        "assess_full_text",
        "exclude_full_text",
        "include",
    ]
    reason: str | None = Field(default=None, min_length=1, max_length=200)
    study_id: Name | None = None
    duplicate_of: PaperID | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if self.action.startswith("exclude_") and not self.reason:
            raise ValueError("Give one main reason for each exclusion.")
        if (self.action == "include") != bool(self.study_id):
            raise ValueError("Give a study_id for each included report only.")
        if (self.action == "duplicate") != bool(self.duplicate_of):
            raise ValueError("Use duplicate_of only with the duplicate action.")
        return self


Decisions = Annotated[dict[PaperID, Decision], Field(max_length=200)]


class Review(Input):
    dataset: Dataset
    criteria: Criteria
    decisions: Decisions = Field(default_factory=dict)


async def collect(library: Library, query: str, sources: list[Source] | None, limit: int) -> dict:
    if not query.strip():
        raise ValueError("Enter public search terms.")
    chosen = list(dict.fromkeys(sources or ["arxiv", "openalex", "crossref"]))
    search = Search(query=query, searched_at=datetime.now(UTC), sources=chosen, per_source=limit)
    # Count raw records before the usual cross-library merge in search_papers.
    responses = await asyncio.gather(
        *(safe(library.search_one(source, search.query, limit)) for source in chosen),
        return_exceptions=True,
    )
    records = []
    for source, items in zip(chosen, responses, strict=True):
        if isinstance(items, LibraryError):
            search.errors[source] = str(items)
            continue
        if isinstance(items, BaseException):
            raise items
        if len(items) >= limit:
            search.at_limit.append(source)
        for index, paper in enumerate(items[:limit], 1):
            raw = search_id(paper.summary())
            try:
                _, raw = identifier(raw or "")
            except ValueError:
                raw = f"local:{source}-{index}"
            records.append(
                Record(
                    source=source,
                    paper_id=raw,
                    title=paper.title[:2000],
                    year=paper.year,
                    abstract=(paper.abstract or "")[:6000],
                    retracted=paper.retracted,
                )
            )
    requests = {
        source: Request(
            parameters=parameters(source, search.query, limit),
            paper_ids=[r.paper_id for r in records if r.source == source],
        )
        for source in chosen
    }
    search.requests = requests
    return Dataset(records=records, search=search).model_dump(mode="json", exclude_none=True)


def from_bibtex(text: str) -> Dataset:
    records = []
    for key, group in entries(text).items():
        for fields in group:
            year = fields.get("year", "")
            records.append(
                Record(
                    source="BibTeX",
                    bib_key=key,
                    paper_id=paper_id(fields) or f"local:entry-{len(records) + 1}",
                    title=fields.get("title", "")[:2000],
                    abstract=fields.get("abstract", "")[:6000],
                    year=int(year) if re.fullmatch(r"[1-9]\d{3}", year) else None,
                )
            )
    if not records:
        raise ValueError("No BibTeX entries found.")
    if len(records) > 200:
        raise ValueError("Use up to 200 records in one review.")
    return Dataset(records=records)


def hints(group: list[Record], rules: Criteria) -> dict:
    fields = [
        " " + " ".join(words(value)) + " "
        for r in group
        for value in (r.title, r.abstract)
        if value
    ]

    def contains(phrase):
        needle = " " + " ".join(words(phrase)) + " "
        return any(needle in field for field in fields)

    missing = [p for p in rules.include if not contains(p)]
    found = [p for p in rules.exclude if contains(p)]
    years = {r.year for r in group if r.year}
    flags = []
    if any(r.retracted for r in group):
        flags.append("Retraction flag")
    if len(years) > 1:
        flags.append("Different years")
    if len({title_text(r.title) for r in group if r.title}) > 1:
        flags.append("Different titles")
    if not any(r.abstract for r in group):
        flags.append("No abstract")
    if not any(r.title for r in group):
        flags.append("No title")
    if rules.from_year or rules.to_year:
        if not years:
            flags.append("No year")
        elif not any((rules.from_year or 1000) <= y <= (rules.to_year or 9999) for y in years):
            flags.append("Outside year range")
    if missing:
        flags.append("Terms not found — " + ", ".join(missing))
    if found:
        flags.append("Exclusion terms — " + ", ".join(found))
    return {"missing_terms": missing, "exclusion_terms": found, "flags": flags}


def normalize_decisions(ids, decisions):
    choices = {}
    for key, decision in decisions.items():
        normalized = canonical(key)
        if normalized not in ids or normalized in choices:
            raise ValueError("Each decision must refer to a different ID in this dataset.")
        if decision.duplicate_of:
            decision = decision.model_copy(
                update={"duplicate_of": canonical(decision.duplicate_of)}
            )
        choices[normalized] = decision
    return choices


def group_records(records, decisions):
    groups = defaultdict(list)
    for record in records:
        groups[canonical(record.paper_id)].append(record)
    choices = normalize_decisions(groups, decisions)
    aliases = {key: d.duplicate_of for key, d in choices.items() if d.action == "duplicate"}
    for key, target in aliases.items():
        if target not in groups or target in aliases:
            raise ValueError(
                "Point duplicate_of to a retained ID. Do not link duplicates in a chain."
            )
        groups[target].extend(groups.pop(key))
    return groups, choices, aliases


def summarize(rows, identified):
    actions = Counter(row["action"] for row in rows)
    included = actions["include"]
    assessed = included + actions["exclude_full_text"] + actions["assess_full_text"]
    sought = assessed + actions["not_retrieved"] + actions["seek_full_text"]
    return {
        "identified": identified,
        "duplicates": identified - len(rows),
        "awaiting_screening": actions["pending"],
        "screened": len(rows) - actions["pending"],
        "excluded_screening": actions["exclude_screening"],
        "sought": sought,
        "awaiting_retrieval": actions["seek_full_text"],
        "not_retrieved": actions["not_retrieved"],
        "assessed": assessed,
        "awaiting_decision": actions["assess_full_text"],
        "excluded_full_text": actions["exclude_full_text"],
        "reports_included": included,
        "studies_included": len({r["study_id"] for r in rows if r["action"] == "include"}),
    }


ID_COLUMNS = ("row", "source", "bib_key", "paper_id", "title", "year")
EDIT_COLUMNS = ("action", "duplicate_of", "reason", "study_id")
COLUMNS = (*ID_COLUMNS, *EDIT_COLUMNS, "flags")


def cell(value):
    text = " ".join(str(value or "").split())
    # Keep paper and reviewer text from becoming a spreadsheet formula.
    return "'" + text if text.startswith(("=", "+", "-", "@", "'")) else text


def identity(index, record):
    return [
        cell(v)
        for v in (index, record.source, record.bib_key, record.paper_id, record.title, record.year)
    ]


def selection_csv(records, by_id, aliases, choices):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(COLUMNS)
    seen = set()
    for index, record in enumerate(records, 1):
        key = canonical(record.paper_id)
        row = by_id[aliases.get(key, key)]
        if key in seen:
            values = ["duplicate", key, "Same ID", ""]
        elif key in aliases:
            values = ["duplicate", aliases[key], choices[key].reason, ""]
        else:
            values = [row["action"], "", row.get("reason"), row.get("study_id")]
        seen.add(key)
        writer.writerow(
            identity(index, record) + [cell(v) for v in [*values, " | ".join(row["flags"])]]
        )
    return stream.getvalue()


def edited_fields(row):
    return {k: row[k].strip().removeprefix("'") for k in EDIT_COLUMNS if row[k].strip()}


def read_decisions(dataset: Dataset, text: str) -> dict[str, Decision]:
    """Accept a complete, possibly sorted table from this batch only."""
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")), strict=True)
    expected = {str(i): identity(i, r) for i, r in enumerate(dataset.records, 1)}
    first = {}
    for i, record in enumerate(dataset.records, 1):
        first.setdefault(canonical(record.paper_id), str(i))
    choices = {}
    try:
        if reader.fieldnames != list(COLUMNS):
            raise ValueError("Use the original CSV header and comma separators.")
        for row in reader:
            number = row["row"]
            if (
                None in row
                or None in row.values()
                or number not in expected
                or expected.pop(number) != [row[k] for k in ID_COLUMNS]
            ):
                raise ValueError(
                    "The CSV does not match the original records. Check row numbers and source fields."
                )
            key = canonical(dataset.records[int(number) - 1].paper_id)
            data = edited_fields(row)
            if number != first[key]:
                if data != {"action": "duplicate", "duplicate_of": key, "reason": "Same ID"}:
                    raise ValueError(f"Leave automatic duplicate row {number} unchanged.")
                continue
            if data == {"action": "pending"}:
                continue
            try:
                choices[key] = Decision.model_validate(data)
            except ValueError:
                raise ValueError(f"Check the action, reason and IDs on CSV row {number}.") from None
    except csv.Error:
        raise ValueError("Check the quotes and separators in the CSV file.") from None
    if expected:
        raise ValueError("Keep every original row in the CSV file.")
    return choices


def markdown(report):
    c = report["counts"]
    lines = [
        "# Study selection",
        "",
        f"Records found — {c['identified']}. Duplicates removed — {c['duplicates']}.",
        f"Reports included — {c['reports_included']}. Studies included — {c['studies_included']}.",
        "",
        f"Pending decisions or retrievals — {report['pending']}.",
        "",
    ]
    if log := report.get("search_log"):
        lines.extend(
            [
                "## Search log",
                "",
                "| Batch | Date and time | Source | Query | Limit | Records | Status |",
                "| --- | --- | --- | --- | ---: | ---: | --- |",
            ]
        )
        for row in log:
            count = "—" if row["records"] is None else row["records"]
            lines.append(
                f"| {row['batch']} | {row['searched_at']} | {row['source']} | "
                f"{plain(row['query'])} | {row['limit']} | {count} | {row['status']} |"
            )
        lines.append("")
    elif search := report.get("search"):
        lines.extend(
            [
                "Search — " + plain(search["query"]) + " · " + search["searched_at"],
                f"Up to {search['per_source']} records per library.",
                "",
            ]
        )
    lines.extend(
        [
            "Records by source — "
            + (", ".join(f"{plain(k)} ({v})" for k, v in report["by_source"].items()) or "none"),
            "",
        ]
    )
    for warning in report["warnings"]:
        lines.append("- " + plain(warning))
    lines.extend(["", "## Screening criteria", ""])
    if not any(report["criteria"].values()):
        lines.append("No term or year filters set.")
    for key, value in report["criteria"].items():
        if value:
            lines.append(
                "- "
                + key.replace("_", " ").title()
                + " — "
                + plain(", ".join(value) if isinstance(value, list) else str(value))
            )
    lines.extend(
        [
            "",
            "## Decisions",
            "",
            "| ID and title | Action | Reason or study | Flags |",
            "| --- | --- | --- | --- |",
        ]
    )
    for row in report["rows"]:
        label = row["paper_id"] + " · " + row["title"]
        details = " · ".join(v for v in (row.get("reason"), row.get("study_id")) if v)
        lines.append(
            f"| {plain(label)} | {row['action'].replace('_', ' ')} | {plain(details)} | {plain(' / '.join(row['flags']))} |"
        )
    fence = chr(96) * 3
    lines.extend(["", fence + "mermaid", report["mermaid"], fence, "", report["attribution"]])
    return "\n".join(lines)


def screen(dataset: Dataset, criteria: Criteria, decisions: Decisions | None = None) -> dict:
    records = dataset.records
    groups, choices, aliases = group_records(records, decisions or {})
    rows = []
    titles = Counter(
        t for group in groups.values() for t in {title_text(r.title) for r in group if r.title}
    )
    for key, group in groups.items():
        choice = choices.get(key)
        title = next((r.title for r in group if r.title), "")
        row = {
            "paper_id": key,
            "title": title,
            "sources": list(dict.fromkeys(r.source for r in group)),
            "bib_keys": list(dict.fromkeys(r.bib_key for r in group if r.bib_key)),
            "record_count": len(group),
            "merged_ids": list(
                dict.fromkeys(canonical(r.paper_id) for r in group if canonical(r.paper_id) != key)
            ),
            **hints(group, criteria),
        }
        if title and titles[title_text(title)] > 1:
            row["flags"].append("Same title under another ID")
        row.update(choice.model_dump(exclude_none=True) if choice else {"action": "pending"})
        rows.append(row)
    counts = summarize(rows, len(records))
    pending = sum(
        counts[name] for name in ("awaiting_screening", "awaiting_retrieval", "awaiting_decision")
    )
    reasons = {
        action: dict(Counter(row["reason"] for row in rows if row["action"] == action))
        for action in ("exclude_screening", "exclude_full_text")
    }
    warnings = ["Term and year checks are hints. Only reviewer decisions change the selection."]
    if not records:
        warnings.append("No records to screen. Check the search and the input.")
    if dataset.batches:
        warnings.append("This search uses a limited number of results per library.")
    for index, search in enumerate(dataset.batches, 1):
        prefix = f"Batch {index} — " if dataset.searches else ""
        if search.at_limit:
            warnings.append(prefix + "Result limit reached — " + ", ".join(search.at_limit))
        for source in search.errors:
            warnings.append(f"{prefix}{source} failed. Check the saved search.")
    if pending:
        warnings.append("The review is still in progress.")
    by_source = dict(Counter(r.source for r in records))
    for batch in dataset.batches:
        for source in batch.sources:
            if source not in batch.errors:
                by_source.setdefault(source, 0)
    included = [r["paper_id"] for r in rows if r["action"] == "include"]
    result = {
        "counts": counts,
        "pending": pending,
        "by_source": by_source,
        "reasons": reasons,
        "rows": rows,
        "criteria": criteria.model_dump(exclude_none=True),
        "warnings": warnings,
        "included_ids": included,
        "included_bib_keys": [
            r["bib_keys"][0] for r in rows if r["action"] == "include" and r["bib_keys"]
        ],
        "paper_ids": [key for key in included if not key.startswith("local:")],
        "csv": selection_csv(records, {r["paper_id"]: r for r in rows}, aliases, choices),
        **diagrams(counts, reasons, by_source),
    }
    if dataset.search:
        result["search"] = dataset.search.model_dump(mode="json", exclude_none=True)
    if dataset.batches:
        result["search_plan"] = [
            {"query": batch.query, "sources": batch.sources, "limit": batch.per_source}
            for batch in dataset.batches
        ]
    if log := log_rows(dataset.batches):
        result["search_log"] = log
        result["search_csv"] = search_csv(log)
    return result | {"markdown": markdown(result)}
