import asyncio
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2 as http
from mcp import Client

from papergraph.library import Library, LibraryError
from papergraph.literature import literature_review
from papergraph.pdf import SessionPDFs, parse_pages
from papergraph.server import server
from papergraph.zotero import Zotero

TEXT = (
    "Methods\n\nWe fit the light curves from the northern field.\n\n"
    "Data\nThe sample used a local telescope.\f"
    "Results\nThe survey measured 17 stars. The survey did not detect a second planet.\n\n"
    "Limitations\nClouds increased uncertainty in the light curves.\n\nPage 1 of 2\f"
)


class Literature(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.lib = Library()
        self.lib.fetch = AsyncMock(side_effect=AssertionError("unexpected network call"))
        self.local = Zotero()
        self.local.get = AsyncMock(side_effect=AssertionError("unexpected Zotero call"))
        self.docs = {"a.pdf": TEXT, "b.pdf": TEXT.replace("17", "23").replace("did not", "did")}

        def load(name):
            if name not in self.docs:
                raise ValueError("Cannot open the PDF.")
            return parse_pages(self.docs[name])

        self.load = self.enterContext(patch("papergraph.evidence.load_pdf", side_effect=load))

    async def run_review(self, **kwargs):
        return await literature_review(self.lib, self.local, mode="keyword", **kwargs)

    async def test_offline(self):
        files = {"North": "a.pdf", "South": "b.pdf"}
        result = await self.run_review(
            pdfs=files, themes={"Photometry": "light curves", "Mass": "mass"}
        )
        self.assertEqual(result["counts"], {"reviewed": 2})
        self.assertEqual(result["pdfs"], files)
        self.assertIn(r"\cite[p.~1]{North}", result["latex"])
        self.assertIn(r"\cite[p.~1]{South}", result["latex"])
        self.assertEqual(result["bibtex"], "")
        self.assertEqual(result["groups"]["Photometry"], ["P1", "P2"])
        self.assertEqual(result["groups"]["Mass"], [])
        self.assertIn(
            {"phrase": "light curves", "pages": {"P1": 1, "P2": 1}}, result["shared_phrases"]
        )
        self.assertEqual(
            [x["signal"] for x in result["differences"]],
            ["different_numbers", "different_negation"],
        )
        row = result["papers"][0]
        self.assertEqual(row["evidence"]["results"]["latex"], r"\cite[p.~1]{North}")
        self.assertEqual(
            row["evidence"]["methods"]["excerpt"],
            "We fit the light curves from the northern field.",
        )
        for change in result["differences"]:
            for key in ("left", "right"):
                side = change[key]
                file = result["papers"][int(side["id"][1:]) - 1]["file"]
                page = parse_pages(self.docs[file])[side["page"] - 1]
                self.assertTrue(page.text[side["offset"] :].startswith(side["text"]))
        self.assertEqual(self.load.call_count, 2)

    async def test_no_conflict_across_units_or_unrelated_sentences(self):
        self.docs["b.pdf"] = TEXT.replace("17 stars", "23 hours")
        result = await self.run_review(pdfs={"One": "a.pdf", "Two": "b.pdf"})
        self.assertFalse(result["differences"])

    async def test_failures_and_duplicates(self):
        self.docs["empty.pdf"] = "A quiet evening.\nReferences\nResults on a different topic."
        result = await self.run_review(
            pdfs={"One": "a.pdf", "Other": "a.pdf", "Gone": "bad.pdf", "Empty": "empty.pdf"}
        )
        self.assertEqual(
            result["counts"], {"reviewed": 1, "unavailable": 1, "duplicate": 1, "no_match": 1}
        )
        self.assertFalse(result["differences"])
        self.assertIn("Same PDF as P1", result["markdown"])
        self.assertNotIn("different topic", result["markdown"])

    async def test_validation_before_search(self):
        for args in (
            {},
            {"query": " "},
            {"query": "stars", "paper_ids": ["W1"]},
            {"pdfs": {"bad key": "a.pdf"}},
            {"pdfs": {"A": "a.pdf", "a": "b.pdf"}},
            {"query": "stars", "themes": {"Field": "the"}},
            {"paper_ids": ["W1"], "sources": ["arxiv"]},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                await self.run_review(**args)
        self.lib.fetch.assert_not_awaited()

    async def test_zotero_and_unavailable_paper(self):
        self.local.item = AsyncMock(
            return_value={
                "title": "Star survey",
                "file": "a.pdf",
                "citation": {
                    "key": "Saved",
                    "bibtex": "@misc{Saved,title={Star survey}}",
                    "notes": [],
                },
            }
        )
        with patch("papergraph.literature.open_copy", side_effect=LibraryError("Offline")):
            out = await self.run_review(paper_ids=["zotero:ABCD1234", "W123", "bad"])
        self.local.item.assert_awaited_once_with("ABCD1234", with_pdf=True)
        self.assertEqual(out["counts"], {"reviewed": 1, "unavailable": 2})
        self.assertEqual(out["pdfs"], {"Saved": "a.pdf"})
        self.assertIn("@misc{Saved,", out["bibtex"])

    async def test_collision_and_unsafe_markup(self):
        self.docs["a.pdf"] = "Results\nWe saw <script> [test](bad) | last night."

        async def local(value, with_pdf):
            return {
                "title": "A <b>title",
                "file": "a.pdf" if value == "ABCD1234" else "b.pdf",
                "citation": {"key": "Saved", "bibtex": "@misc{Saved,title={Test}}", "notes": []},
            }

        self.local.item = local
        out = await self.run_review(paper_ids=["zotero:ABCD1234", "zotero:ABCD2345"])
        self.assertIn("@misc{Saved2,", out["bibtex"])
        self.assertNotIn("<script>", out["markdown"])
        self.assertNotIn("[test](bad)", out["markdown"])
        self.assertIn("{Saved2}", out["papers"][1]["evidence"]["results"]["latex"])

    async def test_search_to_page(self):
        calls = []
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <id>http://arxiv.org/abs/2401.01234v2</id><title>Ice and dust</title>
          <author><name>Lee Fox</name></author><published>2024-01-04</published>
          </entry></feed>"""

        def handler(request):
            lib.next_arxiv = 0
            calls.append(str(request.url))
            if request.url.host == "export.arxiv.org":
                return http.Response(200, content=atom)
            if request.url.host == "api.crossref.org":
                return http.Response(429)
            self.assertEqual(str(request.url), "https://arxiv.org/pdf/2401.01234v2")
            return http.Response(
                200, content=b"%PDF-1.7\nsample\n%%EOF", headers={"Content-Type": "application/pdf"}
            )

        lib = Library(http.MockTransport(handler))
        self.load.side_effect = None
        self.load.return_value = parse_pages(TEXT)
        with patch("papergraph.open_paper.session_pdfs", SessionPDFs()):
            out = await literature_review(
                lib,
                self.local,
                query="stars",
                themes={"private": "planet"},
                sources=["arxiv", "crossref"],
                mode="keyword",
            )
        self.assertEqual(len(calls), 4)
        self.assertNotIn("planet", str(calls))
        self.assertIn("crossref", out["errors"])
        row = out["papers"][0]
        self.assertIn("2401.01234v2", out["bibtex"])
        self.assertEqual(
            row["evidence"]["results"]["page_url"], "https://arxiv.org/pdf/2401.01234v2#page=2"
        )
        self.assertIn("#page=2", out["markdown"])

    async def test_tex_and_citation_errors(self):
        self.docs["a.pdf"] = r"Results from \input{bad} are 50% higher."
        out = await self.run_review(pdfs={"North": "a.pdf"}, themes={r"\input{bad}": "higher"})
        self.assertNotIn(r"\input{bad}", out["latex"])
        self.assertIn(r"50\%", out["latex"])
        self.local.item = AsyncMock(
            return_value={"title": "No key", "file": "a.pdf", "citation_error": "Check key."}
        )
        out = await self.run_review(paper_ids=["zotero:ABCD1234"])
        self.assertEqual(out["latex"], "")
        self.assertIn("Check key.", out["markdown"])

    async def test_public_search_cannot_request_zotero(self):
        self.lib.search = AsyncMock(
            return_value={
                "papers": [{"source": "crossref", "doi": "zotero:ABCD1234"}],
                "errors": {},
            }
        )
        out = await self.run_review(query="stars")
        self.assertEqual(out["counts"], {"unavailable": 1})
        self.local.get.assert_not_awaited()

    async def test_exclusions(self):
        self.lib.search = AsyncMock(
            return_value={
                "papers": [
                    {"title": "Old", "retracted": True},
                    {"source": "openalex", "openalex": "W1"},
                    {"source": "openalex", "openalex": "W2"},
                ],
                "errors": {},
            }
        )
        with patch(
            "papergraph.literature.open_copy",
            side_effect=[
                {"paper": {"title": "Pulled"}, "version": None, "retracted": True},
                {
                    "paper": {"title": "Closed"},
                    "version": None,
                    "status": "link_only",
                    "message": "Check the copy.",
                },
            ],
        ) as mocked:
            out = await self.run_review(query="stars")
        self.assertEqual(mocked.await_count, 2)
        self.assertEqual(out["counts"], {"excluded": 2, "unavailable": 1})
        self.assertEqual(out["bibtex"], "")
        self.load.assert_not_called()


@unittest.skipUnless(
    shutil.which("pdflatex") and shutil.which("pdftotext"), "Install TeX and Poppler"
)
class ReviewPDFs(unittest.IsolatedAsyncioTestCase):
    async def test_full_review(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PAPERGRAPH_PDF_DIR=str(folder)))
        for name in ("north", "south"):
            source = Path(__file__).resolve().parents[1] / "examples" / "review" / f"{name}.tex"
            await asyncio.to_thread(
                subprocess.run,
                ["pdflatex", "-no-shell-escape", "-halt-on-error", str(source)],
                cwd=folder,
                timeout=20,
                capture_output=True,
                check=True,
            )
        files = {"North": "north.pdf", "South": "south.pdf"}
        async with Client(server) as client:
            result = await client.call_tool("literature_review", {"pdfs": files})
            self.assertFalse(result.is_error, result.content)
            out = result.structured_content
            self.assertEqual(len(out["differences"]), 2)
            for row in out["papers"]:
                hit = row["evidence"]["results"]
                page = await client.call_tool(
                    "read_pdf",
                    {"filename": row["file"], "page": hit["page"], "offset": hit["offset"]},
                )
                self.assertTrue(page.structured_content["text"].startswith(hit["excerpt"]))
            bad = await client.call_tool("literature_review", {"paper_ids": ["W1"] * 6})
            self.assertTrue(bad.is_error)
