import csv
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from papergraph.article import Article, draft
from papergraph.article_bias import LABEL, BiasInput, read_bias
from papergraph.bias import Plan
from papergraph.journal import Submission, prepare
from papergraph.meta_analysis import Analysis
from papergraph.pdf import parse_pages
from papergraph.peer_review import assess
from papergraph.revision import revise
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "bias"
REVIEW = Review.model_validate_json((EXAMPLES / "screening/review.json").read_text())
ARTICLE = Article.model_validate_json((DEMO / "article.json").read_text())
ANALYSIS = Analysis.model_validate_json((DEMO / "analysis.json").read_text())
SUBMISSION = Submission.model_validate_json((DEMO / "submission.json").read_text())
PDFS = EXAMPLES / "extraction/pdfs.json"
TEXT = {
    "north.pdf": "Methods\nWe used paired thermometers at dusk and dawn. The summer sample included\n40 nights.",
    "winter.pdf": "Methods\nWe used the same instruments in winter. The winter sample included 24 nights.",
    "coast.pdf": "Methods\nWe used hourly temperature logs from 3 sites. The final sample included 36 nights.",
}
SUMMARY = {"recorded": 4, "pending": 2, "total": 6}


def mock_reports():
    return patch("papergraph.bias.load_pdf", side_effect=lambda name: parse_pages(TEXT[name]))


class ManuscriptBias(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock_reports())
        self.bias = read_bias([PDFS, DEMO / "reviewed.json"])
        self.result = draft(ARTICLE, REVIEW, ANALYSIS, bias_input=self.bias)
        self.tex = self.result["files"]["main.tex"]
        self.bib = self.result["files"]["references.bib"]

    def package(self, text):
        return prepare(text, self.bib, ARTICLE, REVIEW, ANALYSIS, SUBMISSION, bias_input=self.bias)

    def test_pages_in_article_and_reasons_in_working_file(self):
        self.assertEqual(self.result["risk_of_bias"], SUMMARY)
        self.assertIn(r"\cite[PDF p.~1]{Report1}, \cite[PDF p.~1]{Report2}", self.tex)
        self.assertEqual(self.tex.count("& Pending &"), 2)
        first = self.bias.plan.judgments[0]
        for value in (self.bias.plan.reviewer, first.reason, first.evidence[0].quote, "north.pdf"):
            self.assertNotIn(value, self.tex)
        data = self.result["files"]["risk-of-bias.csv"]
        self.assertEqual(data, (DEMO / "risk-of-bias.csv").read_text())
        rows = list(csv.DictReader(io.StringIO(data)))
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0]["source_pages"], "Report1 p. 1 | Report2 p. 1")
        self.assertEqual(rows[0]["reason"], first.reason)
        self.assertEqual(rows[-1]["source_pages"], "")
        self.assertEqual(self.result["pooled"], draft(ARTICLE, REVIEW, ANALYSIS)["pooled"])

    def test_partial_batch_keeps_the_other_study_pending(self):
        partial = BiasInput(pdfs={"local:coast": "coast.pdf"}, plan=Plan(outcome=ANALYSIS.outcome))
        result = draft(ARTICLE, REVIEW, ANALYSIS, bias_input=partial)
        self.assertEqual(result["risk_of_bias"]["pending"], 10)
        self.assertIn("North Ridge & Selection & Pending", result["files"]["main.tex"])
        partial.pdfs = {"local:followup": "winter.pdf"}
        with self.assertRaisesRegex(ValueError, "report selected"):
            draft(ARTICLE, REVIEW, ANALYSIS, bias_input=partial)

    def test_same_outcome_and_timepoint_required(self):
        for field in ("outcome", "timepoint"):
            item = self.bias.model_copy(deep=True)
            setattr(item.plan, field, "Different")
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "outcome and timepoint"),
            ):
                draft(ARTICLE, REVIEW, ANALYSIS, bias_input=item)

    def test_match_accepted_csv_source_and_inferred_timepoint(self):
        data = (EXAMPLES / "extraction/checked.csv").read_text()
        data = data.replace("accept,Nightly cooling,,Winter,", "reject,Nightly cooling,,Winter,")
        data = data.replace("accept,Nightly cooling,,,", "accept,Nightly cooling,,Summer,")
        analysis = ANALYSIS.model_copy(update={"studies": None})
        with self.assertRaisesRegex(ValueError, "outcome and timepoint"):
            draft(ARTICLE, REVIEW, analysis, data, bias_input=self.bias)
        self.bias.plan.timepoint = "Summer"
        result = draft(ARTICLE, REVIEW, analysis, data, bias_input=self.bias)
        self.assertIn("Nightly cooling (Summer)", result["files"]["main.tex"])
        self.bias.pdfs["local:north"] = "other.pdf"
        with self.assertRaisesRegex(ValueError, "same PDF"):
            draft(ARTICLE, REVIEW, analysis, data, bias_input=self.bias)

    def test_recheck_original_evidence_and_request_missing_inputs(self):
        args = self.tex, REVIEW, ANALYSIS, self.bib, ARTICLE
        report = assess(*args, bias_input=self.bias)
        self.assertEqual(report["summary"]["fix"], 0)
        self.assertEqual(
            [b["name"] for b in report["blocks"][-2:]], ["Funnel plot", "Risk of bias table"]
        )
        self.assertIn("bias_inputs_missing", {f["code"] for f in assess(*args)["findings"]})
        self.bias.plan.judgments[0].evidence[0].quote = "A quotation no longer present."
        with self.assertRaisesRegex(ValueError, "Quotation does not match"):
            assess(*args, bias_input=self.bias)

    def test_manual_changes_require_correction_and_are_never_overwritten(self):
        for old, new in [("& Low &", "& High &"), ("PDF p.~1", "PDF p.~2")]:
            with self.subTest(old=old):
                changed = self.tex.replace(old, new, 1)
                result = revise(changed, REVIEW, ANALYSIS, self.bib, ARTICLE, bias_input=self.bias)
                self.assertEqual(result["files"]["main.tex"], changed)
                self.assertEqual(
                    result["files"]["risk-of-bias.csv"], self.result["files"]["risk-of-bias.csv"]
                )
                self.assertIn(
                    ("bias_table_changed", "fix"),
                    {(f["code"], f["level"]) for f in result["after"]["findings"]},
                )
                self.assertIn("required corrections", self.package(changed)["markdown"])

    def test_missing_diagram_does_not_hide_a_changed_rating(self):
        text = self.tex.replace("tikzpicture", "externalfigure", 2)
        for rating, status in [("Low", "match"), ("High", "changed")]:
            with self.subTest(rating=rating):
                edited = text.replace("& Low &", f"& {rating} &", 1)
                report = assess(edited, REVIEW, ANALYSIS, self.bib, ARTICLE, bias_input=self.bias)
                findings = {f["code"]: f for f in report["findings"]}
                self.assertIn("block_structure", findings)
                self.assertEqual(report["blocks"][-1]["name"], "Risk of bias table")
                self.assertEqual(report["blocks"][-1]["status"], status)
                if status == "changed":
                    finding = findings["bias_table_changed"]
                    self.assertEqual(finding["level"], "fix")
                    self.assertIn("& High &", edited.splitlines()[finding["line"] - 1])
                else:
                    self.assertNotIn("bias_table_changed", findings)

    def test_missing_or_duplicate_table_label_requires_correction(self):
        duplicate = rf"\begin{{longtable}}{{l}}{LABEL}\end{{longtable}}"
        for edited in (
            self.tex.replace(LABEL, ""),
            self.tex.replace(r"\end{document}", duplicate + r"\end{document}"),
        ):
            report = assess(edited, REVIEW, ANALYSIS, self.bib, ARTICLE, bias_input=self.bias)
            self.assertIn(
                ("bias_table_changed", "fix"),
                {(f["code"], f["level"]) for f in report["findings"]},
            )
            self.assertNotIn("Risk of bias table", {b["name"] for b in report["blocks"]})

    def test_journal_keeps_working_file_and_distinguishes_footnotes_from_font_size(self):
        result = self.package(self.tex)
        self.assertEqual(result["risk_of_bias"], SUMMARY)
        self.assertIn("2 pending risk-of-bias judgments", result["markdown"])
        self.assertEqual(
            result["files"]["checks/risk-of-bias.csv"], self.result["files"]["risk-of-bias.csv"]
        )
        self.assertNotIn("Move footnote", result["markdown"])
        discussion = r"\section{Discussion and limitations}"
        changed = self.tex.replace(discussion, discussion + r"\footnote{Check this}")
        self.assertIn("Move footnote", self.package(changed)["markdown"])


class BiasTools(unittest.IsolatedAsyncioTestCase):
    async def test_manuscript_workflow(self):
        args = {
            "article": json.loads((DEMO / "article.json").read_text()),
            "review": json.loads((EXAMPLES / "screening/review.json").read_text()),
            "analysis": json.loads((DEMO / "analysis.json").read_text()),
            "bias_input": {
                "pdfs": json.loads(PDFS.read_text()),
                "plan": json.loads((DEMO / "reviewed.json").read_text()),
            },
        }
        with mock_reports():
            async with Client(server) as client:
                for tool in (
                    "draft_review_article",
                    "peer_review_article",
                    "revise_review_article",
                    "prepare_submission_package",
                ):
                    if tool == "prepare_submission_package":
                        args["submission"] = json.loads((DEMO / "submission.json").read_text())
                    response = await client.call_tool(tool, args)
                    self.assertFalse(response.is_error, response.content)
                    result = response.structured_content
                    if tool == "draft_review_article":
                        args.update(
                            latex=result["files"]["main.tex"],
                            references=result["files"]["references.bib"],
                        )
                    self.assertEqual(result.get("after", result)["risk_of_bias"], SUMMARY)
