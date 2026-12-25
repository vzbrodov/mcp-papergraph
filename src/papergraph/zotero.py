"""Read My Library using the Zotero desktop API on this computer."""

import asyncio
import json
import os
import re
from pathlib import Path
from urllib.parse import quote

import httpx2 as http

from .latex import citation
from .library import LibraryError
from .pdf import MAX_BYTES, local_stream, session_pdfs, valid_name
from .records import Paper, clean, identifier

BASE = "http://127.0.0.1:23119/api/users/0"
MAX_REPLY = 4 * 1024 * 1024
STORED = {"imported_file", "imported_url"}
SKIP = {"attachment", "note", "annotation"}


def key(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[A-Z0-9]{8}", value):
        raise ValueError("Use the eight-character key from Zotero.")
    return value


def data_of(record: dict) -> dict:
    data = record["data"]
    if key(record["key"]) != data.get("key", record["key"]) or data.get("deleted"):
        raise LibraryError("Check the record in Zotero. Its key changed or it is in the trash.")
    return data


def cite_key(data: dict) -> tuple[str | None, str]:
    if value := (data.get("citationKey") or "").strip():
        return value, "citationKey"
    match = re.search(
        r"^Citation Key:[ \t]*([^\r\n]+)", data.get("extra") or "", re.IGNORECASE | re.MULTILINE
    )
    if match and match[1].strip():
        return match[1].strip(), "extra"
    return None, "generated"


def paper_from(data: dict) -> Paper:
    kind = data["itemType"]
    if kind in SKIP:
        raise LibraryError("Choose the parent paper from search_zotero.")
    authors = []
    for creator in data.get("creators", []):
        if creator.get("creatorType") != "author":
            continue
        name = creator.get("name") or ", ".join(
            creator[k] for k in ("lastName", "firstName") if creator.get(k)
        )
        if name:
            authors.append(name)
    date = re.search(r"\b[12][0-9]{3}\b", data.get("date") or "")
    doi = arxiv = None
    for raw in (data.get("DOI"), data.get("url"), data.get("archiveID")):
        if not raw:
            continue
        try:
            source, value = identifier(raw)
        except ValueError:
            continue
        if source == "crossref" and not doi:
            doi = value
        if source == "arxiv" and not arxiv:
            arxiv = value
    # Never export a private file URL, a Zotero link or an arbitrary query string.
    url = f"https://doi.org/{quote(doi, safe='/')}" if doi else ""
    if arxiv and (kind == "preprint" or not doi):
        url = f"https://arxiv.org/abs/{arxiv}"
    return Paper(
        source="zotero",
        url=url,
        title=clean(data.get("title") or ""),
        authors=authors,
        year=int(date[0]) if date else None,
        doi=doi,
        arxiv=arxiv,
        kind={"journalArticle": "journal-article", "conferencePaper": "proceedings-article"}.get(
            kind, kind
        ),
        venue=data.get("publicationTitle") or data.get("proceedingsTitle") or data.get("bookTitle"),
        volume=data.get("volume"),
        issue=data.get("issue"),
        pages=data.get("pages"),
    )


def describe(record: dict, full: bool = False) -> dict:
    data = data_of(record)
    paper = paper_from(data)
    item = record["key"]
    saved, origin = cite_key(data)
    row = paper.summary() | {
        "item_key": item,
        "citation_id": f"zotero:{item}",
        "select": f"zotero://select/library/items/{item}",
        "citation_key": saved or f"Zotero{item}",
        "key_source": origin,
        "collections": data.get("collections", [])[:50],
        "tags": [t["tag"][:120] for t in data.get("tags", [])[:20]],
    }
    if full:
        row["abstract"] = clean(data.get("abstractNote") or "")[:6000]
        try:
            row["citation"] = citation(paper, row["citation_key"])
        except ValueError as exc:
            row["citation_error"] = str(exc)
    return row


def store_pdf(attachment: str, filename: str) -> str:
    """Only read a stored file directly inside the selected attachment folder."""
    root = Path(os.environ.get("PAPERGRAPH_ZOTERO_STORAGE") or Path.home() / "Zotero" / "storage")
    directory = root / key(attachment)
    if not valid_name(filename) or not root.is_absolute():
        raise ValueError("Check the Zotero storage folder and PDF name.")
    try:
        if directory.is_symlink() or directory.resolve().parent != root.resolve():
            raise ValueError("Choose a stored Zotero PDF without links.")
        with local_stream(directory / filename) as stream:
            body = stream.read(MAX_BYTES + 1)
    except OSError:
        raise ValueError("Open the PDF in Zotero first and check the storage folder.") from None
    if len(body) > MAX_BYTES:
        raise ValueError("Use a PDF up to 32 MiB.")
    return session_pdfs.store(f"zotero:{attachment}", body)


class Zotero:
    def __init__(self, transport=None):
        self.transport = transport

    async def get(self, path: str, **params):
        if os.getenv("PAPERGRAPH_ZOTERO") != "1":
            raise LibraryError("Enable Zotero with --zotero in setup or set PAPERGRAPH_ZOTERO=1.")
        try:
            async with (
                asyncio.timeout(12),
                http.AsyncClient(
                    transport=self.transport,
                    trust_env=False,
                    timeout=6,
                    follow_redirects=False,
                    headers={"Zotero-API-Version": "3"},
                ) as client,
                client.stream("GET", BASE + path, params=params) as response,
            ):
                if response.status_code == 403:
                    raise LibraryError(
                        "Allow other applications to communicate with Zotero in Settings > Advanced."
                    )
                if response.status_code == 404:
                    raise LibraryError("Zotero could not find this key. Check My Library.")
                if response.status_code != 200:
                    raise LibraryError(f"Zotero returned HTTP {response.status_code}.")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > MAX_REPLY:
                        raise LibraryError("The Zotero reply is too large. Try a smaller limit.")
                    body.extend(chunk)
                return json.loads(body)
        except (TimeoutError, http.HTTPError):
            raise LibraryError(
                "Could not reach Zotero. Open the desktop app and enable its local API."
            ) from None
        except ValueError:
            raise LibraryError("Zotero did not return readable JSON.") from None

    async def page(self, path, offset, limit, **params):
        items = await self.get(path, start=offset, limit=limit + 1, **params)
        if not isinstance(items, list):
            raise LibraryError("Expected a list from Zotero.")
        return items[:limit], offset + limit if len(items) > limit else None

    async def collections(self, offset: int, limit: int) -> dict:
        items, more = await self.page("/collections", offset, limit)
        rows = []
        for record in items:
            data = data_of(record)
            rows.append(
                {
                    "collection_key": record["key"],
                    "name": data["name"][:300],
                    "parent": data.get("parentCollection") or None,
                }
            )
        return {"collections": rows, "next_offset": more}

    async def search(self, query, collection, tag, offset, limit) -> dict:
        path = f"/collections/{key(collection)}" if collection else ""
        params = {}
        if query:
            params["q"] = query.strip()
        if tag:
            value = tag.strip()
            params["tag"] = "\\" + value if value.startswith("-") else value
        # A single negative OR filter can match children in the desktop API.
        params["itemType"] = ["-attachment", "-note", "-annotation"]
        items, more = await self.page(path + "/items/top", offset, limit, **params)
        return {
            "papers": [describe(item) for item in items if data_of(item)["itemType"] not in SKIP],
            "next_offset": more,
        }

    async def record(self, item_key: str) -> dict:
        record = await self.get(f"/items/{key(item_key)}")
        if record["key"] != item_key:
            raise LibraryError("Zotero returned a different paper.")
        return describe(record, full=True)

    async def item(
        self, item_key: str, include_notes=False, with_pdf=False, attachment_key=None, offset=0
    ) -> dict:
        if attachment_key is not None:
            key(attachment_key)
        result = await self.record(item_key)
        children, more = await self.page(
            f"/items/{item_key}/children",
            offset,
            20,
            itemType="attachment || note" if include_notes else "attachment",
        )
        pdfs, notes = [], []
        for child in children:
            data = data_of(child)
            if data.get("parentItem") != item_key:
                raise LibraryError("Zotero returned a child of a different paper.")
            if data["itemType"] == "note" and include_notes:
                text = clean(data.get("note") or "")
                notes.append(
                    {"note_key": child["key"], "text": text[:1500], "truncated": len(text) > 1500}
                )
            if data["itemType"] == "attachment" and data.get("contentType") == "application/pdf":
                stored = data.get("linkMode") in STORED and valid_name(data.get("filename") or "")
                pdfs.append(
                    {
                        "attachment_key": child["key"],
                        "title": data.get("title", "")[:200],
                        "stored": stored,
                        "filename": data["filename"] if stored else None,
                    }
                )
        result.update(attachments=pdfs, next_offset=more)
        if include_notes:
            result["notes"] = notes
        if with_pdf or attachment_key:
            choices = [
                a
                for a in pdfs
                if a["stored"] and (not attachment_key or a["attachment_key"] == attachment_key)
            ]
            if not any(a["stored"] for a in pdfs) and not (offset or more):
                result["pdf_error"] = "This paper has no stored PDF. Check its files in Zotero."
            elif len(choices) != 1 or (not attachment_key and (offset or more)):
                result["pdf_error"] = "Choose one stored PDF by attachment_key on this page."
            else:
                chosen = choices[0]
                try:
                    result["file"] = await asyncio.to_thread(
                        store_pdf, chosen["attachment_key"], chosen["filename"]
                    )
                    result["attachment_key"] = chosen["attachment_key"]
                    if "citation" in result:
                        result["pdfs"] = {result["citation_key"]: result["file"]}
                except ValueError as exc:
                    result["pdf_error"] = str(exc)
        return result
