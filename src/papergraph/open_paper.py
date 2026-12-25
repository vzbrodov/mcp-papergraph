"""Find one open copy and keep it available for local PDF tools."""

import asyncio
import re
from contextlib import nullcontext
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx2 as http

from .evidence import SearchMode, review
from .latex import citation, page_cite
from .library import USER_AGENT, Library, LibraryError, safe
from .pdf import MAX_BYTES, session_pdfs
from .records import Paper, base_id, identifier, openalex


@dataclass(frozen=True)
class Copy:
    paper: Paper
    url: str | None
    version: str | None = None
    license: str | None = None
    retracted: bool | None = None
    can_download: bool = False


async def preprint(library: Library, raw: str, retracted: bool | None = None) -> Copy:
    source, value = identifier(raw)
    if source != "arxiv":
        raise LibraryError("Check the arXiv ID for this paper.")
    paper = await library.lookup(value)
    if not paper.arxiv or paper.arxiv == base_id(paper.arxiv):
        raise LibraryError("arXiv did not give a version for this paper.")
    return Copy(
        paper,
        f"https://arxiv.org/pdf/{paper.arxiv}",
        "preprint",
        retracted=retracted,
        can_download=True,
    )


def published_url(doi: str, url: str) -> bool:
    """Only allow known PDF paths with the same DOI as the record."""
    if re.fullmatch(r"10\.18653/v1/[a-z0-9][a-z0-9.-]*", doi):
        return url.lower() == f"https://aclanthology.org/{doi.split('/')[-1]}.pdf"
    if re.fullmatch(r"10\.1038/[a-z0-9-]+", doi):
        return url == f"https://www.nature.com/articles/{doi.split('/')[-1]}.pdf"
    if re.fullmatch(r"10\.1007/[a-z0-9._-]+", doi):
        return url.lower() == f"https://link.springer.com/content/pdf/{doi}.pdf"
    if re.fullmatch(r"10\.1371/journal\.[a-z]+\.\d+", doi):
        return bool(
            re.fullmatch(
                r"https://journals\.plos\.org/[a-z]+/article/file\?id="
                + re.escape(doi)
                + r"&type=printable",
                url,
            )
        )
    return False


def link(value: str | None) -> str | None:
    if not value or not re.fullmatch(r"https://[A-Za-z0-9.-]+\.[a-zA-Z]{2,}/[^\s\\#]*", value):
        return None
    return value


async def resolve(library: Library, raw: str) -> Copy:
    source, value = identifier(raw)
    if source == "ads":
        record = await library.lookup(value)
        if record.arxiv:
            return await preprint(library, record.arxiv)
        if not record.doi:
            return Copy(record, None)
        source, value = identifier(record.doi)
        if source not in ("arxiv", "crossref"):
            raise LibraryError("Check the DOI in the ADS record.")
    if source == "arxiv":
        return await preprint(library, value)

    work = await library.work(value)
    paper = openalex(work)
    actual = paper.doi if source == "crossref" else paper.openalex
    if actual != value:
        raise LibraryError("OpenAlex returned a different ID. Check the record before citing it.")

    fallback = None
    arxiv = None
    for location in [work.get("best_oa_location"), *(work.get("locations") or [])]:
        if not location or location.get("is_oa") is not True:
            continue
        pdf = location.get("pdf_url") or ""
        landing = location.get("landing_page_url") or ""
        version = location.get("version")
        license = location.get("license")
        if version == "publishedVersion" and paper.doi and published_url(paper.doi, pdf):
            return Copy(paper, pdf, version, license, paper.retracted, can_download=True)
        for candidate in (pdf, landing):
            if not arxiv and re.match(r"https?://(?:www\.)?arxiv\.org/(abs|pdf)/", candidate):
                try:
                    arxiv = identifier(candidate)[1]
                except ValueError:
                    continue
        if not fallback and (url := link(pdf) or link(landing)):
            fallback = Copy(paper, url, version, license, paper.retracted)
    if arxiv or paper.arxiv:
        return await preprint(library, arxiv or paper.arxiv, paper.retracted)
    return fallback or Copy(paper, link(paper.open_url), retracted=paper.retracted)


async def download(library: Library, url: str) -> bytes:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/pdf", "Accept-Encoding": "identity"}
    slot = library.arxiv_slot() if urlsplit(url).hostname == "arxiv.org" else nullcontext()
    try:
        async with (
            slot,
            asyncio.timeout(30),
            http.AsyncClient(
                transport=library.transport, timeout=12, headers=headers, follow_redirects=False
            ) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code != 200:
                raise LibraryError(f"PDF request returned HTTP {response.status_code}.")
            mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if mime not in ("application/pdf", "application/octet-stream"):
                raise LibraryError("The site did not send a PDF.")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise LibraryError("The site sent a compressed response.")
            length = response.headers.get("content-length")
            if length and (not length.isdecimal() or len(length) > 12 or int(length) > MAX_BYTES):
                raise LibraryError("Check the file size. The limit is 32 MiB.")
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > MAX_BYTES:
                    raise LibraryError("The PDF is over 32 MiB.")
                data.extend(chunk)
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
                raise LibraryError("The file is not a complete PDF.")
            return bytes(data)
    except (http.HTTPError, TimeoutError):
        raise LibraryError("Could not download the PDF. Try again later.") from None


async def open_copy(
    library: Library,
    paper_id: str,
    query: str | None,
    key: str | None,
    mode: SearchMode,
    limit: int,
    *,
    include_abstract: bool = False,
) -> dict:
    identifier(paper_id)
    if query is not None and not query.strip():
        raise ValueError("Enter a search term or leave out query.")
    copy = await safe(resolve(library, paper_id))
    result = {
        "paper": copy.paper.summary(),
        "version": copy.version,
        "license": copy.license,
        "retracted": copy.retracted,
        "url": copy.url,
    }
    if include_abstract:
        result["abstract"] = (copy.paper.abstract or "")[:12000]
    try:
        result["citation"] = citation(copy.paper, key)
    except ValueError as exc:
        result["citation_error"] = str(exc)
    if not copy.url:
        return result | {"status": "unavailable", "message": "No open copy found."}
    if not copy.can_download:
        return result | {
            "status": "link_only",
            "message": "The citation is for the record. Check the linked version before you cite it.",
        }
    if copy.retracted and "citation" in result and not copy.paper.retracted:
        result["citation"]["notes"].append("OpenAlex marks the linked work as retracted.")
    filename = session_pdfs.find(copy.url)
    if not filename:
        try:
            data = await download(library, copy.url)
        except LibraryError as exc:
            return result | {"status": "download_failed", "message": str(exc)}
        filename = session_pdfs.store(copy.url, data)
    result.update(status="ready", file=filename)
    if query is None:
        return result
    try:
        search = await asyncio.to_thread(review, [filename], {"query": query}, limit, False, mode)
    except ValueError as exc:
        return result | {"status": "search_failed", "message": str(exc)}
    row = search["papers"][0]
    if "error" in row:
        return result | {"status": "search_failed", "message": row["error"]}
    hits = row["matches"]["query"]
    for hit in hits:
        hit["page_url"] = f"{copy.url}#page={hit['page']}"
        if "citation" in result:
            hit["latex"] = page_cite(result["citation"]["key"], hit)
    if "warning" in row:
        result["warning"] = row["warning"]
    return result | {
        "pages": row["pages"],
        "mode": row["mode"],
        "matches": hits,
        "note": search["note"],
    }
