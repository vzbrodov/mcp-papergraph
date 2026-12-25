"""Read a review JSON or BibTeX file and print one offline export."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .screening import Criteria, Review, from_bibtex, read_decisions, screen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--decisions", type=Path, help="Replace decisions with the complete edited CSV table."
    )
    parser.add_argument(
        "--format",
        choices=["input", "json", "markdown", "csv", "mermaid", "dot"],
        default="markdown",
    )
    args = parser.parse_args()
    try:
        text = args.file.read_text(encoding="utf-8-sig")
        if args.file.suffix.lower() == ".bib":
            review = Review(dataset=from_bibtex(text), criteria=Criteria())
        else:
            review = Review.model_validate_json(text)
        if args.decisions:
            review.decisions = read_decisions(
                review.dataset, args.decisions.read_text(encoding="utf-8-sig")
            )
        result = screen(review.dataset, review.criteria, review.decisions)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "review"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Could not read the review. {exc}\n")
    if args.format == "input":
        print(review.model_dump_json(indent=2, exclude_none=True))
    elif args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.format == "csv":
        sys.stdout.write(result["csv"])
    else:
        print(result[args.format])


if __name__ == "__main__":
    main()
