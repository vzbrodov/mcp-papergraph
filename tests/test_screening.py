import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2 as http
from mcp import Client
from pydantic import ValidationError

from papergraph.library import Library, LibraryError
from papergraph.screening import (
    Criteria,
    Dataset,
    Decision,
    Review,
    collect,
    from_bibtex,
    read_decisions,
    screen,
)
from papergraph.server import server

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "screening"
DEMO = json.loads((EXAMPLE / "review.json").read_text())
BIB = r"""@article{Fox, title={Cloud cover}, doi={10.1234/ABC}, year=2022}
@article{Fox2, title={{Cloud cover}}, url={https://doi.org/10.1234/abc}, year=2023,
 abstract={We report nightly cooling.}}
@misc{Local,title={No ID}}"""


def dataset(*ids):
    return Dataset(
        records=[{"source": "Sky", "paper_id": key, "title": "Sky survey"} for key in ids]
    )


class Screening(unittest.TestCase):
    def assert_balanced(self, c):
        self.assertEqual(c["identified"], c["duplicates"] + c["awaiting_screening"] + c["screened"])
        self.assertEqual(c["screened"], c["excluded_screening"] + c["sought"])
        self.assertEqual(c["sought"], c["not_retrieved"] + c["awaiting_retrieval"] + c["assessed"])
        self.assertEqual(
            c["assessed"], c["excluded_full_text"] + c["awaiting_decision"] + c["reports_included"]
        )
        self.assertLessEqual(c["studies_included"], c["reports_included"])

    def test_example_balances(self):
        review = Review.model_validate(DEMO)
        result = screen(review.dataset, review.criteria, review.decisions)
        c = result["counts"]
        self.assert_balanced(c)
        self.assertEqual(
            [
                c[k]
                for k in (
                    "identified",
                    "duplicates",
                    "screened",
                    "sought",
                    "assessed",
                    "reports_included",
                    "studies_included",
                )
            ],
            [9, 2, 7, 5, 4, 3, 2],
        )
        self.assertEqual(result["pending"], 0)
        self.assertEqual(result["by_source"], {"Sky Index": 4, "Field Index": 5})
        self.assertEqual(result["reasons"]["exclude_full_text"], {"No field measurements": 1})
        self.assertEqual(result["rows"][2]["merged_ids"], ["local:coast-copy"])
        self.assertEqual(result["paper_ids"], [])
        self.assertEqual(result["markdown"] + "\n", (EXAMPLE / "report.md").read_text())
        self.assertEqual(result["csv"], (EXAMPLE / "selection.csv").read_text())
        csv_rows = list(csv.DictReader(io.StringIO(result["csv"])))
        self.assertEqual(len(csv_rows), 9)
        self.assertEqual(sum(r["action"] == "duplicate" for r in csv_rows), 2)

    def test_in_progress_is_not_exclusion(self):
        data = dataset("W1", "W2", "W3", "W4")
        out = screen(
            data,
            Criteria(),
            {
                "W1": Decision(action="seek_full_text"),
                "W2": Decision(action="assess_full_text"),
                "W3": Decision(action="include", study_id="S1"),
            },
        )
        self.assert_balanced(out["counts"])
        self.assertEqual(out["pending"], 3)
        self.assertEqual(out["paper_ids"], ["W3"])
        for text in ("Waiting for retrieval", "Waiting for screening", "Waiting for a decision"):
            self.assertIn(text, out["dot"])
        self.assertEqual(out["counts"]["excluded_screening"], 0)

    def test_rules_and_missing_metadata(self):
        data = Dataset(
            records=[
                {
                    "source": "Sky",
                    "paper_id": "W1",
                    "title": "Summer CLOUD-COVER",
                    "abstract": "A simple model. It uses nightly cooling.",
                    "retracted": True,
                },
                {"source": "Sky", "paper_id": "W2", "title": "Cloud cover", "year": 2010},
            ]
        )
        out = screen(
            data,
            Criteria(
                include=["cloud cover", "nightly cooling"],
                exclude=["model", "night"],
                from_year=2019,
            ),
        )
        a, b = out["rows"]
        self.assertEqual(a["missing_terms"], [])
        self.assertEqual(a["exclusion_terms"], ["model"])
        self.assertIn("Retraction flag", a["flags"])
        self.assertIn("No year", a["flags"])
        self.assertIn("Outside year range", b["flags"])
        self.assertIn("No abstract", b["flags"])
        self.assertEqual(b["missing_terms"], ["nightly cooling"])
        self.assertEqual(out["pending"], 2)
        self.assert_balanced(out["counts"])

    def test_normalize_aliases_and_keep_versions(self):
        data = dataset(
            "2401.01234v1",
            "https://arxiv.org/pdf/2401.01234v1.pdf",
            "2401.01234v2",
            "10.1234/ABC",
            "https://doi.org/10.1234/abc",
        )
        out = screen(
            data, Criteria(), {"doi:10.1234/abc": Decision(action="include", study_id="Study")}
        )
        self.assertEqual(out["counts"]["duplicates"], 2)
        self.assertEqual(out["paper_ids"], ["10.1234/abc"])
        self.assertEqual(
            [r["paper_id"] for r in out["rows"]], ["2401.01234v1", "2401.01234v2", "10.1234/abc"]
        )
        for row in out["rows"]:
            self.assertIn("Same title under another ID", row["flags"])
        self.assert_balanced(out["counts"])

    def test_invalid_actions(self):
        for action in (
            {"action": "include"},
            {"action": "exclude_full_text", "reason": " "},
            {"action": "exclude_screening"},
            {"action": "missing"},
            {"action": "duplicate"},
            {"action": "seek_full_text", "study_id": "x"},
        ):
            with self.subTest(action=action), self.assertRaises(ValidationError):
                Decision(**action)

        def duplicate(key):
            return Decision(action="duplicate", duplicate_of=key)

        for choices in (
            {"W1": duplicate("W9")},
            {"W1": duplicate("W1")},
            {"W9": duplicate("W1")},
            {"W1": duplicate("W2"), "W2": duplicate("W1")},
            {"W1": duplicate("W2"), "W2": duplicate("W3")},
            {"W1": duplicate("W2"), "w1": duplicate("W3")},
        ):
            with self.assertRaises(ValueError):
                screen(dataset("W1", "W2", "W3"), Criteria(), choices)
        for criteria in (
            {"from_year": 2022, "to_year": 2021},
            {"include": ["   "]},
            {"include": ["cloud cover"], "exclude": ["Cloud-cover"]},
        ):
            with self.assertRaises(ValueError):
                Criteria(**criteria)

    def test_bib_import(self):
        data = from_bibtex(BIB)
        out = screen(
            data,
            Criteria(include=["nightly cooling"]),
            {"10.1234/abc": Decision(action="include", study_id="S")},
        )
        self.assertEqual(out["counts"]["duplicates"], 1)
        self.assertEqual(out["rows"][0]["flags"], ["Different years"])
        self.assertEqual(out["rows"][0]["bib_keys"], ["Fox", "Fox2"])
        self.assertEqual(out["included_bib_keys"], ["Fox"])
        self.assertEqual(out["rows"][1]["paper_id"], "local:entry-3")
        for invalid in ("no entries", "@misc{A,", "@misc{A,title={a}}" * 201):
            with self.assertRaises(ValueError):
                from_bibtex(invalid)

    def test_escaped_exports_and_diagram(self):
        data = Dataset(
            records=[
                {
                    "source": "=SUM(A1:A9)",
                    "paper_id": "W1",
                    "title": "\t+cmd, <script> [x](bad) | hi",
                }
            ]
        )
        reason = '@x"]\n evil -> node [href="x"'
        out = screen(data, Criteria(), {"W1": Decision(action="exclude_full_text", reason=reason)})
        row = next(csv.DictReader(io.StringIO(out["csv"])))
        for key in ("title", "reason", "source"):
            self.assertTrue(row[key].startswith("'"))
        self.assertNotIn("<script>", out["markdown"])
        self.assertNotIn("[x](bad)", out["markdown"])
        for graph in ("dot", "mermaid"):
            self.assertNotIn("evil -> node", out[graph])
        if shutil.which("dot"):
            result = subprocess.run(
                ["dot", "-Tsvg"],
                input=out["dot"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertIn("<svg", result.stdout)

    def test_csv_decisions_and_reordering(self):
        review = Review.model_validate(DEMO)
        csv_text = (EXAMPLE / "selection.csv").read_text()
        header, *rows = csv_text.splitlines()
        edited = "\n".join([header, *reversed(rows)])
        choices = read_decisions(review.dataset, edited)
        self.assertEqual(choices, review.decisions)
        self.assertEqual(screen(review.dataset, review.criteria, choices)["csv"], csv_text)
        for bad in (
            edited.replace("coast", "lake"),
            edited.replace("Same ID", ""),
            edited + "\n" + rows[0],
            edited.rsplit("\n", 1)[0],
            edited.replace("include,", "bad,"),
            edited.replace("source,", "library,"),
        ):
            with self.assertRaises(ValueError):
                read_decisions(review.dataset, bad)

    def test_pending_csv_to_decisions(self):
        data = dataset("W1", "W2")
        original = screen(data, Criteria())["csv"]
        self.assertEqual(read_decisions(data, original), {})
        edited = original.replace("pending,,,,", "include,,,S1,", 1)
        choices = read_decisions(data, edited)
        out = screen(data, Criteria(), choices)
        self.assertEqual(out["pending"], 1)
        self.assertEqual(out["paper_ids"], ["W1"])
        self.assert_balanced(out["counts"])

    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as root:
            bib = Path(root) / "sources.bib"
            bib.write_text(BIB)
            cmd = [sys.executable, "-m", "papergraph.screen_cli"]
            result = subprocess.run(
                [*cmd, str(bib), "--format", "input"], capture_output=True, check=True, timeout=10
            )
            draft = json.loads(result.stdout)
            draft["decisions"]["10.1234/abc"] = {"action": "include", "study_id": "A"}
            review = Path(root) / "review.json"
            review.write_text(json.dumps(draft))
            result = subprocess.run(
                [*cmd, str(review), "--format", "json"], capture_output=True, check=True, timeout=10
            )
            self.assertEqual(json.loads(result.stdout)["included_bib_keys"], ["Fox"])


class ReviewTools(unittest.IsolatedAsyncioTestCase):
    async def test_search_to_offline_mcp(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            if request.url.host == "api.crossref.org":
                return http.Response(
                    200,
                    json={"message": {"items": [{"DOI": "10.1234/A", "title": ["Cloud cover"]}]}},
                )
            if request.url.host == "api.openalex.org":
                return http.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "https://openalex.org/W21",
                                "doi": "https://doi.org/10.1234/a",
                                "title": "Cloud cover",
                                "publication_year": 2020,
                            }
                        ]
                    },
                )
            return http.Response(429, text="private value")

        with patch("papergraph.server.library", Library(http.MockTransport(handler))):
            async with Client(server) as client:
                first = await client.call_tool(
                    "search_review_records",
                    {
                        "query": "cloud cover",
                        "sources": ["openalex", "crossref", "arxiv", "crossref"],
                        "limit": 1,
                    },
                )
                self.assertFalse(first.is_error, first.content)
                saved = first.structured_content
                self.assertEqual(len(saved["records"]), 2)
                self.assertEqual(saved["search"]["at_limit"], ["openalex", "crossref"])
                self.assertIn("arxiv", saved["search"]["errors"])
                self.assertNotIn("private value", str(saved))
                args = {"dataset": saved, "criteria": {"include": ["Private words"]}}
                pending = await client.call_tool("systematic_review", args)
                self.assertFalse(pending.is_error, pending.content)
                self.assertEqual(pending.structured_content["pending"], 1)
                result = await client.call_tool(
                    "systematic_review",
                    args | {"decisions": {"10.1234/a": {"action": "include", "study_id": "Sky"}}},
                )
                self.assertFalse(result.is_error, result.content)
                out = result.structured_content
                self.assertEqual(out["counts"]["duplicates"], 1)
                self.assertEqual(out["counts"]["reports_included"], 1)
                self.assertIn("arxiv failed", out["markdown"])
                self.assertEqual(len(calls), 3)
                self.assertNotIn("private", str(calls).lower())

    async def test_mcp_accepts_csv(self):
        async with Client(server) as client:
            args = {
                "dataset": DEMO["dataset"],
                "criteria": DEMO["criteria"],
                "decisions_csv": (EXAMPLE / "selection.csv").read_text(),
            }
            out = await client.call_tool("systematic_review", args)
            self.assertFalse(out.is_error, out.content)
            self.assertEqual(out.structured_content["counts"]["studies_included"], 2)
            self.assertTrue(
                (await client.call_tool("systematic_review", args | {"decisions": {}})).is_error
            )

    async def test_all_sources_unavailable(self):
        lib = Library()
        lib.search_one = AsyncMock(side_effect=LibraryError("No connection."))
        data = Dataset.model_validate(await collect(lib, "cloud cover", None, 3))
        self.assertEqual(len(data.search.errors), 3)
        out = screen(data, Criteria())
        self.assertIn("No records to screen", out["markdown"])
        self.assertEqual(out["by_source"], {})

    async def test_mcp_offline_and_invalid_inputs(self):
        async with Client(server) as client:
            reply = await client.call_tool("systematic_review", {"bibtex": BIB, "criteria": {}})
            self.assertFalse(reply.is_error, reply.content)
            self.assertEqual(reply.structured_content["pending"], 2)
            for params in (
                {},
                {"dataset": DEMO["dataset"], "bibtex": BIB},
                {"bibtex": BIB, "decisions": {"W1": {"action": "include"}}},
                {"bibtex": BIB, "decisions": {"W1": {"action": "seek_full_text"}}},
            ):
                self.assertTrue(
                    (
                        await client.call_tool("systematic_review", {"criteria": {}} | params)
                    ).is_error
                )
