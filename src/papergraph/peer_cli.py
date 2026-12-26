"""Review an edited English PaperGraph article locally without executing LaTeX."""

import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from .article import Article
from .article_bias import add_bias_option, read_bias
from .meta_analysis import Analysis
from .peer_review import assess
from .revision import revise
from .screening import Review


def save_revision(directory, report):
    directory.mkdir(parents=True, exist_ok=False)
    files = dict(report["files"])
    for key in ("before", "after"):
        files[key + ".md"] = report[key]["markdown"] + "\n"
    files["changes.md"] = report["markdown"] + "\n"
    manifest = {k: v for k, v in report.items() if k != "files"}
    files["revision.json"] = (
        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    for name, value in files.items():
        (directory / name).write_bytes(value.encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("latex", type=Path, help="Current manuscript source.")
    parser.add_argument("review", type=Path, help="Review JSON with screening decisions.")
    parser.add_argument("analysis", type=Path, help="Meta-analysis JSON.")
    parser.add_argument("--article", type=Path, help="Original article JSON with report choices.")
    parser.add_argument("--accepted", type=Path, help="Accepted extraction CSV.")
    parser.add_argument("--references", type=Path, help="Current manuscript bibliography.")
    parser.add_argument(
        "--revise",
        type=Path,
        metavar="DIR",
        help="Save both versions, changes and repeat review in a new directory.",
    )
    parser.add_argument(
        "--qualify-claims",
        action="store_true",
        help="Also qualify supported discussion claims during revision.",
    )
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument(
        "--fail-on-fix",
        action="store_true",
        help="Exit with status 2 if the report includes fixes.",
    )
    add_bias_option(parser)
    args = parser.parse_args()
    if args.qualify_claims and not args.revise:
        parser.error("--qualify-claims requires --revise DIR.")

    def read(path):
        return path.read_text(encoding="utf-8-sig") if path else None

    try:
        inputs = (
            args.latex.read_bytes().decode("utf-8"),
            Review.model_validate_json(read(args.review)),
            Analysis.model_validate_json(read(args.analysis)),
            args.references.read_bytes().decode("utf-8") if args.references else None,
            Article.model_validate_json(read(args.article)) if args.article else None,
            read(args.accepted),
        )
        bias_input = read_bias(args.bias)
        if args.revise:
            report = revise(*inputs, qualify_claims=args.qualify_claims, bias_input=bias_input)
            save_revision(args.revise, report)
            final = report["after"]
        else:
            final = report = assess(*inputs, bias_input=bias_input)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ".".join(map(str, error["loc"])) or "input"
        parser.exit(1, f"Check {path}. {error['msg']}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Could not review the manuscript. {exc}\n")
    print(
        report["markdown"]
        if args.format == "markdown"
        else json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    )
    if args.fail_on_fix and final["summary"]["fix"]:
        parser.exit(2)


if __name__ == "__main__":
    main()
