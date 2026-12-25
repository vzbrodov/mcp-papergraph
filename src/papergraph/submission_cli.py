"""Check a LaTeX draft and print a Markdown or JSON report."""

import argparse
import asyncio
import json
import logging
import os
from pathlib import Path
from typing import get_args

from .audit_cli import mapping
from .evidence import SearchMode
from .library import Library
from .project import check_project
from .submission import check_submission


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("latex", type=Path)
    parser.add_argument(
        "bibtex",
        type=Path,
        nargs="?",
        help="Check only this file pair. Omit to follow project files.",
    )
    parser.add_argument("--pdf-dir", type=Path, help="Read local PDFs from this folder.")
    parser.add_argument("--pdf", action="append", type=mapping, default=[], metavar="KEY=FILE")
    parser.add_argument("--online", action="store_true", help="Look up IDs and try open PDFs.")
    parser.add_argument("--mode", choices=get_args(SearchMode), default="auto")
    parser.add_argument(
        "--json", action="store_true", help="Include structured checks and evidence."
    )
    parser.add_argument(
        "--fail-on-fix", action="store_true", help="Exit with code 3 for missing or duplicate keys."
    )
    args = parser.parse_args()
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    try:
        if args.pdf_dir:
            os.environ["PAPERGRAPH_PDF_DIR"] = str(args.pdf_dir.expanduser().resolve())
        options = {"pdfs": dict(args.pdf), "online": args.online, "mode": args.mode}
        if args.bibtex is None:
            result = asyncio.run(
                check_project(Library(), args.latex.name, root=args.latex.parent, **options)
            )
        else:
            result = asyncio.run(
                check_submission(
                    Library(),
                    args.latex.read_text(encoding="utf-8-sig"),
                    args.bibtex.read_text(encoding="utf-8-sig"),
                    **options,
                )
            )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not check the files. {exc}\n")
    print(json.dumps(result) if args.json else result["markdown"])
    if args.fail_on_fix and result["counts"]["fix"]:
        parser.exit(3)


if __name__ == "__main__":
    main()
