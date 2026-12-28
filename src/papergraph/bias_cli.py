"""Check reviewer judgments against included reports in PAPERGRAPH_PDF_DIR."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .bias import Plan, assess
from .bias_reconciliation import reconcile_bias
from .screening import Review


def read_plan(path):
    return Plan.model_validate_json(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="Screening review with inclusion decisions.")
    parser.add_argument("pdfs", type=Path, help="JSON mapping retained paper IDs to PDF names.")
    parser.add_argument("plan", type=Path, help="Outcome, optional domains and reviewer judgments.")
    parser.add_argument("--compare", type=Path, help="Second reviewer's independent plan.")
    parser.add_argument(
        "--resolutions", type=Path, help="Plan with agreed changes to disputed judgments."
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "csv", "json", "svg", "plan"],
        default="markdown",
        help="In comparison mode, plan and svg show only matching and resolved judgments.",
    )
    args = parser.parse_args()
    if not args.compare and (args.resolutions or args.format == "plan"):
        parser.error("Use --compare PLAN.json for resolutions and joint plan export.")
    try:
        review = Review.model_validate_json(args.review.read_text(encoding="utf-8-sig"))
        plan = read_plan(args.plan)
        pdfs = json.loads(args.pdfs.read_text(encoding="utf-8-sig"))
        if args.compare:
            result = reconcile_bias(
                review,
                pdfs,
                plan,
                read_plan(args.compare),
                read_plan(args.resolutions) if args.resolutions else None,
            )
        else:
            result = assess(review, pdfs, plan)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "request"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Could not check the assessment. {exc}\n")
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.format == "markdown":
        print(result["markdown"])
    else:
        for warning in result["warnings"]:
            print(warning, file=sys.stderr)
        if args.format == "plan":
            if pending := result["counts"]["pending"]:
                print(f"{pending} judgments still pending in the joint plan.", file=sys.stderr)
            print(json.dumps(result["plan"], ensure_ascii=False, indent=2))
        else:
            sys.stdout.write(result[args.format])


if __name__ == "__main__":
    main()
