import os
import subprocess
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from papergraph.article_cli import compile_pdf
from papergraph.journal_cli import render, tiff
from papergraph.pdf import convert


class DocumentEnvironment(unittest.TestCase):
    def setUp(self):
        self.private = {
            "OPENALEX_API_KEY",
            "ADS_API_TOKEN",
            "CROSSREF_MAILTO",
            "PAPERGRAPH_ZOTERO_STORAGE",
            "PAPERGRAPH_PDF_DIR",
            "PAPERGRAPH_TEX_DIR",
            "HTTPS_PROXY",
            "UNRELATED_APP_SECRET",
        }
        self.enterContext(patch.dict(os.environ, dict.fromkeys(self.private, "test value")))

    def check_env(self, call):
        env = call.kwargs.get("env")
        self.assertIsNotNone(env)
        self.assertFalse(self.private.intersection(env))
        self.assertEqual(env["PATH"], os.environ["PATH"])

    def test_read_pdf(self):
        with (
            patch("papergraph.pdf.pdf_stream", return_value=nullcontext()),
            patch("papergraph.pdf.shutil.which", return_value="pdftotext"),
            patch("papergraph.pdf.subprocess.Popen") as start,
            patch("papergraph.pdf.Timer"),
        ):
            process = start.return_value.__enter__.return_value
            process.stdout.read.return_value = b"text"
            process.wait.return_value = 0
            convert("test.pdf", "pdftotext", [])
        self.check_env(start.call_args)

    def test_compile_article(self):
        def compile_step(command, *, cwd, **kwargs):
            (cwd / "main.log").touch()
            (cwd / "main.pdf").write_bytes(b"pdf")
            return subprocess.CompletedProcess(command, 0)

        with patch("papergraph.article_cli.subprocess.run", side_effect=compile_step) as run:
            compile_pdf({"main.tex": "test"})
        self.assertEqual({call.args[0][0] for call in run.call_args_list}, {"pdflatex", "bibtex"})
        for call in run.call_args_list:
            self.check_env(call)
            self.assertEqual(call.kwargs["env"]["openin_any"], "p")
            self.assertEqual(call.kwargs["env"]["openout_any"], "p")

    def test_journal_rendering(self):
        def run_step(command, **kwargs):
            if command[0] == "pdftoppm":
                Path(command[-1]).with_suffix(".tif").write_bytes(b"II" + bytes(10))
            return subprocess.CompletedProcess(command, 0, b"Pages: 1\n")

        with (
            patch("papergraph.journal_cli.compile_pdf", return_value=b"pdf"),
            patch("papergraph.journal_cli.subprocess.run", side_effect=run_step) as run,
        ):
            render({"files": {"cover-letter.tex": "", "plos2025.bst": ""}})
            tiff(b"pdf")
        self.assertEqual({call.args[0][0] for call in run.call_args_list}, {"pdfinfo", "pdftoppm"})
        for call in run.call_args_list:
            self.check_env(call)
