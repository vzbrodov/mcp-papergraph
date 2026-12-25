"""Check saved PaperGraph searches from a terminal or task scheduler."""

import argparse
import asyncio
import json
import logging

from .library import Library, LibraryError
from .watches import check, list_watches


async def run(library: Library, name: str | None, preview: bool, as_json: bool) -> int:
    names = [name] if name is not None else [w["name"] for w in list_watches()["watches"]]
    reports = []
    failed = False
    for watch in names:
        try:
            report = await check(library, watch, preview)
        except (ValueError, LibraryError) as exc:
            report = {"name": watch, "error": str(exc)}
            failed = True
        reports.append(report)
        if as_json:
            continue
        print(watch)
        if "error" in report:
            print("  Check failed.", report["error"])
            continue
        for item in report["changes"]:
            before = item.get("previous_id")
            change = (before + " -> " if before else "") + item["paper_id"]
            title = " ".join(item["paper"]["title"].split())
            title = "".join(c for c in title if c.isprintable())
            print(f"  {item['status']}  {change}  {title}")
        if not report["changes"]:
            print("  No changes found.")
        if report["window_full"]:
            print("  Only the 20 most recent results were checked.")
    if as_json:
        print(json.dumps(reports, ensure_ascii=False))
    elif not reports:
        print("No saved watches. Use save_watch in your MCP app first.")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    targets = parser.add_mutually_exclusive_group(required=True)
    targets.add_argument("--name", help="Check one saved search.")
    targets.add_argument("--all", action="store_true", help="Check every saved search.")
    parser.add_argument("--preview", action="store_true", help="Leave changes unread.")
    parser.add_argument("--json", action="store_true", help="Print a JSON list.")
    args = parser.parse_args()
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    try:
        raise SystemExit(asyncio.run(run(Library(), args.name, args.preview, args.json)))
    except ValueError as exc:
        parser.exit(1, f"Could not read watches. {exc}\n")


if __name__ == "__main__":
    main()
