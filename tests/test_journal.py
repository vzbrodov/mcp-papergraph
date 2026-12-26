import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from mcp import Client

from papergraph.article import Article, draft
from papergraph.journal import Submission, prepare
from papergraph.journal_cli import render
from papergraph.latex import check
from papergraph.meta_analysis import Analysis
from papergraph.screening import Review
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "journal"
FILES = [
    DEMO / "revised.tex",
    EXAMPLES / "article" / "references.bib",
    EXAMPLES / "article" / "article.json",
    EXAMPLES / "article" / "review.json",
    EXAMPLES / "meta" / "analysis.json",
    DEMO / "submission.json",
]
TEX, BIB, ARTICLE, REVIEW, PLAN, SUB = (p.read_text() for p in FILES)
INPUTS = (
    Article.model_validate_json(ARTICLE),
    Review.model_validate_json(REVIEW),
    Analysis.model_validate_json(PLAN),
)


def package(source=TEX, refs=BIB, **changes):
    return prepare(source, refs, *INPUTS, Submission(**(json.loads(SUB) | changes)))


class JournalTests(unittest.TestCase):
    def test_plos(self):
        result = package()
        files = result["files"]
        main = files["main.tex"]
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(
            result["blockers"], ["Fictional study data. Do not submit this demonstration."]
        )
        self.assertIn("FICTIONAL EXAMPLE", main)
        self.assertIn("DO NOT SUBMIT", files["cover-letter.txt"])
        self.assertIn(result["title"], files["cover-letter.txt"])
        self.assertIn("Mira Vale", main)
        self.assertEqual(main.count("Example Institute"), 1)
        self.assertLess(main.index("Correspondence"), main.index(r"\section*{Abstract}"))
        self.assertIn(r"\linenumbers", main)
        self.assertIn(r"\doublespacing", main)
        self.assertIn(r"\bibliographystyle{plos2025}", main)
        self.assertIn("LaTeX Project Public License", files["plos2025.bst"])
        self.assertFalse(any(check(main, files["references.bib"]).values()))
        self.assertEqual(files["references.bib"].count("10.1136/bmj.n71"), 1)
        self.assertEqual(result["source_summary"], {"fix": 0, "review": 1, "unchecked": 0})
        self.assertEqual(files["checks/checklist.md"], (DEMO / "checklist.md").read_text())
        self.assertEqual(files["cover-letter.txt"], (DEMO / "cover-letter.txt").read_text())

    def test_figures(self):
        files = package()["files"]
        main = files["main.tex"]
        self.assertNotIn("tikzpicture", main)
        self.assertEqual(main.count(r"\captionof{figure}"), 3)
        self.assertEqual(main.count(r"\begin{longtable}"), 2)
        for i, marker in enumerate(["Records identified", "Estimate and 95", "Standard error"], 1):
            self.assertIn(f"Fig~{i}", main)
            fig = files[f"Fig{i}.tex"]
            self.assertIn(marker, fig)
            self.assertNotIn("captionof", fig)
            self.assertEqual(fig.count(r"\begin{tikzpicture}"), 1)
        for change in [
            TEX.replace(r"\captionof{figure}", r"\caption", 1),
            TEX.replace("Records identified", "Reordered"),
        ]:
            with self.assertRaisesRegex(ValueError, "figure|Fig1"):
                package(change)

    def test_checklist_source_lines(self):
        result = package()
        rows = list(csv.DictReader(io.StringIO(result["files"]["checks/prisma.csv"])))
        self.assertEqual(len(rows), 42)
        self.assertTrue(all(not row["confirmed_page"] for row in rows))
        self.assertEqual(
            result["counts"]["prisma_unlocated"], sum(not r["candidate_source_line"] for r in rows)
        )
        lines = result["files"]["main.tex"].splitlines()
        for row, word in zip(
            rows[:3], ["systematic review", "Abstract", "Introduction"], strict=True
        ):
            self.assertIn(word, lines[int(row["candidate_source_line"]) - 1])

    def test_custom_profile(self):
        profile = {
            "name": "Example Journal",
            "title_characters": 8,
            "abstract_words": 7,
            "double_spacing": False,
            "line_numbers": False,
            "bibliography": "plain",
        }
        result = package(journal=profile)
        files = result["files"]
        self.assertNotIn("plos2025.bst", files)
        self.assertNotIn("Fig1.tex", files)
        self.assertEqual(files["main.tex"].count(r"\begin{tikzpicture}"), 3)
        self.assertNotIn(r"\linenumbers", files["main.tex"])
        self.assertNotIn(r"\doublespacing", files["main.tex"])
        self.assertIn(r"\bibliographystyle{plain}", files["main.tex"])
        self.assertIn("abstract words", result["markdown"])
        self.assertIn("title characters", result["markdown"])
        self.assertEqual(result["title"], INPUTS[0].title)
        self.assertEqual(result["counts"]["abstract_words"], package()["counts"]["abstract_words"])

    def test_does_not_invent_author_statements(self):
        changed = package(
            funding=None, prior_contact=None, competing_interests=None, short_title=None
        )
        self.assertEqual(len(changed["blockers"]), 5)
        self.assertNotIn("Prior correspondence", changed["files"]["cover-letter.txt"])
        self.assertIn("Author input needed", changed["files"]["checks/portal.md"])
        self.assertNotIn("Author input needed", changed["files"]["main.tex"])
        self.assertNotIn("No competing interests", changed["files"]["cover-letter.txt"])

    def test_validation_and_escaping(self):
        with self.assertRaises(ValueError):
            package(corresponding_author="Other")
        with self.assertRaises(ValueError):
            package(email="not an email")
        with self.assertRaises(ValueError):
            package(journal={"name": "Example", "bibliography": "../../file"})
        with self.assertRaisesRegex(ValueError, "preamble"):
            package(TEX.replace(INPUTS[0].title, "Wrong title"))
        with self.assertRaisesRegex(ValueError, "self-contained"):
            package(TEX.replace("The outcome was", r"\input{notes} The outcome was"))
        files = package(
            acknowledgments=r"One & two 50% \input{file}", contribution=r"\include{secret}"
        )["files"]
        self.assertIn(r"One \& two 50\% \textbackslash{}input\{file\}", files["main.tex"])
        self.assertNotIn(r"\include{secret}", files["cover-letter.tex"])

    def test_edited_source_and_unresolved_issues(self):
        text = TEX.replace("10 records,", "38 records,").replace(
            "We compared", r"We compared \cite{Report1}"
        )
        result = package(text)
        self.assertIn("38 records,", result["files"]["main.tex"])
        self.assertIn("required corrections", result["markdown"])
        self.assertIn("Remove citations", result["markdown"])
        self.assertIn("missing dated search", result["markdown"])

    def test_author_review_is_not_approval(self):
        article = Article(
            title="A systematic review",
            objective="We compared sites.",
            background="Test.",
            authors=["Mira Vale", "Alex Reed"],
        )
        fresh = draft(
            article, INPUTS[1], INPUTS[2], bibtex=(EXAMPLES / "article" / "sources.bib").read_text()
        )
        args = (
            fresh["files"]["main.tex"],
            fresh["files"]["references.bib"],
            article,
            INPUTS[1],
            INPUTS[2],
        )
        sub = Submission.model_validate_json(SUB)
        result = prepare(*args, sub)
        self.assertEqual(result["status"], "author_review")
        self.assertNotIn("DO NOT SUBMIT", result["files"]["cover-letter.txt"])
        sub.authors.reverse()
        with self.assertRaisesRegex(ValueError, "author names"):
            prepare(*args, sub)

    def test_long_letter(self):
        result = package()
        with (
            patch("papergraph.journal_cli.compile_pdf", return_value=b"pdf"),
            patch("papergraph.journal_cli.tiff", return_value=b"tif"),
            patch(
                "papergraph.journal_cli.subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, b"Pages:  2\n"),
            ),
        ):
            render(result)
        self.assertIn("Shorten the cover letter", result["files"]["checks/checklist.md"])

    def test_cli_local_zip_and_protected_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "new"
            cmd = [
                sys.executable,
                "-m",
                "papergraph.journal_cli",
                *FILES,
                "--output",
                output,
                "--fail-on-blocker",
            ]
            proc = subprocess.run(cmd, capture_output=True, check=False, timeout=15)
            self.assertEqual(proc.returncode, 2, proc.stderr)
            with ZipFile(output / "working-package.zip") as z:
                self.assertIsNone(z.testzip())
                self.assertNotIn("main.pdf", z.namelist())
                self.assertNotIn("submission.json", z.namelist())
                self.assertEqual(json.loads(z.read("checks/manifest.json"))["status"], "blocked")
                self.assertEqual(z.read("main.tex"), (output / "main.tex").read_bytes())
            (output / "main.tex").write_text("user edits")
            retry = subprocess.run(cmd, capture_output=True, check=False, timeout=10)
            self.assertEqual(retry.returncode, 1)
            self.assertEqual((output / "main.tex").read_text(), "user edits")

    @unittest.skipUnless(
        all(
            shutil.which(k)
            for k in ("pdflatex", "bibtex", "pdfinfo", "pdftoppm", "kpsewhich", "pdftotext")
        ),
        "TeX and Poppler required",
    )
    def test_pdf_and_tiff(self):
        for package_name in (
            "standalone.cls",
            "tikz.sty",
            "changepage.sty",
            "lastpage.sty",
            "lineno.sty",
            "microtype.sty",
            "setspace.sty",
            "parskip.sty",
            "cite.sty",
        ):
            if subprocess.run(
                ["kpsewhich", package_name], capture_output=True, check=False
            ).returncode:
                self.skipTest("Missing " + package_name)
        result = package()
        output = render(result)
        self.assertEqual(len(result["blockers"]), 1)
        for key, word in [("main.pdf", "PRISMA"), ("cover-letter.pdf", "DO NOT SUBMIT")]:
            text = subprocess.check_output(["pdftotext", "-", "-"], input=output[key]).decode()
            self.assertIn(word, text)
            self.assertNotIn("[?]", text)
        for i in (1, 2, 3):
            tif = output[f"Fig{i}.tif"]
            self.assertGreater(len(tif), 10000)
            self.assertIn(tif[:4], (b"II*\0", b"MM\0*"))
            offset = int.from_bytes(tif[4:8], "little" if tif[0] == 73 else "big")
            self.assertTrue(8 <= offset < len(tif))


class JournalTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        args = {
            "latex": TEX,
            "references": BIB,
            "article": json.loads(ARTICLE),
            "review": json.loads(REVIEW),
            "analysis": json.loads(PLAN),
            "submission": json.loads(SUB),
        }
        async with Client(server) as client:
            reply = await client.call_tool("prepare_submission_package", args)
            self.assertFalse(reply.is_error, reply.content)
            self.assertEqual(reply.structured_content, package())
            wrong = await client.call_tool(
                "prepare_submission_package", args | {"latex": "unrelated draft"}
            )
            self.assertTrue(wrong.is_error)
