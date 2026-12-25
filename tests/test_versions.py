import asyncio
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph import versions
from papergraph.library import Library, LibraryError
from papergraph.pdf import SessionPDFs, parse_pages
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "versions"


def diff(old, new, focus="all", offset=0, limit=10, include_references=False):
    with patch("papergraph.versions.load_pdf", side_effect=[parse_pages(old), parse_pages(new)]):
        return versions.compare(
            {"file": "a.pdf"}, {"file": "b.pdf"}, focus, offset, limit, include_references
        )


class CompareText(unittest.TestCase):
    def test_pages_and_filters(self):
        old = "Results\n  We found −1.2e-3 units.\n   y = 2x    (7)\nPage 5 of 9"
        new = "Cover\fResults\nWe found +1.2e-3 units.\n y = 4x    (8)\nPage 6 of 9"
        out = diff(old, new, "numbers", limit=1)
        self.assertEqual(out["total"], 2)
        self.assertEqual(out["counts"], {"changed": 2, "added": 1, "removed": 0})
        self.assertEqual(out["next_offset"], 1)
        change = out["changes"][0]
        self.assertEqual(change["before"]["values"], ["-1.2e-3"])
        self.assertEqual(change["after"]["values"], ["+1.2e-3"])
        for side, body, page in (("before", old, 1), ("after", new, 2)):
            hit = change[side]
            self.assertEqual(hit["page"], page)
            self.assertTrue(
                parse_pages(body)[page - 1].text[hit["offset"] :].startswith(hit["text"])
            )
        last = diff(old, new, "numbers", offset=1)
        self.assertIsNone(last["next_offset"])
        eq = last["changes"][0]
        self.assertEqual(eq["before"]["equation"], "7")
        self.assertEqual(eq["after"]["equation"], "8")
        self.assertEqual(eq["after"]["printed_page"], "6")
        self.assertEqual(diff(old, new, "equations")["changes"], [eq])

    def test_layout_and_references(self):
        old = "arXiv:2401.01234v1 [astro-ph.EP] 1 Jan 2024\n1   Results\nThe mean\nis stable.\nP = t   (1)\n1\fReferences\nFox 2020."
        new = "2 Results\nThe  mean is stable.\n P = t  (7)\nPage 2 of 4\f3 References\nFox 2021."
        self.assertEqual(diff(old, new)["total"], 0)
        self.assertEqual(diff(old, new, include_references=True)["total"], 1)

    def test_added_and_removed(self):
        old = "Methods\nA long night.\nResults\nWe see a peak.\nConclusions\nThe peak is real."
        new = "Methods\nResults\nWe see a peak.\nLimitations\nCloud cover.\nConclusions\nThe peak is not real."
        self.assertEqual(diff(old, new)["counts"], {"removed": 1, "added": 2, "changed": 1})
        self.assertEqual(diff(old, new, "sections")["changes"][0]["after"]["text"], "Limitations")
        out = diff(old, new, "negation")
        self.assertEqual(out["changes"], diff(old, new, "conclusions")["changes"])
        self.assertEqual(out["total"], 1)

    def test_no_text_and_limits(self):
        for text in ("", "Page 2 of 3", "References\nFox 2020."):
            with self.assertRaisesRegex(ValueError, "No text"):
                diff(text, "Results")
        with patch.object(versions, "MAX_UNITS", 2), self.assertRaisesRegex(ValueError, "shorter"):
            diff("A. B. C.", "A.")
        self.assertNotIn("<img", diff("Old.", "<img src=x>")["markdown"])

    def test_wrapped_text_and_long_passages(self):
        old = "Results\nA stable\nperiod of 4 hours."
        new = "Results\nA stable\nperiod of 5 hours."
        self.assertEqual(diff(old, new)["changes"][0]["before"]["text"], old.split("\n", 1)[1])
        text = "word " * 170 + "end."
        hit = diff("Intro.", text)["changes"][-1]["after"]
        self.assertLessEqual(len(hit["text"]), 600)
        self.assertEqual(text[hit["offset"] :], hit["text"])


class VersionTools(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ, PAPERGRAPH_WATCH_DIR=str(self.root), PAPERGRAPH_PDF_DIR=str(self.root)
            )
        )
        cache = SessionPDFs()
        for module in ("papergraph.open_paper", "papergraph.pdf"):
            self.enterContext(patch(module + ".session_pdfs", cache))
        self.latest = "2401.01234v1"
        self.calls = []
        self.lib = Library(http.MockTransport(self.handler))
        self.enterContext(patch("papergraph.server.library", self.lib))

    def handler(self, request):
        self.lib.next_arxiv = 0
        self.calls.append(str(request.url))
        if request.url.host == "export.arxiv.org":
            value = request.url.params["id_list"]
            if value == "2401.01234":
                value = self.latest
            body = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
            <id>https://arxiv.org/abs/{value}</id><title>Stars</title>
            <author><name>Ann Fox</name></author><published>2024-01-01</published>
            </entry></feed>"""
            return http.Response(200, content=body.encode())
        self.assertEqual(request.url.host, "arxiv.org")
        if request.url.path.endswith("v9"):
            return http.Response(404)
        return http.Response(
            200,
            headers={"Content-Type": "application/pdf"},
            content=b"%PDF-1.7\n" + request.url.path.encode() + b"\n%%EOF",
        )

    async def test_validate_before_network(self):
        for first, last in (
            ("2401.01234", "2401.01234v3"),
            ("W1", "2401.01234v2"),
            ("2401.01234v1", "2401.01235v2"),
            ("2401.01234v2", "2401.01234v1"),
            ("2401.01234v1", "2401.01234v1"),
        ):
            with self.assertRaises(ValueError):
                await versions.arxiv(self.lib, first, last)
        self.assertFalse(self.calls)

    async def test_missing_copy(self):
        with self.assertRaisesRegex(LibraryError, "2401.01234v9.*404"):
            await versions.arxiv(
                self.lib, "arXiv:2401.01234v1", "https://arxiv.org/pdf/2401.01234v9.pdf"
            )

    async def test_watch_to_page_citations(self):
        async with Client(server) as client:

            async def call(tool, **args):
                reply = await client.call_tool(tool, args)
                self.assertFalse(reply.is_error, reply.content)
                return reply.structured_content

            await call("save_watch", name="Sky", arxiv_ids=["2401.01234"])
            self.latest = "2401.01234v3"
            change = (await call("check_watch", name="Sky", preview=True))["changes"][0]
            pages = [
                parse_pages("Results\nTime is 4 hours.\nPage 3 of 6"),
                parse_pages("Title\fResults\nTime is 6 hours."),
            ]
            with patch("papergraph.versions.load_pdf", side_effect=pages):
                out = await call(
                    "compare_versions",
                    previous_id=change["previous_id"],
                    focus="numbers",
                    paper_id=change["paper_id"],
                )
            self.assertEqual(out["total"], 1)
            self.assertNotEqual(out["previous"]["file"], out["current"]["file"])
            for name, side, version, page, label in (
                ("previous", "before", 1, 1, "p.~3"),
                ("current", "after", 3, 2, "PDF p.~2"),
            ):
                paper = f"2401.01234v{version}"
                url = f"https://arxiv.org/pdf/{paper}"
                self.assertIn(url, self.calls)
                hit = out["changes"][0][side]
                self.assertEqual(hit["page_url"], f"{url}#page={page}")
                citation = out[name]["citation"]
                self.assertIn(paper, citation["bibtex"])
                self.assertEqual(hit["latex"], r"\cite[" + label + "]{" + citation["key"] + "}")
            self.assertNotEqual(
                out["previous"]["citation"]["key"], out["current"]["citation"]["key"]
            )

    @unittest.skipUnless(
        shutil.which("pdflatex") and shutil.which("pdftotext"), "Install TeX and Poppler"
    )
    async def test_offline_example(self):
        for version in ("v1", "v3"):
            await asyncio.to_thread(
                subprocess.run,
                [
                    "pdflatex",
                    "-no-shell-escape",
                    "-halt-on-error",
                    str(EXAMPLES / f"{version}.tex"),
                ],
                cwd=self.root,
                stdout=subprocess.DEVNULL,
                check=True,
            )
        async with Client(server) as client:
            args = {"previous_file": "v1.pdf", "file": "v3.pdf"}
            result = await client.call_tool("compare_pdf_versions", args)
            self.assertFalse(result.is_error, result.content)
            out = result.structured_content
            self.assertEqual(out["markdown"] + "\n", (EXAMPLES / "changes.md").read_text())
            self.assertEqual(
                out["flag_counts"],
                {"equations": 1, "numbers": 2, "sections": 1, "negation": 1, "conclusions": 1},
            )
            for name, side in (("previous", "before"), ("current", "after")):
                hit = out["changes"][1][side]
                page = await client.call_tool(
                    "read_pdf",
                    {"filename": out[name]["file"], "page": hit["page"], "offset": hit["offset"]},
                )
                self.assertTrue(page.structured_content["text"].startswith(hit["text"]))
            for values in (
                {"previous_file": "../a.pdf"},
                {"file": "v1.pdf"},
                {"limit": 21},
                {"focus": "bad"},
            ):
                self.assertTrue(
                    (await client.call_tool("compare_pdf_versions", args | values)).is_error
                )
        self.assertFalse(self.calls)
