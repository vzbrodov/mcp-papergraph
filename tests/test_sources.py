import io
import os
import unittest
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph.library import Library, LibraryError
from papergraph.records import identifier
from papergraph.server import check_sources, server
from papergraph.verify import Reference, verify

CODE = "2020A&A...640A...1A"
ADS_ITEM = {
    "bibcode": CODE,
    "title": ["Small bodies"],
    "author": ["Fox, Lee"],
    "year": "2020",
    "doi": ["10.1234/XYZ"],
    "identifier": ["arXiv:2001.01234", CODE],
    "pub": "Astronomy & Astrophysics",
    "doctype": "article",
    "page_range": ["19-25"],
    "citation_count": 5,
}
DOI_ITEM = {
    "doi": "10.1234/data",
    "titles": [{"title": "Dust & ice"}],
    "publicationYear": 2020,
    "creators": [{"name": "Fox, Lee"}],
    "types": {"resourceTypeGeneral": "Dataset"},
}


class Astronomy(unittest.IsolatedAsyncioTestCase):
    def test_bibcode(self):
        for value in [
            CODE,
            f"ads:{CODE}",
            f"https://ui.adsabs.harvard.edu/abs/{CODE.replace('&', '%26')}/abstract",
        ]:
            self.assertEqual(identifier(value), ("ads", CODE))
        with self.assertRaises(ValueError):
            identifier('ads:2020A&A...640A..."A')

    async def test_no_token(self):
        with (
            patch.dict(os.environ, ADS_API_TOKEN=""),
            self.assertRaisesRegex(LibraryError, "ADS_API_TOKEN"),
        ):
            await Library().lookup(CODE)

    async def test_ads_search_and_token_scope(self):
        def respond(request):
            if request.url.host == "api.adsabs.harvard.edu":
                self.assertEqual(request.headers["authorization"], "Bearer sample")
                self.assertEqual(request.url.params["q"], "small bodies")
                return http.Response(200, json={"response": {"docs": [ADS_ITEM]}})
            self.assertNotIn("authorization", request.headers)
            item = {"DOI": "10.1234/xyz", "title": ["Small bodies"]}
            return http.Response(200, json={"message": {"items": [item]}})

        library = Library(http.MockTransport(respond))
        with patch.dict(os.environ, ADS_API_TOKEN="sample"):
            result = await library.search("small bodies", ["ads", "crossref"], 2, True)
        self.assertEqual(len(result["papers"]), 1)
        row = result["papers"][0]
        self.assertEqual(row["arxiv"], "2001.01234")
        self.assertIn("19--25", row["citation"]["bibtex"])
        self.assertIn("@article", row["citation"]["bibtex"])
        self.assertIn("A%26A", row["url"])
        self.assertNotIn("sample", str(result))

    async def test_ads_to_graph(self):
        def respond(request):
            if request.url.host == "api.adsabs.harvard.edu":
                self.assertEqual(request.url.params["q"], f'bibcode:"{CODE}"')
                return http.Response(200, json={"response": {"docs": [ADS_ITEM]}})
            self.assertEqual(request.url.path, "/works/doi:10.1234/xyz")
            self.assertNotIn("authorization", request.headers)
            return http.Response(
                200, json={"id": "https://openalex.org/W6", "referenced_works": []}
            )

        with patch.dict(os.environ, ADS_API_TOKEN="sample", OPENALEX_API_KEY=""):
            graph = await Library(http.MockTransport(respond)).graph(CODE, "references", 1)
        self.assertEqual(graph["total"], 0)

    async def test_other_bibcode(self):
        def respond(request):
            return http.Response(200, json={"response": {"docs": [ADS_ITEM]}})

        with (
            patch.dict(os.environ, ADS_API_TOKEN="sample"),
            self.assertRaisesRegex(LibraryError, "different bibcode"),
        ):
            await Library(http.MockTransport(respond)).lookup(CODE[:-1] + "B")


class Verification(unittest.IsolatedAsyncioTestCase):
    async def test_check_over_mcp(self):
        requests = []

        def respond(request):
            requests.append(request)
            if request.url.host == "api.crossref.org":
                return http.Response(404)
            self.assertEqual(request.url.host, "api.datacite.org")
            self.assertEqual(request.url.path, "/dois/10.1234/data")
            self.assertNotIn("mailto", request.url.params)
            return http.Response(200, json={"data": {"attributes": DOI_ITEM}})

        rows = [
            {"paper_id": "10.1234/data", "key": "Fox", "title": r"{Dust} \& Ice", "year": 2020},
            {"paper_id": "https://doi.org/10.1234/DATA", "title": "Other title", "year": 2021},
            {"paper_id": "10.1234/data"},
            {"paper_id": "not an ID"},
        ]
        with patch("papergraph.server.library", Library(http.MockTransport(respond))):
            async with Client(server) as client:
                reply = await client.call_tool("verify_references", {"references": rows})
                over = await client.call_tool("verify_references", {"references": rows * 3})
                self.assertTrue(over.is_error)
        self.assertFalse(reply.is_error, reply.content)
        data = reply.structured_content
        self.assertEqual(data["counts"], {"match": 1, "review": 1, "found": 1, "invalid_id": 1})
        self.assertEqual(data["results"][0]["record"]["source"], "datacite")
        self.assertEqual(data["results"][0]["key"], "Fox")
        self.assertEqual(set(data["results"][1]["differences"]), {"year", "title"})
        self.assertEqual(len(requests), 2)
        self.assertTrue(all("title" not in str(r.url).lower() for r in requests))

    async def test_missing_vs_unavailable(self):
        def respond(request):
            if request.url.path.endswith("/missing"):
                return http.Response(404)
            self.assertEqual(request.url.host, "api.crossref.org")
            return http.Response(429)

        refs = [Reference(paper_id=f"10.1234/{x}") for x in ["busy", "missing"]]
        result = await verify(Library(http.MockTransport(respond)), refs)
        self.assertEqual(result["counts"], {"unavailable": 1, "not_found": 1})

    async def test_wrong_doi(self):
        def respond(request):
            return http.Response(200, json={"message": {"DOI": "10.1234/other"}})

        result = await verify(
            Library(http.MockTransport(respond)), [Reference(paper_id="10.1234/one")]
        )
        self.assertEqual(result["counts"], {"unavailable": 1})

    async def test_retracted_paper(self):
        def respond(request):
            return http.Response(
                200, json={"id": "https://openalex.org/W3", "title": "Ice", "is_retracted": True}
            )

        result = await verify(
            Library(http.MockTransport(respond)), [Reference(paper_id="W3", title="Ice")]
        )
        self.assertEqual(result["counts"], {"review": 1})
        self.assertTrue(result["results"][0]["record"]["retracted"])


class Connections(unittest.IsolatedAsyncioTestCase):
    async def test_offline_check(self):
        hosts = set()

        def respond(request):
            hosts.add(request.url.host)
            raise http.ConnectError("network error")

        with (
            patch("papergraph.server.library", Library(http.MockTransport(respond))),
            patch.dict(os.environ, ADS_API_TOKEN=""),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            self.assertEqual(await check_sources(), 1)
        self.assertEqual(
            hosts, {"export.arxiv.org", "api.openalex.org", "api.crossref.org", "api.datacite.org"}
        )
        self.assertEqual(output.getvalue().count("Could not reach"), 4)
        self.assertIn("ads: skipped", output.getvalue())

    async def test_wrong_openalex_work(self):
        def respond(request):
            return http.Response(200, json={"id": "https://openalex.org/W2", "title": "A"})

        result = await verify(
            Library(http.MockTransport(respond)), [Reference(paper_id="W1", title="A")]
        )
        self.assertEqual(result["counts"], {"unavailable": 1})
