import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph.library import Library, LibraryError
from papergraph.open_paper import open_copy, published_url
from papergraph.pdf import SessionPDFs, parse_pages
from papergraph.server import server

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/2401.01234v2</id><title>Ice and dust</title>
<author><name>Lee Fox</name></author><published>2024-01-04</published>
</entry></feed>"""
DOI = "10.18653/v1/2020.acl-main.703"
URL = "https://aclanthology.org/2020.acl-main.703.pdf"
LOCATION = {"is_oa": True, "pdf_url": URL, "version": "publishedVersion", "license": "cc-by"}
WORK = {"id": "https://openalex.org/W12", "doi": "https://doi.org/" + DOI, "title": "Sample"}
PDF = b"%PDF-1.7\nsample\n%%EOF"
HEADERS = {"Content-Type": "application/pdf"}


class OpenPaper(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cache = SessionPDFs()
        for module in ("papergraph.open_paper", "papergraph.pdf"):
            self.enterContext(patch(module + ".session_pdfs", self.cache))
        self.enterContext(patch.dict(os.environ, PAPERGRAPH_PDF_DIR="", OPENALEX_API_KEY="sample"))

    def library(self, respond):
        # Skip the delay only in these offline tests.
        def handler(request):
            library.next_arxiv = 0
            return respond(request)

        library = Library(http.MockTransport(handler))
        return library

    async def test_versioned_preprint_and_page(self):
        calls = []

        def respond(request):
            calls.append(request.url.host)
            if request.url.host == "api.openalex.org":
                location = LOCATION | {"pdf_url": "http://arxiv.org/pdf/2401.01234.pdf"}
                return http.Response(
                    200, json=WORK | {"locations": [location], "is_retracted": True}
                )
            self.assertNotIn("authorization", request.headers)
            if request.url.host == "export.arxiv.org":
                self.assertEqual(request.url.params["id_list"], "2401.01234")
                return http.Response(200, content=ATOM)
            self.assertEqual(str(request.url), "https://arxiv.org/pdf/2401.01234v2")
            return http.Response(200, content=PDF, headers=HEADERS)

        pages = parse_pages("Cover\fResults\nSome ice.\nPage 1 of 2\f")
        with patch("papergraph.evidence.load_pdf", return_value=pages):
            result = await open_copy(self.library(respond), DOI, "ice", "Ice", "keyword", 1)
        self.assertEqual(calls, ["api.openalex.org", "export.arxiv.org", "arxiv.org"])
        self.assertTrue(result["retracted"])
        self.assertEqual(result["version"], "preprint")
        self.assertIn("2401.01234v2", result["citation"]["bibtex"])
        self.assertNotIn(DOI, result["citation"]["bibtex"])
        hit = result["matches"][0]
        self.assertEqual(hit["page_url"], "https://arxiv.org/pdf/2401.01234v2#page=2")
        self.assertEqual(hit["latex"], r"\cite[p.~1]{Ice}")

    async def test_published_and_reuse(self):
        calls = []

        def respond(request):
            if request.url.host == "api.openalex.org":
                self.assertEqual(request.headers["authorization"], "Bearer sample")
                return http.Response(200, json=WORK | {"best_oa_location": LOCATION})
            calls.append(str(request.url))
            self.assertNotIn("authorization", request.headers)
            return http.Response(200, content=PDF, headers=HEADERS)

        for value in (DOI, "W12"):
            result = await open_copy(self.library(respond), value, None, None, "auto", 1)
            self.assertEqual(result["license"], "cc-by")
            self.assertEqual(self.cache.read(result["file"]), PDF)
        self.assertEqual(calls, [URL])

    async def test_search_failure_keeps_file_and_citation(self):
        def respond(request):
            if request.url.host == "api.openalex.org":
                return http.Response(200, json=WORK | {"best_oa_location": LOCATION})
            return http.Response(200, content=PDF, headers=HEADERS)

        with patch("papergraph.evidence.load_pdf", side_effect=ValueError("Run OCR.")):
            result = await open_copy(self.library(respond), DOI, "dust", "Fox", "keyword", 1)
        self.assertEqual(result["status"], "search_failed")
        self.assertEqual(result["message"], "Run OCR.")
        self.assertEqual(self.cache.read(result["file"]), PDF)
        self.assertEqual(result["citation"]["key"], "Fox")
        self.assertNotIn("matches", result)

    async def test_ads_to_arxiv(self):
        code = "2020A&A...640A...1A"

        def respond(request):
            if request.url.host == "api.adsabs.harvard.edu":
                self.assertEqual(request.headers["authorization"], "Bearer example")
                item = {"bibcode": code, "identifier": ["arXiv:2401.01234"]}
                return http.Response(200, json={"response": {"docs": [item]}})
            self.assertNotIn("authorization", request.headers)
            if request.url.host == "export.arxiv.org":
                return http.Response(200, content=ATOM)
            self.assertEqual(str(request.url), "https://arxiv.org/pdf/2401.01234v2")
            return http.Response(200, content=PDF, headers=HEADERS)

        with patch.dict(os.environ, ADS_API_TOKEN="example"):
            result = await open_copy(self.library(respond), code, None, None, "auto", 1)
        self.assertEqual(result["paper"]["arxiv"], "2401.01234v2")
        self.assertEqual(result["status"], "ready")

    async def test_no_untrusted_requests(self):
        for url, status in [
            ("https://aclanthology.org/other.pdf", "link_only"),
            ("https://aclanthology.org.evil.example/test.pdf", "link_only"),
            ("https://other.example/ice.pdf", "link_only"),
            ("http://localhost/test.pdf", "unavailable"),
            ("file:///paper.pdf", "unavailable"),
            ("https://user:pw@example.org/test.pdf", "unavailable"),
        ]:

            def respond(request, url=url):
                self.assertEqual(request.url.host, "api.openalex.org")
                item = WORK | {
                    "locations": [LOCATION | {"is_oa": False}, LOCATION | {"pdf_url": url}]
                }
                return http.Response(200, json=item)

            result = await open_copy(self.library(respond), "W12", None, None, "auto", 1)
            self.assertEqual(result["status"], status)
            self.assertNotIn("file", result)
            self.assertNotIn("matches", result)

    async def test_wrong_record(self):
        for value in ("2401.01234v1", "W99", "10.1234/other", "https://example.org/a.pdf"):

            def respond(request):
                if request.url.host == "export.arxiv.org":
                    return http.Response(200, content=ATOM)
                self.assertEqual(request.url.host, "api.openalex.org")
                return http.Response(200, json=WORK | {"best_oa_location": LOCATION})

            with self.assertRaises((LibraryError, ValueError)):
                await open_copy(self.library(respond), value, None, None, "auto", 1)

    async def test_failed_download(self):
        for status, headers, data in (
            (302, {"Location": "http://localhost/private"}, b""),
            (429, {}, b""),
            (200, {"Content-Type": "text/html"}, PDF),
            (200, HEADERS, b"%PDF-1.7\ntruncated"),
            (200, HEADERS | {"Content-Length": "99999999"}, PDF),
            (200, HEADERS | {"Content-Length": "1"}, PDF * 10),
        ):

            def respond(request, status=status, headers=headers, data=data):
                if request.url.host == "api.openalex.org":
                    return http.Response(200, json=WORK | {"best_oa_location": LOCATION})
                self.assertEqual(str(request.url), URL)
                return http.Response(status, headers=headers, content=data)

            with patch("papergraph.open_paper.MAX_BYTES", 64):
                result = await open_copy(self.library(respond), DOI, None, None, "auto", 1)
            self.assertEqual(result["status"], "download_failed")
            self.assertNotIn("file", result)
            self.assertIsNone(self.cache.find(URL))

    def test_supported_paths(self):
        for doi, url in (
            (DOI, URL),
            ("10.1038/s123-456", "https://www.nature.com/articles/s123-456.pdf"),
            ("10.1007/s123-456", "https://link.springer.com/content/pdf/10.1007/s123-456.pdf"),
            (
                "10.1371/journal.pone.123",
                "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.123&type=printable",
            ),
        ):
            self.assertTrue(published_url(doi, url))
            self.assertFalse(published_url(doi, url + "/extra"))
            self.assertFalse(published_url(doi + "1", url))

    def test_session_limit(self):
        first = self.cache.store("first", PDF)
        for i in range(5):
            self.cache.store(str(i), PDF + bytes([i]))
        with self.assertRaisesRegex(ValueError, "open_paper"):
            self.cache.read(first)

    @unittest.skipUnless(
        all(shutil.which(tool) for tool in ("pdflatex", "bibtex", "pdftotext", "pdftoppm")),
        "Install TeX and Poppler",
    )
    async def test_mcp_to_latex_without_local_folder(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))

        def run(*args):
            subprocess.run(args, cwd=root, check=True, capture_output=True, timeout=20)

        tex = ["pdflatex", "-no-shell-escape", "-halt-on-error", "main.tex"]
        (root / "main.tex").write_text(
            r"\documentclass{article}\begin{document}Cover\newpage "
            r"\section{Results}We measured 17 stars.\end{document}"
        )
        run(*tex)
        document = (root / "main.pdf").read_bytes()

        def respond(request):
            if request.url.host == "export.arxiv.org":
                return http.Response(200, content=ATOM)
            self.assertEqual(str(request.url), "https://arxiv.org/pdf/2401.01234v2")
            return http.Response(200, content=document, headers=HEADERS)

        with patch("papergraph.server.library", self.library(respond)):
            async with Client(server) as client:
                args = {
                    "paper_id": "2401.01234",
                    "query": "17 stars",
                    "key": "Fox",
                    "mode": "keyword",
                }
                response = await client.call_tool("open_paper", args)
                self.assertFalse(response.is_error, response.content)
                result = response.structured_content
                self.assertEqual(result["status"], "ready")
                hit = result["matches"][0]
                self.assertEqual(hit["latex"], r"\cite[PDF p.~2]{Fox}")
                location = {"filename": result["file"], "page": hit["page"]}
                text = await client.call_tool("read_pdf", location | {"offset": hit["offset"]})
                self.assertTrue(text.structured_content["text"].startswith(hit["excerpt"]))
                image = await client.call_tool("view_pdf_page", location)
                self.assertEqual(image.content[0].mime_type, "image/png")
        (root / "references.bib").write_text(result["citation"]["bibtex"])
        (root / "main.tex").write_text(
            r"\documentclass{article}\begin{document}See "
            + hit["latex"]
            + "\n"
            + result["citation"]["setup"]
            + r"\end{document}"
        )
        run(*tex)
        run("bibtex", "main")
        run(*tex)
        run(*tex)
        self.assertNotIn("undefined", (root / "main.log").read_text())
