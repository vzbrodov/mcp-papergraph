"""Extract candidate study data from PDFs in PAPERGRAPH_PDF_DIR."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .extraction import Request, extract
from .screening import Review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdfs", type=Path, help="JSON object mapping paper IDs to PDF names.")
    parser.add_argument(
        "--review", type=Path, help="Review JSON from papergraph-screen --format input."
    )
    parser.add_argument("--outcome", action="append", default=[], help="Repeat for more phrases.")
    parser.add_argument(
        "--checked", type=Path, help="Complete extraction CSV with reviewer decisions."
    )
    parser.add_argument(
        "--format", choices=["markdown", "json", "csv", "accepted"], default="markdown"
    )
    args = parser.parse_args()
    if args.format == "accepted" and not args.checked:
        parser.error("Use --checked with a reviewed CSV to export accepted data.")
    try:
        request = Request(
            pdfs=json.loads(args.pdfs.read_text(encoding="utf-8-sig")),
            review=Review.model_validate_json(args.review.read_text(encoding="utf-8-sig"))
            if args.review
            else None,
            outcomes=args.outcome,
        )
        result = extract(
            request, args.checked.read_text(encoding="utf-8-sig") if args.checked else None
        )
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "request"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Could not extract study data. {exc}\n")
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.format == "markdown":
        print(result["markdown"])
    else:
        for warning in result["warnings"]:
            print(warning, file=sys.stderr)
        for paper in result["papers"]:
            for warning in paper["warnings"]:
                print(paper["paper_id"], "—", warning, file=sys.stderr)
        sys.stdout.write(result["accepted_csv" if args.format == "accepted" else "csv"])


if __name__ == "__main__":
    main()
