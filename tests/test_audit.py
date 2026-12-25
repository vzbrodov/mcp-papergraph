import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2 as http
from mcp import Client

from papergraph.audit import audit, compare
from papergraph.library import Library, LibraryError
from papergraph.manuscript import claims, entries, paper_id
from papergraph.pdf import parse_pages
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "audit"
DRAFT = (EXAMPLES / "draft.tex").read_text()
BIB = (EXAMPLES / "references.bib").read_text()
PAGES = parse_pages(
    "Cover\f1    Results\nThe sample included 17 stars. The survey did not detect a second planet.\nPage 1 of 2\f"
)


class Manuscript(unittest.TestCase):
    def test_claims(self):
        text = r"""\newcommand{\example}{\cite{ignore}}
\begin{document}
\section{Data}
We measured 2.53~days
\citep[see][p.~3]{A,B}. % \cite{ignore}
\citet{C} found \emph{two} stars. We measured 5\% \cite{D}.
\verb|\cite{ignore}| \nocite{*} \citeyear{ignore}
\begin{verbatim}\cite{ignore}\end{verbatim}
\end{document}
\cite{ignore}"""
        rows = list(claims(text))
        self.assertEqual([r["key"] for r in rows], ["A", "B", "C", "D"])
        self.assertEqual([r["line"] for r in rows], [5, 5, 6, 6])
        self.assertEqual(rows[0]["locator"], {"field": "printed_page", "number": "3"})
        self.assertEqual(rows[0]["claim"], "We measured 2.53 days")
        self.assertEqual(rows[2]["claim"], "found two stars")
        self.assertEqual(rows[3]["claim"], "We measured 5%")

    def test_bibtex_fields(self):
        bib = r"""% @misc{ignore, doi="10.1111/ignore"}
@comment{ @article{ignore, doi={10.1111/ignore}} }
@article{A, title = {{Title}, doi={10.1111/fake}}, DOI = "10.1234/Real\_1"}
@misc(B, title = "Some, more (text)", eprint={astro-ph/0601001v2})
@misc{C, url={https://openalex.org/W123}}
@misc{D, file={local.pdf}, url={https://other.example/paper.pdf}}
@misc{E, archivePrefix={other}, eprint={2105.12345}}
@misc{F, bibcode={2020A\&A...640A...1A}}
@misc{G, url={https://arxiv.org/abs/2205.01833v2}}"""
        values = entries(bib)
        self.assertNotIn("ignore", values)
        self.assertEqual(
            [paper_id(v[0]) for v in values.values()],
            [
                "10.1234/real_1",
                "astro-ph/0601001v2",
                "W123",
                None,
                None,
                "2020A&A...640A...1A",
                "2205.01833v2",
            ],
        )
        with self.assertRaises(ValueError):
            entries("@article{broken, title={unclosed}")

    def test_signals_are_conservative(self):
        self.assertEqual(
            compare("The value was -2.3", "The value was 2.3.")["signal"], "different_numbers"
        )
        self.assertEqual(
            compare("The period was 2 days", "The period was 2 hours.")["signal"], "related_text"
        )
        self.assertEqual(
            compare("The period was 2 days", "Some say the period was 2 days.")["signal"],
            "related_text",
        )
        self.assertEqual(
            compare("We detected ice", "We detected ice in one sample.")["signal"], "related_text"
        )
        self.assertEqual(
            compare("The signal was present", "The signal was not present.")["signal"],
            "different_negation",
        )


class Audit(unittest.IsolatedAsyncioTestCase):
    async def test_local_evidence(self):
        with (
            patch("papergraph.evidence.load_pdf", return_value=PAGES) as load,
            patch("papergraph.audit.open_copy") as fetch,
        ):
            result = await audit(Library(), DRAFT, BIB, {"Survey": "source.pdf"}, mode="keyword")
        fetch.assert_not_called()
        load.assert_called_once_with("source.pdf")
        self.assertEqual(result["counts"], {"same_text": 1, "possible_conflict": 2})
        a, b, c = result["results"]
        self.assertEqual(a["line"], 3)
        self.assertTrue(a["evidence"][0]["on_cited_page"])
        self.assertEqual(b["evidence"][0]["claim_values"], ["18"])
        self.assertEqual(b["evidence"][0]["source_values"], ["17"])
        self.assertEqual(c["evidence"][0]["signal"], "different_negation")
        for row in result["results"]:
            hit = row["evidence"][0]
            self.assertTrue(PAGES[hit["page"] - 1].text[hit["offset"] :].startswith(hit["excerpt"]))

    async def test_issues_and_paging(self):
        latex = r"Some claim \cite{missing,dup,noid,online}. Another claim \cite{online}."
        bib = "@misc{dup,}@misc{dup,}@misc{noid,}@misc{online,eprint={2205.01833}}"
        with patch("papergraph.audit.open_copy") as fetch:
            result = await audit(Library(), latex, bib, limit=4, fetch_open=False)
            self.assertEqual(
                result["counts"],
                {"missing_key": 1, "duplicate_key": 1, "missing_id": 1, "offline": 1},
            )
            more = await audit(
                Library(), latex, bib, offset=result["next_offset"], fetch_open=False
            )
            self.assertEqual(more["results"][0]["claim"], "Another claim")
            self.assertIsNone(more["next_offset"])
            fetch.assert_not_called()

    async def test_page_and_absent_passage(self):
        text = (
            r"The sample included 17 stars \cite[p.~2]{Survey}. Unrelated galaxies \cite{Survey}."
        )
        with patch("papergraph.evidence.load_pdf", return_value=PAGES):
            result = await audit(Library(), text, BIB, {"Survey": "source.pdf"}, mode="keyword")
        wrong, absent = result["results"]
        self.assertEqual(wrong["status"], "needs_review")
        self.assertFalse(wrong["evidence"][0]["on_cited_page"])
        self.assertEqual(absent["status"], "no_passage")

    async def test_no_fallback_from_local_file(self):
        with patch("papergraph.audit.open_copy") as fetch:
            result = await audit(
                Library(), DRAFT, "@misc{Survey,doi={10.1234/stars}}", {"Survey": "../secret.pdf"}
            )
            self.assertEqual(result["counts"], {"unavailable": 3})
            fetch.assert_not_called()

    async def test_source_warnings_and_partial_failure(self):
        copy = {
            "url": "https://arxiv.org/pdf/2205.01833v2",
            "version": "preprint",
            "status": "ready",
            "paper": {"title": "Other title"},
            "retracted": True,
            "file": "source.pdf",
        }
        online = AsyncMock(side_effect=[copy, LibraryError("No record.")])
        with (
            patch("papergraph.audit.open_copy", online),
            patch("papergraph.evidence.load_pdf", return_value=PAGES),
        ):
            report = await audit(
                Library(),
                r"The sample included 17 stars \cite{A,B}. Other text \cite{A}.",
                "@misc{A,doi={10.1234/stars},title={Different}}@misc{B,eprint={2205.01833}}",
                mode="keyword",
            )
        a, b, _ = report["results"]
        self.assertEqual(online.await_count, 2)
        self.assertEqual(len(a["warnings"]), 3)
        self.assertEqual(a["status"], "needs_review")
        self.assertTrue(a["evidence"][0]["page_url"].endswith("#page=2"))
        self.assertEqual(b["status"], "unavailable")

    async def test_only_ids_go_online(self):
        calls = []

        def handle(request):
            calls.append(str(request.url))
            return http.Response(200, json={"id": "https://openalex.org/W12", "title": "Stars"})

        library = Library(http.MockTransport(handle))
        with patch("papergraph.server.library", library):
            async with Client(server) as client:
                args = {
                    "latex": r"Private sentence \cite{SecretKey}.",
                    "bibtex": "@misc{SecretKey,url={https://openalex.org/W12}}",
                }
                reply = await client.call_tool("audit_citations", args)
                self.assertFalse(reply.is_error, reply.content)
                self.assertEqual(reply.structured_content["results"][0]["reason"], "unavailable")
                invalid = await client.call_tool("audit_citations", args | {"limit": 6})
                self.assertTrue(invalid.is_error)
        self.assertEqual(calls, ["https://api.openalex.org/works/W12"])

    @unittest.skipUnless(
        shutil.which("pdflatex") and shutil.which("pdftotext"), "Install TeX and Poppler"
    )
    async def test_real_pdf_cli_and_mcp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        await asyncio.to_thread(
            subprocess.run,
            ["pdflatex", "-no-shell-escape", "-halt-on-error", str(EXAMPLES / "source.tex")],
            cwd=folder,
            capture_output=True,
            check=True,
            timeout=20,
        )
        args = {
            "latex": DRAFT,
            "bibtex": BIB,
            "pdfs": {"Survey": "source.pdf"},
            "fetch_open": False,
            "mode": "keyword",
        }
        with patch.dict(os.environ, PAPERGRAPH_PDF_DIR=str(folder)):
            async with Client(server) as client:
                reply = await client.call_tool("audit_citations", args)
                self.assertFalse(reply.is_error, reply.content)
                self.assertEqual(
                    reply.structured_content["counts"], {"same_text": 1, "possible_conflict": 2}
                )
        draft = folder / "long.tex"
        draft.write_text(
            (DRAFT.split(r"\begin{document}")[1].split(r"\bibliographystyle")[0] + "\n") * 2
        )
        run = await asyncio.to_thread(
            subprocess.run,
            [
                sys.executable,
                "-m",
                "papergraph.audit_cli",
                str(draft),
                str(EXAMPLES / "references.bib"),
                "--offline",
                "--pdf-dir",
                str(folder),
                "--pdf",
                "Survey=source.pdf",
                "--mode",
                "keyword",
            ],
            capture_output=True,
            check=True,
            timeout=20,
        )
        self.assertEqual(json.loads(run.stdout)["counts"], {"same_text": 2, "possible_conflict": 4})
