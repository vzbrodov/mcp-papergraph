import csv
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2 as http
from mcp import Client

from papergraph.article import Article, draft
from papergraph.journal import Submission, prepare
from papergraph.library import Library
from papergraph.meta_analysis import Analysis
from papergraph.screening import Criteria, Dataset, Review, collect, combine, read_decisions, screen
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "search"
BATCHES = [DEMO / "clouds.json", DEMO / "cooling.json"]


def batches():
    return [Dataset.model_validate_json(p.read_text()) for p in BATCHES]


class SearchLog(unittest.TestCase):
    def test_example_is_reproducible(self):
        data = combine(batches())
        result = screen(data, Criteria())
        self.assertEqual(result["search_csv"], (DEMO / "search-log.csv").read_text())
        self.assertEqual(result["csv"], (DEMO / "selection.csv").read_text())
        self.assertEqual(result["markdown"] + "\n", (DEMO / "report.md").read_text())
        self.assertEqual(result["counts"]["duplicates"], 1)
        self.assertEqual(result["pending"], 3)
        self.assertEqual(read_decisions(data, result["csv"]), {})
        log = list(csv.DictReader(io.StringIO(result["search_csv"])))
        self.assertEqual([r["records"] for r in log], ["0", "2", "1", "1", ""])
        self.assertEqual([r["status"] for r in log], ["ok", "at_limit", "ok", "ok", "failed"])
        for row in log:
            if row["first_row"]:
                records = data.records[int(row["first_row"]) - 1 : int(row["last_row"])]
                self.assertEqual(json.loads(row["paper_ids"]), [r.paper_id for r in records])
                self.assertTrue(all(r.source == row["source"] for r in records))

    def test_standalone_cli(self):
        def run(*args):
            return subprocess.run(
                [sys.executable, "-m", "papergraph.screen_cli", *args],
                capture_output=True,
                check=False,
                text=True,
                timeout=15,
            )

        combined = run(BATCHES[0], "--combine", BATCHES[1], "--format", "input")
        self.assertEqual(combined.returncode, 0, combined.stderr)
        self.assertEqual(Review.model_validate_json(combined.stdout).dataset, combine(batches()))
        log = run(BATCHES[0], "--combine", BATCHES[1], "--format", "search-log")
        self.assertEqual(log.stdout, (DEMO / "search-log.csv").read_text())
        plan = run(BATCHES[0], "--combine", BATCHES[1], "--format", "search-plan")
        self.assertEqual(plan.stdout, (DEMO / "search-plan.json").read_text())
        self.assertEqual(run(BATCHES[0], "--format", "csv").returncode, 0)
        missing = run(EXAMPLES / "screening/review.json", "--format", "search-log")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("No per-source log", missing.stderr)
        self.assertEqual(missing.stdout, "")

    def test_reject_mismatched_log(self):
        for change in (
            lambda d: d["records"].reverse(),
            lambda d: d["records"].pop(),
            lambda d: d["records"][0].update(source="arxiv"),
            lambda d: d["search"].update(at_limit=[]),
            lambda d: d["search"].update(errors={"crossref": "failed"}),
            lambda d: d["search"].update(searched_at="2026-01-01"),
            lambda d: d["search"]["requests"]["arxiv"]["parameters"].update(mailto="user"),
            lambda d: d["search"]["requests"].pop("arxiv"),
        ):
            data = json.loads(BATCHES[0].read_text())
            change(data)
            with self.assertRaises(ValueError):
                Dataset.model_validate(data)

    def test_plan_contains_only_public_search_arguments(self):
        data = combine(batches())
        report = screen(data, Criteria(include=["private criterion"]))
        self.assertEqual(
            report["search_plan"],
            [
                {
                    "query": "cloud cover summer nights",
                    "sources": ["arxiv", "crossref"],
                    "limit": 2,
                },
                {
                    "query": "nightly cooling",
                    "sources": ["openalex", "crossref", "arxiv"],
                    "limit": 2,
                },
            ],
        )

    def test_old_search_does_not_invent_request_data(self):
        old, other = batches()
        old.search.requests = None
        old = Dataset.model_validate_json(old.model_dump_json())
        result = screen(old, Criteria())
        self.assertIn(old.search.query, result["markdown"])
        self.assertNotIn("search_csv", result)
        with self.assertRaises(ValueError):
            combine([old, other])

    def test_reject_repeated_combined_or_overlarge_batches(self):
        first, second = batches()
        for items in ([first], [first, first], [combine([first, second]), first], [second] * 21):
            with self.assertRaises(ValueError):
                combine(items)
        with self.assertRaisesRegex(ValueError, "200 records"):
            combine([Dataset(records=first.records * 100), second])

    def test_no_collision_or_mutation_for_local_ranks(self):
        first = batches()[0]
        second = first.model_copy(deep=True)
        second.search.searched_at = second.search.searched_at.replace(day=2)
        result = combine([first, second])
        self.assertNotEqual(result.records[1].paper_id, result.records[3].paper_id)
        self.assertEqual(first, batches()[0])
        self.assertEqual(screen(result, Criteria())["pending"], 3)

    def test_article_and_private_checks_keep_search_log(self):
        inputs = json.loads((EXAMPLES / "article/review.json").read_text())
        dataset = inputs["dataset"]
        dataset["searches"] = []
        for path, records in zip(
            BATCHES, [dataset["records"][:6], dataset["records"][6:]], strict=True
        ):
            search = json.loads(path.read_text())["search"]
            for record in records:
                record["source"] = "crossref"
            search.update(per_source=10, at_limit=[])
            for source, request in search["requests"].items():
                request["paper_ids"] = [r["paper_id"] for r in records if r["source"] == source]
                param = {"arxiv": "max_results", "crossref": "rows", "openalex": "per_page"}[source]
                request["parameters"][param] = 10
            dataset["searches"].append(search)
        dataset["searches"][1]["errors"]["arxiv"] = "private error text"
        review = Review.model_validate(inputs)
        article = Article.model_validate_json((EXAMPLES / "article/article.json").read_text())
        plan = Analysis.model_validate_json((EXAMPLES / "meta/analysis.json").read_text())
        files = draft(article, review, plan, bibtex=(EXAMPLES / "article/sources.bib").read_text())[
            "files"
        ]
        self.assertEqual(files["main.tex"].count("The recorded search on"), 2)
        self.assertIn("failed for arxiv", files["main.tex"])
        self.assertNotIn("private error text", str(files))
        sub = Submission.model_validate_json((EXAMPLES / "journal/submission.json").read_text())
        package = prepare(files["main.tex"], files["references.bib"], article, review, plan, sub)
        self.assertEqual(package["files"]["checks/search-log.csv"], files["search-log.csv"])
        self.assertIn("Batch 2", package["files"]["checks/source-review.md"])
        self.assertNotIn("private error text", str(package))
        self.assertNotIn("missing dated search log", str(package))


class OnlineSearchLog(unittest.IsolatedAsyncioTestCase):
    async def test_parameters_match_public_requests_only(self):
        sent = {}

        def handler(request):
            host = request.url.host
            source = next(s for s in ("arxiv", "crossref", "openalex", "ads") if s in host)
            sent[source] = dict(request.url.params)
            return http.Response(429, text="private response")

        with patch.dict(
            os.environ,
            OPENALEX_API_KEY="private key",
            CROSSREF_MAILTO="private contact",
            ADS_API_TOKEN="private token",
        ):
            data = await collect(
                Library(http.MockTransport(handler)),
                "cloud  cover",
                ["arxiv", "openalex", "ads", "crossref"],
                4,
            )
        self.assertEqual(sent["crossref"].pop("mailto"), "private contact")
        self.assertEqual(sent["arxiv"]["search_query"], 'all:"cloud" AND all:"cover"')
        self.assertNotIn("private", str(data))
        rows = screen(Dataset.model_validate(data), Criteria())["search_log"]
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertEqual({k: str(v) for k, v in row["parameters"].items()}, sent[row["source"]])
            self.assertEqual(row["status"], "failed")
            self.assertIsNone(row["records"])

    async def test_csv_and_invalid_expression(self):
        def handler(request):
            self.fail("An empty arXiv expression should not reach the network")

        result = await collect(Library(http.MockTransport(handler)), "=()|", ["arxiv"], 3)
        report = screen(Dataset.model_validate(result), Criteria())
        row = next(csv.DictReader(io.StringIO(report["search_csv"])))
        self.assertEqual(row["query"], "'=()|")
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["parameters"], "{}")
        self.assertIn(r"=()\|", report["markdown"])

    async def test_mcp_combine_then_screen(self):
        async with Client(server) as client:
            saved = [json.loads(p.read_text()) for p in BATCHES]
            result = await client.call_tool("combine_review_searches", {"batches": saved})
            self.assertFalse(result.is_error, result.content)
            out = await client.call_tool(
                "systematic_review", {"dataset": result.structured_content, "criteria": {}}
            )
            self.assertFalse(out.is_error, out.content)
            self.assertEqual(
                out.structured_content["search_csv"], (DEMO / "search-log.csv").read_text()
            )
