"""Write an editable article project to a new folder. Optionally build its PDF."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from pydantic import ValidationError

from .article import Article, draft
from .article_bias import add_bias_option, read_bias
from .meta_analysis import Analysis
from .pdf import document_env
from .screening import Review


def compile_pdf(files, *, bibliography=True):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name, text in files.items():
            (work / name).write_text(text, encoding="utf-8")
        tex = [
            "pdflatex",
            "-no-shell-escape",
            "-halt-on-error",
            "-interaction=nonstopmode",
            "main.tex",
        ]
        env = {
            **document_env(),
            "TEXMFVAR": str(work / "texmf-var"),
            "openin_any": "p",
            "openout_any": "p",
        }
        commands = (tex, ["bibtex", "main"], tex, tex) if bibliography else (tex, tex)
        for command in commands:
            proc = subprocess.run(
                command, cwd=work, env=env, capture_output=True, timeout=90, check=False
            )
            if proc.returncode:
                details = (proc.stdout + proc.stderr).decode(errors="replace")[-1000:]
                raise ValueError(f"{command[0]} failed.\n{details}")
        log = (work / "main.log").read_text(errors="replace")
        if (
            "undefined citations" in log
            or "undefined references" in log
            or "Missing character:" in log
        ):
            raise ValueError("Check unresolved citations and missing font characters in main.tex.")
        return (work / "main.pdf").read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("article", "review", "analysis"):
        parser.add_argument(name, type=Path, help=f"{name.capitalize()} JSON file.")
    parser.add_argument(
        "--accepted", type=Path, help="Extraction CSV instead of studies in the analysis."
    )
    parser.add_argument("--bibtex", type=Path, help="Optional BibTeX source metadata.")
    parser.add_argument("--output", type=Path, required=True, help="New project directory.")
    parser.add_argument(
        "--pdf", action="store_true", help="Run pdfLaTeX and BibTeX on generated sources."
    )
    add_bias_option(parser)
    args = parser.parse_args()

    def read(path):
        return path.read_text(encoding="utf-8-sig") if path else None

    try:
        result = draft(
            Article.model_validate_json(read(args.article)),
            Review.model_validate_json(read(args.review)),
            Analysis.model_validate_json(read(args.analysis)),
            read(args.accepted),
            read(args.bibtex),
            bias_input=read_bias(args.bias),
        )
        args.output.mkdir(parents=True, exist_ok=False)
        files = result.pop("files")
        for name, text in files.items():
            (args.output / name).write_text(text, encoding="utf-8")
        (args.output / "manifest.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if args.pdf:
            (args.output / "main.pdf").write_bytes(compile_pdf(files))
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "input"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Could not finish the article. {exc}\n")
    print(args.output / ("main.pdf" if args.pdf else "main.tex"))
    for warning in result["warnings"]:
        print(warning)


if __name__ == "__main__":
    main()
