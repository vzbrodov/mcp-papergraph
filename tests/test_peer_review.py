import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client

from papergraph.article import Article, draft
from papergraph.extraction import export
from papergraph.meta_analysis import Analysis, analyze
from papergraph.peer_review import assess
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "article"
TEX = (DEMO / "main.tex").read_text()
BIB = (DEMO / "references.bib").read_text()
PLAN = EXAMPLES / "meta" / "analysis.json"
ARTICLE = Article.model_validate_json((DEMO / "article.json").read_text())


def codes(report):
    return {row["code"] for row in report["findings"]}


def review_for(names):
    records = [
        {"paper_id": f"W{i}", "source": "Example", "title": name} for i, name in enumerate(names, 1)
    ]
    choices = {r["paper_id"]: {"action": "include", "study_id": r["title"]} for r in records}
    return Review(dataset={"records": records}, criteria={}, decisions=choices)


class PeerReview(unittest.TestCase):
    def setUp(self):
        self.review = Review.model_validate_json((DEMO / "review.json").read_text())
        self.plan = Analysis.model_validate_json(PLAN.read_text())

    def run_review(self, text=TEX, refs=BIB):
        return assess(text, self.review, self.plan, refs, ARTICLE)

    def test_example(self):
        result = self.run_review()
        self.assertEqual(result["summary"], {"fix": 0, "review": 1, "unchecked": 0})
        self.assertEqual(codes(result), {"search_log"})
        self.assertEqual(result["refit"]["pooled"], analyze(self.plan)["pooled"])
        self.assertEqual(len(result["checks"]), 11)
        self.assertEqual(len(result["blocks"]), 5)
        self.assertTrue(all(r["status"] == "match" for r in result["checks"] + result["blocks"]))
        self.assertEqual(result["markdown"] + "\n", (DEMO / "peer-review.md").read_text())

    def test_map_keeps_line_numbers_and_excludes_headers(self):
        report = self.run_review()
        mapped = {row["item"]: row for row in report["prisma"]}
        self.assertEqual(len(mapped), 42)
        self.assertEqual(mapped["1"]["status"], "not_located")
        self.assertEqual(mapped["6"]["status"], "not_located")
        self.assertIn("The synthesis", TEX.splitlines()[mapped["20b"]["line"] - 1])
        text = TEX.replace("Cloud cover and overnight cooling", "A systematic review")
        text = text.replace(
            r"\end{document}", "This review was not registered.\n" + r"\end{document}"
        )
        mapped = {row["item"]: row for row in self.run_review(text)["prisma"]}
        self.assertEqual(mapped["1"]["status"], "candidate")
        self.assertEqual(mapped["24a"]["status"], "candidate")
        self.assertIsNone(mapped["25"]["line"])

    def test_comments_verbatim_and_after_end(self):
        extra = "The pooled estimate was 99. This proves causation. Funding."
        text = (
            TEX.replace(
                r"\section{Background}",
                "% " + extra + "\n" + r"\begin{verbatim}" + extra + r"\end{verbatim}",
            )
            + extra
        )
        result = self.run_review(text)
        self.assertEqual(codes(result), {"search_log"})
        self.assertIsNone(next(r for r in result["prisma"] if r["item"] == "25")["line"])

    def test_numbers_and_locations(self):
        for before, after, label in [
            ("10 records", "18 records", "Selection counts"),
            ("synthesis of 6", "synthesis of 8", "Synthesis size and estimate"),
            (r"was \(-0.4887", r"was \(0.4887", "Pooled estimate"),
            ("-0.1974", "-0.2197", "Pooled 95% interval"),
            ("Q(5)", "Q(4)", "Cochran Q and degrees of freedom"),
            ("0.01574", "0.1574", "Q p-value"),
            ("0.08431", "0.8", "Between-study variance"),
            ("64.2", "15.0", "I² (%)"),
            ("-0.5792", "0.5792", "Leave-one-out range"),
            ("0 of 6 refits", "1 of 6 refits", "Sign reversals and refits"),
        ]:
            with self.subTest(label):
                changed = TEX.replace(before, after, 1)
                result = self.run_review(changed)
                failures = [r for r in result["checks"] if r["status"] == "different"]
                self.assertEqual([r["name"] for r in failures], [label])
                self.assertIn(after, changed.splitlines()[failures[0]["line"] - 1])
                self.assertEqual(result["summary"]["fix"], 1)

    def test_rounding_and_multiple_mentions(self):
        for number in ["-0.49", r"-4.887\times 10^{-1}", "−0.48872"]:
            result = self.run_review(TEX.replace("-0.4887", number, 2))
            self.assertEqual(codes(result), {"search_log"})
        changed = TEX.replace(r"\section{Background}", "The pooled estimate was 2.23 K.")
        self.assertEqual(self.run_review(changed)["summary"]["fix"], 1)
        self.assertIn(
            "unparsed_statistics",
            codes(self.run_review(TEX.replace("pooled estimate was", "effect amounted to"))),
        )

    def test_changed_tables_plots_and_methods(self):
        changed = TEX.replace("17.24", "19.99").replace("6.51887", "1.75000")
        changed = changed.replace("random-effects model", "fixed-effect model").replace(
            "Cloudy minus Clear", "Clear minus Cloudy"
        )
        changed = changed.replace(" K. Between-study", " metres. Between-study")
        result = self.run_review(changed)
        self.assertIn("study_weight", codes(result))
        self.assertTrue(
            {"methods_changed", "wrong_model", "reversed_groups", "unit_changed"} <= codes(result)
        )
        self.assertEqual(
            [row["name"] for row in result["blocks"] if row["status"] == "changed"],
            ["Study table", "Funnel plot"],
        )
        self.assertIn(
            "block_structure",
            codes(self.run_review(TEX.replace("tikzpicture", "externalfigure", 2))),
        )

    def test_conclusion_signals(self):
        sentence = "This proves causation. We found no publication bias. Egger's regression showed asymmetry. This proves equivalence."
        result = self.run_review(TEX.replace("All six refits", sentence + " All six refits"))
        self.assertTrue(
            {"causal_claim", "bias_claim", "null_claim", "egger_claim"} <= codes(result)
        )
        self.assertEqual(result["summary"]["fix"], 0)
        negative = TEX.replace("All six refits", "This does not prove causation. All six refits")
        self.assertNotIn("causal_claim", codes(self.run_review(negative)))

    def test_review_links_and_retractions(self):
        self.review.dataset.records[0].retracted = True
        self.review.decisions.pop("local:missing")
        self.review.decisions.pop("local:FirLake")
        result = self.run_review()
        self.assertTrue(
            {"incomplete_selection", "study_link", "retracted", "unlinked_analysis"}
            <= codes(result)
        )
        self.assertIsNone(result["study_reports"])
        self.assertFalse(result["blocks"])

    def test_references(self):
        self.assertIn("no_bibliography", codes(self.run_review(refs=None)))
        self.assertIn(
            "report_id",
            codes(self.run_review(refs=BIB.replace("local:FirLake", "local:unrelated"))),
        )
        result = self.run_review(TEX.replace(r"\cite{Report1}", r"\cite{Missing}"), BIB + BIB)
        self.assertTrue({"missing_keys", "duplicate_keys", "unused_keys"} <= codes(result))

    def test_fictional_disclosure_and_inputs(self):
        result = self.run_review(r"\input{main}")
        self.assertTrue(
            {"external_files", "fictional_label", "unparsed_statistics"} <= codes(result)
        )
        with self.assertRaisesRegex(ValueError, "document body"):
            self.run_review("% Nothing here")

    def test_egger_recalculated(self):
        plan = Analysis.model_validate_json((EXAMPLES / "meta" / "twelve.json").read_text())
        review = review_for([s.study_id for s in plan.studies])
        text = draft(ARTICLE, review, plan)["files"]["main.tex"]
        result = assess(text, review, plan)
        self.assertTrue(all(row["status"] == "match" for row in result["checks"]), result["checks"])
        result = assess(text.replace("0.01496", "0.95").replace("-2.933", "2.933"), review, plan)
        self.assertEqual(result["summary"]["fix"], 2)

    def test_small_probabilities_and_scientific_notation(self):
        plan = Analysis(
            outcome="Rate",
            unit="K",
            model="fixed",
            measure="estimate",
            studies=[
                {"study_id": name, "estimate": v, "se": 1e-8}
                for name, v in [("A", 0.000002), ("B", 0.000003)]
            ],
        )
        review = review_for(["A", "B"])
        text = draft(ARTICLE, review, plan)["files"]["main.tex"]
        self.assertIn(r"p<10^{-12}", text)
        result = assess(text, review, plan)
        self.assertTrue(all(row["status"] == "match" for row in result["checks"]), result["checks"])
        changed = TEX.replace("p=0.01574", r"p<10^{-12}")
        self.assertEqual(self.run_review(changed)["summary"]["fix"], 1)

    def test_search_limits_and_direction(self):
        data = self.review.model_dump()
        data["dataset"]["search"] = {
            "query": "cooling",
            "searched_at": "2026-01-01T00:00:00Z",
            "sources": ["arxiv", "openalex"],
            "per_source": 6,
            "at_limit": ["arxiv"],
            "errors": {"openalex": "internal details"},
        }
        self.review = Review(**data)
        text = TEX.replace("All six refits", "The pooled effect was positive. All six refits")
        result = self.run_review(text)
        self.assertTrue(
            {"search_limit", "failed_sources", "methods_changed", "effect_direction"}
            <= codes(result)
        )
        self.assertNotIn("internal details", result["markdown"])

    def test_accepted_rows_and_inconclusive_interval(self):
        review = review_for(["A", "B"])
        plan = Analysis(outcome="Cooling", unit="K", measure="mean", model="fixed")
        rows = []
        for i, name in enumerate(["A", "B"], 1):
            for key, value in [("n", "10"), ("mean", "0"), ("sd", "1")]:
                rows.append(
                    {
                        "row": len(rows) + 1,
                        "page": 3,
                        "paper_id": f"W{i}",
                        "file": name + ".pdf",
                        "study_id": name,
                        "field": "sample_size" if key == "n" else "statistic",
                        "measure": key,
                        "decision": "accept",
                        "operator": "=",
                        "outcome": "Cooling",
                        "value": value,
                        "unit": "nights" if key == "n" else "K",
                    }
                )
        csv = export(rows)
        text = draft(ARTICLE, review, plan, csv)["files"]["main.tex"]
        changed = text.replace(
            "All six refits", "The pooled effect was significant. All six refits"
        )
        result = assess(changed, review, plan, accepted_csv=csv)
        self.assertIn("significance_claim", codes(result))
        self.assertEqual(result["refit"]["k"], 2)
        self.assertEqual(result["study_reports"], {"A": "W1", "B": "W2"})
        self.assertNotIn("changed_block", codes(result))
        self.assertNotIn("unparsed_statistics", codes(result))
        self.assertIn(
            "study_link", codes(assess(text, review, plan, accepted_csv=csv.replace("W2", "W3")))
        )

    def test_cli_exit_status_and_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "current.tex"
            text = TEX.replace("10 records", "15 records")
            path.write_text(text)
            command = [
                sys.executable,
                "-m",
                "papergraph.peer_cli",
                path,
                DEMO / "review.json",
                PLAN,
                "--references",
                DEMO / "references.bib",
                "--article",
                DEMO / "article.json",
            ]
            json_run = subprocess.run(
                [*command, "--format", "json", "--fail-on-fix"],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )
            self.assertEqual(json_run.returncode, 2, json_run.stderr)
            self.assertEqual(json.loads(json_run.stdout), self.run_review(text))
            self.assertEqual(path.read_text(), text)
            self.assertEqual(
                subprocess.check_output(command, text=True, timeout=10),
                self.run_review(text)["markdown"] + "\n",
            )


class PeerTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        args = {
            "latex": TEX,
            "references": BIB,
            "article": ARTICLE.model_dump(),
            "review": json.loads((DEMO / "review.json").read_text()),
            "analysis": json.loads(PLAN.read_text()),
        }
        async with Client(server) as client:
            result = await client.call_tool("peer_review_article", args)
            self.assertFalse(result.is_error, result.content)
            self.assertEqual(
                result.structured_content["summary"], {"fix": 0, "review": 1, "unchecked": 0}
            )
            bad = await client.call_tool("peer_review_article", args | {"latex": " "})
            self.assertTrue(bad.is_error)
