import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph import watches
from papergraph.library import Library, LibraryError
from papergraph.server import server
from papergraph.watch_cli import run


def atom(ids):
    entries = "".join(
        f"""<entry>
        <id>https://arxiv.org/abs/{value}</id>
        <title>Test paper {value}</title>
        <author><name>Lee Fox</name></author>
        <published>2024-01-01T00:00:00Z</published>
        </entry>"""
        for value in ids
    )
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode()


class Watches(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "watch #1"
        self.enterContext(
            patch.dict(
                os.environ, PAPERGRAPH_WATCH_DIR=str(self.root), OPENALEX_API_KEY="test-secret"
            )
        )
        self.calls = []
        self.ids = ["2401.01234v1"]
        self.works = ["W2"]
        self.fail = False
        self.lib = Library(http.MockTransport(self.handler))
        self.enterContext(patch("papergraph.server.library", self.lib))

    def handler(self, request):
        self.calls.append(request.url)
        self.lib.next_arxiv = 0
        if request.url.host == "export.arxiv.org":
            self.assertNotIn("authorization", request.headers)
            if self.fail:
                return http.Response(429, text="Private response")
            return http.Response(200, content=atom(self.ids))
        self.assertEqual(request.url.host, "api.openalex.org")
        self.assertEqual(request.headers["authorization"], "Bearer test-secret")
        if request.url.path == "/authors":
            return http.Response(
                200,
                json={
                    "meta": {"count": 1},
                    "results": [
                        {
                            "id": "https://openalex.org/A42",
                            "display_name": "Lee Fox",
                            "orcid": "https://orcid.org/0000-0002-1825-0097",
                        }
                    ],
                },
            )
        self.assertEqual(request.url.path, "/works")
        return http.Response(
            200,
            json={
                "meta": {"count": len(self.works)},
                "results": [
                    {"id": f"https://openalex.org/{value}", "title": "Stellar rotation"}
                    for value in self.works
                ],
            },
        )

    async def test_lifecycle(self):
        self.assertEqual(watches.list_watches(), {"watches": []})
        self.assertFalse(self.root.exists())
        result = await watches.save(self.lib, "Night sky", query="light curves")
        self.assertEqual(len(result["baseline"]), 1)
        self.assertEqual(result["changes"], [])
        self.assertEqual(result["scanned"], 1)
        params = self.calls[0].params
        self.assertEqual(params["sortBy"], "lastUpdatedDate")
        self.assertEqual(params["sortOrder"], "descending")
        self.assertEqual(params["search_query"], 'all:"light" AND all:"curves"')
        self.assertNotIn("Night", str(self.calls[0]))
        initial = watches.list_watches()
        self.ids = ["2401.01234v2", "2401.01235v3", "2401.01234v1"]
        preview = await watches.check(self.lib, "Night sky", True)
        self.assertEqual(preview["paper_ids"], ["2401.01234v2", "2401.01235v3"])
        self.assertEqual([x["status"] for x in preview["changes"]], ["updated", "new"])
        self.assertEqual(preview["changes"][0]["previous_id"], "2401.01234v1")
        self.assertEqual(initial, watches.list_watches())
        result = await watches.check(self.lib, "Night sky")
        self.assertEqual(result["changes"], preview["changes"])
        self.assertFalse((await watches.check(self.lib, "Night sky"))["changes"])
        self.assertEqual(watches.list_watches()["watches"][0]["seen"], 2)
        if os.name != "nt":
            self.assertEqual(watches.database().stat().st_mode & 0o077, 0)
        self.assertNotIn(b"test-secret", watches.database().read_bytes())
        self.assertNotIn(b"Test paper", watches.database().read_bytes())
        watches.remove("Night sky")
        self.assertFalse(watches.list_watches()["watches"])
        db = sqlite3.connect(watches.database())
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT count(*) FROM seen").fetchone()[0], 0)

    async def test_history_survives_window_and_old_versions(self):
        self.ids = ["2401.01234v10"]
        await watches.save(self.lib, "Stars", query="stars")
        for self.ids in ([], ["2401.01234v2"], ["2401.01234v10"]):
            self.assertFalse((await watches.check(self.lib, "Stars"))["changes"])
        self.ids = ["2401.01234v11"]
        self.assertEqual(
            (await watches.check(self.lib, "Stars"))["changes"][0]["previous_id"], "2401.01234v10"
        )

    async def test_preprints(self):
        self.ids = ["2401.01234v3", "astro-ph/0601001v1"]
        result = await watches.save(
            self.lib,
            "Revisions",
            arxiv_ids=["https://arxiv.org/abs/2401.01234v1", "astro-ph/0601001"],
        )
        self.assertEqual(self.calls[-1].params["id_list"], "2401.01234,astro-ph/0601001")
        self.assertNotIn("search_query", self.calls[-1].params)
        self.assertEqual(result["paper_ids"], ["2401.01234v3"])
        self.assertEqual(result["baseline"][0]["paper_id"], "astro-ph/0601001v1")
        self.ids = ["2401.01234v4"]
        before = watches.list_watches()
        with self.assertRaises(LibraryError):
            await watches.check(self.lib, "Revisions")
        self.assertEqual(watches.list_watches(), before)
        self.ids.append("astro-ph/0601001v1")
        self.assertEqual(
            (await watches.check(self.lib, "Revisions"))["paper_ids"], ["2401.01234v4"]
        )

    async def test_stale_initial_data(self):
        with self.assertRaises(LibraryError):
            await watches.save(self.lib, "Test", arxiv_ids=["2401.01234v2"])
        self.assertEqual(watches.list_watches(), {"watches": []})
        await watches.save(self.lib, "Test", arxiv_ids=["2401.01234"])
        with self.assertRaises(ValueError):
            await watches.save(self.lib, "Test", query="other")

    async def test_author_and_openalex_topic(self):
        result = await watches.save(
            self.lib, "Researcher", author_id="0000-0002-1825-0097", query="stars"
        )
        self.assertEqual(result["author_id"], "A42")
        self.assertEqual(self.calls[-1].params["filter"], "author.id:A42")
        self.assertEqual(self.calls[-1].params["sort"], "publication_date:desc")
        self.works = ["W3", "W2"]
        out = await watches.check(self.lib, "Researcher")
        self.assertEqual(out["paper_ids"], ["W3"])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.calls[-1].params["search"], "stars")
        await watches.save(self.lib, "Topic", query="light", source="openalex")
        self.assertNotIn("filter", self.calls[-1].params)
        self.assertEqual(self.calls[-1].params["search"], "light")

    async def test_failures_leave_history(self):
        self.fail = True
        with self.assertRaises(LibraryError):
            await watches.save(self.lib, "Stars", query="star")
        self.assertFalse(self.root.exists())
        self.fail = False
        await watches.save(self.lib, "Stars", query="star")
        before = watches.list_watches()
        self.fail = True
        with self.assertRaises(LibraryError):
            await watches.check(self.lib, "Stars")
        self.assertEqual(watches.list_watches(), before)

    async def test_stale_writer(self):
        await watches.save(self.lib, "Stars", query="stars")
        old = watches.find("Stars")
        await watches.check(self.lib, "Stars")
        with self.assertRaisesRegex(ValueError, "changed"):
            watches.record("Stars", {}, old, {}, {}, False)
        watches.remove("Stars")
        await watches.save(self.lib, "Stars", query="dust")
        with self.assertRaisesRegex(ValueError, "changed"):
            watches.record("Stars", {}, old, {}, {}, False)
        self.assertEqual(watches.list_watches()["watches"][0]["query"], "dust")

    async def test_validation(self):
        for args in (
            {},
            {"query": " "},
            {"query": "bad", "arxiv_ids": ["2401.01234"]},
            {"arxiv_ids": ["W2"]},
            {"arxiv_ids": ["2401.01234v1", "2401.01234v2"]},
            {"author_id": "A2", "source": "arxiv"},
            {"arxiv_ids": ["2401.01234v" + "9" * 40]},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                await watches.save(self.lib, "Sky", **args)
        for name in ("../bad", "/etc/stars", "bad\nname", " "):
            with self.assertRaises(ValueError):
                await watches.save(self.lib, name, query="sky")
        with self.assertRaises(ValueError):
            await watches.check(self.lib, "Missing")
        self.assertFalse(self.calls)
        self.assertFalse(self.root.exists())

    async def test_window_and_empty_results(self):
        self.ids = []
        empty = await watches.save(self.lib, "Sky", query="stars")
        self.assertEqual(empty["scanned"], 0)
        self.ids = [f"2401.{n:05d}v1" for n in range(20)]
        full = await watches.check(self.lib, "Sky")
        self.assertTrue(full["window_full"])
        self.assertEqual(len(full["changes"]), 20)
        self.ids = ["2401.00000"]
        before = watches.list_watches()
        with self.assertRaises(LibraryError):
            await watches.check(self.lib, "Sky")
        self.assertEqual(before, watches.list_watches())

    async def test_private_folder(self):
        with (
            patch.dict(os.environ, PAPERGRAPH_WATCH_DIR="relative"),
            self.assertRaises(ValueError),
        ):
            watches.list_watches()
        self.root.mkdir()
        path = watches.database()
        try:
            path.symlink_to(self.root / "other")
        except OSError:
            self.skipTest("Symlinks are unavailable")
        with self.assertRaises(ValueError):
            await watches.save(self.lib, "Sky", query="stars")
        self.assertFalse(self.calls)

    async def test_cli_and_partial_failure(self):
        await watches.save(self.lib, "Sky", query="sky")
        await watches.save(self.lib, "Stars", author_id="A42")
        self.works = ["W2", "W8"]
        self.fail = True
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(await run(self.lib, None, True, True), 1)
        data = json.loads(output.getvalue())
        self.assertIn("error", data[0])
        self.assertNotIn("Private", output.getvalue())
        self.assertEqual(data[1]["paper_ids"], ["W8"])
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(await run(self.lib, "Stars", False, False), 0)
        self.assertIn("W8", output.getvalue())

    async def test_mcp(self):
        async with Client(server) as client:

            async def call(tool, **args):
                reply = await client.call_tool(tool, args)
                self.assertFalse(reply.is_error, reply.content)
                return reply.structured_content

            await call("save_watch", name="Sky", query="stars")
            listing = await call("list_watches")
            self.assertEqual(listing["watches"][0]["name"], "Sky")
            self.ids = ["2401.01234v2"]
            out = await call("check_watch", name="Sky")
            self.assertEqual(out["paper_ids"], self.ids)
            bib = await call("build_bibliography", paper_ids=out["paper_ids"])
            self.assertIn("2401.01234v2", bib["append_bibtex"])
            await call("remove_watch", name="Sky")
            self.assertFalse((await call("list_watches"))["watches"])
