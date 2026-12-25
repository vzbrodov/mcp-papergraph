"""Compare a list of references with the records for their IDs."""

import re
import unicodedata
from collections import Counter
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from .library import Library, LibraryError, RecordNotFound, safe
from .records import Paper, identifier

PaperID = Annotated[str, Field(min_length=1, max_length=512)]


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    paper_id: PaperID
    key: str | None = Field(default=None, min_length=1, max_length=100)
    title: str | None = Field(default=None, min_length=1, max_length=2000)
    year: int | None = Field(default=None, ge=1000, le=9999)


def title_text(value: str) -> str:
    text = unicodedata.normalize("NFC", value).casefold()
    text = re.sub(r"\\([%&_$#])", r"\1", text)
    return " ".join(text.replace("{", "").replace("}", "").split())


def compare(ref: Reference, paper: Paper) -> dict:
    differences = {}
    for field in ("title", "year"):
        supplied = getattr(ref, field)
        actual = getattr(paper, field)
        if supplied is None:
            continue
        if field == "title" and title_text(supplied) == title_text(actual):
            continue
        if actual != supplied:
            differences[field] = {"given": supplied, "record": actual}
    status = "found" if ref.title is None and ref.year is None else "match"
    if differences or paper.retracted:
        status = "review"
    return {"status": status, "differences": differences, "record": paper.summary()}


async def verify(library: Library, references: list[Reference]) -> dict:
    # Keep input order, reuse repeated IDs and avoid bursts of requests.
    cache = {}
    results = []
    for ref in references:
        row = {"paper_id": ref.paper_id, "key": ref.key}
        results.append(row)
        try:
            canonical = identifier(ref.paper_id)
        except ValueError as exc:
            row.update(status="invalid_id", message=str(exc))
            continue
        if canonical not in cache:
            try:
                cache[canonical] = await safe(library.lookup(ref.paper_id))
            except LibraryError as exc:
                cache[canonical] = exc
        result = cache[canonical]
        if isinstance(result, LibraryError):
            status = "not_found" if isinstance(result, RecordNotFound) else "unavailable"
            row.update(status=status, message=str(result))
        else:
            row.update(compare(ref, result))
    return {"counts": dict(Counter(row["status"] for row in results)), "results": results}
