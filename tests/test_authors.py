import asyncio
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph import authors
from papergraph.library import Library, LibraryError
from papergraph.map import citation_map
from papergraph.server import server

ORCID = "0000-0002-1825-0097"
AUTHOR = {
    "id": "https://openalex.org/A123",
    "display_name": "Lee Fox",
    "orcid": f"https://orcid.org/{ORCID}",
    "topics": [{"display_name": "Astronomy"}],
    "last_known_institutions": [{"display_name": "Sample Observatory"}],
    "works_count": 12,
    "cited_by_count": 32,
}
OTHER = AUTHOR | {
    "id": "https://openalex.org/A456",
    "orcid": None,
    "topics": [],
    "last_known_institutions": [],
}


def work(number, year, title, refs):
    return {
        "id": f"https://openalex.org/W{number}",
        "title": title,
        "publication_year": year,
        "referenced_works": [f"https://openalex.org/W{n}" for n in refs],
        "authorships": [{"author": {"id": AUTHOR["id"], "display_name": "Lee Fox"}}],
    }


PAPERS = {
    1: work(1, 2024, "Light curves of small stars", [3, 4, 4, 2]),
    2: work(2, 2023, "How fast do stars spin?", [4, 5]),
    3: work(3, 2021, "A small star survey", []),
    4: work(4, 2020, "Measuring star rotation", []),
    5: work(5, 2018, "Observations from the south", []),
    6: work(6, 2025, "A new rotation catalogue", [1, 2]),
    7: work(7, 2026, "New light curves", [1]),
}


def page(rows, count=None):
    return http.Response(
        200, json={"results": rows, "meta": {"count": len(rows) if count is None else count}}
    )


def fixture(request):
    path = request.url.path
    params = request.url.params
    if path == "/authors":
        return page([AUTHOR] if "filter" in params else [AUTHOR, OTHER])
    if path == "/authors/A123":
        return http.Response(200, json=AUTHOR)
    if path.startswith("/works/W"):
        return http.Response(200, json=PAPERS[int(path.split("W")[1])])
    if path == "/works":
        rule = params["filter"]
        if rule.startswith("author.id:A123"):
            return page([PAPERS[1], PAPERS[2]], 12)
        if rule.startswith("openalex:"):
            return page([PAPERS[int(value[1:])] for value in rule.split(":")[1].split("|")][::-1])
        if rule.startswith("cites:"):
            return page([PAPERS[7], PAPERS[6], PAPERS[3]])
    raise AssertionError("Unexpected OpenAlex request")


class Research(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, OPENALEX_API_KEY="test-key"))
        self.calls = []

        def handler(request):
            self.assertEqual(request.url.host, "api.openalex.org")
            self.assertEqual(request.headers["authorization"], "Bearer test-key")
            self.calls.append(request.url)
            return fixture(request)

        self.lib = Library(http.MockTransport(handler))
        self.enterContext(patch("papergraph.server.library", self.lib))

    def test_orcid(self):
        for raw in (ORCID, "orcid:" + ORCID, "https://orcid.org/" + ORCID, ORCID.replace("-", "")):
            self.assertEqual(authors.orcid(raw), ORCID)
        self.assertEqual(authors.orcid("0000-0002-1694-233x"), "0000-0002-1694-233X")
        for value in (
            ORCID[:-1] + "4",
            "https://example.org/" + ORCID,
            "0000-0002-1825-0097/a",
            "A123",
        ):
            with self.assertRaises(ValueError):
                authors.orcid(value)

    async def test_search(self):
        result = await authors.search(self.lib, " Lee Fox ", 2, 1)
        self.assertEqual(self.calls[0].params["search"], "Lee Fox")
        first, second = result["authors"]
        self.assertEqual(first["author_id"], "A123")
        self.assertEqual(first["topics"], ["Astronomy"])
        self.assertEqual(first["institutions"], ["Sample Observatory"])
        self.assertIsNone(second["orcid"])
        self.assertEqual(second["name"], first["name"])
        direct = await authors.search(self.lib, "https://openalex.org/a123", 2, 1)
        self.assertEqual(direct["authors"], [first])
        self.assertEqual(self.calls[-1].path, "/authors/A123")
        self.assertNotIn("test-key", str(direct))

    async def test_works_and_filters(self):
        result = await authors.publications(
            self.lib, ORCID, "stars", 2020, 2024, "most_cited", 2, 3, True
        )
        self.assertEqual(self.calls[0].params["filter"], "orcid:" + ORCID)
        query = self.calls[1].params
        self.assertEqual(
            query["filter"],
            "author.id:A123,from_publication_date:2020-01-01,to_publication_date:2024-12-31",
        )
        self.assertEqual(query["sort"], "cited_by_count:desc")
        self.assertEqual(query["search"], "stars")
        self.assertEqual((query["page"], query["per_page"]), ("3", "2"))
        self.assertEqual((result["total"], result["next_page"]), (12, 4))
        self.assertIn("Fox", result["papers"][0]["citation"]["latex"])
        self.assertEqual(result["author_id"], "A123")

    async def test_check_inputs_before_network(self):
        for query in (" ", ORCID[:-1] + "0", "https://example.org/A1"):
            with self.assertRaises(LibraryError):
                await authors.search(self.lib, query, 2, 1)
        for value in ("Lee Fox", "A123,author.id:A456", "A123|A456", "W234"):
            with self.assertRaises(LibraryError):
                await authors.publications(self.lib, value, None, None, None, "newest", 3, 1, False)
        with self.assertRaises(LibraryError):
            await authors.publications(self.lib, "A123", None, 2025, 2024, "newest", 3, 1, False)
        with self.assertRaises(LibraryError):
            await authors.search(self.lib, "Fox", 20, 501)
        self.assertTrue(authors.paging({"meta": {"count": 12345}}, 500, 20)["page_limit_reached"])
        self.assertFalse(self.calls)

    async def test_ambiguous_orcid(self):
        for matches in ([], [OTHER], [AUTHOR, OTHER]):

            def respond(request, matches=matches):
                self.assertEqual(request.url.path, "/authors")
                return page(matches)

            lib = Library(http.MockTransport(respond))
            with self.assertRaisesRegex(LibraryError, "search_authors"):
                await authors.publications(lib, ORCID, None, None, None, "newest", 5, 1, False)
        self.assertEqual(authors.profile(OTHER, ORCID)["orcid_match"], "other")

    async def test_map(self):
        result = await citation_map(self.lib, ["W1", "W2", "W1"], 2)
        self.assertEqual(result["seeds"], ["W1", "W2"])
        self.assertEqual(result["shared_references"], ["W4"])
        self.assertEqual(result["reference_count"], 3)
        self.assertEqual(self.calls[2].params["filter"], "openalex:W4|W3")
        self.assertEqual(self.calls[3].params["filter"], "cites:W1|W2")
        self.assertEqual(
            [n["openalex"] for n in result["nodes"]], ["W1", "W2", "W4", "W3", "W7", "W6"]
        )
        self.assertEqual(len(result["edges"]), 7)
        self.assertIn({"from": "W1", "to": "W2"}, result["edges"])
        self.assertIn("W6 --> W1", result["mermaid"])
        self.assertNotIn("W1 --> W6", result["mermaid"])
        self.assertIn("W1 -> W4", result["dot"])
        self.assertIn("same OpenAlex work", result["warnings"][0])

    async def test_map_partial_results(self):
        def respond(request):
            if request.url.path == "/works":
                if request.url.params["filter"].startswith("cites:"):
                    return http.Response(429, text="private reply")
                return page([PAPERS[4], PAPERS[7]])
            return fixture(request)

        result = await citation_map(Library(http.MockTransport(respond)), ["W1", "W2"], 2)
        self.assertEqual(len(result["warnings"]), 2)
        self.assertEqual(len(result["nodes"]), 3)
        self.assertNotIn("private reply", str(result))
        self.assertNotIn("test-key", str(result))

    async def test_map_limits_and_labels(self):
        def respond(request):
            if request.url.path == "/works":
                return page([PAPERS[6], PAPERS[7]])
            return http.Response(
                200, json=work(9, 2020, 'Ice"]\nclick X "https://example.org" <b>', [])
            )

        lib = Library(http.MockTransport(respond))
        out = await citation_map(lib, ["W9"], 1)
        self.assertEqual(len(out["nodes"]), 1)
        self.assertFalse(out["edges"])
        for field in ("dot", "mermaid"):
            self.assertNotIn("\nclick", out[field])
            self.assertNotIn("https://", out[field])
            self.assertNotIn("<b>", out[field])
        with self.assertRaisesRegex(LibraryError, "different work"):
            await citation_map(lib, ["W1"], 1)

    @unittest.skipUnless(shutil.which("dot"), "Install Graphviz")
    async def test_svg(self):
        out = await citation_map(self.lib, ["W1", "W2"], 3)
        svg = await asyncio.to_thread(
            subprocess.run,
            ["dot", "-Tsvg"],
            input=out["dot"].encode(),
            capture_output=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(svg.stdout.count(b'class="node"'), len(out["nodes"]))
        self.assertEqual(svg.stdout.count(b'class="edge"'), len(out["edges"]))

    async def test_mcp_flow(self):
        async with Client(server) as client:

            async def call(name, **args):
                reply = await client.call_tool(name, args)
                self.assertFalse(reply.is_error, reply.content)
                return reply.structured_content

            people = await call("search_authors", query=ORCID)
            works = await call(
                "author_papers", author_id=people["authors"][0]["author_id"], limit=2
            )
            ids = [paper["openalex"] for paper in works["papers"]]
            graph = await call("map_papers", paper_ids=ids, limit=1)
            self.assertEqual(graph["shared_references"], ["W4"])
            bib = await call("build_bibliography", paper_ids=ids)
            self.assertEqual(bib["counts"], {"added": 2})
            bad = await client.call_tool("map_papers", {"paper_ids": ["W1"] * 6})
            self.assertTrue(bad.is_error)
