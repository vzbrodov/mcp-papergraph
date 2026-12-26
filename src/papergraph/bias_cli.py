"""Check reviewer judgments against included reports in PAPERGRAPH_PDF_DIR."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .bias import Plan, assess
from .screening import Review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="Screening review with inclusion decisions.")
    parser.add_argument("pdfs", type=Path, help="JSON mapping retained paper IDs to PDF names.")
    parser.add_argument("plan", type=Path, help="Outcome, optional domains and reviewer judgments.")
    parser.add_argument("--format", choices=["markdown", "csv", "json", "svg"], default="markdown")
    args = parser.parse_args()
    try:
        review = Review.model_validate_json(args.review.read_text(encoding="utf-8-sig"))
        plan = Plan.model_validate_json(args.plan.read_text(encoding="utf-8-sig"))
        result = assess(review, json.loads(args.pdfs.read_text(encoding="utf-8-sig")), plan)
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
        sys.stdout.write(result[args.format])


if __name__ == "__main__":
    main()
