import asyncio
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph.library import LibraryError
from papergraph.server import check_zotero, server
from papergraph.zotero import Zotero, describe, store_pdf

ITEM = "ABCD2345"
PDF = "ZYXW9876"
COLLECTION = "STARS234"
PAPER = {
    "key": ITEM,
    "data": {
        "key": ITEM,
        "itemType": "journalArticle",
        "title": "Star <i>survey</i>",
        "creators": [
            {"creatorType": "author", "firstName": "Lee", "lastName": "Fox"},
            {"creatorType": "editor", "name": "Do not cite"},
        ],
        "date": "2024-04-23",
        "publicationTitle": "Star Journal",
        "pages": "1-9",
        "DOI": "10.1234/Stars",
        "citationKey": "Survey",
        "extra": "Citation Key: Old\nPrivate",
        "tags": [{"tag": "sample"}],
        "collections": [COLLECTION],
        "abstractNote": "Details",
        "url": "file:///private/file",
    },
}
ATTACHMENT = {
    "key": PDF,
    "data": {
        "itemType": "attachment",
        "parentItem": ITEM,
        "title": "Main PDF",
        "filename": "source.pdf",
        "contentType": "application/pdf",
        "linkMode": "imported_file",
    },
}
NOTE = {
    "key": "NOTE2345",
    "data": {
        "itemType": "note",
        "parentItem": ITEM,
        "note": '<p data-citation="hidden">Personal &amp; private</p>',
    },
}


class ZoteroTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                PAPERGRAPH_ZOTERO="1",
                PAPERGRAPH_ZOTERO_STORAGE=str(self.root),
                PAPERGRAPH_PDF_DIR="",
                ADS_API_TOKEN="example",
                OPENALEX_API_KEY="example",
            )
        )
        self.requests = []
        self.children = [ATTACHMENT, NOTE]
        self.api = Zotero(http.MockTransport(self.reply))
        self.enterContext(patch("papergraph.server.zotero", self.api))

    def reply(self, request):
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.host, "127.0.0.1")
        self.assertEqual(request.url.port, 23119)
        self.assertNotIn("authorization", request.headers)
        self.assertNotIn("zotero-api-key", request.headers)
        self.requests.append(request)
        base = "/api/users/0"
        if request.url.path == base + "/collections":
            collection = {"key": COLLECTION, "data": {"name": "Sky", "parentCollection": False}}
            return http.Response(
                200,
                json=[
                    collection,
                    {"key": "CHILD234", "data": {"name": "Stars", "parentCollection": COLLECTION}},
                ],
            )
        if request.url.path == base + f"/collections/{COLLECTION}/items/top":
            return http.Response(200, json=[PAPER])
        if request.url.path == base + f"/items/{ITEM}":
            return http.Response(200, json=PAPER)
        self.assertEqual(request.url.path, base + f"/items/{ITEM}/children")
        return http.Response(200, json=self.children)

    async def test_disabled_by_default(self):
        with (
            patch.dict(os.environ, PAPERGRAPH_ZOTERO=""),
            self.assertRaisesRegex(LibraryError, "--zotero"),
        ):
            await self.api.collections(0, 1)
        self.assertFalse(self.requests)

    async def test_paging_filters_and_privacy(self):
        result = await self.api.collections(0, 1)
        self.assertEqual(result["next_offset"], 1)
        self.assertEqual(result["collections"][0]["collection_key"], COLLECTION)
        result = await self.api.search("Fox", COLLECTION, "sample", 3, 4)
        params = self.requests[-1].url.params
        self.assertEqual(
            (params["q"], params["tag"], params["start"], params["limit"]),
            ("Fox", "sample", "3", "5"),
        )
        self.assertEqual(params.get_list("itemType"), ["-attachment", "-note", "-annotation"])
        await self.api.search(None, COLLECTION, "-review", 0, 2)
        self.assertEqual(self.requests[-1].url.params["tag"], r"\-review")
        self.assertEqual(result["papers"][0]["citation_key"], "Survey")
        self.assertEqual(result["papers"][0]["citation_id"], f"zotero:{ITEM}")
        self.assertNotIn("private", str(result).lower())
        self.assertNotIn("Details", str(result))
        with patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(await check_zotero(), 0)
            self.assertNotIn("Sky", output.getvalue())

    async def test_notes_and_bibtex(self):
        row = await self.api.item(ITEM)
        self.assertEqual(self.requests[-1].url.params["itemType"], "attachment")
        self.assertNotIn("notes", row)
        self.assertNotIn("file", row)
        self.assertNotIn("private", str(row).lower())
        self.assertEqual(row["key_source"], "citationKey")
        self.assertEqual(row["citation"]["latex"], r"\cite{Survey}")
        bib = row["citation"]["bibtex"]
        for text in (
            "@article{Survey,",
            "Fox, Lee",
            "Star survey",
            "1--9",
            "10.1234/stars",
            "2024",
        ):
            self.assertIn(text, bib)
        self.assertNotIn("Do not cite", bib)
        row = await self.api.item(ITEM, include_notes=True)
        self.assertEqual(row["notes"][0]["text"], "Personal & private")
        self.assertNotIn("hidden", str(row))

    def test_saved_and_generated_keys(self):
        def item(**fields):
            return describe({"key": ITEM, "data": PAPER["data"] | fields}, full=True)

        self.assertEqual(item(citationKey="")["citation_key"], "Old")
        generated = item(citationKey="", extra="", DOI="")
        self.assertEqual(generated["citation"]["key"], "Zotero" + ITEM)
        summary = describe({"key": ITEM, "data": PAPER["data"] | {"citationKey": "", "extra": ""}})
        self.assertEqual(summary["citation_key"], generated["citation"]["key"])
        self.assertNotIn("file:", str(generated))
        self.assertIn("citation_error", item(citationKey=r"\input{bad}"))
        preprint = item(itemType="preprint", url="https://arxiv.org/abs/2401.01234v2")
        self.assertIn("eprint = {2401.01234v2}", preprint["citation"]["bibtex"])
        self.assertNotIn("doi =", preprint["citation"]["bibtex"])

    async def test_parent_keys_and_attachments(self):
        for bad in ("../trash", "AAAA/BBB", "A?XXXXXX", "a" * 8):
            with self.assertRaises(ValueError):
                await self.api.item(bad)
        self.assertFalse(self.requests)
        self.children = [ATTACHMENT | {"data": ATTACHMENT["data"] | {"parentItem": "OTHER234"}}]
        with self.assertRaisesRegex(LibraryError, "different paper"):
            await self.api.item(ITEM, with_pdf=True)
        self.children = [
            ATTACHMENT
            | {"data": ATTACHMENT["data"] | {"linkMode": "linked_file", "path": "/private"}}
        ]
        result = await self.api.item(ITEM, with_pdf=True)
        self.assertIn("pdf_error", result)
        self.assertNotIn("private", str(result))
        self.children = [ATTACHMENT, ATTACHMENT | {"key": "MORE2345"}]
        self.assertIn("pdf_error", await self.api.item(ITEM, with_pdf=True))
        self.assertIn("pdf_error", await self.api.item(ITEM, attachment_key="NONE2345"))
        missing = await self.api.item(ITEM, attachment_key=PDF)
        self.assertIn("pdf_error", missing)
        self.assertIn("citation", missing)
        self.assertNotIn(str(self.root), str(missing))

    def test_file_scope(self):
        folder = self.root / PDF
        folder.mkdir()
        (folder / "bad.pdf").write_bytes(b"plain text")
        for name in ("bad.pdf", "../other.pdf", r"..\other.pdf", ".hidden.pdf", "file://paper.pdf"):
            with self.assertRaises(ValueError):
                store_pdf(PDF, name)
        try:
            (self.root / "LINK2345").symlink_to(folder, target_is_directory=True)
            (folder / "link.pdf").symlink_to(folder / "bad.pdf")
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "without links"):
            store_pdf("LINK2345", "bad.pdf")
        with self.assertRaisesRegex(ValueError, "not found"):
            store_pdf(PDF, "link.pdf")

    async def test_api_errors(self):
        for code, expected in [(403, "Settings"), (404, "key"), (302, "HTTP 302"), (200, "JSON")]:

            def broken(request, code=code):
                self.assertEqual(request.url.host, "127.0.0.1")
                return http.Response(
                    code, headers={"location": "https://example.org/"}, content=b"private reply"
                )

            with self.assertRaisesRegex(LibraryError, expected) as exc:
                await Zotero(http.MockTransport(broken)).collections(0, 1)
            self.assertNotIn("private", str(exc.exception))
        with (
            patch("papergraph.zotero.MAX_REPLY", 1),
            self.assertRaisesRegex(LibraryError, "too large"),
        ):
            await self.api.collections(0, 1)

    @unittest.skipUnless(
        shutil.which("pdflatex") and shutil.which("pdftotext"), "Install TeX and Poppler"
    )
    async def test_mcp_to_pdf_and_audit(self):
        folder = self.root / PDF
        folder.mkdir()
        source = Path(__file__).resolve().parents[1] / "examples" / "audit" / "source.tex"
        await asyncio.to_thread(
            subprocess.run,
            ["pdflatex", "-no-shell-escape", "-halt-on-error", str(source)],
            cwd=folder,
            capture_output=True,
            check=True,
            timeout=20,
        )
        async with Client(server) as client:

            async def call(name, **args):
                result = await client.call_tool(name, args)
                self.assertFalse(result.is_error, result.content)
                return result.structured_content

            collection = (await call("list_zotero_collections"))["collections"][0]
            found = await call(
                "search_zotero", query="Fox", collection_key=collection["collection_key"]
            )
            item = await call(
                "open_zotero_item", item_key=found["papers"][0]["item_key"], with_pdf=True
            )
            page = await call("read_pdf", filename=item["file"], page=2)
            self.assertIn("17 stars", page["text"])
            audit = await call(
                "audit_citations",
                latex=r"The sample included 18 stars \cite{Survey}.",
                bibtex=item["citation"]["bibtex"],
                pdfs=item["pdfs"],
                fetch_open=False,
                mode="keyword",
            )
            self.assertEqual(audit["counts"], {"possible_conflict": 1})
            self.assertEqual(audit["results"][0]["evidence"][0]["page"], 2)
