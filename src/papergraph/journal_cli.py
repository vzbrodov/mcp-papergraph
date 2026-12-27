"""Prepare a local journal package. No uploads or editorial correspondence."""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import ValidationError

from .article import Article
from .article_bias import add_bias_option, read_bias
from .article_cli import compile_pdf
from .journal import Submission, checklist, prepare
from .meta_analysis import Analysis
from .pdf import document_env
from .screening import Review


def tiff(pdf):
    # TIFF writers need a seekable destination to finish the directory of strips.
    with tempfile.TemporaryDirectory() as tmp:
        prefix = Path(tmp) / "figure"
        command = [
            "pdftoppm",
            "-r",
            "600",
            "-singlefile",
            "-tiff",
            "-tiffcompression",
            "lzw",
            "-",
            str(prefix),
        ]
        proc = subprocess.run(
            command, input=pdf, capture_output=True, check=False, timeout=90, env=document_env()
        )
        if proc.returncode:
            raise ValueError("Figure export failed. " + proc.stderr.decode(errors="replace")[-500:])
        data = prefix.with_suffix(".tif").read_bytes()
        if len(data) <= 8 or data[:2] not in (b"II", b"MM"):
            raise ValueError("The TIFF figure is incomplete.")
        return data


def render(result):
    files = result["files"]
    source = {k: v for k, v in files.items() if k in {"main.tex", "references.bib", "plos2025.bst"}}
    output = {"main.pdf": compile_pdf(source)}
    letter = compile_pdf({"main.tex": files["cover-letter.tex"]}, bibliography=False)
    output["cover-letter.pdf"] = letter
    if "plos2025.bst" in files:
        info = subprocess.run(
            ["pdfinfo", "-"],
            input=letter,
            capture_output=True,
            check=False,
            timeout=30,
            env=document_env(),
        )
        if info.returncode:
            raise ValueError("Could not measure the cover letter.")
        if not re.search(rb"^Pages:\s+1\s*$", info.stdout, re.MULTILINE):
            result["blockers"].append("Shorten the cover letter to one page.")
            checklist(result)
    for key, text in files.items():
        if re.fullmatch(r"Fig\d+\.tex", key):
            output[key[:-4] + ".tif"] = tiff(compile_pdf({"main.tex": text}, bibliography=False))
    return output


def save(result, target, rendered):
    target.mkdir(parents=True, exist_ok=False)
    data = {k: v.encode("utf-8") for k, v in result["files"].items()} | rendered
    manifest = {k: v for k, v in result.items() if k not in ("files", "markdown")}
    manifest["files"] = sorted(data)
    data["checks/manifest.json"] = (
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with ZipFile(target / "working-package.zip", "x", compression=ZIP_DEFLATED) as archive:
        for name, content in data.items():
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            archive.writestr(name, content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("latex", "references", "article", "review", "analysis", "submission"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--accepted", type=Path, help="Accepted extraction CSV.")
    parser.add_argument("--output", required=True, type=Path, help="New working directory.")
    parser.add_argument(
        "--pdf",
        action="store_true",
        help="Run local pdfLaTeX and BibTeX on trusted files. Render separate figures as TIFF.",
    )
    parser.add_argument(
        "--fail-on-blocker",
        action="store_true",
        help="Exit with status 2 after writing a blocked package.",
    )
    add_bias_option(parser)
    args = parser.parse_args()

    def read(path):
        return path.read_text(encoding="utf-8-sig")

    try:
        if args.output.exists():
            raise ValueError("Use a new output directory.")
        sub = Submission.model_validate_json(read(args.submission))
        result = prepare(
            read(args.latex),
            read(args.references),
            Article.model_validate_json(read(args.article)),
            Review.model_validate_json(read(args.review)),
            Analysis.model_validate_json(read(args.analysis)),
            sub,
            read(args.accepted) if args.accepted else None,
            bias_input=read_bias(args.bias),
        )
        rendered = render(result) if args.pdf else {}
        save(result, args.output, rendered)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "input"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Could not build the submission package. {exc}\n")
    print(args.output / "working-package.zip")
    print(result["markdown"])
    if args.fail_on_blocker and result["blockers"]:
        parser.exit(2)


if __name__ == "__main__":
    main()
