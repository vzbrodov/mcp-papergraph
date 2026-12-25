import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2 as http
from mcp import Client

from papergraph.latex import check
from papergraph.library import Library, LibraryError
from papergraph.novelty import check_novelty
from papergraph.pdf import SessionPDFs, parse_pages
from papergraph.server import server
from papergraph.zotero import Zotero

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "novelty"
ARGS = json.loads((EXAMPLE / "request.json").read_text())
CLAIM = ARGS["hypothesis"]
TEXT = (
    "Title\fResults\n" + CLAIM + " The team recorded 17 clear nights.\n\n"
    "Discussion\nFuture work should test the effect of cloud cover on the cooling rate.\n"
    "Page 1 of 2\f"
)


class Novelty(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.lib = Library()
        self.lib.fetch = AsyncMock(side_effect=AssertionError("Unexpected network call"))
        self.local = Zotero()
        self.local.get = AsyncMock(side_effect=AssertionError("Unexpected private library call"))
        self.files = {
            "coast.pdf": TEXT,
            "hill.pdf": TEXT.replace("did reduce", "did not reduce").replace("17", "23"),
        }

        def load(name):
            if name not in self.files:
                raise ValueError("The file cannot be read.")
            return parse_pages(self.files[name])

        self.load = self.enterContext(patch("papergraph.novelty.load_pdf", side_effect=load))

    async def run_check(self, **args):
        return await check_novelty(self.lib, self.local, **(ARGS | args))

    async def test_exact_pages_questions_and_differences(self):
        out = await self.run_check()
        self.assertEqual(out["counts"], {"pdf": 2, "abstract": 0})
        self.assertEqual(out["read_first"], ["P1", "P2"])
        hyp, sample, sensor = out["checks"]
        self.assertEqual([h["signal"] for h in hyp["matches"]], ["same_text", "different_negation"])
        b = sample["matches"][1]
        self.assertEqual(b["signal"], "different_numbers")
        self.assertEqual(b["source_values"], ["23"])
        self.assertEqual(b["claim_values"], ["17"])
        self.assertEqual(b["latex"], r"\cite[p.~1]{Hill}")
        self.assertEqual(sensor["status"], "no_close_match")
        self.assertNotIn("novelty_score", out)
        self.assertIn("does not prove novelty", out["markdown"])
        self.assertEqual(out["open_questions"][0]["compare_with"], ["P2"])
        self.assertEqual(self.load.call_count, 2)
        for hit in [*hyp["matches"], *sample["matches"], *out["open_questions"]]:
            name = out["papers"][int(hit["source"][1:]) - 1]["file"]
            page = parse_pages(self.files[name])[hit["page"] - 1]
            self.assertTrue(page.text[hit["offset"] :].startswith(hit["excerpt"]))
        self.lib.fetch.assert_not_awaited()
        self.local.get.assert_not_awaited()

    async def test_weak_overlap_and_references(self):
        self.files["coast.pdf"] = (
            "Cloud cover is thick. The nightly cooling rate is high.\n"
            "References\n" + CLAIM + " Future work should check cloud cover and cooling rate."
        )
        out = await self.run_check(
            hypothesis="Cloud cover affects nightly cooling rate.",
            results=None,
            pdfs={"Coast": "coast.pdf"},
        )
        self.assertEqual(out["checks"][0]["status"], "related_only")
        self.assertFalse(out["open_questions"])
        self.assertEqual(
            out["checks"][0]["matches"][0]["excerpt"], "The nightly cooling rate is high."
        )
        self.files["coast.pdf"] = "Clouds obscure the sky. Cool air.\nReferences\n" + CLAIM
        out = await self.run_check(pdfs={"Coast": "coast.pdf"})
        self.assertFalse(out["read_first"])
        self.assertEqual(out["checks"][0]["status"], "no_close_match")

    async def test_partial_and_missing_sources(self):
        out = await self.run_check(
            pdfs={"One": "coast.pdf", "Two": "coast.pdf", "Three": "gone.pdf"}
        )
        self.assertEqual(out["counts"], {"pdf": 1, "abstract": 0, "duplicate": 1, "unavailable": 1})
        self.assertEqual(out["read_first"], ["P1"])
        out = await self.run_check(pdfs={"One": "gone.pdf"})
        self.assertTrue(all(row["status"] == "unassessed" for row in out["checks"]))
        self.assertIn("No readable sources", out["markdown"])

    async def test_validation_before_network(self):
        for opts in (
            {"hypothesis": "the"},
            {"results": {"hypothesis": "private data"}},
            {"results": {"a": "private data", "A": "other study"}},
            {"results": {"": "bad"}},
            {"paper_ids": ["W1"]},
        ):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                await self.run_check(**opts, query="stars", pdfs=None)
        self.lib.fetch.assert_not_awaited()

    async def test_abstract_fallback_and_key_collisions(self):
        async def item(key, with_pdf):
            return {
                "title": "One paper",
                "file": "gone.pdf" if key == "ABCD1234" else None,
                "abstract": CLAIM,
                "citation": {"key": "Fox", "bibtex": "@misc{Fox,title={A}}", "notes": []},
            }

        self.local.item = AsyncMock(side_effect=item)
        out = await self.run_check(pdfs=None, paper_ids=["zotero:ABCD1234", "zotero:ABCD2345"])
        self.assertEqual(out["counts"], {"pdf": 0, "abstract": 2})
        self.assertIn("Fox2", out["bibtex"])
        for hit in out["checks"][0]["matches"]:
            self.assertFalse({"page", "offset", "page_url", "printed_page"}.intersection(hit))
            self.assertIn(hit["latex"], out["latex"])
        self.assertNotIn("PDF p.", out["latex"])
        self.assertFalse(any(check(out["latex"], out["bibtex"]).values()))
        self.lib.fetch.assert_not_awaited()

    async def test_public_search_privacy(self):
        calls = []

        def handler(request):
            lib.next_arxiv = 0
            calls.append(str(request.url))
            if request.url.host == "export.arxiv.org":
                return http.Response(
                    200,
                    content=f"""<feed xmlns="http://www.w3.org/2005/Atom">
                <entry><id>https://arxiv.org/abs/2401.01234v2</id><title>Cooling</title>
                <published>2024-01-01</published><author><name>Lee Fox</name></author>
                <summary>{CLAIM}</summary></entry></feed>""".encode(),
                )
            return http.Response(429, text="private diagnostic")

        lib = Library(http.MockTransport(handler))
        with patch("papergraph.open_paper.session_pdfs", SessionPDFs()):
            out = await check_novelty(
                lib,
                self.local,
                CLAIM,
                {"Private": "Infrared cameras detect ice crystals."},
                query="weather",
                sources=["arxiv", "crossref"],
                mode="keyword",
            )
        self.assertEqual(len(calls), 4)
        self.assertIn("weather", str(calls))
        for term in ("cloud", "infrared", "private"):
            self.assertNotIn(term, str(calls).lower())
        self.assertIn("crossref", out["errors"])
        self.assertNotIn("diagnostic", str(out))
        self.assertEqual(out["papers"][0]["year"], 2024)
        self.assertEqual(out["checks"][0]["matches"][0]["kind"], "abstract")
        self.assertIn("2401.01234v2", out["bibtex"])
        self.assertIn("abstract", out["latex"])

    async def test_failed_search_is_not_a_gap(self):
        self.lib.search = AsyncMock(side_effect=LibraryError("No connection."))
        out = await self.run_check(query="cloud cover", pdfs=None, sources=["openalex"])
        self.assertEqual(
            out["search"], {"query": "cloud cover", "sources": ["openalex"], "limit": 3}
        )
        self.assertEqual(out["errors"], {"search": "No connection."})
        self.assertIn("No connection.", out["markdown"])
        self.assertNotIn("No papers found", out["markdown"])
        self.assertEqual(out["checks"][0]["status"], "unassessed")

    async def test_retraction_and_untrusted_search(self):
        self.lib.search = AsyncMock(
            return_value={
                "papers": [
                    {"title": "Removed", "retracted": True},
                    {"source": "crossref", "doi": "zotero:ABCD1234"},
                ],
                "errors": {},
            }
        )
        out = await self.run_check(pdfs=None, query="weather")
        self.assertEqual(out["counts"]["excluded"], 1)
        self.assertEqual(out["checks"][0]["status"], "unassessed")
        self.local.get.assert_not_awaited()

    async def test_online_pdf_link_and_escape(self):
        item = {
            "paper": {
                "title": "Cooling <script>",
                "year": 2021,
                "url": "https://arxiv.org/abs/2401.01234v1",
            },
            "version": "preprint",
            "file": "coast.pdf",
            "url": "https://arxiv.org/pdf/2401.01234v1",
            "citation": {"key": "Survey", "bibtex": "@misc{Survey,title={X}}", "notes": []},
        }
        with patch("papergraph.literature.open_copy", return_value=item):
            out = await self.run_check(
                pdfs=None,
                paper_ids=["2401.01234v1"],
                results={r"\input{bad}": "Ice crystals form."},
            )
        self.assertNotIn(r"\input{bad}", out["latex"])
        self.assertNotIn("<script>", out["markdown"])
        self.assertEqual(out["checks"][0]["matches"][0]["page_url"], item["url"] + "#page=2")
        self.assertIn(r"\cite[p.~1]{Survey}", out["latex"])

    async def test_semantic_lead_separate_from_wording(self):
        self.files["shore.pdf"] = "Atmospheric conditions affect temperature loss after sunset."
        with (
            patch("papergraph.semantic.installed", return_value=True),
            patch("papergraph.semantic.similarities", return_value=[[0.75]]),
        ):
            out = await self.run_check(pdfs={"Shore": "shore.pdf"}, results=None, mode="semantic")
        self.assertEqual(out["checks"][0]["matches"][0]["signal"], "semantic_lead")
        self.assertEqual(out["checks"][0]["status"], "related_only")

    async def test_mcp_limits(self):
        async with Client(server) as client:
            for extra in (
                {"results": {str(i): "some words" for i in range(5)}},
                {"limit": 6},
                {"hypothesis": "a" * 601},
                {"results": {"A": "z" * 601}},
            ):
                reply = await client.call_tool("check_novelty", ARGS | extra)
                self.assertTrue(reply.is_error)


@unittest.skipUnless(
    all(shutil.which(cmd) for cmd in ("pdflatex", "bibtex", "pdftotext")), "Install TeX and Poppler"
)
class OfflineDemo(unittest.IsolatedAsyncioTestCase):
    async def test_pdf_to_latex_via_mcp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PAPERGRAPH_PDF_DIR=str(folder)))

        async def run(*cmd):
            await asyncio.to_thread(
                subprocess.run, cmd, cwd=folder, capture_output=True, check=True, timeout=20
            )

        tex = ["pdflatex", "-no-shell-escape", "-halt-on-error"]
        for name in ("coast.tex", "hill.tex"):
            await run(*tex, str(EXAMPLE / name))
        async with Client(server) as client:
            reply = await client.call_tool("check_novelty", ARGS)
            self.assertFalse(reply.is_error, reply.content)
            out = reply.structured_content
            self.assertEqual(out["markdown"] + "\n", (EXAMPLE / "report.md").read_text())
            self.assertEqual(out["latex"] + "\n", (EXAMPLE / "notes.tex").read_text())
            (folder / "notes.tex").write_text(out["latex"])
        for name in ("main.tex", "references.bib"):
            shutil.copyfile(EXAMPLE / name, folder / name)
        await run(*tex, "main.tex")
        await run("bibtex", "main")
        for _ in range(2):
            await run(*tex, "main.tex")
        self.assertNotIn("undefined", (folder / "main.log").read_text().lower())
