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
from xml.etree import ElementTree

from mcp import Client

from papergraph.article_bias import read_bias
from papergraph.bias_reconciliation import reconcile_bias
from papergraph.bias_sensitivity import BiasRule, Comparison, compare, sensitivity
from papergraph.extraction import export
from papergraph.meta_analysis import Analysis, fit
from papergraph.pdf import parse_pages
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "sensitivity"
REVIEW = EXAMPLES / "article/review.json"
ANALYSIS = EXAMPLES / "meta/analysis.json"
RULE = DEMO / "rule.json"


def batches():
    return [read_bias([DEMO / f"pdfs-{s}.json", DEMO / f"plan-{s}.json"]) for s in ("a", "b")]


def mock_pdfs():
    texts = {}
    for batch in batches():
        for entry in batch.plan.judgments:
            ref = entry.evidence[0]
            texts[batch.pdfs[ref.paper_id]] = "Methods\n" + ref.quote
    return patch("papergraph.bias.load_pdf", side_effect=lambda name: parse_pages(texts[name]))


def audit(result):
    return list(csv.DictReader(io.StringIO(result["csv"])))


class Sensitivity(unittest.TestCase):
    def setUp(self):
        self.analysis = Analysis.model_validate_json(ANALYSIS.read_text())
        self.review = Review.model_validate_json(REVIEW.read_text())
        self.rule = BiasRule.model_validate_json(RULE.read_text())
        self.batches = batches()
        self.load = self.enterContext(mock_pdfs())

    def run_check(self):
        return sensitivity(self.analysis, self.review, self.rule, self.batches)

    def test_full_and_restricted_fits_match_separate_runs(self):
        self.batches.reverse()
        decisions = self.review.model_dump()
        for model in ("fixed", "random"):
            self.analysis.model = model
            result = self.run_check()
            self.assertEqual(result["status"], "computed")
            self.assertEqual(result["matched_studies"], ["Cedar Point", "East Marsh"])
            self.assertEqual(result["baseline"], fit(self.analysis)[0])
            subset = self.analysis.model_copy(deep=True)
            del subset.studies[4], subset.studies[2]
            expected, _ = fit(subset)
            for key in ("studies", "k", "pooled", "heterogeneity"):
                self.assertEqual(result["refit"][key], expected[key])
            self.assertAlmostEqual(
                result["change"],
                expected["pooled"]["estimate"] - result["baseline"]["pooled"]["estimate"],
            )
            self.assertIn("Few studies remain", result["markdown"])
            self.assertNotIn("Cedar Point", result["svg"])
            ElementTree.fromstring(result["svg"])
        self.assertEqual(result["refit"]["heterogeneity"]["tau2"], 0)
        self.assertEqual(self.load.call_count, 12)
        self.assertEqual(self.review.model_dump(), decisions)

    def test_multiple_matches_omit_a_study_once(self):
        self.rule.domains.append("Selection")
        self.rule.omit_ratings.append("unclear")
        for batch in self.batches:
            for entry in batch.plan.judgments.copy():
                rating = "unclear" if entry.study_id in {"Cedar Point", "Fir Lake"} else "low"
                batch.plan.judgments.append(
                    entry.model_copy(update={"domain": "Selection", "rating": rating})
                )
        result = self.run_check()
        self.assertEqual(result["matched_studies"], ["Cedar Point", "East Marsh", "Fir Lake"])
        self.assertEqual(result["refit"]["k"], 3)
        self.assertEqual(len(result["rows"]), 12)
        fir = [r for r in audit(result) if r["study_id"] == "Fir Lake"]
        self.assertEqual([r["matches_rule"] for r in fir], ["False", "True"])
        self.assertTrue(
            all(r["study_action"] == "omitted" and not r["refit_weight_percent"] for r in fir)
        )

        self.rule.min_domains = 2
        result = self.run_check()
        self.assertEqual(result["matched_studies"], ["Cedar Point"])
        self.assertEqual(result["refit"]["k"], 5)
        self.assertIn("at least 2 selected domains", result["markdown"])
        for row in audit(result):
            self.assertEqual(row["min_domains"], "2")
            if row["study_id"] == "Fir Lake":
                self.assertEqual(row["matching_domains"], "1")
                self.assertEqual(row["study_action"], "retained")
        self.batches.pop()
        self.assertEqual(self.run_check()["status"], "skipped")

    def test_compare_checks_each_pdf_once_and_matches_independent_fits(self):
        plan = Comparison.model_validate_json((DEMO / "scenarios.json").read_text())
        result = compare(self.analysis, self.review, plan, self.batches)
        self.assertEqual(self.load.call_count, 6)
        self.assertEqual(len(result["evidence"]), 6)
        for scenario, item in zip(plan.scenarios, result["scenarios"], strict=True):
            self.rule = BiasRule(**scenario.model_dump(exclude={"name"}))
            single = self.run_check()
            self.assertEqual(result["baseline"], single["baseline"])
            for key in ("refit", "matched_studies", "change", "reason", "status", "warnings"):
                self.assertEqual(item[key], single[key])
        self.assertEqual([r["k"] for r in audit(result)], ["6", "4", "3", ""])
        self.assertIn("No study", audit(result)[-1]["reason"])

    def test_pending_only_skips_affected_scenario(self):
        plan = Comparison.model_validate_json((DEMO / "scenarios.json").read_text())
        plan.scenarios[0].name = "=A1 | [test]"
        plan.scenarios[1].domains = ["Selection"]
        result = compare(self.analysis, self.review, plan, self.batches)
        self.assertEqual(result["scenarios"][0]["status"], "computed")
        self.assertEqual(result["scenarios"][1]["pending"], 6)
        self.assertIn("6 pending", result["markdown"])
        self.assertNotIn("[test]", result["markdown"])
        self.assertTrue(audit(result)[1]["scenario"].startswith("'="))

    def test_scenario_names_and_limits(self):
        rule = self.rule.model_dump(exclude={"report_ids"})
        for names in (["one"], ["Main", "two"], ["One", " one "], list(map(str, range(11)))):
            with self.subTest(names=names), self.assertRaises(ValueError):
                Comparison(scenarios=[dict(rule, name=name) for name in names])

    def test_threshold_bounds(self):
        for value in (0, 2, True, 1.5, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                BiasRule(domains=["Measurement"], omit_ratings=["high"], min_domains=value)

    def test_pending_joint_plan_or_absent_batch_blocks_refit(self):
        a = self.batches[0]
        other = a.plan.model_copy(deep=True)
        other.reviewer = "Second reviewer"
        other.judgments[0].reason = "Different interpretation"
        comparison = reconcile_bias(self.review, a.pdfs, a.plan, other)
        a.plan = a.plan.model_validate(comparison["plan"])
        self.batches.pop()
        result = self.run_check()
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["pending"], 4)
        self.assertEqual(result["baseline"]["k"], 6)
        self.assertEqual(result["rows"][0]["rating"], "pending")
        self.assertIsNone(result["rows"][0]["matches_rule"])
        self.assertIn("4 pending", result["reason"])
        for key in ("svg", "refit", "change"):
            self.assertIsNone(result[key])
        self.assertTrue(all(r["study_action"] == "no_refit" for r in audit(result)))

    def test_skip_no_match_or_too_few_remaining(self):
        for ratings, reason in [(["unclear"], "No study"), (["low", "high"], "Fewer than two")]:
            self.rule.omit_ratings = ratings
            result = self.run_check()
            self.assertEqual(result["status"], "skipped")
            self.assertIn(reason, result["reason"])
            self.assertIsNone(result["refit"])
            self.assertEqual(result["pending"], 0)

    def test_rule_requires_known_domains_and_ratings(self):
        for domains, ratings in [
            ([], ["high"]),
            (["Measurement"], []),
            (["Measurement"], ["pending"]),
            (["Selection"] * 2, ["high"]),
            (["Selection"], ["high"] * 2),
        ]:
            with self.subTest(domains=domains, ratings=ratings), self.assertRaises(ValueError):
                BiasRule(domains=domains, omit_ratings=ratings)
        self.rule.domains = ["Other"]
        with self.assertRaisesRegex(ValueError, "Choose domains"):
            self.run_check()
        self.load.assert_not_called()

    def test_reject_protocol_mismatch_and_stale_passages(self):
        plan = self.batches[1].plan
        for attr in ("timepoint", "outcome"):
            with (
                patch.object(plan, attr, "Other"),
                self.assertRaisesRegex(ValueError, "outcome and timepoint"),
            ):
                self.run_check()
        with (
            patch.object(plan.domains["Measurement"], "question", "Other?"),
            self.assertRaisesRegex(ValueError, "domain definitions"),
        ):
            self.run_check()
        for entry in plan.judgments:
            with (
                patch.object(entry.evidence[0], "page", 2),
                self.assertRaisesRegex(ValueError, "page 2"),
            ):
                self.run_check()

    def test_batch_and_review_integrity(self):
        a, b = self.batches
        with patch.object(self, "batches", [a, a]), self.assertRaisesRegex(ValueError, "each PDF"):
            self.run_check()
        with (
            patch.object(b, "pdfs", {"local:AlderValley": "report-5.pdf"}),
            self.assertRaisesRegex(ValueError, "each study in one"),
        ):
            self.run_check()
        with patch.object(self, "batches", [a] * 21), self.assertRaisesRegex(ValueError, "1 to 20"):
            self.run_check()
        with (
            patch.object(self.review.dataset.records[0], "retracted", True),
            self.assertRaisesRegex(ValueError, "retraction"),
        ):
            self.run_check()
        self.review.decisions.pop("local:missing")
        with self.assertRaisesRegex(ValueError, "Complete screening"):
            self.run_check()

    def test_csv_provenance_and_inferred_timepoint(self):
        batch = self.batches[0]
        rows = []
        for entry in batch.plan.judgments:
            key = entry.evidence[0].paper_id
            for name, value in [("n", 20), ("mean", len(rows) + 1), ("sd", 1)]:
                rows.append(
                    {
                        "row": len(rows) + 1,
                        "paper_id": key,
                        "file": batch.pdfs[key],
                        "page": 1,
                        "study_id": entry.study_id,
                        "decision": "accept",
                        "outcome": "Nightly cooling",
                        "timepoint": "Summer",
                        "field": "sample_size" if name == "n" else "statistic",
                        "measure": name,
                        "value": str(value),
                        "operator": "=",
                        "unit": "nights" if name == "n" else "K",
                    }
                )
        analysis = Analysis(outcome="Nightly cooling", model="fixed", measure="mean", unit="K")
        result = sensitivity(analysis, self.review, self.rule, [batch], export(rows))
        self.assertEqual(result["baseline"]["timepoint"], "Summer")
        self.assertEqual(result["refit"]["pooled"]["estimate"], 2.5)
        self.assertEqual(result["refit"]["studies"][0]["source"]["file"], "report-1.pdf")
        batch.pdfs["local:AlderValley"] = "different.pdf"
        with self.assertRaisesRegex(ValueError, "same PDF"):
            sensitivity(analysis, self.review, self.rule, [batch], export(rows))

    def test_choose_one_report_per_study(self):
        duplicate = self.review.dataset.records[0].model_copy(update={"paper_id": "local:second"})
        self.review.dataset.records.append(duplicate)
        self.review.decisions["local:second"] = self.review.decisions["local:AlderValley"]
        with self.assertRaisesRegex(ValueError, "Choose the report"):
            self.run_check()
        self.rule.report_ids = {"Alder Valley": "local:second"}
        with self.assertRaisesRegex(ValueError, "report selected"):
            self.run_check()
        self.rule.report_ids = {"Alder Valley": "local:AlderValley"}
        self.assertEqual(self.run_check()["status"], "computed")

    def test_escape_outputs_and_reject_unreadable_report(self):
        self.batches[0].plan.judgments[0].reason = "=A1"
        self.analysis.outcome = "<img> | [link](text)"
        for batch in self.batches:
            batch.plan.outcome = self.analysis.outcome
        result = self.run_check()
        self.assertEqual(audit(result)[0]["reason"], "'=A1")
        self.assertNotIn("<img>", result["svg"])
        self.assertNotIn("[link](text)", result["markdown"])
        self.load.side_effect = OSError("private path")
        with self.assertRaisesRegex(ValueError, "Could not open the PDF") as exc:
            self.run_check()
        self.assertNotIn("private path", str(exc.exception))


class SensitivityTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        args = {
            "analysis": json.loads(ANALYSIS.read_text()),
            "review": json.loads(REVIEW.read_text()),
            "rule": json.loads(RULE.read_text()),
            "assessments": [batch.model_dump(exclude_none=True) for batch in batches()],
        }
        with mock_pdfs():
            async with Client(server) as client:
                reply = await client.call_tool("bias_sensitivity", args)
                self.assertFalse(reply.is_error, reply.content)
                self.assertEqual(reply.structured_content["refit"]["k"], 4)
                comparison = json.loads((DEMO / "scenarios.json").read_text())
                multi = {k: v for k, v in args.items() if k != "rule"}
                reply = await client.call_tool(
                    "compare_bias_scenarios", dict(multi, comparison=comparison)
                )
                self.assertFalse(reply.is_error, reply.content)
                self.assertEqual(reply.structured_content["scenarios"][1]["refit"]["k"], 3)
                args["assessments"].pop()
                reply = await client.call_tool("bias_sensitivity", args)
                self.assertEqual(reply.structured_content["status"], "skipped")
                args["rule"]["omit_ratings"] = ["pending"]
                reply = await client.call_tool("bias_sensitivity", args)
                self.assertTrue(reply.is_error)


class SensitivityCLI(unittest.TestCase):
    def run_cli(self, *args, folder=""):
        return subprocess.run(
            [sys.executable, "-m", "papergraph.meta_cli", ANALYSIS, *args],
            env={**os.environ, "PAPERGRAPH_PDF_DIR": folder},
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_cli_modes(self):
        mode = ("--bias-sensitivity", REVIEW, RULE)
        batch = ("--bias", DEMO / "pdfs-a.json", DEMO / "plan-a.json")
        for args in (mode, batch, (*mode, *batch, "--diagnostics")):
            run = self.run_cli(*args)
            self.assertEqual(run.returncode, 2)
            self.assertFalse(run.stdout)

    @unittest.skipUnless(
        all(shutil.which(p) for p in ("pdflatex", "pdftotext", "pdfseparate")),
        "Needs TeX and Poppler",
    )
    def test_six_pdf_example(self):
        with tempfile.TemporaryDirectory() as folder:
            for cmd in [
                [
                    "pdflatex",
                    "-no-shell-escape",
                    "-halt-on-error",
                    "-interaction=batchmode",
                    DEMO / "reports.tex",
                ],
                ["pdfseparate", "reports.pdf", "report-%d.pdf"],
            ]:
                subprocess.run(cmd, cwd=folder, capture_output=True, check=True, timeout=20)
            first = (
                "--bias-sensitivity",
                REVIEW,
                RULE,
                "--bias",
                DEMO / "pdfs-a.json",
                DEMO / "plan-a.json",
            )
            run = self.run_cli(*first, "--format", "svg", folder=folder)
            self.assertEqual(run.returncode, 1)
            self.assertFalse(run.stdout)
            self.assertIn("3 pending", run.stderr)
            both = (*first, "--bias", DEMO / "pdfs-b.json", DEMO / "plan-b.json")
            for fmt, file in [("markdown", "report.md"), ("csv", "audit.csv")]:
                run = self.run_cli(*both, "--format", fmt, folder=folder)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout, (DEMO / file).read_text())
            multi = ("--compare-bias", REVIEW, DEMO / "scenarios.json", *both[3:])
            run = self.run_cli(*multi, folder=folder)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout, (DEMO / "comparison.md").read_text())
            self.assertEqual(self.run_cli(*multi, "--format", "svg").returncode, 2)
