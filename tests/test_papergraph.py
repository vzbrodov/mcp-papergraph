import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client, StdioServerParameters

from papergraph.latex import check, citation
from papergraph.library import Library, LibraryError
from papergraph.records import arxiv_feed, crossref, identifier, openalex
from papergraph.server import server

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2401.01234v2</id><title>Ice &amp; dust</title>
<author><name>Lee Fox</name></author><published>2024-01-04T00:00:00Z</published>
<summary>Small grains</summary><arxiv:doi>10.1234/ICE_1</arxiv:doi></entry></feed>"""
JOURNAL = {
    "DOI": "10.1234/ice_1",
    "title": ["Ice & dust at 5%"],
    "volume": "6",
    "issue": "3",
    "author": [{"given": "Lee", "family": "Fox"}, {"given": "Eva", "family": "Li"}],
    "type": "journal-article",
    "container-title": ["Test Journal"],
    "page": "3-12",
    "published": {"date-parts": [[2025, 2]]},
}


def work(num, refs=()):
    return {
        "id": f"https://openalex.org/W{num}",
        "title": f"Paper {num}",
        "abstract_inverted_index": {"dust": [1], "Ice": [0]},
        "referenced_works": [f"https://openalex.org/W{n}" for n in refs],
        "cited_by_count": 1,
        "is_retracted": False,
    }


class Records(unittest.TestCase):
    def test_ids(self):
        for value, expected in (
            ("https://arxiv.org/pdf/2401.01234v2.pdf", ("arxiv", "2401.01234v2")),
            ("arXiv:astro-ph/0601001", ("arxiv", "astro-ph/0601001")),
            ("https://doi.org/10.48550/arXiv.2205.01833", ("arxiv", "2205.01833")),
            ("https://doi.org/10.1234/A_1?x=1", ("crossref", "10.1234/a_1")),
            ("https://openalex.org/W12", ("openalex", "W12")),
        ):
            self.assertEqual(identifier(value), expected)
        for bad in ("", "https://example.com/test", "10.1234/../oops", "W1|W2"):
            with self.assertRaises(ValueError):
                identifier(bad)

    def test_versions(self):
        preprint = citation(arxiv_feed(ATOM)[0])
        self.assertIn("2401.01234v2", preprint["bibtex"])
        self.assertNotIn("doi =", preprint["bibtex"])
        self.assertIn("10.1234/ice_1", preprint["notes"][0])
        self.assertIn("2024", preprint["bibtex"])
        journal = citation(crossref(JOURNAL), "Fox25")
        self.assertIn("2025", journal["bibtex"])
        self.assertIn("Fox, Lee and Li, Eva", journal["bibtex"])
        self.assertIn("3--12", journal["bibtex"])
        self.assertIn(r"Ice \& dust at 5\%", journal["bibtex"])
        self.assertEqual(journal["latex"], r"\cite{Fox25}")

    def test_unsafe_tex(self):
        paper = crossref(JOURNAL | {"title": [r"\input{file}"]})
        self.assertNotIn(r"\input", citation(paper)["bibtex"])
        with self.assertRaises(ValueError):
            citation(paper, "x}oops")

    def test_retracted_and_missing_fields(self):
        paper = openalex(work(1) | {"is_retracted": True})
        self.assertEqual(paper.abstract, "Ice dust")
        self.assertEqual(len(citation(paper)["notes"]), 4)
        self.assertNotIn("year =", citation(paper)["bibtex"])

    def test_check_keys(self):
        text = r"""\citep[see][p. 2]{a, b} % \cite{c}
        \begin{verbatim}\cite{d}\end{verbatim}"""
        bib = "@article{a,}\n@book{a,}\n@misc(unused,)\n% @misc{b,}"
        self.assertEqual(
            check(text, bib), {"missing": ["b"], "unused": ["unused"], "duplicates": ["a"]}
        )
        self.assertFalse(check(r"\nocite{*}", bib)["unused"])

    @unittest.skipUnless(
        shutil.which("bibtex") and shutil.which("pdflatex"), "Install TeX to build a PDF"
    )
    def test_build_pdf(self):
        items = [citation(crossref(JOURNAL)), citation(arxiv_feed(ATOM)[0])]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "references.bib").write_text("\n".join(i["bibtex"] for i in items))
            (path / "main.tex").write_text(
                "\n".join(
                    [
                        r"\documentclass{article}",
                        r"\begin{document}",
                        *(i["latex"] for i in items),
                        items[0]["setup"],
                        r"\end{document}",
                    ]
                )
            )
            latex = ["pdflatex", "-no-shell-escape", "-halt-on-error", "main.tex"]
            for command in (latex, ["bibtex", "main"], latex, latex):
                run = subprocess.run(
                    command, cwd=temp, capture_output=True, timeout=20, check=False
                )
                self.assertEqual(run.returncode, 0, run.stdout[-1500:])
            self.assertNotIn("undefined", (path / "main.log").read_text())
            self.assertTrue((path / "main.pdf").is_file())


class Libraries(unittest.IsolatedAsyncioTestCase):
    async def test_search_and_link(self):
        def respond(request):
            if request.url.host == "export.arxiv.org":
                self.assertEqual(request.url.params["search_query"], 'all:"ice" AND all:"dust"')
                return http.Response(200, content=ATOM)
            if request.url.host == "api.openalex.org":
                oa = work(1) | {"ids": {"arxiv": "https://arxiv.org/abs/2401.01234"}}
                return http.Response(200, json={"results": [oa]})
            return http.Response(200, json={"message": {"items": [JOURNAL]}})

        library = Library(http.MockTransport(respond))
        result = await library.search(
            "ice dust", ["crossref", "openalex", "arxiv"], 4, with_bibtex=True
        )
        self.assertEqual(len(result["papers"]), 1)
        self.assertEqual(len(result["papers"][0]["links"]), 3)
        self.assertEqual(result["papers"][0]["citation"]["type"], "article")

    async def test_short_author_list(self):
        def respond(request):
            item = work(1) | {"is_authors_truncated": True}
            return http.Response(200, json={"results": [item]})

        library = Library(http.MockTransport(respond))
        result = await library.search("ice", ["openalex"], 1, with_bibtex=True)
        self.assertIn("citation_error", result["papers"][0])
        self.assertNotIn("citation", result["papers"][0])

    async def test_partial_failure(self):
        def respond(request):
            if request.url.host == "api.openalex.org":
                self.assertEqual(request.headers["authorization"], "Bearer sample")
                return http.Response(429)
            self.assertNotIn("authorization", request.headers)
            return http.Response(200, json={"message": {"items": [JOURNAL]}})

        library = Library(http.MockTransport(respond))
        with patch.dict(os.environ, OPENALEX_API_KEY="sample"):
            result = await library.search("ice", ["openalex", "crossref"], 3)
            self.assertEqual(len(result["papers"]), 1)
            self.assertIn("openalex", result["errors"])
            self.assertNotIn("sample", str(result))
            with self.assertRaises(LibraryError):
                await library.search("ice", ["openalex"], 1)

    async def test_graph(self):
        filters = []

        def respond(request):
            if request.url.path == "/works/W1":
                return http.Response(200, json=work(1, [3, 4]))
            if request.url.path == "/works/W2":
                return http.Response(200, json=work(2, [4, 5]))
            filters.append(request.url.params["filter"])
            return http.Response(200, json={"results": [work(4)]})

        library = Library(http.MockTransport(respond))
        shared = await library.graph("W1", "shared", 10, "W2")
        self.assertEqual(shared["total"], 1)
        await library.graph("W1", "citations", 10)
        await library.graph("W1", "references", 10)
        self.assertEqual(filters, ["openalex:W4", "cites:W1", "openalex:W3|W4"])

    async def test_cite_over_mcp(self):
        def respond(request):
            self.assertEqual(request.url.path, "/works/10.1234/ice_1")
            return http.Response(200, json={"message": JOURNAL})

        with patch("papergraph.server.library", Library(http.MockTransport(respond))):
            async with Client(server) as client:
                reply = await client.call_tool(
                    "cite_paper", {"paper_id": "10.1234/ice_1", "key": "fox"}
                )
                self.assertEqual(reply.structured_content["latex"], r"\cite{fox}")
                bad = await client.call_tool("search_papers", {"query": "ice", "limit": 21})
                self.assertTrue(bad.is_error)

    async def test_stdio(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "papergraph.server"],
            env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")},
        )
        async with Client(params, read_timeout_seconds=10) as client:
            tools = (await client.list_tools()).tools
            self.assertEqual(
                {tool.name for tool in tools},
                {
                    "save_watch",
                    "list_watches",
                    "check_watch",
                    "compare_versions",
                    "compare_pdf_versions",
                    "remove_watch",
                    "list_zotero_collections",
                    "search_zotero",
                    "open_zotero_item",
                    "search_authors",
                    "author_papers",
                    "map_papers",
                    "literature_review",
                    "check_novelty",
                    "search_review_records",
                    "combine_review_searches",
                    "systematic_review",
                    "reconcile_reviews",
                    "extract_study_data",
                    "assess_risk_of_bias",
                    "reconcile_risk_of_bias",
                    "meta_analysis",
                    "meta_diagnostics",
                    "bias_sensitivity",
                    "compare_bias_scenarios",
                    "draft_review_article",
                    "peer_review_article",
                    "revise_review_article",
                    "prepare_submission_package",
                    "search_papers",
                    "get_paper",
                    "open_paper",
                    "follow_citations",
                    "shared_references",
                    "cite_paper",
                    "build_bibliography",
                    "verify_references",
                    "audit_citations",
                    "check_submission",
                    "check_project",
                    "find_citation_gaps",
                    "suggest_citations",
                    "check_bibliography",
                    "list_pdfs",
                    "read_pdf",
                    "view_pdf_page",
                    "find_evidence",
                    "compare_papers",
                },
            )
            self.assertEqual(
                {t.name for t in tools if not t.annotations.read_only_hint},
                {"save_watch", "check_watch", "remove_watch"},
            )
            self.assertEqual(
                {t.name for t in tools if t.annotations.destructive_hint}, {"remove_watch"}
            )
            self.assertTrue(all(t.output_schema for t in tools if t.name != "view_pdf_page"))
            reply = await client.call_tool(
                "check_bibliography", {"latex": r"\cite{abc}", "bibtex": ""}
            )
            self.assertEqual(reply.structured_content["missing"], ["abc"])
