"""Read saved searches, a review JSON or BibTeX and print one offline export."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .reconciliation import reconcile
from .screening import Criteria, Dataset, Review, combine, from_bibtex, read_decisions, screen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--combine",
        type=Path,
        nargs="+",
        metavar="BATCH.json",
        help="Append saved search batches to the first raw search before screening.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--decisions", type=Path, help="Replace decisions with the complete edited CSV table."
    )
    mode.add_argument(
        "--reviewers",
        nargs=2,
        type=Path,
        metavar=("A.csv", "B.csv"),
        help="Replace decisions by comparing two independent screening tables.",
    )
    parser.add_argument("--resolutions", type=Path, help="Edited conflict CSV from --reviewers.")
    parser.add_argument(
        "--format",
        choices=[
            "input",
            "json",
            "markdown",
            "csv",
            "mermaid",
            "dot",
            "conflicts",
            "search-log",
            "search-plan",
        ],
        default="markdown",
    )
    args = parser.parse_args()
    if not args.reviewers and (args.resolutions or args.format == "conflicts"):
        parser.error("Use --reviewers A.csv B.csv for conflict tables and resolutions.")
    try:
        text = args.file.read_text(encoding="utf-8-sig")
        if args.combine:
            batches = [Dataset.model_validate_json(text)]
            batches.extend(
                Dataset.model_validate_json(p.read_text(encoding="utf-8-sig")) for p in args.combine
            )
            review = Review(dataset=combine(batches), criteria=Criteria())
        elif args.file.suffix.lower() == ".bib":
            review = Review(dataset=from_bibtex(text), criteria=Criteria())
        elif isinstance(data := json.loads(text), dict) and "records" in data:
            review = Review(dataset=Dataset.model_validate(data), criteria=Criteria())
        else:
            review = Review.model_validate(data)
        if args.reviewers:
            result = reconcile(
                review.dataset,
                review.criteria,
                *(path.read_text(encoding="utf-8-sig") for path in args.reviewers),
                resolutions=args.resolutions.read_text(encoding="utf-8-sig")
                if args.resolutions
                else None,
            )
            if args.format == "input":
                review = Review(
                    dataset=review.dataset,
                    criteria=review.criteria,
                    decisions=result["comparison"]["decisions"],
                )
        else:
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
    elif args.format == "search-log":
        if "search_csv" not in result:
            parser.exit(1, "No per-source log. Supply saved searches with request details.\n")
        sys.stdout.write(result["search_csv"])
    elif args.format == "search-plan":
        if "search_plan" not in result:
            parser.exit(1, "No searches recorded in this dataset.\n")
        print(json.dumps(result["search_plan"], indent=2, ensure_ascii=False))
    elif args.format == "conflicts":
        sys.stdout.write(result["comparison"]["conflicts_csv"])
    else:
        print(result[args.format])


if __name__ == "__main__":
    main()
