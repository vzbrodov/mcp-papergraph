import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from papergraph.extraction import Request, extract, inspect, statistics
from papergraph.pdf import load_pdf, parse_pages
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
REVIEW = EXAMPLES / "screening" / "review.json"
FOLDER = EXAMPLES / "extraction"
DEMO = Review.model_validate_json(REVIEW.read_text())
PDFS = json.loads((FOLDER / "pdfs.json").read_text())
PAGES = parse_pages(
    "Methods\nWe fitted a model to a sample of 40 stars.\n\nThe subset had n = 15."
    "\f2 Results\nFor nightly\ncooling, the mean was −0.25 K (SD = 0.10 K, 95% CI [−0.4, −0.1]). "
    "We observed cloud cover (p < .05).\nPage 1 of 2"
    "\fReferences\nAnother group reported mean = 999 K."
)


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


def edit(text, changes):
    rows = table(text)
    for index, change in changes.items():
        rows[index].update(change)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(reversed(rows))
    return "\ufeff" + out.getvalue()


class Extraction(unittest.TestCase):
    def test_page_and_offset_round_trip(self):
        rows, warnings = inspect(PAGES, [])
        self.assertEqual(warnings, [])
        for row in rows:
            page = PAGES[row["page"] - 1]
            self.assertTrue(page.text[row["offset"] :].startswith(row["excerpt"]))
            self.assertNotIn("999", row["excerpt"])
        samples = [(r["value"], r["unit"]) for r in rows if r["field"] == "sample_size"]
        self.assertEqual(samples, [("40", "stars"), ("15", "")])
        self.assertEqual(rows[0]["field"], "method")
        measures = {r["measure"]: r for r in rows if "measure" in r}
        mean = measures["mean"]
        self.assertEqual(
            (mean["page"], mean["printed_page"], mean["section"]), (2, "1", "2 Results")
        )
        self.assertEqual((mean["value"], mean["unit"]), ("-0.25", "K"))
        self.assertEqual(measures["sd"]["value"], "0.10")
        self.assertEqual((measures["p"]["operator"], measures["p"]["value"]), ("<", ".05"))
        ci = measures["confidence interval"]
        self.assertEqual((ci["level_percent"], ci["lower"], ci["upper"]), ("95", "-0.4", "-0.1"))

    def test_outcome_is_sentence_local(self):
        rows, warnings = inspect(PAGES, ["Nightly-cooling", "missing phrase"])
        self.assertIn("missing phrase", warnings[0])
        self.assertTrue(any(r["field"] == "method" for r in rows))
        self.assertTrue(any(r["field"] == "sample_size" for r in rows))
        self.assertEqual(
            [r["measure"] for r in rows if "measure" in r], ["mean", "sd", "confidence interval"]
        )
        self.assertEqual(rows[-1]["mentions"], ["Nightly-cooling"])

    def test_measures_and_thresholds(self):
        items = list(statistics("RR = 1.30 (90% CI 1.1 to 1.5), p ≤ 1.5e−3, median: 75%."))
        self.assertEqual([r.get("value") for r in items], ["1.30", "1.5e-3", "75", None])
        self.assertEqual(items[1]["operator"], "≤")
        self.assertEqual(items[2]["unit"], "%")
        self.assertEqual(items[-1]["upper"], "1.5")
        self.assertEqual(list(statistics("Published in 2020 or 2021. Figure 3, page 44.")), [])
        for value in ("1,234", "0,23", "3/4", "2–4", "2 × 10", "1e"):
            with self.subTest(value=value):
                self.assertEqual(list(statistics("mean = " + value)), [])

    def test_sample_sizes_do_not_consume_fragments(self):
        pages = parse_pages("n=1.5, n=50%, n=1,234, 3.2 nights, 8–10 stars, N=42 observations.")
        rows, _ = inspect(pages, [])
        self.assertEqual([(r["value"], r["unit"]) for r in rows], [("42", "observations")])

    def test_headers_footers_and_limits(self):
        pages = parse_pages("Results\n" + "Found mean = 3. " * 23 + "\n\n" + "x" * 610 + "\n 1")
        rows, warnings = inspect(pages, [])
        self.assertEqual(sum(r["field"] == "statistic" for r in rows), 20)
        self.assertEqual(sum(r["field"] == "result" for r in rows), 6)
        self.assertEqual(len(warnings), 3)
        self.assertFalse(inspect(parse_pages("Results\nOne result.\n\n1"), [])[0][1:])

    def test_request_validation(self):
        for files in (
            {},
            {"W1": "a.pdf", "w1": "b.pdf"},
            {"W1": "a.pdf", "W2": "a.pdf"},
            {"bad": "a.pdf"},
            {f"W{i}": f"{i}.pdf" for i in range(6)},
        ):
            with self.assertRaises(ValueError):
                Request(pdfs=files)
        for names in (["ice", "Ice!"], [" "], ["---"], [str(i) for i in range(9)]):
            with self.assertRaises(ValueError):
                Request(pdfs=PDFS, outcomes=names)

    def test_review_filter_runs_before_file_access(self):
        with patch("papergraph.extraction.load_pdf") as load:
            for key in ("local:lake", "local:coast-copy", "local:new"):
                with self.assertRaisesRegex(ValueError, "included"):
                    extract(Request(pdfs={key: "test.pdf"}, review=DEMO))
            load.assert_not_called()
            modified = DEMO.model_copy(deep=True)
            modified.dataset.records[1].retracted = True
            del modified.decisions["local:lake"]
            output = extract(Request(pdfs={"local:north": "n.pdf"}, review=modified))
            self.assertIn("Retraction flag", output["markdown"])
            self.assertIn("still in progress", output["markdown"])
            self.assertIn("2 included reports", output["markdown"])
            load.assert_not_called()

    def test_shared_studies_and_partial_failure(self):
        with patch(
            "papergraph.extraction.load_pdf", side_effect=[PAGES, PAGES, OSError("private")]
        ):
            result = extract(Request(pdfs=PDFS, review=DEMO))
        self.assertEqual({r["study_id"] for r in result["rows"]}, {"North Ridge"})
        self.assertEqual({r["paper_id"] for r in result["rows"]}, {"local:north", "local:followup"})
        self.assertIn("Could not open", result["markdown"])
        self.assertNotIn("private", result["markdown"])
        self.assertEqual(table(result["accepted_csv"]), [])
        self.assertEqual(result["counts"]["pending"], len(result["rows"]))

    def test_reviewed_csv_and_stale_data(self):
        request = Request(pdfs={"https://doi.org/10.1234/X": "a.pdf"})
        with patch("papergraph.extraction.load_pdf", return_value=PAGES) as load:
            original = extract(request)["csv"]
            checked = edit(
                original,
                {
                    1: {
                        "decision": "accept",
                        "outcome": "Size",
                        "group": "A",
                        "timepoint": "Day 1",
                        "note": "=SUM(A1:A2)",
                    },
                    0: {"decision": "reject"},
                },
            )
            report = extract(request, checked)
            self.assertEqual(report["counts"]["reject"], 1)
            (accepted,) = table(report["accepted_csv"])
            self.assertEqual(accepted["paper_id"], "10.1234/x")
            self.assertEqual(accepted["value"], "40")
            self.assertEqual(accepted["note"], "'=SUM(A1:A2)")
            self.assertEqual(accepted["group"], "A")
            self.assertEqual(accepted["timepoint"], "Day 1")
            self.assertEqual(
                extract(request, report["csv"])["accepted_csv"], report["accepted_csv"]
            )
            header, *rows = original.splitlines()
            for bad in (
                original.replace("offset", "index"),
                original.replace("40", "41"),
                original.replace("pending", "maybe"),
                original + rows[0],
                "\n".join([header, *rows[1:]]),
                original.rstrip() + ",extra",
                original.rstrip()[:-1],
                original + '"',
                edit(original, {0: {"note": "a" * 301}}),
            ):
                with self.assertRaises(ValueError):
                    extract(request, bad)
            load.return_value = parse_pages("Methods\nChanged study.")
            with self.assertRaises(ValueError):
                extract(request, checked)

    def test_spreadsheet_and_markdown_text(self):
        with patch(
            "papergraph.extraction.load_pdf",
            return_value=parse_pages("Results\n=1+2 | <script> [click](x) mean = -4."),
        ):
            report = extract(Request(pdfs={"W1": "@file.pdf"}))
        row = table(report["csv"])[-1]
        self.assertEqual(row["value"], "-4")
        self.assertEqual(row["operator"], "=")
        self.assertTrue(row["file"].startswith("'"))
        self.assertTrue(row["excerpt"].startswith("'"))
        self.assertNotIn("<script>", report["markdown"])
        self.assertNotIn("[click](x)", report["markdown"])

    def test_no_match_is_visible(self):
        with patch("papergraph.extraction.load_pdf", return_value=parse_pages("Nothing here.")):
            report = extract(Request(pdfs={"W1": "a.pdf"}))
        self.assertIn("No matching data", report["markdown"])
        self.assertEqual(table(report["csv"]), [])


class ExtractionTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_and_review_checks(self):
        params = {
            "pdfs": {"local:north": "file.pdf"},
            "review": json.loads(REVIEW.read_text()),
            "outcomes": ["nightly cooling"],
        }
        with patch("papergraph.extraction.load_pdf", return_value=PAGES):
            async with Client(server) as client:
                reply = await client.call_tool("extract_study_data", params)
                self.assertFalse(reply.is_error, reply.content)
                data = reply.structured_content
                self.assertEqual(data["papers"][0]["study_id"], "North Ridge")
                checked = edit(data["csv"], {0: {"decision": "accept"}})
                out = await client.call_tool(
                    "extract_study_data", params | {"checked_csv": checked}
                )
                self.assertFalse(out.is_error, out.content)
                self.assertEqual(len(table(out.structured_content["accepted_csv"])), 1)
                for bad in (
                    {"pdfs": {"local:model": "a.pdf"}},
                    {"outcomes": ["..."]},
                    {"pdfs": {}},
                ):
                    self.assertTrue(
                        (await client.call_tool("extract_study_data", params | bad)).is_error
                    )


@unittest.skipUnless(
    shutil.which("pdflatex") and shutil.which("pdftotext"), "Needs LaTeX and Poppler"
)
class Example(unittest.TestCase):
    def test_real_pdf_cli(self):
        with tempfile.TemporaryDirectory() as root:
            self.enterContext(patch.dict(os.environ, PAPERGRAPH_PDF_DIR=root))
            for source in FOLDER.glob("*.tex"):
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
                    timeout=15,
                )
            cmd = [
                sys.executable,
                "-m",
                "papergraph.extract_cli",
                FOLDER / "pdfs.json",
                "--review",
                REVIEW,
            ]

            def run(*args, check=True):
                return subprocess.run(
                    [*cmd, *args], capture_output=True, check=check, text=True, timeout=15
                )

            result = json.loads(run("--format", "json").stdout)
            self.assertEqual({r["study_id"] for r in result["rows"]}, {"North Ridge", "Coast"})
            means = [r for r in result["rows"] if r.get("measure") == "mean"]
            self.assertEqual([r["value"] for r in means], ["3.2", "4.1", "2.8"])
            self.assertEqual(means[0]["page"], 2)
            pages = {name: load_pdf(name) for name in PDFS.values()}
            for row in result["rows"]:
                page = pages[row["file"]][row["page"] - 1]
                self.assertTrue(page.text[row["offset"] :].startswith(row["excerpt"]))
            sheet = Path(root) / "checked.csv"
            sheet.write_text(edit(result["csv"], {means[0]["row"] - 1: {"decision": "accept"}}))
            accepted = run("--checked", sheet, "--format", "accepted")
            self.assertEqual(table(accepted.stdout)[0]["value"], "3.2")
            self.assertEqual(run("--format", "accepted", check=False).returncode, 2)
            self.assertEqual(
                run("--checked", sheet, "--outcome", "absent", check=False).returncode, 1
            )
