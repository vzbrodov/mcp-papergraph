"""Check all citations in a pair of files. Write a JSON report to standard output."""

import argparse
import asyncio
import json
import logging
import os
from collections import Counter
from itertools import batched
from pathlib import Path
from typing import get_args

from .audit import GUIDE, check_rows
from .evidence import SearchMode
from .library import Library
from .manuscript import claims, entries
from .pdf import valid_name


def mapping(value: str) -> tuple[str, str]:
    key, _, filename = value.partition("=")
    if not key or not valid_name(filename):
        raise argparse.ArgumentTypeError("Use KEY=paper.pdf. Set the folder with --pdf-dir.")
    return key, filename


async def run(args: argparse.Namespace) -> None:
    library = Library()
    text = args.latex.read_text(encoding="utf-8-sig")
    bibliography = entries(args.bibtex.read_text(encoding="utf-8-sig"))
    counts = Counter()
    print('{"results": [')
    first = True
    for batch in batched(claims(text), 5):
        await check_rows(
            library, list(batch), bibliography, dict(args.pdf), not args.offline, args.mode
        )
        for row in batch:
            counts[row["status"]] += 1
            print(("" if first else ",") + json.dumps(row), flush=True)
            first = False
    print('], "counts":', json.dumps(counts), ', "review_guide":', json.dumps(GUIDE), "}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("latex", type=Path)
    parser.add_argument("bibtex", type=Path)
    parser.add_argument("--pdf-dir", type=Path, help="Read local PDFs from this folder.")
    parser.add_argument("--pdf", action="append", type=mapping, default=[], metavar="KEY=FILE")
    parser.add_argument("--offline", action="store_true", help="Use only local files.")
    parser.add_argument("--mode", choices=get_args(SearchMode), default="auto")
    args = parser.parse_args()
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    try:
        if args.pdf_dir:
            os.environ["PAPERGRAPH_PDF_DIR"] = str(args.pdf_dir.expanduser().resolve())
        asyncio.run(run(args))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not check the files. {exc}\n")


if __name__ == "__main__":
    main()
