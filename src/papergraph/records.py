"""Read the fields we need from each library."""

import re
from html import unescape
from typing import Literal
from urllib.parse import quote, unquote
from xml.etree import ElementTree as ET

from pydantic import BaseModel

Source = Literal["arxiv", "openalex", "crossref", "ads"]


def identifier(raw: str) -> tuple[Source, str]:
    value = raw.strip()
    doi = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", value, flags=re.IGNORECASE)
    if doi != value and value.lower().startswith("http"):
        doi = unquote(doi.split("?")[0].split("#")[0])
    if doi.lower().startswith("10.48550/arxiv."):
        value = doi[len("10.48550/arxiv.") :]
    elif re.fullmatch(r"10\.\d{4,9}/[^\s\\{}]+", doi) and not set(doi.split("/")) & {".", ".."}:
        return "crossref", doi.lower()
    bibcode = re.sub(
        r"^(?:ads:\s*|https?://(?:ui\.adsabs\.harvard\.edu|scixplorer\.org)/abs/)",
        "",
        value,
        flags=re.IGNORECASE,
    )
    bibcode = unquote(bibcode.removesuffix("/abstract"))
    if re.fullmatch(r"\d{4}[A-Za-z0-9.&+_-]{15}", bibcode):
        return "ads", bibcode
    work = re.sub(r"^https?://(?:api\.)?openalex\.org/(?:works/)?", "", value, flags=re.IGNORECASE)
    if re.fullmatch(r"W\d+", work, re.IGNORECASE):
        return "openalex", work.upper()
    preprint = re.sub(
        r"^(?:arxiv:\s*|https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)", "", value, flags=re.IGNORECASE
    )
    preprint = preprint.split("?")[0].split("#")[0].removesuffix(".pdf")
    if re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-zA-Z][a-zA-Z.-]*/\d{7})(?:v[1-9]\d*)?", preprint):
        return "arxiv", preprint
    raise ValueError("Use a DOI, arXiv ID, ADS bibcode or OpenAlex work ID.")


def base_id(value: str) -> str:
    return re.sub(r"v\d+$", "", value)


class Paper(BaseModel):
    source: Source | Literal["datacite", "zotero"]
    bibcode: str | None = None
    url: str
    title: str
    authors: list[str]
    year: int | None = None
    doi: str | None = None
    arxiv: str | None = None
    openalex: str | None = None
    abstract: str | None = None
    venue: str | None = None
    kind: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    open_url: str | None = None
    retracted: bool | None = None
    citations: int | None = None
    authors_cut: bool = False

    def summary(self) -> dict:
        data = self.model_dump(exclude_none=True, exclude={"abstract"})
        data["authors"] = self.authors[:5]
        data["more_authors"] = max(0, len(self.authors) - 5)
        return data


def clean(text: str) -> str:
    return " ".join(unescape(re.sub(r"</?[\w:.-]+(?:\s[^>]*)?>", " ", text)).split())


def crossref(item: dict) -> Paper:
    authors = []
    for person in item.get("author", []):
        name = person.get("name") or ", ".join(
            person[k] for k in ("family", "suffix", "given") if person.get(k)
        )
        if name:
            authors.append(name)
    date = item.get("published-print") or item.get("published") or item.get("issued") or {}
    parts = date.get("date-parts") or [[]]
    doi = item["DOI"].lower()
    return Paper(
        source="crossref",
        url=f"https://doi.org/{quote(doi, safe='/')}",
        doi=doi,
        title=clean(" ".join(item.get("title") or [])),
        authors=authors,
        year=parts[0][0] if parts[0] else None,
        abstract=clean(item.get("abstract") or "") or None,
        kind=item.get("type"),
        venue=next(iter(item.get("container-title") or []), None),
        volume=item.get("volume"),
        issue=item.get("issue"),
        pages=item.get("page") or item.get("article-number"),
    )


def openalex(item: dict) -> Paper:
    index = item.get("abstract_inverted_index") or {}
    words = sorted((pos, word) for word, positions in index.items() for pos in positions)
    journal = (item.get("primary_location") or {}).get("source") or {}
    arxiv = (item.get("ids") or {}).get("arxiv")
    bib = item.get("biblio") or {}
    start, end = bib.get("first_page"), bib.get("last_page")
    return Paper(
        source="openalex",
        url=item["id"],
        openalex=item["id"].rsplit("/", 1)[-1],
        title=item.get("title") or item.get("display_name") or "",
        doi=(item.get("doi") or "").removeprefix("https://doi.org/").lower() or None,
        arxiv=arxiv.split("/abs/")[-1] if arxiv else None,
        authors=[
            a["author"]["display_name"]
            for a in item.get("authorships", [])
            if (a.get("author") or {}).get("display_name")
        ],
        year=item.get("publication_year"),
        kind=item.get("type"),
        venue=journal.get("display_name"),
        volume=bib.get("volume"),
        issue=bib.get("issue"),
        pages=f"{start}-{end}" if start and end and start != end else start,
        abstract=" ".join(word for _, word in words) or None,
        open_url=(item.get("open_access") or {}).get("oa_url"),
        authors_cut=bool(item.get("is_authors_truncated")),
        retracted=item.get("is_retracted"),
        citations=item.get("cited_by_count"),
    )


def arxiv_feed(content: bytes) -> list[Paper]:
    if b"<!DOCTYPE" in content.upper():
        raise ValueError("Unexpected XML.")
    root = ET.fromstring(content)
    if root.tag != "{http://www.w3.org/2005/Atom}feed":
        raise ValueError("Expected an arXiv feed.")
    papers = []
    for entry in root.findall("{*}entry"):

        def field(tag: str, entry=entry) -> str:
            return " ".join(entry.findtext("{*}" + tag, "").split())

        source, arxiv = identifier(field("id"))
        if source != "arxiv":
            raise ValueError("Expected an arXiv ID.")
        url = f"https://arxiv.org/abs/{arxiv}"
        papers.append(
            Paper(
                source="arxiv",
                url=url,
                open_url=url,
                arxiv=arxiv,
                doi=field("doi").lower() or None,
                title=field("title"),
                authors=[n.text.strip() for n in entry.findall("{*}author/{*}name") if n.text],
                abstract=field("summary") or None,
                year=int(field("published")[:4]),
                kind="preprint",
            )
        )
    return papers


def datacite(item: dict) -> Paper:
    doi = item["doi"].lower()
    abstract = next(
        (
            d["description"]
            for d in item.get("descriptions", [])
            if d.get("descriptionType") == "Abstract"
        ),
        None,
    )
    return Paper(
        source="datacite",
        doi=doi,
        url=f"https://doi.org/{quote(doi, safe='/')}",
        title=clean(item["titles"][0]["title"]),
        year=item.get("publicationYear"),
        authors=[a["name"] for a in item.get("creators", []) if a.get("name")],
        kind=(item.get("types") or {}).get("resourceTypeGeneral"),
        abstract=clean(abstract) if abstract else None,
    )


def ads(item: dict) -> Paper:
    def first(name: str):
        value = item.get(name)
        if isinstance(value, list):
            return value[0] if value else None
        return value

    code = item["bibcode"]
    arxiv = next(
        (v[6:] for v in item.get("identifier", []) if v.lower().startswith("arxiv:")), None
    )
    dois = [v.lower() for v in item.get("doi", []) if not v.lower().startswith("10.48550/arxiv.")]
    authors = item.get("author") or []
    return Paper(
        source="ads",
        bibcode=code,
        url=f"https://ui.adsabs.harvard.edu/abs/{quote(code)}/abstract",
        title=clean(first("title") or ""),
        authors=authors,
        authors_cut=(item.get("author_count") or 0) > len(authors),
        year=item.get("year"),
        abstract=item.get("abstract"),
        doi=dois[0] if len(dois) == 1 else None,
        arxiv=arxiv,
        kind=item.get("doctype"),
        venue=item.get("pub"),
        volume=item.get("volume"),
        issue=item.get("issue"),
        pages=first("page_range") or first("page"),
        citations=item.get("citation_count"),
        open_url=f"https://arxiv.org/abs/{arxiv}" if arxiv else None,
    )
