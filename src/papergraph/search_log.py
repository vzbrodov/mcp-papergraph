"""Trace raw screening rows to their saved searches without contacting a library."""

import csv
import io
import json
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .library import LibraryError, search_parameters
from .records import Source
from .verify import PaperID


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parameters: dict[str, str | int]
    paper_ids: list[PaperID] = Field(max_length=20)


def parameters(source, query, limit):
    try:
        return search_parameters(source, query, limit)
    except LibraryError:
        # An invalid arXiv expression failed before a request was made.
        return {}


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=300)
    searched_at: datetime
    sources: list[Source] = Field(min_length=1, max_length=4)
    per_source: int = Field(ge=1, le=20)
    errors: dict[Source, str] = Field(default_factory=dict)
    at_limit: list[Source] = Field(default_factory=list)
    # Older datasets contain only the batch summary.
    requests: dict[Source, Request] | None = None

    @model_validator(mode="after")
    def check_requests(self):
        if self.requests is None:
            return self
        if self.searched_at.tzinfo is None:
            raise ValueError("Include a time zone for each search.")
        sources = set(self.sources)
        if (
            len(sources) != len(self.sources)
            or set(self.requests) != sources
            or not self.errors.keys() <= sources
        ):
            raise ValueError("Keep one request per search source.")
        capped = []
        for source in self.sources:
            request = self.requests[source]
            if request.parameters != parameters(source, self.query, self.per_source):
                raise ValueError("Keep the original public search parameters.")
            n = len(request.paper_ids)
            if (
                n > self.per_source
                or (source in self.errors and n)
                or (not request.parameters and source not in self.errors)
            ):
                raise ValueError("Check record counts for failed or limited sources.")
            if n == self.per_source:
                capped.append(source)
        if capped != self.at_limit:
            raise ValueError("Check which sources reached the search limit.")
        return self


Batches = Annotated[list[Search], Field(min_length=2, max_length=20)]


def log_rows(batches: list[Search]) -> list[dict]:
    """Report positions in the original selection CSV, before merging any IDs."""
    rows = []
    first = 1
    for index, search in enumerate(batches, 1):
        if not search.requests:
            continue
        for source in search.sources:
            entry = search.requests[source]
            failed = source in search.errors
            count = len(entry.paper_ids)
            status = "failed" if failed else "at_limit" if source in search.at_limit else "ok"
            rows.append(
                {
                    "batch": index,
                    "searched_at": search.searched_at.isoformat(),
                    "source": source,
                    "query": search.query,
                    "parameters": entry.parameters,
                    "limit": search.per_source,
                    "status": status,
                    "records": None if failed else count,
                    "paper_ids": entry.paper_ids,
                    "first_row": first if count else None,
                    "last_row": first + count - 1 if count else None,
                }
            )
            first += count
    return rows


def search_csv(rows: list[dict]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream, fieldnames=list(rows[0]), lineterminator="\n", quoting=csv.QUOTE_ALL
    )
    writer.writeheader()
    for row in rows:
        query = row["query"]
        if query.startswith(("=", "+", "-", "@", "'")):
            query = "'" + query
        writer.writerow(
            row
            | {
                "query": query,
                "parameters": json.dumps(row["parameters"], ensure_ascii=False, sort_keys=True),
                "paper_ids": json.dumps(row["paper_ids"], ensure_ascii=False),
            }
        )
    return stream.getvalue()
