"""Find uncited prose locally and prepare edits for review."""

import asyncio
import re
from bisect import bisect_right
from itertools import islice

from .audit import NEGATION, NUMBER, assess, normalize
from .evidence import STOP, SearchMode, review, words
from .latex import CITE, check, page_cite
from .library import Library, LibraryError
from .manuscript import entries, paper_id, spans
from .open_paper import open_copy
from .records import Source

PRIOR = re.compile(
    r"\b(?:previous|earlier|prior|recent|several|many|other|published)\s+"
    r"(?:studies|work|research|surveys|observations|reports|experiments|authors|papers|analyses)"
    r"\b|\b(?:according to|et al|the literature|has been shown|have been reported)\b",
    re.IGNORECASE,
)
GENERAL = re.compile(
    r"\b(?:widely|commonly|typically|generally|often|usually|known to|associated with|"
    r"more likely|less likely|more effective|outperforms?|causes?|leads? to)\b",
    re.IGNORECASE,
)
OWN = re.compile(r"\b(?:we|our|ours|this (?:study|paper|work|section|chapter))\b", re.IGNORECASE)
SKIP = re.compile(
    r"\\begin\{(equation\*?|align\*?|figure\*?|table\*?|tabular|thebibliography|abstract)\}"
    r".*?\\end\{\1\}|\\\[.*?\\\]|\$\$.*?\$\$",
    re.DOTALL,
)
FILLER = STOP | set(
    words(
        "previous earlier prior recent several many other published studies study research showed "
        "work according found have been shown reported widely commonly typically generally often "
        "usually known more less most than also can could may might their there these those using "
        "used use has had such about results report show shows suggest suggests that include included "
        "observed were being through into between"
    )
)
KEY = re.compile(r"[A-Za-z][A-Za-z0-9:_.-]{0,79}")


def terms(text: str) -> list[str]:
    return list(
        dict.fromkeys(
            w for w in words(text) if w not in FILLER and len(w) >= 2 and not w[0].isdigit()
        )
    )


def uncited(latex: str, all_sentences: bool):
    # Keep all indexes in the original input. Never suggest edits inside a command.
    clean = SKIP.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), latex)
    for text, left, right, lines in spans(clean):
        raw = text[left:right]
        if CITE.search(raw) or text[right : right + 1] == "?":
            continue
        if text[right : right + 1] == "." and re.match(
            r"\s*\\(?:citep?|parencite)\b", text[right + 1 : right + 100]
        ):
            continue
        sentence = raw.strip()
        start = left + len(raw) - len(raw.lstrip())
        end = start + len(sentence)
        if not 1 <= len(sentence) <= 1000 or len(words(sentence)) < 3:
            continue
        if re.search(r"\\[a-zA-Z]|[{}$]", sentence) or latex[start:end] != sentence:
            continue
        claim = " ".join(sentence.replace("~", " ").replace(r"\%", "%").split())
        reasons = []
        if PRIOR.search(claim):
            reasons.append("Prior work")
        if not OWN.search(claim):
            if NUMBER.search(claim):
                reasons.append("Number or measurement")
            if GENERAL.search(claim):
                reasons.append("General claim or comparison")
        if not reasons and not all_sentences:
            continue
        yield {
            "line": bisect_right(lines, start) + 1,
            "claim": claim,
            "reasons": reasons or ["Uncited sentence"],
            "query": " ".join(terms(claim)[:4])[:300],
            "start": start,
            "insert_at": end,
        }


def find_gaps(latex: str, offset: int, limit: int, all_sentences: bool) -> dict:
    rows = list(islice(uncited(latex, all_sentences), offset, offset + limit + 1))
    return {
        "gaps": rows[:limit],
        "next_offset": offset + limit if len(rows) > limit else None,
        "note": "These are leads. Check if each sentence needs a source before searching.",
    }


def select_key(bib: dict, used: set[str], copy: dict) -> tuple[str, str | None]:
    paper = copy["paper"]
    # Never reuse a journal key for a preprint or a key for another arXiv version.
    ids = (
        {paper["arxiv"]}
        if paper["source"] == "arxiv"
        else {paper.get("doi"), paper.get("openalex")}
    )
    ids.discard(None)
    matches = [
        key for key, group in bib.items() if any(paper_id(fields) in ids for fields in group)
    ]
    if matches:
        key = matches[0]
        if len(matches) != 1 or len(bib[key]) != 1 or not KEY.fullmatch(key):
            raise ValueError("Check duplicate or unsafe BibTeX keys.")
        title = bib[key][0].get("title")
        if title and words(title) != words(paper["title"]):
            raise ValueError("The title in the bibliography differs from the source.")
        return key, None
    if "citation" not in copy:
        raise ValueError(copy.get("citation_error", "Check the source record."))
    citation = copy["citation"]
    base = key = citation["key"]
    suffix = 2
    while key.casefold() in used:
        key = f"{base}{suffix}"
        suffix += 1
    entry = citation["bibtex"].replace("{" + base + ",", "{" + key + ",", 1)
    return key, entry


def close_sentence(claim: str, excerpt: str) -> bool:
    """Look for the terms and measurements in a single sentence."""
    important = set(terms(claim))
    values = set(NUMBER.findall(claim))
    # Preserve the noun or unit after a measurement, e.g. 17 days vs 17 hours.
    amounts = []
    for match in NUMBER.finditer(claim):
        unit = re.match(r"\s+([^\W\d_]+)", claim[match.end() :])
        if unit and unit[1].casefold() not in FILLER:
            amounts.append(re.compile(re.escape(match[0]) + r"\s+" + re.escape(unit[1]) + r"\b"))
    for part in re.split(r"(?<=[.!?])\s+", excerpt):
        sentence = normalize(part)
        overlap = important.intersection(terms(sentence))
        if len(overlap) < 2 or len(overlap) * 2 < len(important):
            continue
        if not values.issubset(NUMBER.findall(sentence)):
            continue
        if not all(pattern.search(sentence) for pattern in amounts):
            continue
        if bool(NEGATION.search(claim)) == bool(NEGATION.search(sentence)):
            return True
    return False


def propose(candidate: dict, gap: dict, latex: str, key: str, entry: str | None) -> None:
    """Keep weak matches visible without turning them into suggested edits."""
    hits = candidate["evidence"]
    if candidate["status"] in {"possible_conflict", "no_passage"}:
        return
    claim = normalize(gap["claim"])
    for hit in sorted(hits, key=lambda h: h["signal"] != "same_text"):
        if hit["signal"] != "same_text" and not close_sentence(claim, hit["excerpt"]):
            continue
        before = latex[gap["start"] : gap["insert_at"]]
        candidate["edit"] = {
            "key": key,
            "before": before,
            "after": before + "~" + page_cite(key, hit),
            "append_bibtex": entry,
            "page": hit["page"],
            "offset": hit["offset"],
        }
        return
    candidate["message"] = "No close sentence match. Check the words, numbers and meaning."


async def suggest(
    library: Library,
    latex: str,
    bibtex: str,
    insert_at: int,
    query: str | None,
    sources: list[Source],
    pdfs: dict[str, str],
    limit: int,
    mode: SearchMode,
) -> dict:
    gap = next((g for g in uncited(latex, True) if g["insert_at"] == insert_at), None)
    if not gap:
        raise ValueError("Use insert_at from find_citation_gaps on the same draft.")
    if not set(words(gap["claim"])) - STOP:
        raise ValueError("The sentence has no search terms.")
    if not pdfs and not (query and query.strip()):
        raise ValueError("Give search words or map a BibTeX key to a PDF.")
    bib = entries(bibtex)
    used = {k.casefold() for k in [*bib, *check(latex, bibtex)["missing"]]}
    candidates = []
    errors = {}
    for key, filename in pdfs.items():
        if not KEY.fullmatch(key) or len(bib.get(key, [])) != 1:
            errors[key] = "Give a safe key with one entry in the bibliography."
            continue
        result = await asyncio.to_thread(
            review, [filename], {"query": gap["claim"]}, 3, False, mode
        )
        row = result["papers"][0]
        if "error" in row:
            errors[key] = row["error"]
            continue
        candidate = {"claim": gap["claim"], "key": key, "file": filename, "mode": row["mode"]}
        if "warning" in row:
            candidate["warning"] = row["warning"]
        assess(candidate, row["matches"]["query"])
        propose(candidate, gap, latex, key, None)
        candidates.append(candidate)
    if query and query.strip():
        try:
            found = await library.search(query.strip(), sources, limit)
        except LibraryError as exc:
            errors["search"] = str(exc)
        else:
            errors.update(found["errors"])
            for record in found["papers"]:
                candidate = await online_candidate(library, record, gap, latex, bib, used, mode)
                candidates.append(candidate)
    candidates.sort(key=lambda c: ("edit" not in c, c["status"] != "same_text"))
    return {
        "gap": gap,
        "candidates": candidates,
        "errors": errors,
        "note": "Check the page and version before using one edit. The server changed no files.",
    }


async def online_candidate(library, record, gap, latex, bib, used, mode):
    raw = (
        record.get("arxiv") or record.get("openalex") or record.get("doi") or record.get("bibcode")
    )
    row = {"title": record["title"], "paper_id": raw, "url": record["url"], "status": "unavailable"}
    if record.get("retracted"):
        return row | {"status": "retracted"}
    if not raw:
        return row | {"message": "No paper ID found."}
    try:
        copy = await open_copy(library, raw, gap["claim"], None, mode, 3)
    except (ValueError, LibraryError) as exc:
        return row | {"message": str(exc)}
    row.update(title=copy["paper"]["title"], url=copy["url"] or row["url"], version=copy["version"])
    if copy["retracted"]:
        return row | {"status": "retracted"}
    if copy["status"] != "ready":
        return row | {"message": copy["message"]}
    row.update(file=copy["file"], claim=gap["claim"], mode=copy["mode"])
    if "warning" in copy:
        row["warning"] = copy["warning"]
    # Build the page citation only after checking for key collisions.
    for hit in copy["matches"]:
        hit.pop("latex", None)
    assess(row, copy["matches"])
    try:
        key, entry = select_key(bib, used, copy)
    except ValueError as exc:
        return row | {"message": str(exc)}
    propose(row, gap, latex, key, entry)
    if "edit" in row:
        used.add(key.casefold())
        row["notes"] = copy.get("citation", {}).get("notes", [])
    return row
