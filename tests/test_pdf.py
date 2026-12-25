import asyncio
import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from papergraph.evidence import passages, rank, review, table
from papergraph.pdf import MAX_BYTES, list_files, load_pdf, parse_pages, read_page
from papergraph.server import server


class PageText(unittest.TestCase):
    def test_locations(self):
        text = "Highlights\f1. Methods\nThe rotation period is 2.34 days.\nPage 1 of 2\f"
        text += "The fitted relation\n y = a + bx      (7)\nPage 2 of 2\f"
        pages = parse_pages(text)
        self.assertEqual(len(pages), 3)
        self.assertEqual(pages[1].printed, "1")
        self.assertEqual(pages[2].location(0)["section"], "1. Methods")
        marker = pages[2].equations[0]
        self.assertEqual(marker["label"], "7")
        self.assertIn("y = a", pages[2].text[marker["offset"] :])
        hits = rank(list(passages(pages)), "rotation period 2.34", 2)
        self.assertEqual(hits[0]["page"], 2)
        self.assertEqual(hits[0]["matched_terms"], ["2.34", "period", "rotation"])
        self.assertTrue(pages[1].text[hits[0]["offset"] :].startswith(hits[0]["excerpt"]))

    def test_skip_standalone_page_number(self):
        pages = parse_pages("Results\n\n17\n\n1\fThe next page.\n\n2\f")
        chunks = list(passages(pages))
        self.assertEqual([c["excerpt"] for c in chunks], ["Results", "17", "The next page."])

    def test_references(self):
        pages = parse_pages("1. Results\nNo signal.\nReferences\nAuthor, 2023. Planet.")
        chunks = list(passages(pages))
        self.assertEqual(rank(chunks, "planet", 2), [])
        self.assertEqual(len(rank(chunks, "planet", 2, True)), 1)
        self.assertEqual(rank(chunks, "absent", 2), [])
        with self.assertRaises(ValueError):
            review(["example.pdf"], {"test": "   "}, 1)

    def test_long_text(self):
        text = "Methods\n" + "measure " * 1200 + "last sample."
        pages = parse_pages(text)
        with patch("papergraph.pdf.load_pdf", return_value=pages):
            first = read_page("sample.pdf", 1, 0)
            last = read_page("sample.pdf", 1, first["next_offset"])
            self.assertEqual(first["text"] + last["text"], text)
            self.assertIsNone(last["next_offset"])
            for page, offset in [(2, 0), (1, 99999)]:
                with self.assertRaises(ValueError):
                    read_page("sample.pdf", page, offset)
        hit = rank(list(passages(pages)), "last sample", 1)[0]
        self.assertIn("last sample.", hit["excerpt"])
        self.assertTrue(text[hit["offset"] :].startswith(hit["excerpt"]))

    def test_table(self):
        def papers(name):
            if name == "bad.pdf":
                raise ValueError("Unreadable")
            return parse_pages("Results\nSmall stars | large stars\n<paper>")

        with patch("papergraph.evidence.load_pdf", side_effect=papers):
            result = review(["one.pdf", "bad.pdf"], {"Size": "stars", "Age": "years"}, 1)
        output = table(result)
        self.assertIn("p. 1", output)
        self.assertIn("No match", output)
        self.assertIn("Unreadable", output)
        self.assertNotIn("<paper>", output)
        self.assertTrue(all(line.count("|") == 4 for line in output.splitlines()))


class LocalFolder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.dict(os.environ, PAPERGRAPH_PDF_DIR=str(self.root)))

    def test_safe_folder(self):
        for name in ("a.pdf", "B.PDF", ".hidden.pdf", "info.txt"):
            (self.root / name).write_text("data")
        (self.root / "sub.pdf").mkdir()
        self.assertEqual(list_files(0, 1), {"total": 2, "files": ["B.PDF"], "next_offset": 1})
        self.assertEqual(list_files(1, 1)["files"], ["a.pdf"])
        for name in ("../a.pdf", "/a.pdf", r"..\a.pdf", "file:///a.pdf", ".hidden.pdf", "info.txt"):
            with self.assertRaises(ValueError):
                load_pdf(name)
        with patch.dict(os.environ, PAPERGRAPH_PDF_DIR=""), self.assertRaises(ValueError):
            list_files(0, 3)

    def test_no_links(self):
        (self.root / "original.pdf").touch()
        try:
            (self.root / "link.pdf").symlink_to(self.root / "original.pdf")
        except OSError:
            self.skipTest("No permission to make a link")
        self.assertEqual(list_files(0, 10)["files"], ["original.pdf"])
        with self.assertRaises(ValueError):
            load_pdf("link.pdf")

    def test_limits(self):
        path = self.root / "test.pdf"
        path.write_bytes(b"no header")
        with patch("papergraph.pdf.shutil.which", return_value="pdftotext"):
            with self.assertRaisesRegex(ValueError, "header"):
                load_pdf(path.name)
            with path.open("wb") as stream:
                stream.truncate(MAX_BYTES + 1)
            with self.assertRaisesRegex(ValueError, "32 MiB"):
                load_pdf(path.name)
        with (
            patch("papergraph.pdf.shutil.which", return_value=None),
            self.assertRaisesRegex(ValueError, "Poppler"),
        ):
            load_pdf(path.name)
        with self.assertRaises(ValueError):
            parse_pages("test\f" * 201)
        with (
            patch("papergraph.pdf.convert", return_value=b"\f"),
            self.assertRaisesRegex(ValueError, "OCR"),
        ):
            load_pdf(path.name)

    @unittest.skipUnless(
        all(shutil.which(cmd) for cmd in ("pdflatex", "pdftotext", "pdftoppm")),
        "Install TeX and Poppler",
    )
    def test_tools_with_two_pdfs(self):
        for name, number in (("one", "17"), ("two", "23")):
            (self.root / f"{name}.tex").write_text(
                r"\documentclass{article}\begin{document}Test paper\newpage "
                r"\section{Results}We measured " + number + r" stars.\end{document}"
            )
            subprocess.run(
                ["pdflatex", "-no-shell-escape", "-halt-on-error", f"{name}.tex"],
                cwd=self.root,
                capture_output=True,
                check=True,
                timeout=15,
            )
        with patch("papergraph.pdf.MAX_TEXT", 5), self.assertRaisesRegex(ValueError, "too large"):
            load_pdf("one.pdf")
        asyncio.run(self.run_tools())

    async def run_tools(self):
        async with Client(server) as client:
            listed = await client.call_tool("list_pdfs", {})
            names = listed.structured_content["files"]
            self.assertEqual(names, ["one.pdf", "two.pdf"])
            response = await client.call_tool(
                "compare_papers", {"files": names, "topics": {"Sample": "stars"}}
            )
            self.assertFalse(response.is_error, response.content)
            for size in ("17 stars", "23 stars"):
                self.assertIn(size, response.structured_content["markdown"])
            evidence = await client.call_tool(
                "find_evidence", {"files": names, "query": "17 stars"}
            )
            hit = evidence.structured_content["papers"][0]["matches"]["query"][0]
            args = {"filename": names[0], "page": hit["page"]}
            self.assertEqual(hit["page"], 2)
            result = await client.call_tool("read_pdf", args | {"offset": hit["offset"]})
            self.assertTrue(result.structured_content["text"].startswith(hit["excerpt"]))
            image = await client.call_tool("view_pdf_page", args)
            self.assertEqual(image.content[0].mime_type, "image/png")
            self.assertTrue(base64.b64decode(image.content[0].data).startswith(b"\x89PNG"))
