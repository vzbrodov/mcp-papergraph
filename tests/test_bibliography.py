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

from papergraph.bibliography import build
from papergraph.latex import check, free_key
from papergraph.library import Library, LibraryError
from papergraph.manuscript import entries
from papergraph.records import Paper
from papergraph.server import server
from papergraph.zotero import Zotero

LOCAL = "zotero:STARS234"
DOI = "10.1234/sky_1"
PREPRINT = "2401.01234v2"
TITLE = "Stars & dust"
JOURNAL = Paper(
    source="crossref",
    title=TITLE,
    url="https://doi.org/" + DOI,
    doi=DOI,
    year=2025,
    authors=["Fox, Lee"],
    kind="journal-article",
    venue="Test Journal",
)


def sample(request):
    if request.startswith("2401."):
        return JOURNAL.model_copy(
            update={
                "source": "arxiv",
                "arxiv": request,
                "url": "https://arxiv.org/abs/" + request,
                "year": 2024,
            }
        )
    if request == DOI:
        return JOURNAL
    raise LibraryError("Library unavailable.")


class Bibliography(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, PAPERGRAPH_ZOTERO="1"))
        self.library = Library()
        self.library.lookup = AsyncMock(side_effect=sample)
        self.data = {
            "title": TITLE,
            "DOI": DOI,
            "date": "2025",
            "itemType": "journalArticle",
            "publicationTitle": "Test Journal",
            "creators": [{"creatorType": "author", "lastName": "Fox", "firstName": "Lee"}],
            "citationKey": "Sky",
            "extra": "Private text",
            "abstractNote": "Private abstract",
        }
        self.requests = []

        def reply(request):
            self.requests.append(request.url.path)
            self.assertEqual(request.url.host, "127.0.0.1")
            self.assertEqual(request.url.path, "/api/users/0/items/STARS234")
            return http.Response(200, json={"key": "STARS234", "data": self.data})

        self.local = Zotero(http.MockTransport(reply))

    async def batch(self, ids, bib="", latex=""):
        return await build(self.library, self.local, ids, bib, latex)

    async def test_mixed_mcp(self):
        with (
            patch("papergraph.server.library", self.library),
            patch("papergraph.server.zotero", self.local),
        ):
            async with Client(server) as client:
                result = await client.call_tool(
                    "build_bibliography",
                    {
                        "paper_ids": [LOCAL, DOI, "https://doi.org/10.1234/SKY_1", LOCAL, PREPRINT],
                        "bibtex": "@misc{First,eprint={2401.01234v2}}",
                    },
                )
                self.assertFalse(result.is_error)
                out = result.structured_content
                bad = await client.call_tool("build_bibliography", {"paper_ids": [DOI] * 11})
                self.assertTrue(bad.is_error)
        self.assertEqual(out["counts"], {"added": 1, "duplicate": 3, "reused": 1})
        self.assertEqual(out["results"][1]["same_as"], 1)
        self.assertEqual(out["latex"], r"\cite{Sky,First}")
        self.assertEqual(list(entries(out["append_bibtex"])), ["Sky"])
        self.assertNotIn("Private", str(out))
        self.assertEqual(len(self.requests), 1)
        self.assertEqual([c.args[0] for c in self.library.lookup.await_args_list], [DOI, PREPRINT])

    async def test_versions_and_rerun(self):
        ids = [PREPRINT, PREPRINT[:-1] + "1", DOI]
        first = await self.batch(ids)
        self.assertEqual(first["counts"], {"added": 3})
        self.assertEqual(len(set(first["keys"])), 3)
        self.assertEqual(first["append_bibtex"].count("doi ="), 1)
        self.assertEqual(first["append_bibtex"].count("eprint ="), 2)
        self.assertIn(DOI, first["results"][0]["notes"][0])
        later = await self.batch(ids, first["append_bibtex"])
        self.assertEqual(later["counts"], {"reused": 3})
        self.assertEqual(later["append_bibtex"], "")
        self.assertEqual(later["latex"], first["latex"])

    async def test_collisions_and_reservations(self):
        out = await self.batch([LOCAL], "@misc{sky,title={Something else}}", r"\cite{Sky2}")
        self.assertEqual(out["keys"], ["Sky3"])
        self.assertIn("@article{Sky3,", out["append_bibtex"])
        self.assertEqual(out["results"][0]["preferred_key"], "Sky")
        long = "A" * 80
        self.assertEqual(free_key(long, {long.lower()}), long[:-1] + "2")
        self.library.lookup.assert_not_awaited()

    async def test_id_conflicts(self):
        base = "@misc{Sky,doi={10.1234/sky_1}}"
        for bib in (
            base + base,
            base + "@misc{sky,title={Different}}",
            base + base.replace("Sky", "Second"),
            base.replace("Sky", "bad!"),
            "@misc{Sky,doi={10.1234/sky_1},title={Different}}",
        ):
            with self.subTest(bib=bib):
                out = await self.batch([DOI], bib)
                self.assertEqual(out["counts"], {"review": 1})
                self.assertEqual(out["latex"], "")
                self.assertEqual(out["append_bibtex"], "")

    async def test_local_without_public_id(self):
        self.data.update(DOI="", citationKey="", extra="Citation Key: Paper")
        first = await self.batch([LOCAL], "@misc{Other,title={Stars & dust}}")
        self.assertEqual(first["keys"], ["Paper"])
        again = await self.batch([LOCAL], first["append_bibtex"])
        self.assertEqual(again["counts"], {"reused": 1})
        self.library.lookup.assert_not_awaited()

    async def test_partial_failure_and_privacy(self):
        with patch.dict(os.environ, PAPERGRAPH_ZOTERO=""):
            out = await self.batch(
                [
                    LOCAL,
                    "zotero:../local",
                    "10.1234/gone",
                    "10.1234/GONE",
                    DOI,
                ],
                "@misc{Other,title={Private topic}}",
                r"Private draft \cite{Other}",
            )
        self.assertEqual(out["counts"], {"error": 4, "added": 1})
        self.assertNotIn("Private", str(out))
        self.assertFalse(self.requests)
        self.assertEqual(self.library.lookup.await_count, 2)
        self.data.update(citationKey=r"\input{bad}")
        unsafe = await self.batch([LOCAL])
        self.assertEqual(unsafe["counts"], {"error": 1})
        self.assertNotIn("input", str(unsafe))

    async def test_retracted_record(self):
        self.library.lookup = AsyncMock(
            return_value=JOURNAL.model_copy(
                update={"source": "openalex", "openalex": "W123", "retracted": True}
            )
        )
        out = await self.batch(["W123"])
        self.assertEqual(out["counts"], {"review": 1})
        self.assertEqual(out["results"][0]["title"], TITLE)
        self.assertIn("retracted", out["results"][0]["message"])
        self.assertEqual(out["keys"], [])
        self.assertFalse(out["append_bibtex"])

    async def test_invalid_bibtex_before_lookup(self):
        with self.assertRaisesRegex(ValueError, "braces"):
            await self.batch([DOI, LOCAL], "@misc{bad,")
        self.library.lookup.assert_not_awaited()
        self.assertFalse(self.requests)

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("bibtex"), "Install TeX")
    async def test_compile(self):
        result = await self.batch([LOCAL, PREPRINT, DOI])
        text = "\n".join(
            [
                r"\documentclass{article}",
                r"\begin{document}",
                result["latex"],
                result["setup"],
                r"\end{document}",
            ]
        )
        self.assertEqual(
            check(text, result["append_bibtex"]), {"missing": [], "unused": [], "duplicates": []}
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "main.tex").write_text(text)
            (root / "references.bib").write_text(result["append_bibtex"])
            tex = ["pdflatex", "-halt-on-error", "-no-shell-escape", "main.tex"]
            for command in (tex, ["bibtex", "main"], tex, tex):
                await asyncio.to_thread(
                    subprocess.run, command, cwd=root, check=True, capture_output=True, timeout=20
                )
            self.assertEqual((root / "main.bbl").read_text().count(r"\bibitem"), 2)
            self.assertNotIn("undefined", (root / "main.log").read_text())
