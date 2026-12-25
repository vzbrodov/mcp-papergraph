"""Compare private statements with selected papers and surface questions to check."""

import asyncio
import re
from collections import Counter

from .audit import compare
from .evidence import SearchMode, match_passages, passages, select_mode, words
from .gaps import terms
from .latex import page_cite, tex
from .library import Library, LibraryError
from .literature import assign_key, open_sources, plain, select_sources
from .pdf import HEADING, load_pdf, parse_pages
from .records import Source
from .zotero import Zotero

QUESTION = re.compile(
    r"\b(?:future (?:work|studies|research)|further (?:work|studies|research) (?:is|are) needed|"
    r"remains? (?:unknown|unclear|open|unexplored)|has not been (?:tested|studied)|"
    r"we did not (?:test|study|measure|examine)|an open question)\b",
    re.IGNORECASE,
)
IGNORE = set(
    words(
        "we our their not no did can could may might will would should result results "
        "hypothesis predict predicts suggest suggests find test tests measured measure"
    )
)
LABELS = {
    "same_text": "Same wording",
    "different_numbers": "Different numbers",
    "different_negation": "Different use of negation",
    "related_terms": "Shared terms",
    "semantic_lead": "Similar meaning to check",
}
CLOSE = {"same_text", "different_numbers", "different_negation"}
NOTE = (
    "This check covers only the listed sources. A missing match does not prove novelty. "
    "Read the context and compare methods, samples, units and dates."
)


def keywords(statement):
    return [word for word in terms(statement) if word not in IGNORE]


def fragments(chunk):
    """Preserve original offsets. Do not combine terms from separate sentences."""
    text = chunk["excerpt"]
    first, _, rest = text.partition("\n")
    start = len(first) + 1 if rest and HEADING.fullmatch(first.strip()) else 0
    for match in re.finditer(r"\S.*?(?:[.!?](?=\s|$)|\Z)", text[start:], re.DOTALL):
        yield {
            "excerpt": match[0],
            "offset": chunk["offset"] + start + match.start(),
            "page": chunk["page"],
            "printed_page": chunk["printed_page"],
            "section": chunk["section"],
        }


def related(shared, keys):
    return len(shared) >= 2 and 2 * len(shared) >= len(keys)


def closest(statement, keys, hits):
    best = None
    best_score = None
    for hit in hits:
        for part in fragments(hit):
            shared = sorted(keys.intersection(keywords(part["excerpt"])))
            signal = compare(statement, part["excerpt"])
            if signal["signal"] not in CLOSE:
                if not related(shared, keys):
                    continue
                signal = {"signal": "related_terms"}
            score = (signal["signal"] in CLOSE, signal["signal"] == "same_text", len(shared))
            if best_score is None or score > best_score:
                best_score = score
                best = part | signal | {"shared_terms": shared}
    if best is None:
        # The model scores a passage, not an individual sentence.
        semantic = max(hits, key=lambda h: h.get("similarity", 0), default={})
        if semantic.get("similarity", 0) >= 0.60:
            best = semantic | {"signal": "semantic_lead"}
    return best


def questions(chunks, topics):
    found = []
    seen = set()
    for chunk in chunks:
        if re.search(r"\b(references|bibliography)$", chunk["section"] or "", re.IGNORECASE):
            continue
        if not QUESTION.search(chunk["excerpt"]):
            continue
        for part in fragments(chunk):
            if not QUESTION.search(part["excerpt"]) or part["excerpt"] in seen:
                continue
            tokens = set(keywords(part["excerpt"]))
            names = [name for name, keys in topics.items() if related(keys & tokens, keys)]
            if names:
                found.append(part | {"topics": names})
                seen.add(part["excerpt"])
                if len(found) == 2:
                    return found
    return found


def inspect(item, statements, keys, mode):
    message = item.get("message")
    pages = None
    if filename := item.get("file"):
        try:
            pages = load_pdf(filename)
        except (OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Could not read the PDF."
    if pages:
        kind = "pdf"
    elif (abstract := item.get("abstract") or "").strip():
        kind = "abstract"
        pages = parse_pages(abstract.replace("\f", " "))
    else:
        return {"status": "unavailable", "message": message or "No PDF or abstract available."}
    chunks = list(passages(pages))
    result = match_passages(chunks, statements, 4, mode)
    if "error" in result:
        return {"status": "unavailable", "message": result["error"]}
    matches = {}
    for name, hits in result["matches"].items():
        if best := closest(statements[name], keys[name], hits):
            matches[name] = best
    warnings = [result["warning"]] if "warning" in result else []
    if kind == "abstract":
        warnings.append(message or "Only the abstract was available.")
    return {
        "status": kind,
        "mode": result["mode"],
        "matches": matches,
        "warnings": warnings,
        "questions": questions(chunks, keys),
    }


def locate(hit, row, item):
    hit.update(source=row["id"], kind=row["status"])
    if row["status"] == "abstract":
        for field in ("page", "printed_page", "section", "offset"):
            hit.pop(field, None)
        if "key" in row:
            hit["latex"] = r"\cite{" + row["key"] + "}"
    else:
        if "key" in row:
            hit["latex"] = page_cite(row["key"], hit)
        if item.get("url"):
            hit["page_url"] = f"{item['url']}#page={hit['page']}"


def describe(hit):
    label = (
        hit["source"]
        + ", "
        + ("abstract" if hit["kind"] == "abstract" else f"PDF p. {hit['page']}")
    )
    if "page_url" in hit:
        label = f"[{label}]({hit['page_url']})"
    return f"**{label}** — {plain(hit['excerpt'])}"


def notes(report):
    lines = [
        "# Prior work check",
        "",
        NOTE,
        "",
        f"Checked {report['counts']['pdf']} PDFs and {report['counts']['abstract']} abstracts.",
        "",
    ]
    if scope := report.get("search"):
        lines.extend(
            ["Search — " + plain(scope["query"]) + " (" + ", ".join(scope["sources"]) + ")", ""]
        )
    latex = [r"\section*{Prior work check}", NOTE]
    for check in report["checks"]:
        lines.extend(["## " + plain(check["name"]), "", plain(check["statement"]), ""])
        latex.extend(
            [r"\subsection*{" + tex(check["name"]) + "}", tex(check["statement"]) + r"\par"]
        )
        for match in check["matches"]:
            label = LABELS[match["signal"]]
            lines.append("- " + label + " — " + describe(match))
            if "latex" in match:
                where = " (abstract)" if match["kind"] == "abstract" else ""
                detail = ""
                if match["signal"] in {"different_numbers", "different_negation"}:
                    detail = "``" + tex(match["excerpt"]) + "''~"
                latex.append(label + where + " --- " + detail + match["latex"] + r".\par")
        if not check["matches"]:
            text = (
                "No readable sources."
                if check["status"] == "unassessed"
                else "No close passage found in this set."
            )
            lines.append(text)
            lines.extend(
                ["", "Terms to try in a wider search — " + plain(" ".join(check["search_terms"]))]
            )
            latex.append(text + r"\par")
        lines.append("")
    if report["open_questions"]:
        lines.extend(
            [
                "## Questions raised by the authors",
                "",
                "Check later work to see if anyone has answered these questions.",
                "",
            ]
        )
        latex.append(r"\subsection*{Questions to follow up}")
        for question in report["open_questions"]:
            lines.append("- " + describe(question))
            if question["compare_with"]:
                lines.append(
                    "  - Other sources on this topic — " + ", ".join(question["compare_with"])
                )
            if "latex" in question:
                where = " (abstract)" if question["kind"] == "abstract" else ""
                latex.append(
                    "``"
                    + tex(question["excerpt"])
                    + "''"
                    + where
                    + "~"
                    + question["latex"]
                    + r"\par"
                )
        lines.append("")
    lines.extend(["## Sources", ""])
    if report["read_first"]:
        lines.extend(["Read first — " + ", ".join(report["read_first"]), ""])
    if not report["papers"] and not report["errors"]:
        lines.append("No papers found. Try a wider search.")
    for row in report["papers"]:
        details = [
            row["title"],
            str(row.get("year") or ""),
            row["status"],
            row.get("key"),
            row.get("record_url"),
            row.get("message"),
        ]
        details.extend(row.get("warnings", []))
        lines.append("- **" + row["id"] + "** " + " · ".join(plain(v) for v in details if v))
    for source, message in report["errors"].items():
        lines.append(f"- {plain(source)} — {plain(message)}")
    return "\n".join(lines), "\n".join(latex)


async def check_novelty(
    library: Library,
    zotero: Zotero,
    hypothesis: str,
    results: dict[str, str] | None = None,
    query: str | None = None,
    paper_ids: list[str] | None = None,
    pdfs: dict[str, str] | None = None,
    sources: list[Source] | None = None,
    limit: int = 3,
    mode: SearchMode = "auto",
) -> dict:
    results = results or {}
    names = [name.strip().casefold() for name in results]
    if not all(names) or len(set(names + ["hypothesis"])) != len(names) + 1:
        raise ValueError("Give each result a distinct name. Hypothesis is reserved.")
    statements = {"Hypothesis": hypothesis, **results}
    keys = {name: set(keywords(value)) for name, value in statements.items()}
    if any(len(tokens) < 2 for tokens in keys.values()):
        raise ValueError("Give each statement at least two different topic words.")
    select_mode(mode)
    if query is not None:
        sources = list(dict.fromkeys(sources or ["arxiv", "openalex", "crossref"]))
    try:
        candidates, errors = await select_sources(library, query, paper_ids, pdfs, sources, limit)
    except LibraryError as exc:
        candidates, errors = [], {"search": str(exc)}
    rows = []
    seen = {}
    used = set()
    entries = []
    comparisons = {name: [] for name in statements}
    open_questions = []
    async for row, item in open_sources(
        library, zotero, candidates, query, pdfs, include_abstract=True
    ):
        rows.append(row)
        if not item:
            continue
        if item.get("year"):
            row["year"] = item["year"]
        if item.get("record_url"):
            row["record_url"] = item["record_url"]
        identity = item.get("file") or item.get("record_url") or row.get("paper_id")
        if identity in seen:
            row.update(status="duplicate", message=f"Same source as {seen[identity]}.")
            continue
        seen[identity] = row["id"]
        row.update(await asyncio.to_thread(inspect, item, statements, keys, mode))
        if row["status"] == "unavailable":
            continue
        if row["status"] == "pdf":
            row["file"] = item["file"]
        matches = row.pop("matches")
        leads = row.pop("questions")
        if matches or leads:
            assign_key(row, item, pdfs, used, entries)
        for name, hit in matches.items():
            locate(hit, row, item)
            comparisons[name].append(hit)
        for hit in leads:
            locate(hit, row, item)
            open_questions.append(hit)
        row["matched"] = list(matches)
        row["close"] = [name for name, hit in matches.items() if hit["signal"] in CLOSE]
    counts = Counter(pdf=0, abstract=0)
    counts.update(r["status"] for r in rows)
    checked = [r for r in rows if "matched" in r]
    ranking = sorted(
        (r for r in checked if r["matched"]),
        key=lambda r: (len(r["close"]), len(r["matched"])),
        reverse=True,
    )
    checks = []
    for name, statement in statements.items():
        matches = comparisons[name]
        matches.sort(key=lambda hit: hit["signal"] not in CLOSE)
        status = "no_close_match" if checked else "unassessed"
        if matches:
            status = "close_wording" if matches[0]["signal"] in CLOSE else "related_only"
        checks.append(
            {
                "name": name,
                "statement": statement,
                "status": status,
                "matches": matches,
                "search_terms": keywords(statement)[:6],
            }
        )
    for lead in open_questions:
        lead["compare_with"] = [
            r["id"]
            for r in ranking
            if r["id"] != lead["source"] and set(lead["topics"]).intersection(r["matched"])
        ]
    report = {
        "checks": checks,
        "papers": rows,
        "counts": dict(counts),
        "errors": errors,
        "read_first": [r["id"] for r in ranking],
        "open_questions": open_questions,
        "bibtex": "\n\n".join(entries),
        "note": NOTE,
    }
    if query is not None:
        report["search"] = {"query": query.strip(), "sources": sources, "limit": limit}
    report["markdown"], report["latex"] = notes(report)
    return report
