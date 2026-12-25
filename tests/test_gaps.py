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

from papergraph.gaps import find_gaps, select_key, suggest
from papergraph.latex import check
from papergraph.library import Library, LibraryError
from papergraph.manuscript import entries
from papergraph.pdf import SessionPDFs, parse_pages
from papergraph.server import server

BIB = "@misc{Survey, title={Star survey}}"
DRAFT = "The sample included 17 stars."
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/2401.01234v2</id><title>Star survey</title>
<author><name>Lee Fox</name></author><published>2024-01-04</published>
</entry></feed>"""


def scan(latex):
    return find_gaps(latex, 0, 10, False)["gaps"]


class GapDetection(unittest.TestCase):
    def test_skip_citations_code_and_own_work(self):
        text = r"""\documentclass{article}
\begin{document}
% The sample included 17 stars.
\section{Methods}
We found 23 stars. The survey found 15 stars~\citep[see][p.~2]{A}.
Previous studies reported
asteroid rotation periods. The rate is typically 5.5\%.
\begin{verbatim}The sample included 17 stars.\end{verbatim}
\begin{table}The sample included 17 stars.\end{table}
\begin{equation}y = 1.5\end{equation}
\end{document}
The sample included 17 stars."""
        first, second = scan(text)
        self.assertEqual(first["query"], "asteroid rotation periods")
        self.assertEqual((first["line"], second["line"]), (6, 7))
        self.assertEqual(second["claim"], "The rate is typically 5.5%")
        for row in (first, second):
            self.assertEqual(text[row["insert_at"]], ".")

    def test_broad_scan_and_paging(self):
        text = "Малые тела отражают свет. " + DRAFT + " " + DRAFT
        self.assertEqual(len(scan(text)), 2)
        result = find_gaps(text, 0, 2, True)
        self.assertEqual(result["gaps"][0]["start"], 0)
        more = find_gaps(text, result["next_offset"], 2, True)
        self.assertIsNone(more["next_offset"])
        self.assertEqual(more["gaps"][0]["insert_at"], len(text) - 1)

    def test_identity_and_keys(self):
        copy = {
            "paper": {"source": "arxiv", "arxiv": "2401.01234v2", "title": "Star survey"},
            "citation": {"key": "Fox", "bibtex": "@misc{Fox,\n title={Star survey}\n}"},
        }
        bib = entries("@misc{Fox,eprint={2401.01234v1}}@article{A,doi={10.1234/stars}}")
        key, entry = select_key(bib, {"fox", "fox2"}, copy)
        self.assertEqual(key, "Fox3")
        self.assertIn("@misc{Fox3,", entry)
        article = "@misc{Known,eprint={2401.01234v2}}"
        self.assertEqual(select_key(entries(article), set(), copy), ("Known", None))
        for bad in (
            article * 2,
            "@misc{Known,eprint={2401.01234v2},title={Wrong}}",
            "@misc{bad!,eprint={2401.01234v2}}",
        ):
            with self.assertRaises(ValueError):
                select_key(entries(bad), set(), copy)


class Suggestions(unittest.IsolatedAsyncioTestCase):
    async def local(self, text, excerpt, query=None):
        library = Library()
        library.search = AsyncMock(side_effect=LibraryError("Offline"))
        with patch("papergraph.evidence.load_pdf", return_value=parse_pages(excerpt)):
            result = await suggest(
                library,
                text,
                BIB,
                len(text) - 1,
                query,
                ["arxiv"],
                {"Survey": "stars.pdf"},
                1,
                "keyword",
            )
        if query is None:
            library.search.assert_not_called()
        return result

    async def test_local_edit_and_partial_failure(self):
        text = "The sample\nincluded 17 stars."
        result = await self.local(text, "Cover\f" + DRAFT + "\nPage 1 of 2", "public terms")
        self.assertEqual(result["errors"]["search"], "Offline")
        edit = result["candidates"][0]["edit"]
        self.assertEqual(edit["before"], text[:-1])
        self.assertEqual(edit["after"], text[:-1] + r"~\cite[p.~1]{Survey}")
        self.assertIsNone(edit["append_bibtex"])
        self.assertFalse(scan(edit["after"] + "."))

    async def test_no_edits_without_evidence(self):
        for excerpt in (
            "The sample included 18 stars.",
            "The sample included 18 stars. We saw 17 galaxies.",
            "No sample included 17 stars.",
            "Unrelated text.",
        ):
            result = await self.local(DRAFT, excerpt)
            self.assertNotIn("edit", result["candidates"][0])

    async def test_units_and_paraphrases(self):
        text = "The rotation period was 17 days."
        mismatch = await self.local(text, "The observed rotation period was 17 hours.")
        self.assertNotIn("edit", mismatch["candidates"][0])
        match = await self.local(text, "The observed rotation period was 17 days.")
        self.assertIn("edit", match["candidates"][0])
        self.assertEqual(match["candidates"][0]["status"], "needs_review")
        self.assertFalse(scan(text + r" \cite{Survey}"))

    async def test_retracted_and_inaccessible_sources(self):
        library = Library()
        library.search = AsyncMock(
            return_value={
                "papers": [
                    {
                        "title": "A",
                        "url": "https://openalex.org/W1",
                        "openalex": "W1",
                        "retracted": True,
                    },
                    {"title": "B", "url": "https://openalex.org/W2", "openalex": "W2"},
                ],
                "errors": {},
            }
        )
        with patch("papergraph.gaps.open_copy", side_effect=LibraryError("No PDF")) as fetch:
            result = await suggest(
                library, DRAFT, "", len(DRAFT) - 1, "sample stars", ["openalex"], {}, 2, "keyword"
            )
        self.assertEqual(fetch.await_count, 1)
        self.assertEqual({c["status"] for c in result["candidates"]}, {"retracted", "unavailable"})
        self.assertTrue(all("edit" not in c for c in result["candidates"]))

    async def test_invalid_offset_no_requests(self):
        library = Library()
        library.search = AsyncMock()
        for offset, query in [(1, "stars"), (len(DRAFT) - 1, None)]:
            with self.assertRaises(ValueError):
                await suggest(library, DRAFT, BIB, offset, query, ["arxiv"], {}, 1, "keyword")
        library.search.assert_not_called()

    @unittest.skipUnless(
        all(shutil.which(cmd) for cmd in ("pdflatex", "pdftotext", "bibtex")),
        "Install TeX and Poppler",
    )
    async def test_mcp_search_apply_compile_and_audit(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

        async def run(*args):
            await asyncio.to_thread(
                subprocess.run, args, cwd=folder, capture_output=True, check=True, timeout=20
            )

        source = Path(__file__).resolve().parents[1] / "examples" / "audit" / "source.tex"
        tex = ("pdflatex", "-no-shell-escape", "-halt-on-error")
        await run(*tex, str(source))
        pdf = (folder / "source.pdf").read_bytes()
        calls = []

        def respond(request):
            calls.append(str(request.url))
            library.next_arxiv = 0
            if request.url.host == "export.arxiv.org":
                return http.Response(200, content=ATOM)
            self.assertEqual(str(request.url), "https://arxiv.org/pdf/2401.01234v2")
            return http.Response(200, content=pdf, headers={"Content-Type": "application/pdf"})

        cache = SessionPDFs()
        for module in ("papergraph.open_paper", "papergraph.pdf"):
            self.enterContext(patch(module + ".session_pdfs", cache))
        library = Library(http.MockTransport(respond))
        self.enterContext(patch("papergraph.server.library", library))
        self.enterContext(patch.dict(os.environ, PAPERGRAPH_PDF_DIR=str(folder)))
        draft = "Private manuscript. " + DRAFT
        async with Client(server) as client:

            async def call(name, **args):
                reply = await client.call_tool(name, args)
                self.assertFalse(reply.is_error, reply.content)
                return reply.structured_content

            gap = (await call("find_citation_gaps", latex=draft))["gaps"][0]
            args = {"latex": draft, "insert_at": gap["insert_at"], "mode": "keyword"}
            local = await call(
                "suggest_citations", **args, bibtex=BIB, pdfs={"Survey": "source.pdf"}
            )
            self.assertEqual(local["candidates"][0]["edit"]["key"], "Survey")
            self.assertFalse(calls)
            result = await call(
                "suggest_citations", **args, bibtex="", query=gap["query"], sources=["arxiv"]
            )
            candidate = result["candidates"][0]
            edit = candidate["edit"]
            self.assertTrue(candidate["evidence"][0]["page_url"].endswith("#page=2"))
            self.assertEqual(len(calls), 3)
            self.assertNotIn("private", str(calls).lower())
            self.assertNotIn("included", str(calls))
            self.assertEqual(draft[gap["start"] : gap["insert_at"]], edit["before"])
            updated = draft[: gap["start"]] + edit["after"] + draft[gap["insert_at"] :]
            bib = edit["append_bibtex"]
            self.assertIn("2401.01234v2", bib)
            self.assertFalse(check(updated, bib)["missing"])
            audit = await call(
                "audit_citations",
                latex=updated,
                bibtex=bib,
                pdfs={edit["key"]: candidate["file"]},
                fetch_open=False,
                mode="keyword",
            )
            self.assertEqual(audit["counts"], {"same_text": 1})
        (folder / "refs.bib").write_text(bib)
        (folder / "main.tex").write_text(
            r"\documentclass{article}\begin{document}"
            + updated
            + r"\bibliographystyle{plain}\bibliography{refs}\end{document}"
        )
        await run(*tex, "main.tex")
        await run("bibtex", "main")
        await run(*tex, "main.tex")
        await run(*tex, "main.tex")
        self.assertNotIn("undefined", (folder / "main.log").read_text())
