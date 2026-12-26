"""Read public records. Use fixed API endpoints."""

import asyncio
import os
import re
import time
from contextlib import asynccontextmanager
from itertools import zip_longest
from urllib.parse import quote
from xml.etree.ElementTree import ParseError

import httpx2 as http

from .latex import citation
from .records import (
    Paper,
    Source,
    ads,
    arxiv_feed,
    base_id,
    crossref,
    datacite,
    identifier,
    openalex,
)

USER_AGENT = "mcp-papergraph/0.18 (https://github.com/vzbrodov/mcp-papergraph)"
ARXIV = "https://export.arxiv.org/api/query"
OPENALEX = "https://api.openalex.org/works"
AUTHORS = "https://api.openalex.org/authors"
CROSSREF = "https://api.crossref.org/works"
DATACITE = "https://api.datacite.org/dois"
ADS = "https://api.adsabs.harvard.edu/v1/search/query"
ADS_FIELDS = (
    "bibcode,title,author,author_count,year,abstract,doi,identifier,doctype,"
    "pub,volume,issue,page,page_range,citation_count"
)


def arxiv_query(query: str) -> str:
    terms = re.findall(r"[\w.-]+", query)
    if not terms:
        raise LibraryError("Enter one or more words.")
    return " AND ".join(f'all:"{t}"' for t in terms)


class LibraryError(Exception):
    pass


class RecordNotFound(LibraryError):
    pass


def search_parameters(source: Source, query: str, limit: int) -> dict[str, str | int]:
    """Public search parameters, before fetch adds credentials or contact details."""
    if source == "arxiv":
        return {"search_query": arxiv_query(query), "max_results": limit, "sortBy": "relevance"}
    if source == "ads":
        return {"q": query, "fl": ADS_FIELDS, "rows": limit}
    if source == "openalex":
        return {"per_page": limit, "search": query}
    return {"query.bibliographic": query, "rows": limit}


class Library:
    def __init__(self, transport=None):
        self.transport = transport
        self.arxiv_lock = asyncio.Lock()
        self.next_arxiv = 0.0

    @asynccontextmanager
    async def arxiv_slot(self):
        async with self.arxiv_lock:
            await asyncio.sleep(max(0, self.next_arxiv - time.monotonic()))
            self.next_arxiv = time.monotonic() + 3.1
            yield

    async def fetch(self, url: str, **params):
        headers = {"User-Agent": USER_AGENT}
        if url == ADS:
            token = os.getenv("ADS_API_TOKEN", "").strip()
            if not token:
                raise LibraryError("Set ADS_API_TOKEN in the server environment to use NASA ADS.")
            headers["Authorization"] = f"Bearer {token}"
        if url.startswith("https://api.openalex.org/") and (key := os.getenv("OPENALEX_API_KEY")):
            headers["Authorization"] = f"Bearer {key}"
        if url.startswith(CROSSREF) and (email := os.getenv("CROSSREF_MAILTO")):
            params["mailto"] = email

        async with http.AsyncClient(
            transport=self.transport, timeout=12, headers=headers
        ) as client:
            try:
                if url == ARXIV:
                    async with self.arxiv_slot():
                        response = await client.get(url, params=params)
                else:
                    response = await client.get(url, params=params)
            except http.HTTPError:
                raise LibraryError("Could not reach the library. Try again later.") from None
        if response.status_code == 429:
            raise LibraryError("Request limit reached. Please wait and try again.")
        if response.status_code == 404:
            raise RecordNotFound("No record found. Check the ID.")
        if not response.is_success:
            raise LibraryError(f"The library returned HTTP {response.status_code}.")
        if url == ARXIV:
            return arxiv_feed(response.content)
        return response.json()

    async def ads_search(self, query: str, limit: int) -> list[Paper]:
        return await self.search_one("ads", query, limit)

    async def search_one(self, source: Source, query: str, limit: int) -> list[Paper]:
        params = search_parameters(source, query, limit)
        if source == "arxiv":
            return await self.fetch(ARXIV, **params)
        if source == "ads":
            result = await self.fetch(ADS, **params)
            return [ads(item) for item in result["response"]["docs"]]
        if source == "openalex":
            result = await self.fetch(OPENALEX, **params)
            return [openalex(item) for item in result["results"]]
        result = await self.fetch(CROSSREF, **params)
        return [crossref(item) for item in result["message"]["items"]]

    async def search(
        self, query: str, sources: list[Source], limit: int, with_bibtex: bool = False
    ) -> dict:
        sources = list(dict.fromkeys(sources))
        tasks = [safe(self.search_one(s, query, limit)) for s in sources]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        errors, lists = {}, []
        for source, result in zip(sources, results):
            if isinstance(result, LibraryError):
                errors[source] = str(result)
            elif isinstance(result, BaseException):
                raise result
            else:
                lists.append(result)
        if not lists:
            raise LibraryError(" ".join(f"{s}: {e}" for s, e in errors.items()))
        # Keep the order of each list. Only join records with a shared ID.
        rows = []
        for group in zip_longest(*lists):
            for paper in group:
                if paper is None:
                    continue
                ids = {
                    k: v
                    for k, v in (
                        ("bibcode", paper.bibcode),
                        ("doi", paper.doi),
                        ("openalex", paper.openalex),
                        ("arxiv", base_id(paper.arxiv or "")),
                    )
                    if v
                }
                matches = [r for r in rows if ids.items() & r["ids"].items()]
                if not matches:
                    rows.append({"ids": ids, "records": [paper]})
                    continue
                first, *others = matches
                for other in others:
                    first["ids"].update(other["ids"])
                    first["records"].extend(other["records"])
                    rows.remove(other)
                first["ids"].update(ids)
                first["records"].append(paper)
        papers = []
        for row in rows[:limit]:
            records = row["records"]
            summary = records[0].summary()
            for key, value in row["ids"].items():
                summary.setdefault(key, value)
            summary["links"] = {p.source: p.url for p in records}
            for p in records:
                if p.retracted is not None:
                    summary["retracted"] = p.retracted
                if p.open_url:
                    summary.setdefault("open_url", p.open_url)
            if with_bibtex:
                try:
                    summary["citation"] = citation(records[0])
                except ValueError as exc:
                    summary["citation_error"] = str(exc)
            papers.append(summary)
        return {"papers": papers, "errors": errors}

    async def datacite_record(self, doi: str) -> Paper:
        result = await self.fetch(f"{DATACITE}/{quote(doi, safe='/')}")
        paper = datacite(result["data"]["attributes"])
        if paper.doi != doi:
            raise LibraryError("DataCite returned a different DOI.")
        return paper

    async def lookup(self, raw: str) -> Paper:
        source, value = identifier(raw)
        if source == "arxiv":
            papers = await self.fetch(ARXIV, id_list=value)
            if not papers:
                raise RecordNotFound("arXiv did not find this paper.")
            paper = papers[0]
            if value not in (paper.arxiv, base_id(paper.arxiv)):
                raise LibraryError("arXiv returned a different version. Check the ID.")
            return paper
        if source == "ads":
            papers = await self.ads_search(f'bibcode:"{value}"', 1)
            if not papers:
                raise RecordNotFound("NASA ADS did not find this record.")
            if papers[0].bibcode != value:
                raise LibraryError("NASA ADS returned a different bibcode.")
            return papers[0]
        if source == "crossref":
            path = quote(value, safe="/")
            try:
                result = await self.fetch(f"{CROSSREF}/{path}")
                paper = crossref(result["message"])
            except RecordNotFound:
                return await self.datacite_record(value)
            if paper.doi != value:
                raise LibraryError("The library returned a different DOI.")
            return paper
        paper = openalex(await self.work(raw))
        if paper.openalex != value:
            raise LibraryError("OpenAlex returned a different work ID. Check for a merged record.")
        return paper

    async def work(self, raw: str) -> dict:
        source, value = identifier(raw)
        if source == "ads":
            paper = await self.lookup(raw)
            if not (paper.doi or paper.arxiv):
                raise LibraryError("This ADS record has no clear DOI or arXiv ID for OpenAlex.")
            source, value = identifier(paper.doi or paper.arxiv)
            if source not in ("crossref", "arxiv"):
                raise LibraryError("Check the DOI or arXiv ID in the ADS record.")
        prefix = {"arxiv": "arxiv:", "crossref": "doi:", "openalex": ""}[source]
        if source == "arxiv":
            value = base_id(value)
        return await self.fetch(f"{OPENALEX}/{prefix}{quote(value, safe='/')}")

    async def works(self, limit: int, **params) -> list[Paper]:
        data = await self.fetch(OPENALEX, per_page=limit, **params)
        return [openalex(item) for item in data["results"]]

    async def graph(self, raw: str, relation: str, limit: int, second: str | None = None) -> dict:
        work = await self.work(raw)
        seed = openalex(work)
        result = {"seed": seed.summary(), "relation": relation}
        if relation == "citations":
            papers = await self.works(
                limit, filter=f"cites:{seed.openalex}", sort="publication_date:desc"
            )
            result["total"] = seed.citations
        else:
            refs = list(dict.fromkeys(work["referenced_works"]))
            if second:
                other = await self.work(second)
                if other["id"] == work["id"]:
                    raise LibraryError(
                        "Both IDs point to the same work. Choose two different papers."
                    )
                result["second"] = openalex(other).summary()
                shared = set(other["referenced_works"])
                refs = [r for r in refs if r in shared]
            result["total"] = len(refs)
            ids = [identifier(ref)[1] for ref in refs[:limit]]
            papers = await self.works(limit, filter="openalex:" + "|".join(ids)) if ids else []
        result["papers"] = [p.summary() for p in papers]
        return result


async def safe(operation):
    """Keep raw responses, request URLs and credentials out of error messages."""
    try:
        return await operation
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, ParseError):
        raise LibraryError("The library sent a record that we could not read.") from None
