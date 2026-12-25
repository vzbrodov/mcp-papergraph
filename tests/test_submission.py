import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph.library import Library
from papergraph.pdf import parse_pages
from papergraph.server import server
from papergraph.submission import check_submission

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "submission"
DRAFT = (DEMO / "draft.tex").read_text()
BIB = (DEMO / "references.bib").read_text()
PAGES = parse_pages(
    "Cover\f1 Results\nThe sample included 17 stars. The survey did not detect a second planet."
)
ARGS = {"latex": DRAFT, "bibtex": BIB, "pdfs": {"Survey": "source.pdf"}, "mode": "keyword"}


def codes(row):
    return [issue["code"] for issue in row["issues"]]


class Submission(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        self.latest = ["2401.01234v3"]
        self.lib = Library(http.MockTransport(self.handler))
        self.enterContext(patch("papergraph.server.library", self.lib))

    def handler(self, request):
        self.calls.append(request.url)
        self.lib.next_arxiv = 0
        if request.url.host == "api.openalex.org":
            return http.Response(
                200,
                json={
                    "id": "https://openalex.org/W42",
                    "title": "Ice",
                    "is_retracted": True,
                    "publication_year": 2024,
                },
            )
        if request.url.host == "api.crossref.org":
            if request.url.path.endswith("missing"):
                return http.Response(429, text="private data")
            return http.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1234/ice",
                        "title": ["Ice"],
                        "issued": {"date-parts": [[2021]]},
                    }
                },
            )
        self.assertEqual(request.url.host, "export.arxiv.org")
        value = request.url.params["id_list"]
        ids = [value] if value.endswith("v1") else self.latest
        if ids is None:
            return http.Response(503, text="private data")
        xml = "".join(
            f"""<entry><id>https://arxiv.org/abs/{paper}</id>
            <title>Survey</title><published>2024-01-01</published>
            <author><name>Lee Fox</name></author></entry>"""
            for paper in ids
        )
        return http.Response(
            200, content=f'<feed xmlns="http://www.w3.org/2005/Atom">{xml}</feed>'.encode()
        )

    async def test_whole_draft_without_network(self):
        with (
            patch("papergraph.evidence.load_pdf", return_value=PAGES) as load,
            patch("papergraph.audit.open_copy") as fetch,
        ):
            out = await check_submission(self.lib, **ARGS)
        load.assert_called_once_with("source.pdf")
        fetch.assert_not_called()
        self.assertFalse(self.calls)
        self.assertEqual(out["counts"], {"fix": 1, "review": 4, "unchecked": 1, "matched": 1})
        self.assertEqual(out["claims"], 5)
        self.assertEqual(out["claims_with_evidence"], 3)
        rows = out["checks"]
        self.assertEqual([r.get("line") for r in rows], [3, 4, 5, 6, 7, 8, None])
        self.assertEqual(codes(rows[1]), ["different_numbers"])
        self.assertEqual(rows[1]["evidence"][0]["source_values"], ["17"])
        self.assertEqual(codes(rows[2]), ["different_negation"])
        self.assertEqual(codes(rows[3]), ["citation_gap"])
        self.assertEqual(DRAFT[rows[3]["insert_at"]], ".")
        self.assertEqual(codes(rows[4]), ["missing_key"])
        self.assertEqual(codes(rows[-1]), ["unused_key"])
        self.assertEqual(out["markdown"] + "\n", (DEMO / "report.md").read_text())

    async def test_non_claim_keys_and_comments(self):
        tex = r"""\newcommand{\test}{\cite{fake}}
\begin{document}
\nocite{*} \citeauthor{A} \citeyear{A} \verb|\cite{fake}| % \cite{fake}
\begin{comment}\cite{fake}\end{comment}
\end{document}\cite{fake}"""
        bib = (
            "@misc{A,title={Test},year=2021}@misc{B,title={X}}@misc{C,title={X}}@misc{C,title={Y}}"
        )
        out = await check_submission(self.lib, tex, bib)
        self.assertEqual([r["key"] for r in out["checks"]], ["A", "C"])
        self.assertEqual(codes(out["checks"][0]), ["offline"])
        self.assertEqual(codes(out["checks"][1]), ["duplicate_key"])
        self.assertEqual(out["claims"], 0)

    async def test_empty_and_bad_input(self):
        out = await check_submission(self.lib, "", "")
        self.assertEqual(out["total"], 0)
        self.assertIn("Check the input", out["markdown"])
        with self.assertRaisesRegex(ValueError, "braces"):
            await check_submission(self.lib, DRAFT, "@misc{A,", online=True)
        self.assertFalse(self.calls)

    async def test_mcp_pagination(self):
        with patch("papergraph.evidence.load_pdf", return_value=PAGES):
            async with Client(server) as client:
                result = await client.call_tool("check_submission", ARGS)
                self.assertFalse(result.is_error, result.content)
                first = result.structured_content
                self.assertEqual(first["next_offset"], 5)
                self.assertIn("Showing 5 of 7", first["markdown"])
                more = await client.call_tool(
                    "check_submission", ARGS | {"offset": first["next_offset"]}
                )
                last = more.structured_content
                self.assertIsNone(last["next_offset"])
                self.assertEqual([r["key"] for r in last["checks"]], ["Notes", "Unused"])
                for extra in ({"limit": 6}, {"offset": -1}, {"mode": "bad"}):
                    self.assertTrue(
                        (await client.call_tool("check_submission", ARGS | extra)).is_error
                    )
        self.assertFalse(self.calls)

    async def test_record_and_new_version(self):
        tex = r"The sample included 17 stars \cite{A}. The sample included 18 stars \cite{A}."
        bib = "@misc{A,eprint={2401.01234v1},title={Survey},year={2024}}"
        with (
            patch("papergraph.evidence.load_pdf", return_value=PAGES),
            patch("papergraph.audit.open_copy") as fetch,
        ):
            out = await check_submission(self.lib, tex, bib, {"A": "a.pdf"}, True, "keyword")
        first, second = out["checks"]
        self.assertEqual(first["record_status"], "match")
        self.assertEqual(first["status"], "same_text")
        self.assertEqual(first["level"], "review")
        self.assertEqual(
            first["compare_versions"], {"previous_id": "2401.01234v1", "paper_id": "2401.01234v3"}
        )
        self.assertEqual(codes(first), ["new_version"])
        self.assertEqual(codes(second), ["different_numbers"])
        self.assertEqual(
            [url.params["id_list"] for url in self.calls], ["2401.01234v1", "2401.01234"]
        )
        fetch.assert_not_called()

    async def test_partial_batch_and_outage(self):
        bib = "".join(
            f"@misc{{{key},eprint={{{value}v1}},title={{Survey}},year=2024}}"
            for key, value in [("A", "2401.01234"), ("B", "2401.01235")]
        )
        for latest, expected in [
            (["2401.01234v1"], []),
            (["2401.01234v3"], ["new_version"]),
            (None, ["version_unknown"]),
        ]:
            self.latest = latest
            out = await check_submission(self.lib, r"\nocite{A,B}", bib, online=True)
            first, second = out["checks"]
            self.assertEqual(codes(first), expected)
            self.assertEqual(codes(second), ["version_unknown"])
            self.assertNotIn("private data", str(out))
            self.assertEqual(self.calls[-1].params["id_list"], "2401.01234,2401.01235")

    async def test_mismatches_and_retraction(self):
        tex = r"\nocite{A,B,C,D,E}"
        bib = """@article{A,title={Snow},year=2020,doi={10.1234/ice}}
@article{B,title={Ice},year=2024,url={https://openalex.org/W42}}
@article{C,title={Survey},year=2024,eprint={2401.01234}}
@article{D,title={Ice},year=2024,doi={10.1234/missing}}
@article{E,title={Ice},year=2024,url={https://example.org/test.pdf}}"""
        out = await check_submission(self.lib, tex, bib, online=True)
        a, b, c, d, e = out["checks"]
        self.assertEqual(codes(a), ["title_mismatch", "year_mismatch"])
        self.assertEqual(a["differences"]["year"]["record"], 2021)
        self.assertIn("retracted", codes(b))
        self.assertEqual(codes(c), ["unpinned"])
        self.assertEqual(c["latest_id"], "2401.01234v3")
        self.assertEqual(codes(d), ["record_unavailable"])
        self.assertEqual(codes(e), ["missing_id"])
        self.assertNotIn("private data", str(out))
        self.assertEqual(len(self.calls), 4)

    async def test_open_pdf_when_online(self):
        copy = {
            "paper": {"title": "Ice"},
            "status": "ready",
            "url": "https://example.org/ice.pdf",
            "version": "publishedVersion",
            "file": "open:test.pdf",
            "retracted": False,
        }
        with (
            patch("papergraph.audit.open_copy", return_value=copy) as fetch,
            patch("papergraph.evidence.load_pdf", return_value=PAGES),
        ):
            out = await check_submission(
                self.lib,
                r"The sample included 17 stars \cite{A}.",
                "@misc{A,year=2021,title={Ice},doi={10.1234/ice}}",
                online=True,
                mode="keyword",
            )
        fetch.assert_awaited_once()
        self.assertEqual(out["checks"][0]["level"], "matched")
        self.assertIn("https://example.org/ice.pdf#page=2", out["markdown"])

    @unittest.skipUnless(
        shutil.which("pdflatex") and shutil.which("pdftotext"), "Install TeX and Poppler"
    )
    async def test_cli_full_report(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        await asyncio.to_thread(
            subprocess.run,
            [
                "pdflatex",
                "-no-shell-escape",
                "-halt-on-error",
                str(EXAMPLES / "audit" / "source.tex"),
            ],
            cwd=folder,
            capture_output=True,
            check=True,
            timeout=20,
        )
        cmd = [
            sys.executable,
            "-m",
            "papergraph.submission_cli",
            str(DEMO / "draft.tex"),
            str(DEMO / "references.bib"),
            "--pdf-dir",
            str(folder),
            "--pdf",
            "Survey=source.pdf",
            "--mode",
            "keyword",
        ]
        report = await asyncio.to_thread(
            subprocess.run, cmd, capture_output=True, check=True, timeout=20
        )
        self.assertEqual(
            report.stdout.decode().splitlines(), (DEMO / "report.md").read_text().splitlines()
        )
        data = await asyncio.to_thread(
            subprocess.run, [*cmd, "--json", "--fail-on-fix"], capture_output=True, timeout=20
        )
        self.assertEqual(data.returncode, 3)
        self.assertEqual(json.loads(data.stdout)["total"], 7)
