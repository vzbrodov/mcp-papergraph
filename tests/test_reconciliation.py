import csv
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path

from mcp import Client

from papergraph.reconciliation import reconcile
from papergraph.screening import Criteria, Dataset, Decision, Review, screen
from papergraph.server import server

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "screening"
DEMO = Review.model_validate_json((EXAMPLE / "review.json").read_text())
A = (EXAMPLE / "selection.csv").read_text()
B = (EXAMPLE / "reviewer-b.csv").read_text()
RESOLUTIONS = (EXAMPLE / "resolutions.csv").read_text()
KEEP = Decision(action="include", study_id="A")
DROP = Decision(action="exclude_screening", reason="Out of scope")


def compare(a, b, resolutions=None):
    return reconcile(DEMO.dataset, DEMO.criteria, a, b, resolutions)


class Reconciliation(unittest.TestCase):
    def test_example_and_pending_flow(self):
        report = compare(A, B)
        comparison = report["comparison"]
        self.assertEqual(
            comparison["counts"],
            {
                "unique_ids": 8,
                "paired": 8,
                "incomplete": 0,
                "agreed": 5,
                "conflicts": 3,
                "resolved": 0,
                "unresolved": 3,
            },
        )
        differences = {
            r["paper_id"]: r["differences"] for r in comparison["rows"] if r["status"] == "conflict"
        }
        self.assertEqual(
            differences,
            {
                "local:followup": ["study_id"],
                "local:model": ["reason"],
                "local:lake": ["action", "reason", "study_id"],
            },
        )
        self.assertEqual(report["pending"], 3)
        self.assertEqual(report["counts"]["duplicates"], 2)
        self.assertEqual(report["included_ids"], ["local:north", "local:coast"])
        self.assertEqual(compare(A, B, comparison["conflicts_csv"]), report)
        self.assertEqual(compare(B, A)["csv"], report["csv"])

    def test_sorted_resolutions_round_trip(self):
        header, *rows = RESOLUTIONS.splitlines()
        table = "\ufeff" + "\r\n".join([header, *reversed(rows)])
        report = compare(A, B, table)
        self.assertEqual(report["comparison"]["conflicts_csv"], RESOLUTIONS)
        self.assertEqual(report["comparison"]["counts"]["resolved"], 3)
        self.assertEqual(report["markdown"] + "\n", (EXAMPLE / "comparison.md").read_text())
        self.assertEqual(report["csv"], A)
        self.assertEqual(report["pending"], 0)
        self.assertEqual(report["counts"]["studies_included"], 2)

    def test_partial_resolution_can_be_a_third_choice(self):
        result = compare(A, B, {"local:lake": Decision(action="assess_full_text")})
        comparison = result["comparison"]
        self.assertEqual(comparison["counts"]["unresolved"], 2)
        self.assertEqual(result["pending"], 3)
        self.assertEqual(result["counts"]["awaiting_decision"], 1)
        self.assertEqual(comparison["rows"][-1]["status"], "resolved")
        self.assertEqual(compare(A, B, comparison["conflicts_csv"]), result)

    def test_incomplete_and_agreed_ids_cannot_be_overridden(self):
        a = {"local:north": KEEP, "local:lake": DROP}
        b = {"local:north": KEEP}
        result = compare(a, b)
        self.assertEqual(result["comparison"]["counts"]["incomplete"], 7)
        self.assertEqual(result["comparison"]["counts"]["agreed"], 1)
        self.assertEqual(result["comparison"]["counts"]["conflicts"], 0)
        self.assertEqual(result["pending"], 7)
        self.assertEqual(result["comparison"]["rows"][-1]["a"]["reason"], "Out of scope")
        for key in ("local:north", "local:lake", "local:coast", "local:other"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(a, b, {key: KEEP})

    def test_normalized_ids_and_duplicate_targets(self):
        dataset = Dataset(
            records=[
                {"source": "Test", "paper_id": key}
                for key in ["W1", "10.1234/x", "https://doi.org/10.1234/X", "W2"]
            ]
        )
        a = {"w1": Decision(action="duplicate", duplicate_of="doi:10.1234/X")}
        b = {"W1": Decision(action="duplicate", duplicate_of="10.1234/x")}
        report = reconcile(dataset, Criteria(), a, b)
        self.assertEqual(report["comparison"]["counts"]["agreed"], 1)
        self.assertEqual(report["counts"]["duplicates"], 2)
        b["W1"] = Decision(action="duplicate", duplicate_of="W2")
        report = reconcile(dataset, Criteria(), a, b)
        self.assertEqual(report["comparison"]["rows"][0]["differences"], ["duplicate_of"])
        self.assertEqual(report["counts"]["duplicates"], 1)
        with self.assertRaises(ValueError):
            reconcile(dataset, Criteria(), a | {"W1": KEEP}, b)
        with self.assertRaises(ValueError):
            reconcile(dataset, Criteria(), a, b, {"w1": KEEP, "W1": DROP})

    def test_duplicate_links_checked_before_and_after_resolution(self):
        link = Decision(action="duplicate", duplicate_of="local:coast")
        reverse = Decision(action="duplicate", duplicate_of="local:lake")
        a = {"local:lake": link, "local:coast": KEEP}
        b = {"local:coast": reverse, "local:lake": DROP}
        cycle = {"local:lake": link, "local:coast": reverse}
        with self.assertRaisesRegex(ValueError, "Reviewer A"):
            compare(cycle, b)
        with self.assertRaisesRegex(ValueError, "Reviewer B"):
            compare(a, B.replace("Same ID", "Other ID"))
        with self.assertRaisesRegex(ValueError, "duplicate_of"):
            compare(a, b, cycle)

    def test_invalid_or_stale_table(self):
        header, *rows = RESOLUTIONS.splitlines()
        for table in (
            RESOLUTIONS.replace("a_reason", "notes"),
            RESOLUTIONS.replace("North Ridge", "South Ridge", 1),
            RESOLUTIONS.replace("Winter", "Spring"),
            RESOLUTIONS.replace(
                "Lake,exclude_full_text,,No field measurements,", "Lake,include,,,"
            ),
            "\n".join([header, *rows[1:]]),
            RESOLUTIONS + rows[0],
            RESOLUTIONS.rstrip() + ",extra",
            RESOLUTIONS.rstrip()[:-1],
            RESOLUTIONS + '"',
        ):
            with self.subTest(table=table), self.assertRaises(ValueError):
                compare(A, B, table)
        with self.assertRaises(ValueError):
            compare(A, B.replace("No observations", "Other reason"), RESOLUTIONS)

    def test_csv_and_markdown_escape_untrusted_text(self):
        dataset = Dataset(records=[{"paper_id": "W1", "source": "Test", "title": "=1+1|<img>"}])
        choice = Decision(action="exclude_screening", reason="@test, [click](x)")
        a, b = {"W1": KEEP}, {"W1": choice}
        report = reconcile(dataset, Criteria(), a, b, b)
        table = report["comparison"]["conflicts_csv"]
        row = next(csv.DictReader(io.StringIO(table)))
        for key in ("title", "b_reason", "reason"):
            self.assertTrue(row[key].startswith("'"))
        self.assertNotIn("<img>", report["markdown"])
        self.assertNotIn("[click](x)", report["markdown"])
        self.assertEqual(reconcile(dataset, Criteria(), a, b, table), report)

    def test_empty_batch(self):
        report = reconcile(Dataset(records=[]), Criteria(), {}, {})
        self.assertEqual(report["comparison"]["rows"], [])
        self.assertEqual(report["comparison"]["counts"]["paired"], 0)
        self.assertIn("No records", report["markdown"])

    def test_cli_exports_and_option_validation(self):
        cmd = [sys.executable, "-m", "papergraph.screen_cli", str(EXAMPLE / "review.json")]
        reviewers = ["--reviewers", str(EXAMPLE / "selection.csv"), str(EXAMPLE / "reviewer-b.csv")]
        resolutions = ["--resolutions", str(EXAMPLE / "resolutions.csv")]

        def run(*args, check=True):
            return subprocess.run(
                [*cmd, *args], check=check, capture_output=True, text=True, timeout=10
            )

        template = run(*reviewers, "--format", "conflicts").stdout
        self.assertEqual(template, compare(A, B)["comparison"]["conflicts_csv"])
        pending = Review.model_validate_json(run(*reviewers, "--format", "input").stdout)
        self.assertEqual(len(pending.decisions), 5)
        final = Review.model_validate_json(
            run(*reviewers, *resolutions, "--format", "input").stdout
        )
        self.assertEqual(final, DEMO)
        self.assertEqual(screen(final.dataset, final.criteria, final.decisions)["csv"], A)
        for args in (resolutions, ["--format", "conflicts"], [*reviewers, "--decisions", "a.csv"]):
            self.assertEqual(run(*args, check=False).returncode, 2)


class ReviewTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_csv_and_structured_resolutions(self):
        async with Client(server) as client:
            params = json.loads(DEMO.model_dump_json(exclude={"decisions"}))
            params.update(reviewer_a=A, reviewer_b=B)
            reply = await client.call_tool("reconcile_reviews", params)
            self.assertFalse(reply.is_error, reply.content)
            self.assertEqual(reply.structured_content["pending"], 3)
            for resolutions, pending in [
                (RESOLUTIONS, 0),
                ({"local:lake": {"action": "include", "study_id": "Lake"}}, 2),
            ]:
                out = await client.call_tool(
                    "reconcile_reviews", params | {"resolutions": resolutions}
                )
                self.assertFalse(out.is_error, out.content)
                self.assertEqual(out.structured_content["pending"], pending)

    async def test_mcp_bibtex_and_mixed_inputs(self):
        bib = "@article{Paper, title={Ice}, doi={10.1234/X}}"
        async with Client(server) as client:
            args = {"bibtex": bib, "criteria": {}, "decisions": {"10.1234/x": KEEP.model_dump()}}
            original = await client.call_tool("systematic_review", args)
            params = {
                "bibtex": bib,
                "criteria": {},
                "reviewer_a": args["decisions"],
                "reviewer_b": original.structured_content["csv"],
            }
            reply = await client.call_tool("reconcile_reviews", params)
            self.assertFalse(reply.is_error, reply.content)
            self.assertEqual(reply.structured_content["included_bib_keys"], ["Paper"])
            for bad in (
                {"reviewer_b": ""},
                {"reviewer_a": {"W1": {"action": "include"}}},
                {"dataset": {"records": []}},
                {"bibtex": None},
            ):
                self.assertTrue(
                    (await client.call_tool("reconcile_reviews", params | bad)).is_error
                )
