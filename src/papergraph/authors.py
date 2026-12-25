"""Find author profiles and their works in OpenAlex."""

import re

from .latex import citation
from .library import AUTHORS, OPENALEX, Library, LibraryError
from .records import openalex

AUTHOR_ID = re.compile(
    r"(?:https?://(?:api\.)?openalex\.org/(?:authors/)?)?(A[0-9]+)/?", re.IGNORECASE
)


def orcid(raw: str) -> str:
    value = re.sub(r"^(?:https?://orcid\.org/|orcid:\s*)", "", raw.strip(), flags=re.IGNORECASE)
    value = value.removesuffix("/").upper()
    if not re.fullmatch(r"(?:[0-9]{4}-){3}[0-9]{3}[0-9X]|[0-9]{15}[0-9X]", value):
        raise ValueError("Use an ORCID iD or an OpenAlex author ID.")
    digits = value.replace("-", "")
    total = 0
    for digit in digits[:-1]:
        total = (total + int(digit)) * 2 % 11
    if digits[-1] != "0123456789X"[(12 - total) % 11]:
        raise ValueError("Check the last character of the ORCID iD.")
    return "-".join(digits[i : i + 4] for i in range(0, 16, 4))


def profile(data: dict, requested: str | None = None) -> dict:
    match = AUTHOR_ID.fullmatch(data["id"])
    if not match:
        raise LibraryError("OpenAlex sent an invalid author ID.")
    author = match[1].upper()
    primary = orcid(data["orcid"]) if data.get("orcid") else None
    row = {
        "author_id": author,
        "url": f"https://openalex.org/{author}",
        "name": data["display_name"],
        "orcid": primary,
        "institutions": [
            i["display_name"] for i in (data.get("last_known_institutions") or [])[:3]
        ],
        "topics": [t["display_name"] for t in (data.get("topics") or [])[:3]],
        "works_count": data.get("works_count"),
        "cited_by_count": data.get("cited_by_count"),
    }
    if requested:
        row["orcid_match"] = "primary" if primary == requested else "other"
    return row


def paging(data: dict, page: int, limit: int) -> dict:
    count = data["meta"]["count"]
    more = count > page * limit
    capped = more and (page + 1) * limit > 10_000
    return {
        "total": count,
        "next_page": page + 1 if more and not capped else None,
        "page_limit_reached": capped,
    }


def check_page(page: int, limit: int) -> None:
    if page * limit > 10_000:
        raise LibraryError("OpenAlex can only show the first 10,000 results. Narrow the search.")


async def search(library: Library, query: str, limit: int, page: int) -> dict:
    check_page(page, limit)
    text = query.strip()
    if not text:
        raise LibraryError("Enter a name, ORCID iD or OpenAlex author ID.")
    if match := AUTHOR_ID.fullmatch(text):
        if page != 1:
            raise LibraryError("Use page 1 for a single author ID.")
        author = match[1].upper()
        row = profile(await library.fetch(f"{AUTHORS}/{author}"))
        if row["author_id"] != author:
            raise LibraryError("OpenAlex returned a different author ID. Check the profile.")
        return {"authors": [row], "total": 1, "next_page": None, "page_limit_reached": False}
    requested = None
    if re.match(r"(?i)^(?:https?://|orcid:|[0-9]{4}-|[0-9]{15})", text):
        try:
            requested = orcid(text)
        except ValueError as exc:
            raise LibraryError(str(exc)) from None
    params = {"filter": f"orcid:{requested}"} if requested else {"search": text}
    data = await library.fetch(AUTHORS, per_page=limit, page=page, **params)
    return {
        "authors": [profile(item, requested) for item in data["results"]],
        **paging(data, page, limit),
    }


async def publications(
    library: Library,
    author_id: str,
    query: str | None,
    from_year: int | None,
    to_year: int | None,
    sort: str,
    limit: int,
    page: int,
    with_bibtex: bool,
) -> dict:
    check_page(page, limit)
    if from_year and to_year and from_year > to_year:
        raise LibraryError("Use a start year before or equal to the end year.")
    if query is not None and not query.strip():
        raise LibraryError("Enter search words or leave out query.")
    if match := AUTHOR_ID.fullmatch(author_id.strip()):
        author = match[1].upper()
    else:
        try:
            value = orcid(author_id)
        except ValueError as exc:
            raise LibraryError(str(exc)) from None
        found = await search(library, value, 2, 1)
        if (
            found["total"] != 1
            or len(found["authors"]) != 1
            or found["authors"][0]["orcid"] != value
        ):
            raise LibraryError("Use search_authors to check the ORCID and choose an OpenAlex ID.")
        author = found["authors"][0]["author_id"]
    filters = [f"author.id:{author}"]
    if from_year:
        filters.append(f"from_publication_date:{from_year}-01-01")
    if to_year:
        filters.append(f"to_publication_date:{to_year}-12-31")
    order = {
        "newest": "publication_date:desc",
        "oldest": "publication_date:asc",
        "most_cited": "cited_by_count:desc",
    }
    data = await library.fetch(
        OPENALEX,
        filter=",".join(filters),
        sort=order[sort],
        page=page,
        per_page=limit,
        **({"search": query.strip()} if query else {}),
    )
    rows = []
    for record in data["results"]:
        paper = openalex(record)
        row = paper.summary()
        if with_bibtex:
            try:
                row["citation"] = citation(paper)
            except ValueError as exc:
                row["citation_error"] = str(exc)
        rows.append(row)
    return {"author_id": author, "papers": rows, **paging(data, page, limit)}
