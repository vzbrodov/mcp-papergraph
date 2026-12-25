"""Review a draft without changing it or sending its prose to libraries."""

import re
from bisect import bisect_right
from collections import Counter
from itertools import batched

from .audit import check_rows
from .evidence import SearchMode
from .gaps import uncited
from .latex import CITE
from .library import ARXIV, Library, LibraryError, safe
from .literature import plain
from .manuscript import entries, paper_id, sentence, spans
from .records import base_id, identifier
from .verify import Reference, verify
from .watches import split_version

LEVELS = ("fix", "review", "unchecked", "matched")
NOTE = (
    "A text match does not prove a claim. Read each source in context. "
    "Check a newer version before you change a citation."
)


def plan(latex: str, bibliography: dict, *, track: bool = False) -> list[dict]:
    """Keep line numbers and schedule just one record check per cited key."""
    rows = []
    used = set()
    references = {}
    all_used = False
    for text, start, end, lines in spans(latex):
        if not CITE.search(text, start, end):
            continue
        for row in sentence(text, start, end, lines, track=track):
            rows.append(row | {"kind": "claim"})
        for match in CITE.finditer(text, start, end):
            if not match[0].startswith((r"\nocite", r"\citeauthor", r"\citeyear")):
                continue
            for key in (k.strip() for k in match[1].split(",")):
                if key == "*":
                    all_used = True
                elif key:
                    references.setdefault(
                        key, (bisect_right(lines, match.start()) + 1, match.start())
                    )
    cited = {row["key"] for row in rows}
    for key, (line, pos) in references.items():
        if key not in cited:
            row = {"kind": "reference", "key": key, "line": line}
            if track:
                row["citation_start"] = pos
            rows.append(row)
    rows.extend(gap | {"kind": "gap"} for gap in uncited(latex, False))
    rows.sort(key=lambda row: row["line"])
    for row in rows:
        if key := row.get("key"):
            row["first_use"] = key not in used
            used.add(key)
    for key, group in bibliography.items():
        if key not in used and (not all_used or len(group) > 1):
            rows.append({"kind": "entry", "key": key, "unused": not all_used})
    return rows


def issue(row, level, code, message):
    item = {"level": level, "code": code, "message": message}
    if item not in row["issues"]:
        row["issues"].append(item)


def prepare(row, bibliography, online):
    row["issues"] = []
    if row["kind"] == "gap":
        issue(row, "review", "citation_gap", "Check if this sentence needs a source.")
        return
    group = bibliography.get(row["key"], [])
    if row.get("unused"):
        issue(row, "review", "unused_key", "This entry has no citation in the draft.")
    if not group:
        issue(row, "fix", "missing_key", "Add the missing BibTeX entry or correct the key.")
    elif len(group) > 1:
        issue(row, "fix", "duplicate_key", "More than one BibTeX entry uses this key.")
    elif row.get("first_use"):
        fields = group[0]
        raw = paper_id(fields)
        row["paper_id"] = raw
        if not fields.get("title"):
            issue(row, "review", "missing_title", "Check the missing title in the bibliography.")
        year = fields.get("year", "")
        if not re.fullmatch(r"[1-9][0-9]{3}", year):
            issue(row, "review", "check_year", "Check the year in the bibliography.")
        if not online:
            row["record_status"] = "offline"
        elif not raw:
            row["record_status"] = "missing_id"
            issue(row, "unchecked", "missing_id", "No supported paper ID for the record check.")
        else:
            title = fields.get("title", "").strip()
            if len(title) > 2000:
                issue(row, "unchecked", "long_title", "The title is too long to check.")
            return Reference(
                paper_id=raw,
                title=title if 0 < len(title) <= 2000 else None,
                year=int(year) if re.fullmatch(r"[1-9][0-9]{3}", year) else None,
            )


async def records(library: Library, pending: list):
    """Check the cited edition independently from the most recent arXiv record."""
    if not pending:
        return
    verified = await verify(library, [ref for _, ref in pending])
    pinned = {}
    for (row, ref), result in zip(pending, verified["results"], strict=True):
        row["record_status"] = result["status"]
        if "record" not in result:
            issue(row, "unchecked", "record_" + result["status"], result["message"])
        else:
            record = result["record"]
            row["record_url"] = record["url"]
            if record.get("retracted"):
                issue(row, "review", "retracted", "The library marks this work as retracted.")
            for field, values in result["differences"].items():
                row.setdefault("differences", {})[field] = values
                issue(
                    row,
                    "review",
                    field + "_mismatch",
                    f"Check the {field}. The library gives {values['record'] or 'no value'}.",
                )
        if identifier(ref.paper_id)[0] != "arxiv":
            continue
        base = base_id(ref.paper_id)
        if base == ref.paper_id:
            row["latest_id"] = result.get("record", {}).get("arxiv")
            issue(
                row, "review", "unpinned", "The arXiv ID has no version. Check which PDF you read."
            )
        else:
            pinned.setdefault(base, []).append(row)
    if not pinned:
        return
    latest = {}
    try:
        papers = await safe(library.fetch(ARXIV, id_list=",".join(pinned), max_results=len(pinned)))
        for paper in papers:
            base, version = split_version(paper.arxiv)
            if base in pinned and version > latest.get(base, 0):
                latest[base] = version
    except (LibraryError, ValueError):
        latest.clear()
    for base, group in pinned.items():
        for row in group:
            cited = int(row["paper_id"][len(base) + 1 :])
            version = latest.get(base, 0)
            if version < cited:
                issue(
                    row,
                    "unchecked",
                    "version_unknown",
                    "Could not confirm the latest arXiv version.",
                )
                continue
            row["latest_id"] = f"{base}v{version}"
            if version > cited:
                row["compare_versions"] = {
                    "previous_id": row["paper_id"],
                    "paper_id": row["latest_id"],
                }
                issue(
                    row,
                    "review",
                    "new_version",
                    f"Compare {row['paper_id']} with {row['latest_id']}.",
                )


def assess_claim(row):
    status = row["status"]
    if status == "possible_conflict":
        for hit in row["evidence"]:
            if hit["signal"] == "different_numbers":
                issue(
                    row,
                    "review",
                    "different_numbers",
                    "The numbers differ. Check the values and units.",
                )
            elif hit["signal"] == "different_negation":
                issue(
                    row,
                    "review",
                    "different_negation",
                    "Check whether the source says the opposite.",
                )
    elif status == "needs_review":
        issue(row, "review", "needs_review", "Read the passage and check the claim.")
    elif status == "check_sentence":
        issue(row, "review", status, "Check which sentence this citation belongs to.")
    elif status in ("offline", "missing_id", "unavailable", "no_passage"):
        message = row.get("message") or (
            "No matching passage found."
            if status == "no_passage"
            else "Provide a PDF to check this claim."
        )
        issue(row, "unchecked", "evidence_" + status, message)
    for warning in row.get("warnings", []):
        issue(row, "review", "warning", warning)


def markdown(report):
    scope = (
        "Online" if report["online"] else "Offline. Library records and versions were not checked"
    )
    lines = [
        "# Submission check",
        "",
        scope + ".",
        "",
        f"Showing {len(report['checks'])} of {report['total']} checks.",
        f"Found passages for {report['claims_with_evidence']} of {report['claims']} cited claims.",
        "",
        " / ".join(f"{key.title()} {n}" for key, n in report["counts"].items()),
        "",
    ]
    if project := report.get("project"):
        lines.extend(
            [
                f"Project — {plain(project['main_file'])}",
                f"TeX files — {len(project['tex_files'])}. BibTeX files — {len(project['bib_files'])}.",
                "",
            ]
        )
        if project["skipped"]:
            lines.extend(
                ["Skipped by includeonly — " + ", ".join(map(plain, project["skipped"])), ""]
            )
    if report["next_offset"] is not None:
        lines.extend([f"More checks start at offset {report['next_offset']}.", ""])
    if not report["total"]:
        lines.extend(["No citations, entries or possible gaps found. Check the input files.", ""])
    for level in LEVELS:
        group = [row for row in report["checks"] if row["level"] == level]
        if not group:
            continue
        lines.extend(["## " + level.title(), ""])
        for row in group:
            label = f"Line {row['line']}" if "line" in row else "Bibliography"
            if "tex_file" in row:
                label = f"{plain(row['tex_file'])}, line {row['line']}"
            if "key" in row:
                label += " / " + plain(row["key"])
            lines.append(
                f"- **{label}**" + (" — " + plain(row["claim"]) if row.get("claim") else "")
            )
            if row.get("bib_locations"):
                locations = [
                    f"{plain(loc['file'])}, line {loc['line']}" for loc in row["bib_locations"]
                ]
                lines.append("  - " + " / ".join(locations))
            for finding in row["issues"]:
                lines.append("  - " + plain(finding["message"]))
            if row.get("evidence"):
                hits = row["evidence"]
                hit = next((h for h in hits if h["signal"].startswith("different_")), None)
                hit = hit or next((h for h in hits if h["signal"] == "same_text"), hits[0])
                page = f"PDF p. {hit['page']}"
                if hit.get("page_url"):
                    page += " — " + plain(hit["page_url"])
                else:
                    page = plain(row["file"]) + ", " + page
                lines.append(f"  - {page} — {plain(hit['excerpt'])}")
            elif row.get("record_url"):
                lines.append("  - " + plain(row["record_url"]))
        lines.append("")
    return "\n".join([*lines, NOTE])


async def check_submission(
    library: Library,
    latex: str,
    bibtex: str,
    pdfs: dict | None = None,
    online: bool = False,
    mode: SearchMode = "auto",
    offset: int = 0,
    limit: int | None = None,
) -> dict:
    bibliography = entries(bibtex)
    tasks = plan(latex, bibliography)
    return await run_checks(library, bibliography, tasks, pdfs, online, mode, offset, limit)


async def run_checks(
    library: Library,
    bibliography: dict,
    tasks: list[dict],
    pdfs: dict | None,
    online: bool,
    mode: SearchMode,
    offset: int,
    limit: int | None,
    project: dict | None = None,
) -> dict:
    end = offset + limit if limit is not None else len(tasks)
    rows = tasks[offset:end]
    for batch in batched(rows, 5):
        pending = []
        for row in batch:
            if ref := prepare(row, bibliography, online):
                pending.append((row, ref))
        await records(library, pending)
        citations = [row for row in batch if row["kind"] == "claim"]
        await check_rows(library, citations, bibliography, pdfs, online, mode)
        for row in citations:
            assess_claim(row)
    for row in rows:
        levels = {item["level"] for item in row["issues"]}
        if row["kind"] == "reference" and row.get("record_status") == "offline" and not levels:
            issue(row, "unchecked", "offline", "Library checks are off.")
            levels.add("unchecked")
        row["level"] = next((level for level in LEVELS if level in levels), "matched")
    counts = Counter(row["level"] for row in rows)
    result = {
        "online": online,
        "claims": sum(row["kind"] == "claim" for row in rows),
        "claims_with_evidence": sum(bool(row.get("evidence")) for row in rows),
        "total": len(tasks),
        "offset": offset,
        "next_offset": end if end < len(tasks) else None,
        "counts": {level: counts[level] for level in LEVELS},
        "checks": rows,
        "note": NOTE,
    }
    if project is not None:
        result["project"] = project
    return result | {"markdown": markdown(result)}
