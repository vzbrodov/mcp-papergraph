import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client

from papergraph.article import Article, draft
from papergraph.meta_analysis import Analysis
from papergraph.peer_review import assess
from papergraph.revision import revise
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "article"
ORIGINAL = (DEMO / "with-errors.tex").read_text()
CORRECT = (DEMO / "main.tex").read_text()
BIB = (DEMO / "references.bib").read_text()
PLAN = EXAMPLES / "meta" / "analysis.json"
ARTICLE = Article.model_validate_json((DEMO / "article.json").read_text())


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.review = Review.model_validate_json((DEMO / "review.json").read_text())
        self.plan = Analysis.model_validate_json(PLAN.read_text())

    def run_revision(self, text=ORIGINAL, qualify=False, refs=BIB):
        return revise(text, self.review, self.plan, refs, ARTICLE, qualify_claims=qualify)

    def test_example_and_source_locations(self):
        result = self.run_revision()
        self.assertEqual(result["status"], "revised")
        self.assertEqual(result["before"], assess(ORIGINAL, self.review, self.plan, BIB, ARTICLE))
        self.assertEqual(result["before"]["summary"]["fix"], 4)
        self.assertEqual(result["after"]["summary"]["fix"], 0)
        self.assertEqual(result["files"]["original.tex"], ORIGINAL)
        self.assertEqual(result["files"]["references.bib"], BIB)
        self.assertEqual([edit["line"] for edit in result["changes"]], [39, 79, 85, 91])
        lines = ORIGINAL.splitlines(keepends=True)
        for edit in reversed(result["changes"]):
            i, c = edit["line"] - 1, edit["column"] - 1
            self.assertTrue(lines[i][c:].startswith(edit["old"]))
            lines[i] = lines[i][:c] + edit["new"] + lines[i][c + len(edit["old"]) :]
        revised = result["files"]["main.tex"]
        self.assertEqual("".join(lines), revised)
        self.assertIn("The result proves causation.", revised)
        self.assertEqual(self.run_revision(revised)["changes"], [])
        self.assertEqual(result["after"], assess(revised, self.review, self.plan, BIB, ARTICLE))

    def test_optional_claims_and_recheck(self):
        result = self.run_revision(qualify=True)
        self.assertEqual(len(result["changes"]), 6)
        self.assertEqual(result["after"]["summary"], {"fix": 0, "review": 1, "unchecked": 0})
        self.assertEqual(result["after"]["findings"][0]["code"], "search_log")
        text = result["files"]["main.tex"]
        self.assertIn("Publication bias remains uncertain.", text)
        self.assertNotIn("proves causation", text)
        self.assertEqual(self.run_revision(text, True)["status"], "unchanged")
        self.assertEqual(result["markdown"] + "\n", (DEMO / "changes.md").read_text())

    def test_unchanged(self):
        report = self.run_revision(CORRECT)
        self.assertEqual(report["files"]["main.tex"], CORRECT)
        self.assertEqual(report["files"]["changes.patch"], "")
        self.assertEqual(report["after"], report["before"])

    def test_preserve_author_edits_and_rounding(self):
        text = CORRECT.replace("10 records", "12 records").replace("-0.4887", "-0.49")
        text = text.replace("The outcome was", "A new author's note. The outcome was")
        text = text.replace("Winter measurements only", "Different reason supplied by author")
        text = text.replace(
            r"\end{document}", r"\end{document}" + "\nOf 12 records, 6 reports from 6 studies"
        )
        result = self.run_revision(text)
        self.assertEqual(result["files"]["main.tex"], text.replace("12 records", "10 records", 1))
        self.assertEqual(len(result["changes"]), 1)

    def test_many_values_same_line(self):
        text = CORRECT
        for old, new in [
            ("10 records, 6 reports from 6 studies", "9 records, 3 reports from 4 studies"),
            ("synthesis of 6 studies", "synthesis of 60 studies"),
            ("-0.4887", "+7.9"),
            ("-0.1974", "3.4"),
            ("-0.78", "-0.31"),
            (r"I^2=64.2", r"I^2=15.6"),
            ("Q(5)=13.98", "Q(1)=78.9"),
            ("p=0.01574", r"p<10^{-12}"),
            ("0.08431", "0.9"),
            ("0 of 6 refits", "1 of 3 refits"),
            ("random-effects model", "fixed-effect model"),
            ("-0.5792", "-0.13"),
        ]:
            text = text.replace(old, new)
        result = self.run_revision(text)
        self.assertEqual(result["after"]["summary"]["fix"], 0)
        # Preserve the manually edited plot and leave-one-out table for inspection.
        self.assertIn("changed_block", {r["code"] for r in result["after"]["findings"]})
        self.assertEqual(result["files"]["main.tex"].splitlines()[84], CORRECT.splitlines()[84])
        self.assertEqual(result["files"]["main.tex"].splitlines()[38], CORRECT.splitlines()[38])

    def test_no_ambiguous_edits(self):
        wrong = CORRECT.splitlines()[84].replace("-0.4887", "8.8")
        text = CORRECT.replace(CORRECT.splitlines()[84], wrong + "\n" + wrong)
        text = text.replace(
            "All six refits", 'They wrote "The result proves causation." All six refits'
        )
        text = text.replace("17.24", "21.5").replace("Alder Valley", "Different study")
        result = self.run_revision(text, True)
        self.assertEqual(result["files"]["main.tex"], text)
        self.assertGreater(result["after"]["summary"]["fix"], 0)

    def test_second_estimate_in_same_paragraph_is_not_overwritten(self):
        line = CORRECT.splitlines()[84]
        extra = " A prior review's pooled estimate was 9 K."
        text = CORRECT.replace(line, line + extra)
        result = self.run_revision(text)
        self.assertEqual(result["files"]["main.tex"], text)
        self.assertEqual(result["after"]["summary"]["fix"], 1)

    def test_egger_and_qualifications(self):
        plan = Analysis.model_validate_json((EXAMPLES / "meta" / "twelve.json").read_text())
        names = {f"W{i}": s.study_id for i, s in enumerate(plan.studies, 1)}
        review = Review(
            dataset={
                "records": [
                    {"paper_id": k, "source": "Example", "title": v} for k, v in names.items()
                ]
            },
            criteria={},
            decisions={k: {"action": "include", "study_id": v} for k, v in names.items()},
        )
        source = draft(ARTICLE, review, plan)["files"]["main.tex"]
        source = source.replace(
            "All six refits",
            "Egger's test showed no publication bias. This proves equivalence. All six refits",
        )
        text = (
            source.replace("-2.073", "-9.8")
            .replace("0.01496", "0.98")
            .replace("t_{10}=-2.933", "t_{21}=7.9")
        )
        result = revise(text, review, plan, qualify_claims=True)
        self.assertEqual(
            result["files"]["main.tex"],
            source.replace(
                "This proves equivalence.",
                "Equivalence requires a prespecified margin and an appropriate test.",
            ),
        )
        self.assertEqual(len(result["changes"]), 5)

    def test_accepted_csv_and_significance(self):
        from papergraph.extraction import export

        plan = Analysis(outcome="Cooling", unit="K", model="fixed", measure="mean")
        rows = []
        for name in ("Alder Valley", "Beacon Hill"):
            for key, value in [("n", "25"), ("mean", "0"), ("sd", "1")]:
                rows.append(
                    {
                        "row": len(rows) + 1,
                        "page": 7,
                        "paper_id": "local:" + name.replace(" ", ""),
                        "file": name + ".pdf",
                        "study_id": name,
                        "decision": "accept",
                        "outcome": "Cooling",
                        "field": "sample_size" if key == "n" else "statistic",
                        "measure": key,
                        "value": value,
                        "unit": "nights" if key == "n" else "K",
                        "operator": "=",
                    }
                )
        accepted = export(rows)
        raw = draft(ARTICLE, self.review, plan, accepted)["files"]["main.tex"]
        text = raw.replace(r"50.00\%", r"23.76\%", 1).replace(
            "All six refits", "The pooled effect was significant. All six refits"
        )
        result = revise(text, self.review, plan, accepted_csv=accepted, qualify_claims=True)
        self.assertEqual(len(result["changes"]), 2)
        self.assertIn(r"\cite[PDF p.~7]{Report1}", result["files"]["main.tex"])
        self.assertIn("includes zero.", result["files"]["main.tex"])
        self.assertEqual(result["after"]["summary"]["fix"], 0)

    def test_comments_and_verbatim(self):
        extra = (
            "% "
            + ORIGINAL.splitlines()[38]
            + "\n"
            + r"\begin{verbatim}"
            + "\n"
            + ORIGINAL.splitlines()[84]
            + "\n"
            + r"\end{verbatim}"
        )
        text = ORIGINAL.replace(r"\section{Background}", extra + "\n" + r"\section{Background}")
        result = self.run_revision(text)
        self.assertEqual(len(result["changes"]), 4)
        self.assertIn(extra, result["files"]["main.tex"])

    def test_conflicting_inputs(self):
        for refs, code in [
            (BIB.replace("local:FirLake", "local:wrong"), "report_id"),
            (BIB + BIB, "duplicate_keys"),
        ]:
            result = self.run_revision(refs=refs)
            self.assertIn(code, result["blocked_by"])
            self.assertEqual(result["files"]["main.tex"], ORIGINAL)
        self.review.dataset.records[0].retracted = True
        self.review.decisions.pop("local:FirLake")
        result = self.run_revision(qualify=True)
        self.assertTrue(
            {"study_link", "retracted", "incomplete_selection"} <= set(result["blocked_by"])
        )
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["changes"])

    def test_scientific_notation_and_tiny_p(self):
        plan = Analysis(
            outcome="Cooling",
            unit="K",
            model="fixed",
            measure="estimate",
            studies=[
                {"study_id": "Alder Valley", "estimate": 2e-6, "se": 1e-8},
                {"study_id": "Beacon Hill", "estimate": 3e-6, "se": 1e-8},
            ],
        )
        baseline = draft(ARTICLE, self.review, plan)["files"]["main.tex"]
        wrong = baseline.replace(r"2.5\times 10^{-6}", r"8.0\times 10^{-4}", 2).replace(
            r"p<10^{-12}", "p=0.3"
        )
        result = revise(wrong, self.review, plan, article=ARTICLE)
        self.assertEqual(result["files"]["main.tex"], baseline)
        self.assertEqual(len(result["changes"]), 3)

    def test_cli_copy_and_existing_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "author.tex"
            raw = ("\ufeff" + ORIGINAL.replace("\n", "\r\n")).encode()
            path.write_bytes(raw)
            output = root / "reviewed"
            args = [
                sys.executable,
                "-m",
                "papergraph.peer_cli",
                path,
                DEMO / "review.json",
                PLAN,
                "--article",
                DEMO / "article.json",
                "--references",
                DEMO / "references.bib",
                "--revise",
                output,
                "--fail-on-fix",
                "--qualify-claims",
            ]
            result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual((output / "original.tex").read_bytes(), raw)
            updated = (output / "main.tex").read_bytes()
            self.assertEqual(raw.count(b"\r\n"), updated.count(b"\r\n"))
            self.assertIn(b"Publication bias remains uncertain.", updated)
            self.assertEqual((output / "changes.md").read_text(), result.stdout)
            self.assertIn("4 to fix", (output / "before.md").read_text())
            self.assertIn("0 to fix", (output / "after.md").read_text())
            self.assertEqual(
                json.loads((output / "revision.json").read_text())["status"], "revised"
            )
            (output / "main.tex").write_text("more edits")
            self.assertNotEqual(
                subprocess.run(args, check=False, capture_output=True, timeout=10).returncode, 0
            )
            self.assertEqual((output / "main.tex").read_text(), "more edits")

    @unittest.skipUnless(shutil.which("patch"), "Requires patch")
    def test_patch_round_trip(self):
        result = self.run_revision(qualify=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "copy.tex"
            path.write_text(ORIGINAL)
            for mode, name in [("--forward", "main.tex"), ("--reverse", "original.tex")]:
                subprocess.run(
                    ["patch", "--silent", mode, path],
                    input=result["files"]["changes.patch"],
                    check=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(path.read_text(), result["files"][name])


class RevisionTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        inputs = {
            "latex": ORIGINAL,
            "references": BIB,
            "article": ARTICLE.model_dump(),
            "qualify_claims": True,
            "review": json.loads((DEMO / "review.json").read_text()),
            "analysis": json.loads(PLAN.read_text()),
        }
        async with Client(server) as client:
            reply = await client.call_tool("revise_review_article", inputs)
            self.assertFalse(reply.is_error, reply.content)
            self.assertEqual(reply.structured_content["after"]["summary"]["fix"], 0)
            self.assertEqual(len(reply.structured_content["changes"]), 6)
            self.assertEqual(reply.structured_content["files"]["original.tex"], ORIGINAL)
