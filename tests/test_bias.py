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
from papergraph.pdf import parse_pages
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "bias"
REVIEW = EXAMPLES / "screening/review.json"
PDFS = EXAMPLES / "extraction/pdfs.json"
FILES = json.loads(PDFS.read_text())
DATA = Review.model_validate_json(REVIEW.read_text())
TEXT = {
    "north.pdf": "Methods\nWe measured cooling.\f2 Results\nThe sample included\n40 nights.\nPage 1 of 2",
    "winter.pdf": "Methods\nWe measured cooling in winter.\nThe sample included 24 nights.",
    "coast.pdf": "Methods\nNo matching terms.\fReferences\nA missing data study.",
}
NORTH = {"paper_id": "local:north", "page": 2, "quote": "The sample included 40 nights."}
WINTER = {"paper_id": "local:followup", "page": 1, "quote": "The sample included 24 nights."}


def plan(*refs, **changes):
    entry = {
        "study_id": "North Ridge",
        "domain": "Selection",
        "rating": "some_concerns",
        "reason": "Uneven seasonal coverage.",
        "evidence": list(refs),
    }
    return Plan(
        outcome="Cooling", timepoint="Dawn", reviewer="Reviewer A", judgments=[entry | changes]
    )


class Worksheet(unittest.TestCase):
    def setUp(self):
        self.load = self.enterContext(
            patch("papergraph.bias.load_pdf", side_effect=lambda name: parse_pages(TEXT[name]))
        )

    def test_no_automatic_judgments(self):
        result = assess(DATA, FILES, Plan(outcome="Cooling"))
        self.assertEqual(result["studies"], ["North Ridge", "Coast"])
        self.assertEqual(result["counts"]["pending"], 10)
        self.assertTrue(all(not row["evidence"] and not row["reason"] for row in result["rows"]))
        self.assertEqual(len(result["rows"][0]["candidates"]), 2)
        for ref in result["rows"][0]["candidates"]:
            page = parse_pages(TEXT[FILES[ref["paper_id"]]])[ref["page"] - 1]
            self.assertTrue(page.text[ref["offset"] :].startswith(ref["quote"]))
        self.assertNotIn("A missing data study", result["markdown"])
        self.assertEqual(self.load.call_count, 3)

    def test_two_reports_one_judgment(self):
        out = assess(DATA, FILES, plan(NORTH, WINTER))
        self.assertEqual(out["counts"]["some_concerns"], 1)
        row = out["rows"][0]
        a, b = row["evidence"]
        self.assertEqual((a["page"], a["printed_page"], a["section"]), (2, "1", "2 Results"))
        self.assertEqual(a["quote"], "The sample included\n40 nights.")
        self.assertEqual(b["file"], "winter.pdf")
        self.assertEqual(len(list(csv.DictReader(io.StringIO(out["csv"])))), 11)
        self.assertIn("PDF p. 2", out["markdown"])
        self.assertIn("Dawn", out["svg"])

    def test_verify_passage_outside_suggestions(self):
        out = assess(DATA, FILES, plan(NORTH, domain="Confounding", rating="unclear"))
        self.assertEqual(out["rows"][1]["candidates"], [])
        self.assertEqual(out["counts"]["unclear"], 1)
        self.assertEqual(out["counts"]["pending"], 9)

    def test_reject_stale_or_misassigned_evidence(self):
        for change in (
            {"page": 1},
            {"page": 3},
            {"offset": 0},
            {"quote": "The sample included 41 nights."},
            {"quote": "The sample included 4"},
            {"paper_id": "local:coast"},
            {"paper_id": "local:old"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                assess(DATA, FILES, plan(NORTH | change))
        with self.assertRaisesRegex(ValueError, "study IDs"):
            assess(DATA, FILES, plan(NORTH, study_id="Other"))

    def test_repeat_requires_exact_offset(self):
        self.load.side_effect = None
        self.load.return_value = parse_pages("Sample. Sample.")
        ref = NORTH | {"page": 1, "quote": "Sample."}
        with self.assertRaisesRegex(ValueError, "offset"):
            assess(DATA, FILES, plan(ref))
        for offset in (0, 8):
            out = assess(DATA, FILES, plan(ref | {"offset": offset}))
            self.assertEqual(out["rows"][0]["evidence"][0]["offset"], offset)
            csv_row = next(csv.DictReader(io.StringIO(out["csv"])))
            self.assertEqual(csv_row["offset"], str(offset))

    def test_reject_invalid_judgments_and_domains(self):
        for change in (
            {"domain": "Unknown"},
            {"rating": "excellent"},
            {"evidence": []},
            {"reason": " "},
        ):
            with self.assertRaises(ValueError):
                plan(NORTH, **change)
        entry = plan(NORTH).judgments[0]
        with self.assertRaises(ValueError):
            Plan(outcome="Cooling", judgments=[entry])
        with self.assertRaises(ValueError):
            Plan(outcome="Cooling", reviewer="A", judgments=[entry, entry])
        for terms in (["-"], ["data", "Data"]):
            with self.assertRaises(ValueError):
                Plan(outcome="X", domains={"D": {"question": "Which?", "terms": terms}})

    def test_excluded_duplicate_and_unreadable_reports(self):
        for key in ("local:coast-copy", "local:model", "local:unknown"):
            with self.assertRaises(ValueError):
                assess(DATA, {key: "coast.pdf"}, Plan(outcome="X"))
        self.load.assert_not_called()
        self.load.side_effect = OSError("private path")
        out = assess(DATA, {"local:north": "north.pdf"}, Plan(outcome="X"))
        self.assertIn("outside this PDF batch", out["markdown"])
        self.assertFalse(out["reports"][0]["readable"])
        self.assertNotIn("private path", str(out))
        self.assertEqual(out["counts"]["pending"], 5)
        with self.assertRaises(ValueError):
            assess(DATA, FILES, plan(NORTH))

    def test_retracted_report_is_skipped(self):
        review = DATA.model_copy(deep=True)
        review.dataset.records[0].retracted = True
        out = assess(review, {"local:north": "north.pdf"}, Plan(outcome="X"))
        self.load.assert_not_called()
        self.assertIn("retraction flag", out["markdown"])

    def test_escaped_outputs(self):
        assessment = plan(NORTH, reason="=A1 | [link](bad) <img>")
        assessment.outcome = "@<script>&"
        result = assess(DATA, FILES, assessment)
        ET.fromstring(result["svg"])
        self.assertNotIn("<script>", result["svg"])
        self.assertNotIn("[link](bad)", result["markdown"])
        row = next(csv.DictReader(io.StringIO(result["csv"])))
        self.assertTrue(row["outcome"].startswith("'@"))
        self.assertTrue(row["reason"].startswith("'="))


class BiasTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_round_trip(self):
        args = {
            "review": json.loads(REVIEW.read_text()),
            "pdfs": FILES,
            "plan": {"outcome": "Cooling"},
        }
        with patch("papergraph.bias.load_pdf", side_effect=lambda name: parse_pages(TEXT[name])):
            async with Client(server) as client:
                first = await client.call_tool("assess_risk_of_bias", args)
                self.assertFalse(first.is_error, first.content)
                ref = first.structured_content["rows"][0]["candidates"][0]
                args["plan"] = plan(ref).model_dump(exclude_none=True)
                checked = await client.call_tool("assess_risk_of_bias", args)
                self.assertFalse(checked.is_error, checked.content)
                self.assertEqual(checked.structured_content["counts"]["some_concerns"], 1)


@unittest.skipUnless(
    shutil.which("pdflatex") and shutil.which("pdftotext"), "Needs LaTeX and Poppler"
)
class Example(unittest.TestCase):
    def test_real_pdfs_and_cli(self):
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
            for fmt, name in [
                ("markdown", "report.md"),
                ("csv", "ratings.csv"),
                ("svg", "ratings.svg"),
            ]:
                run = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "papergraph.bias_cli",
                        REVIEW,
                        PDFS,
                        DEMO / "reviewed.json",
                        "--format",
                        fmt,
                    ],
                    env={**os.environ, "PAPERGRAPH_PDF_DIR": root},
                    capture_output=True,
                    check=True,
                    text=True,
                    timeout=20,
                )
                self.assertEqual(run.stdout, (DEMO / name).read_text())
