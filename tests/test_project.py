import asyncio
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

from papergraph.library import Library
from papergraph.project import Project, check_project
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "project"


def load(main, **files):
    return Project(None, {"main.tex": main, **files}).load("main.tex")


class ProjectFiles(unittest.TestCase):
    def test_nested_inputs_and_duplicate_entries(self):
        main = r"""\addbibresource[datatype=bibtex]{refs/a.bib}
\begin{document}
\input{parts/chapter}
\citeyear{D}
\bibliography{refs/a, refs/b}
\end{document}"""
        files = {
            "parts/chapter.tex": "\ufeff% Test\n\\input parts/detail.tex\n",
            "parts/detail.tex": "\n\nA short claim \\cite{D}.",
            "refs/a.bib": "% test\n@misc{D,title={First}}",
            "refs/b.bib": "@comment{ @misc{fake,title={Test}} }\n\n@misc{D,title={Second}}",
        }
        bib, rows, summary = load(main, **files)
        self.assertEqual(summary["bib_files"], ["refs/a.bib", "refs/b.bib"])
        self.assertEqual(len(bib["D"]), 2)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tex_file"], "parts/detail.tex")
        self.assertEqual(rows[0]["line"], 3)
        self.assertEqual(
            rows[0]["bib_locations"],
            [{"file": "refs/a.bib", "line": 2}, {"file": "refs/b.bib", "line": 3}],
        )

    def test_exact_offsets_for_inline_inputs(self):
        main = (
            "Intro.\nAn inline \\input{frag} claim \\cite{B}.\nEarlier studies observed 30 stars."
        )
        _, rows, _ = load(main, **{"frag.tex": r"citation \cite{A} and another"})
        a, b, gap = rows
        self.assertEqual([a["tex_file"], b["tex_file"]], ["frag.tex", "main.tex"])
        self.assertEqual(a["claim"], "An inline citation and another claim")
        self.assertEqual(b["line"], 2)
        self.assertEqual(main[gap["start"] : gap["insert_at"]], gap["claim"])
        self.assertEqual(gap["line"], 3)
        _, rows, _ = load(r"Earlier studies \input{frag} planets.", **{"frag.tex": "found ten"})
        self.assertNotIn("insert_at", rows[0])

    def test_skip_comments_and_excluded_chapters(self):
        main = r"""\includeonly{parts/first}
\begin{document}
% \input{ignore}
\verb|\input{ignore}|
\begin{verbatim}\include{ignore}\end{verbatim}
\include{parts/other}
\include{parts/first}
\input{last.tex}
\end{document}
\input{outside}"""
        _, rows, summary = load(
            main,
            **{
                "parts/first.tex": r"Test \cite{A}.",
                "last.tex": r"\nocite{B}\endinput\input{ignore}",
            },
        )
        self.assertEqual(summary["skipped"], ["parts/other.tex"])
        self.assertEqual([r["key"] for r in rows], ["A", "B"])
        self.assertEqual(rows[1]["tex_file"], "last.tex")

    def test_repeated_input_and_recursion(self):
        _, rows, summary = load(
            r"\input{note}\input{./note}", **{"note.tex": "One claim \\cite{A}.\n"}
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(summary["tex_files"], ["main.tex", "note.tex"])
        self.assertFalse(rows[1]["first_use"])
        with self.assertRaisesRegex(ValueError, "cycle"):
            load(r"\input{note}", **{"note.tex": r"\input{main.tex}"})
        for limit in ("MAX_INPUTS", "MAX_DEPTH", "MAX_FILES", "MAX_EXPANDED", "MAX_BYTES"):
            with (
                self.subTest(limit=limit),
                patch("papergraph.project." + limit, 1),
                self.assertRaises(ValueError),
            ):
                load(r"\input{part}", **{"part.tex": "Text"})

    def test_bad_names_and_missing_files(self):
        for name in (
            "../private",
            "/outside",
            "dir/../../bad",
            ".hidden/a",
            "dir/.x",
            r"C:\bad",
            r"\jobname",
            "https://example.org",
        ):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "relative"):
                load("\\input{" + name + "}")
        with self.assertRaisesRegex(ValueError, "main.tex, line 2.*chapter.tex"):
            load("Title\n\\input{chapter}")
        with self.assertRaisesRegex(ValueError, "refs.bib.*braces"):
            load(r"\bibliography{refs}", **{"refs.bib": "@misc{A,"})
        with self.assertRaisesRegex(ValueError, "literal"):
            load(r"\input{\directory{foo}}")

    def test_folder_is_opt_in_and_map_never_falls_back(self):
        with (
            patch.dict(os.environ, PAPERGRAPH_TEX_DIR=""),
            self.assertRaisesRegex(ValueError, "PAPERGRAPH_TEX_DIR"),
        ):
            Project(None, None)
        with (
            patch.dict(os.environ, PAPERGRAPH_TEX_DIR=str(DEMO)),
            self.assertRaisesRegex(ValueError, "Add chapters/results.tex"),
        ):
            load(r"\include{chapters/results}")

    @unittest.skipUnless(hasattr(os, "symlink"), "Needs symbolic links")
    def test_reject_file_and_directory_links(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "paper"
            root.mkdir()
            outside = Path(folder) / "separate"
            outside.mkdir()
            (outside / "source.tex").write_text("private")
            try:
                (root / "source.tex").symlink_to(outside / "source.tex")
                (root / "chapters").symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("Cannot create test links")
            for name in ("source.tex", "chapters/source.tex"):
                with self.assertRaises(ValueError) as error:
                    Project(root, None).load(name)
                self.assertNotIn(folder, str(error.exception))
            (root / "broken.tex").write_bytes(b"\xff")
            with self.assertRaisesRegex(ValueError, "UTF-8"):
                Project(root, None).load("broken.tex")


class ProjectTools(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_from_text_and_folder(self):
        files = {
            p.relative_to(DEMO).as_posix(): p.read_text()
            for p in DEMO.rglob("*")
            if p.suffix in (".tex", ".bib")
        }
        with (
            patch.dict(os.environ, PAPERGRAPH_TEX_DIR=str(DEMO)),
            patch("papergraph.audit.open_copy") as fetch,
        ):
            async with Client(server) as client:

                async def call(**args):
                    reply = await client.call_tool("check_project", args)
                    self.assertFalse(reply.is_error, reply.content)
                    return reply.structured_content

                folder = await call()
                mapped = await call(files=files)
                self.assertEqual(folder, mapped)
                self.assertEqual(folder["next_offset"], 5)
                self.assertEqual(folder["total"], 6)
                self.assertEqual(folder["checks"][2]["tex_file"], "chapters/count.tex")
                self.assertEqual(folder["checks"][2]["line"], 2)
                more = await call(offset=folder["next_offset"])
                self.assertIsNone(more["next_offset"])
                self.assertEqual(
                    more["checks"][0]["bib_locations"], [{"file": "refs/notes.bib", "line": 7}]
                )
                for bad in ({"main_file": "../main.tex"}, {"files": {}}, {"limit": 6}):
                    self.assertTrue((await client.call_tool("check_project", bad)).is_error)
            fetch.assert_not_called()

    async def test_no_requests_before_validation(self):
        files = {
            "main.tex": r"Test \cite{A}.\bibliography{refs}\input{missing}",
            "refs.bib": "@misc{A,doi={10.1234/ice}}",
        }
        with (
            patch("papergraph.submission.verify") as verify,
            self.assertRaisesRegex(ValueError, "missing.tex"),
        ):
            await check_project(Library(), "main.tex", files=files, online=True)
        verify.assert_not_called()

    async def test_two_files_share_a_key(self):
        files = {
            "main.tex": r"Test \cite{D}.\bibliography{one,two}",
            "one.bib": "@misc{D,title={First}}",
            "two.bib": "@misc{D,title={Second}}",
        }
        out = await check_project(Library(), "main.tex", files=files)
        self.assertEqual(out["counts"]["fix"], 1)
        self.assertIn("one.bib, line 1 / two.bib, line 1", out["markdown"])

    @unittest.skipUnless(
        shutil.which("pdflatex") and shutil.which("pdftotext"), "Install TeX and Poppler"
    )
    async def test_cli_and_source_pdf(self):
        with tempfile.TemporaryDirectory() as folder:
            await asyncio.to_thread(
                subprocess.run,
                [
                    "pdflatex",
                    "-no-shell-escape",
                    "-halt-on-error",
                    str(EXAMPLES / "audit" / "source.tex"),
                ],
                cwd=folder,
                capture_output=True,
                check=True,
                timeout=20,
            )
            run = await asyncio.to_thread(
                subprocess.run,
                [
                    sys.executable,
                    "-m",
                    "papergraph.submission_cli",
                    str(DEMO / "main.tex"),
                    "--mode",
                    "keyword",
                    "--pdf-dir",
                    folder,
                    "--pdf",
                    "Survey=source.pdf",
                    "--json",
                ],
                capture_output=True,
                check=True,
                timeout=20,
            )
            report = json.loads(run.stdout)
            self.assertEqual(report["markdown"] + "\n", (DEMO / "report.md").read_text())
            self.assertEqual(report["checks"][2]["evidence"][0]["source_values"], ["17"])
            self.assertEqual(report["checks"][2]["file"], "source.pdf")
