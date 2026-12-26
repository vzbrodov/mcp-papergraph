import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import Client

from papergraph.article import Article, draft
from papergraph.extraction import export
from papergraph.latex import check
from papergraph.manuscript import entries, paper_id
from papergraph.meta_analysis import Analysis, analyze
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "article"
PLAN = EXAMPLES / "meta" / "analysis.json"
ARTICLE = Article.model_validate_json((DEMO / "article.json").read_text())
BIB = (DEMO / "sources.bib").read_text()


def accepted():
    data = []
    for site in ["Alder Valley", "Beacon Hill"]:
        for key, value in [("n", "25"), ("mean", "3"), ("sd", "2")]:
            data.append(
                {
                    "row": len(data) + 1,
                    "paper_id": "local:" + site.replace(" ", ""),
                    "file": site + ".pdf",
                    "page": 1 if key == "n" or site == "Beacon Hill" else 2,
                    "study_id": site,
                    "decision": "accept",
                    "outcome": "Temperature",
                    "field": "sample_size" if key == "n" else "statistic",
                    "measure": key,
                    "value": value,
                    "operator": "=",
                    "unit": "nights" if key == "n" else "K",
                }
            )
    return export(data)


class ArticleTests(unittest.TestCase):
    def setUp(self):
        self.review = json.loads((DEMO / "review.json").read_text())
        self.plan = Analysis.model_validate_json(PLAN.read_text())

    def generate(self, article=ARTICLE, bibtex=BIB, csv=None):
        return draft(article, Review(**self.review), self.plan, csv, bibtex)

    def test_example_reproducible(self):
        result = self.generate()
        self.assertEqual(result["counts"]["duplicates"], 1)
        self.assertEqual(result["k"], 6)
        self.assertEqual(result["study_reports"]["Fir Lake"], "local:FirLake")
        for key in ("pooled", "heterogeneity"):
            self.assertEqual(result[key], analyze(self.plan)[key])
        for name, contents in result["files"].items():
            self.assertEqual(contents, (DEMO / name).read_text())
        text = result["files"]["main.tex"]
        self.assertIn("FICTIONAL EXAMPLE", text)
        self.assertIn("Cloudy minus Clear", text)
        self.assertEqual(text.count(r"\begin{tikzpicture}"), 3)
        self.assertIn("fewer than ten studies", text)
        self.assertTrue(any("no search log" in w for w in result["warnings"]))
        self.assertFalse(any(check(text, result["files"]["references.bib"]).values()))

    def test_unfinished_and_retracted(self):
        self.review["decisions"]["local:missing"] = {"action": "seek_full_text"}
        with self.assertRaisesRegex(ValueError, "Complete screening"):
            self.generate()
        self.review["decisions"]["local:missing"] = {"action": "not_retrieved"}
        self.review["dataset"]["records"][6]["retracted"] = True
        with self.assertRaisesRegex(ValueError, "retraction"):
            self.generate()

    def test_excluded_study(self):
        self.review["decisions"]["local:FirLake"] = {
            "action": "exclude_full_text",
            "reason": "Wrong outcome",
        }
        with self.assertRaisesRegex(ValueError, "No included report for study Fir Lake"):
            self.generate()

    def test_multiple_reports(self):
        self.review["decisions"]["local:winter"] = {"action": "include", "study_id": "Fir Lake"}
        with self.assertRaisesRegex(ValueError, "Choose the report"):
            self.generate()

        def choose(pid):
            return self.generate(ARTICLE.model_copy(update={"report_ids": {"Fir Lake": pid}}))

        with self.assertRaisesRegex(ValueError, "belonging to study"):
            choose("local:BeaconHill")
        result = choose("local:FirLake")
        self.assertEqual(result["counts"]["studies_included"], 6)
        self.assertEqual(len(result["citation_keys"]), 7)
        self.assertIn(r"\cite{Report7} did not supply", result["files"]["main.tex"])

    def test_accepted_rows_and_page_locators(self):
        self.plan = Analysis(outcome="Temperature", unit="K", model="fixed", measure="mean")
        csv = accepted()
        result = self.generate(csv=csv)
        self.assertEqual(result["pooled"]["estimate"], 3)
        text = result["files"]["main.tex"]
        self.assertIn(r"\cite[PDF pp.~1, 2]{Report1}", text)
        self.assertIn(r"\cite[PDF p.~1]{Report2}", text)
        self.assertIn("With two studies", text)
        self.assertIn("fixed-effect weights", text)
        with self.assertRaisesRegex(ValueError, "belonging to study"):
            self.generate(csv=csv.replace("local:AlderValley", "local:winter"))
        article = ARTICLE.model_copy(update={"report_ids": {"Alder Valley": "local:missing"}})
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.generate(article, csv=csv)

    def test_egger_and_precomputed_estimates(self):
        self.plan = Analysis.model_validate_json((EXAMPLES / "meta" / "twelve.json").read_text())
        self.review = {"dataset": {"records": []}, "criteria": {}, "decisions": {}}
        for i, study in enumerate(self.plan.studies):
            pid = f"local:site{i}"
            self.review["dataset"]["records"].append({"paper_id": pid, "source": "Example"})
            self.review["decisions"][pid] = {"action": "include", "study_id": study.study_id}
        result = self.generate(bibtex=None)
        self.assertIn(r"t_{10}=-2.933", result["files"]["main.tex"])
        self.assertIn("0.01496", result["files"]["main.tex"])
        self.assertTrue(any("incomplete reference" in w for w in result["warnings"]))

    def test_bibliography_ambiguity(self):
        with self.assertRaisesRegex(ValueError, "Duplicate bibliography"):
            self.generate(bibtex=BIB + BIB)
        with self.assertRaisesRegex(ValueError, "Bibliography ID"):
            self.generate(bibtex=BIB.replace("2019}", "2019}, doi={10.1234/wrong}"))
        self.review["dataset"]["records"][1]["bib_key"] = "AlderValley"
        with self.assertRaisesRegex(ValueError, "multiple reports"):
            self.generate()

    def test_no_raw_commands_from_inputs(self):
        article = Article(title=r"\input{secret} & 20%", objective="Check #1")
        bib = r'@preamble{"\input{secret}"}' + BIB.replace("Survey Team", r"\input{secret}")
        result = self.generate(article, bib)
        text, refs = result["files"]["main.tex"], result["files"]["references.bib"]
        self.assertNotIn(r"\input", text + refs)
        self.assertNotIn("@preamble", refs)
        self.assertIn(r"\textbackslash{}input\{secret\} \& 20\%", text)
        self.assertIn("DRAFT", text)
        self.assertNotIn("FICTIONAL EXAMPLE", text)

    def test_public_identifier_round_trip(self):
        doi = "10.1234/demo_1"
        self.review["dataset"]["records"][1].update(paper_id=doi, bib_key=None)
        choices = self.review["decisions"]
        choices[doi] = choices.pop("local:BeaconHill")
        bib = BIB.replace("BeaconHill,", "NewKey, doi={10.1234/DEMO_1},").replace(
            "at Beacon Hill}", "at {Beacon Hill}}"
        )
        result = self.generate(bibtex=bib)
        ref = entries(result["files"]["references.bib"])["Report2"][0]
        self.assertEqual(paper_id(ref), doi)
        self.assertIn("Beacon Hill Survey Team", ref["author"])
        self.assertIn("at Beacon Hill", ref["title"])

    def test_capped_search(self):
        self.review["dataset"]["search"] = {
            "query": "clouds & heat",
            "searched_at": "2026-01-02T00:00:00Z",
            "sources": ["arxiv", "openalex"],
            "per_source": 10,
            "at_limit": ["arxiv"],
            "errors": {"openalex": "private error text"},
        }
        result = self.generate()
        text = result["files"]["main.tex"]
        self.assertIn(r"clouds \& heat", text)
        self.assertIn("failed for openalex", text)
        self.assertIn("limit for arxiv", text)
        self.assertNotIn("private error text", text)

    def cli(self, output, *args):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "papergraph.article_cli",
                DEMO / "article.json",
                DEMO / "review.json",
                PLAN,
                "--bibtex",
                DEMO / "sources.bib",
                "--output",
                output,
                *args,
            ],
            capture_output=True,
            check=False,
            text=True,
            timeout=60,
        )

    def test_cli_preserves_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "article"
            run = self.cli(folder)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads((folder / "manifest.json").read_text())["k"], 6)
            self.assertFalse((folder / "main.pdf").exists())
            (folder / "main.tex").write_text("author edits")
            self.assertNotEqual(self.cli(folder).returncode, 0)
            self.assertEqual((folder / "main.tex").read_text(), "author edits")

    @unittest.skipUnless(
        all(shutil.which(c) for c in ["pdflatex", "bibtex", "kpsewhich", "pdftotext"]),
        "Requires TeX and Poppler",
    )
    def test_compile_example(self):
        for package in [
            "tikz",
            "caption",
            "titlesec",
            "booktabs",
            "fancyhdr",
            "geometry",
            "hyperref",
        ]:
            if subprocess.run(
                ["kpsewhich", package + ".sty"], capture_output=True, check=False
            ).returncode:
                self.skipTest(f"Missing {package}")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "article"
            run = self.cli(folder, "--pdf")
            self.assertEqual(run.returncode, 0, run.stderr)
            pdf = subprocess.check_output(["pdftotext", folder / "main.pdf", "-"], text=True)
            self.assertNotIn("[?]", pdf)
            self.assertIn("FICTIONAL EXAMPLE", pdf)
            self.assertIn("References", pdf)
            self.assertIn("10.1136/bmj.n71", pdf)


class ArticleTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        inputs = {
            "article": ARTICLE.model_dump(),
            "review": json.loads((DEMO / "review.json").read_text()),
            "analysis": json.loads(PLAN.read_text()),
            "bibtex": BIB,
        }
        async with Client(server) as client:
            response = await client.call_tool("draft_review_article", inputs)
            self.assertFalse(response.is_error, response.content)
            self.assertEqual(
                response.structured_content["files"]["main.tex"], (DEMO / "main.tex").read_text()
            )
            inputs["review"]["decisions"] = {}
            self.assertTrue((await client.call_tool("draft_review_article", inputs)).is_error)
