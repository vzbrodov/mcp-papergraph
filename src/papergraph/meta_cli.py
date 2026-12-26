"""Pool independent estimates and render a forest plot offline."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .meta_analysis import Analysis, analyze
from .meta_diagnostics import diagnose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "analysis", type=Path, help="Analysis settings and optional studies as JSON."
    )
    parser.add_argument(
        "--accepted", type=Path, help="CSV from papergraph-extract instead of studies."
    )
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="Check sensitivity and funnel asymmetry. CSV lists omitted studies and SVG draws the funnel.",
    )
    parser.add_argument("--format", choices=["markdown", "json", "csv", "svg"], default="markdown")
    args = parser.parse_args()
    try:
        plan = Analysis.model_validate_json(args.analysis.read_text(encoding="utf-8-sig"))
        run = diagnose if args.diagnostics else analyze
        result = run(plan, args.accepted.read_text(encoding="utf-8-sig") if args.accepted else None)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "analysis"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Could not pool studies. {exc}\n")
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    elif args.format == "csv":
        if args.diagnostics and not result["leave_one_out"]:
            print(result["sensitivity"]["reason"], file=sys.stderr)
        sys.stdout.write(result["csv"])
    else:
        print(result[args.format])


if __name__ == "__main__":
    main()
