"""Pool independent estimates and render a forest plot offline."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .article_bias import add_bias_option, read_bias
from .bias_sensitivity import BiasRule, Comparison, compare, sensitivity
from .meta_analysis import Analysis, analyze
from .meta_diagnostics import diagnose
from .screening import Review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "analysis", type=Path, help="Analysis settings and optional studies as JSON."
    )
    parser.add_argument(
        "--accepted", type=Path, help="CSV from papergraph-extract instead of studies."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--diagnostics",
        action="store_true",
        help="Check sensitivity and funnel asymmetry. CSV lists omitted studies and SVG draws the funnel.",
    )
    mode.add_argument(
        "--bias-sensitivity",
        nargs=2,
        type=Path,
        metavar=("REVIEW.json", "RULE.json"),
        help="Compare the full model with a refit using the specified domains and ratings.",
    )
    mode.add_argument(
        "--compare-bias",
        nargs=2,
        type=Path,
        metavar=("REVIEW.json", "SCENARIOS.json"),
        help="Compare named omission rules using the same verified assessments.",
    )
    add_bias_option(parser, repeat=True)
    parser.add_argument("--format", choices=["markdown", "json", "csv", "svg"], default="markdown")
    args = parser.parse_args()
    inputs = args.bias_sensitivity or args.compare_bias
    if bool(inputs) != bool(args.bias):
        parser.error("Pair --bias-sensitivity or --compare-bias with --bias PDFS.json PLAN.json.")
    if args.compare_bias and args.format == "svg":
        parser.error("Choose markdown, csv or json for a scenario comparison.")
    try:
        plan = Analysis.model_validate_json(args.analysis.read_text(encoding="utf-8-sig"))
        accepted = args.accepted.read_text(encoding="utf-8-sig") if args.accepted else None
        if inputs:
            review, rule = inputs
            run, schema = (compare, Comparison) if args.compare_bias else (sensitivity, BiasRule)
            result = run(
                plan,
                Review.model_validate_json(review.read_text(encoding="utf-8-sig")),
                schema.model_validate_json(rule.read_text(encoding="utf-8-sig")),
                [read_bias(paths) for paths in args.bias],
                accepted,
            )
            if result.get("reason") and args.format == "svg":
                parser.exit(1, f"No refit plot. {result['reason']}\n")
            if result.get("reason") and args.format == "csv":
                print(result["reason"], file=sys.stderr)
        else:
            run = diagnose if args.diagnostics else analyze
            result = run(plan, accepted)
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
