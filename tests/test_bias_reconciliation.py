import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from papergraph.bias import Plan, assess
from papergraph.bias_reconciliation import reconcile_bias
from papergraph.pdf import parse_pages
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "bias"
REVIEW = EXAMPLES / "screening/review.json"
PDFS = EXAMPLES / "extraction/pdfs.json"
DATA = Review.model_validate_json(REVIEW.read_text())
FILES = json.loads(PDFS.read_text())
TEXT = {
    "north.pdf": "We used paired thermometers at dusk and dawn. The summer sample included\n40 nights.",
    "winter.pdf": "We used the same instruments in winter. The winter sample included 24 nights.",
    "coast.pdf": "We used hourly temperature logs from 3 sites. The final sample included 36 nights.",
}


def read_plan(name):
    return Plan.model_validate_json((DEMO / name).read_text())


def reports():
    return patch("papergraph.bias.load_pdf", side_effect=lambda name: parse_pages(TEXT[name]))


class Comparison(unittest.TestCase):
    def setUp(self):
        self.load = self.enterContext(reports())
        self.a = read_plan("reviewed.json")
        self.b = read_plan("reviewer-b.json")
        self.choices = read_plan("resolutions.json")

    def compare(self, resolutions=None):
        return reconcile_bias(DATA, FILES, self.a, self.b, resolutions)

    def test_compare_by_study_and_domain_on_one_pdf_snapshot(self):
        self.b.judgments.reverse()
        self.b.domains = dict(reversed(self.b.domains.items()))
        result = self.compare()
        self.assertEqual(self.load.call_count, len(FILES))
        self.assertEqual(
            result["counts"],
            {
                "total": 6,
                "paired": 3,
                "rating_matches": 2,
                "agreed": 1,
                "conflicts": 2,
                "resolved": 0,
                "unresolved": 2,
                "incomplete": 3,
                "pending": 5,
            },
        )
        rows = result["rows"]
        self.assertEqual(rows[0]["differences"], ["rating", "reason", "evidence"])
        self.assertEqual(rows[3]["differences"], ["reason"])
        self.assertEqual(rows[3]["rating"], "pending")
        self.assertIsNone(rows[4]["b"])
        self.assertEqual(rows[4]["status"], "incomplete")
        self.assertEqual(rows[5]["status"], "incomplete")
        self.assertEqual([j["domain"] for j in result["plan"]["judgments"]], ["Measurement"])

    def test_resolution_retains_both_opinions_and_reusable_pdf_offsets(self):
        result = self.compare(self.choices)
        self.assertEqual(result["counts"]["resolved"], 1)
        self.assertEqual(result["counts"]["unresolved"], 1)
        self.assertEqual(result["counts"]["pending"], 4)
        row = result["rows"][0]
        self.assertEqual(row["status"], "resolved")
        for key, plan in (("a", self.a), ("b", self.b), ("resolution", self.choices)):
            self.assertEqual(row[key]["reason"], plan.judgments[0].reason)
        joint = Plan.model_validate(result["plan"])
        self.assertEqual(joint.judgments[0].rating, "unclear")
        self.assertTrue(all(ref.offset is not None for j in joint.judgments for ref in j.evidence))
        self.assertEqual(assess(DATA, FILES, joint)["counts"]["pending"], 4)
        self.assertIn("2 of 6 judgments recorded", result["svg"])
        self.assertIn("PDF p. 1", result["markdown"])
        self.assertEqual(self.a, read_plan("reviewed.json"))

    def test_compare_verified_locations_not_quote_spacing_or_order(self):
        self.b.judgments[0] = self.a.judgments[0].model_copy(deep=True)
        refs = self.b.judgments[0].evidence
        refs.reverse()
        refs[1].quote = refs[1].quote.replace("40", "  40")
        refs[1].offset = TEXT["north.pdf"].index("The summer")
        self.assertEqual(self.compare()["rows"][0]["status"], "agreed")
        refs.pop()
        self.assertEqual(self.compare()["rows"][0]["differences"], ["evidence"])

    def test_identical_words_at_different_positions_need_review(self):
        self.load.side_effect = lambda name: parse_pages(TEXT[name] + " " + TEXT[name])
        for i, plan in enumerate((self.a, self.b)):
            plan.judgments = [plan.judgments[1]]
            for ref in plan.judgments[0].evidence:
                ref.offset = i * (len(TEXT[FILES[ref.paper_id]]) + 1)
        row = self.compare()["rows"][1]
        self.assertEqual(row["differences"], ["evidence"])
        self.assertEqual(row["rating"], "pending")

    def test_check_evidence_even_when_not_merged(self):
        for name, plan, index in (
            ("Reviewer A", self.a, 3),
            ("Reviewer B", self.b, 0),
            ("Resolutions", self.choices, 0),
        ):
            ref = plan.judgments[index].evidence[0]
            with (
                self.subTest(name=name),
                patch.object(ref, "page", 5),
                self.assertRaisesRegex(ValueError, name + ".*page 5"),
            ):
                self.compare(self.choices)

    def test_only_resolve_recorded_conflicts(self):
        for index in (1, 3):
            self.choices.judgments = [self.a.judgments[index]]
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "Only resolve"):
                self.compare(self.choices)

    def test_require_distinct_reviewers_and_same_protocol(self):
        for name in (None, "EXAMPLE   reviewer (fictional)"):
            with (
                patch.object(self.b, "reviewer", name),
                self.assertRaisesRegex(ValueError, "distinct"),
            ):
                self.compare()
        for plan in (self.b, self.choices):
            for field in ("outcome", "timepoint"):
                with (
                    patch.object(plan, field, "Other"),
                    self.assertRaisesRegex(ValueError, "same outcome"),
                ):
                    self.compare(self.choices)
            with (
                patch.object(plan.domains["Selection"], "question", "Different?"),
                self.assertRaisesRegex(ValueError, "domain definitions"),
            ):
                self.compare(self.choices)
        self.load.assert_not_called()

    def test_partial_batch_warns_once_and_never_adds_other_studies(self):
        for plan in (self.a, self.b):
            plan.judgments = plan.judgments[:2]
        files = {k: v for k, v in FILES.items() if k != "local:coast"}
        result = reconcile_bias(DATA, files, self.a, self.b)
        self.assertEqual(result["studies"], ["North Ridge"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("outside this PDF batch", result["markdown"])
        with self.assertRaisesRegex(ValueError, "study IDs"):
            reconcile_bias(DATA, files, self.a, read_plan("reviewer-b.json"))

    def test_escape_reviewer_text_and_csv_fields(self):
        self.b.reviewer = "@user | <img>"
        self.choices.judgments[0].reason = "=A1 | [link](url)"
        result = self.compare(self.choices)
        rows = list(csv.DictReader(io.StringIO(result["csv"])))
        self.assertEqual(len(rows), 6)
        self.assertTrue(rows[0]["b_reviewer"].startswith("'@"))
        self.assertTrue(rows[0]["resolution_reason"].startswith("'="))
        self.assertIn("local:followup p. 1 @", rows[0]["a_pages"])
        self.assertEqual(rows[0]["joint_rating"], "unclear")
        self.assertNotIn("[link](url)", result["markdown"])
        self.assertNotIn("<img>", result["markdown"])
        ET.fromstring(result["svg"])


class ReconcileTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_to_manuscript(self):
        args = {
            "review": json.loads(REVIEW.read_text()),
            "pdfs": FILES,
            "reviewer_a": json.loads((DEMO / "reviewed.json").read_text()),
            "reviewer_b": json.loads((DEMO / "reviewer-b.json").read_text()),
            "resolutions": json.loads((DEMO / "resolutions.json").read_text()),
        }
        with reports():
            async with Client(server) as client:
                reply = await client.call_tool("reconcile_risk_of_bias", args)
                self.assertFalse(reply.is_error, reply.content)
                article = await client.call_tool(
                    "draft_review_article",
                    {
                        "review": args["review"],
                        "article": json.loads((DEMO / "article.json").read_text()),
                        "analysis": json.loads((DEMO / "analysis.json").read_text()),
                        "bias_input": {"pdfs": FILES, "plan": reply.structured_content["plan"]},
                    },
                )
                self.assertFalse(article.is_error, article.content)
                result = article.structured_content
                self.assertEqual(result["risk_of_bias"], {"recorded": 2, "pending": 4, "total": 6})
                self.assertIn("Coast & Selection & Pending", result["files"]["main.tex"])
                self.assertNotIn(args["reviewer_b"]["reviewer"], result["files"]["main.tex"])


class ComparisonCLI(unittest.TestCase):
    def run_cli(self, *args, folder=None):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "papergraph.bias_cli",
                REVIEW,
                PDFS,
                DEMO / "reviewed.json",
                *args,
            ],
            env={**os.environ, "PAPERGRAPH_PDF_DIR": str(folder or "")},
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_comparison_options_require_second_plan(self):
        for args in (("--format", "plan"), ("--resolutions", DEMO / "resolutions.json")):
            run = self.run_cli(*args)
            self.assertEqual(run.returncode, 2)
            self.assertIn("--compare", run.stderr)
            self.assertFalse(run.stdout)

    @unittest.skipUnless(
        shutil.which("pdflatex") and shutil.which("pdftotext"), "Needs LaTeX and Poppler"
    )
    def test_real_pdf_comparison_and_plan_export(self):
        with tempfile.TemporaryDirectory() as root:
            for source in PDFS.parent.glob("*.tex"):
                subprocess.run(
                    [
                        "pdflatex",
                        "-no-shell-escape",
                        "-halt-on-error",
                        "-interaction=batchmode",
                        source,
                    ],
                    cwd=root,
                    capture_output=True,
                    check=True,
                    timeout=20,
                )
            args = (
                "--compare",
                DEMO / "reviewer-b.json",
                "--resolutions",
                DEMO / "resolutions.json",
            )
            report = self.run_cli(*args, folder=root)
            self.assertEqual(report.returncode, 0, report.stderr)
            self.assertEqual(report.stdout, (DEMO / "comparison.md").read_text())
            joint = self.run_cli(*args, "--format", "plan", folder=root)
            self.assertEqual(joint.returncode, 0, joint.stderr)
            self.assertIn("4 judgments still pending", joint.stderr)
            self.assertEqual(len(Plan.model_validate_json(joint.stdout).judgments), 2)
