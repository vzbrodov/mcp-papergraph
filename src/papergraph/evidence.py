"""Rank passages from local papers. A match is not proof of a claim."""

import html
import re
import unicodedata
from collections import Counter
from itertools import pairwise

from .pdf import Page, load_pdf

DEFAULT_TOPICS = {
    "methods": "methods methodology modelling model fitting procedure experimental",
    "data": "data observations sample dataset measurements participants",
    "results": "results findings found showed measured conclusions",
    "limits": "limitations uncertainty bias assumptions errors caveats",
}
STOP = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "do",
    "does",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "what",
    "which",
    "with",
}
WINDOW = 640


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:\.\d+)?", unicodedata.normalize("NFKC", text).casefold())


def passages(pages: list[Page]):
    # Skip repeated headers without changing the offsets.
    headers = Counter(p.text.split("\n", 1)[0].strip() for p in pages)
    for page in pages:
        text = page.text
        first = text.split("\n", 1)[0]
        start = len(first) if headers[first.strip()] >= 3 and "\n" in text else 0
        boundaries = {start, len(text)}
        boundaries.update(pos for pos, _ in page.headings if pos > start)
        boundaries.update(m.end() for m in re.finditer(r"\n[ \t]*\n", text) if m.end() > start)
        edges = sorted(boundaries)
        for left, right in pairwise(edges):
            pos = left
            while pos < right:
                end = min(right, pos + WINDOW)
                if end < right:
                    space = text.rfind(" ", pos + WINDOW // 2, end)
                    if space != -1:
                        end = space
                raw = text[pos:end]
                excerpt = raw.strip()
                if excerpt:
                    offset = pos + len(raw) - len(raw.lstrip())
                    yield page.location(offset) | {"excerpt": excerpt}
                if end == right:
                    break
                # Start the next window at a word boundary, with some overlap.
                pos = end - 120
                gap = re.search(r"\s+", text[pos:end])
                if gap:
                    pos += gap.end()


def rank(
    chunks: list[dict], query: str, limit: int, include_references: bool = False
) -> list[dict]:
    tokens = [word for word in words(query) if word not in STOP]
    if not tokens:
        raise ValueError("Use at least one search term, such as a name or a number.")
    terms = set(tokens)
    candidates = []
    for chunk in chunks:
        section = chunk["section"] or ""
        if not include_references and re.search(
            r"\b(references|bibliography)$", section, re.IGNORECASE
        ):
            continue
        body = words(chunk["excerpt"])
        matched = terms.intersection(body)
        if not matched:
            continue
        phrase = len(tokens) > 1 and f" {' '.join(tokens)} " in f" {' '.join(body)} "
        score = (
            len(matched),
            phrase,
            len(matched.intersection(words(section))),
            min(len(body), 40),
        )
        candidates.append((score, chunk | {"matched_terms": sorted(matched)}))
    hits = []
    for _, item in sorted(candidates, key=lambda pair: pair[0], reverse=True):
        if any(
            other["page"] == item["page"]
            and max(other["offset"], item["offset"])
            < min(other["offset"] + len(other["excerpt"]), item["offset"] + len(item["excerpt"]))
            for other in hits
        ):
            continue
        hits.append(item)
        if len(hits) == limit:
            break
    return hits


def review(
    files: list[str], topics: dict[str, str], limit: int, include_references: bool = False
) -> dict:
    if not topics or any(
        not name.strip() or not set(words(q)) - STOP for name, q in topics.items()
    ):
        raise ValueError("Give each topic a name and at least one search term.")
    rows = []
    for filename in dict.fromkeys(files):
        try:
            pages = load_pdf(filename)
        except (OSError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Could not open the PDF."
            rows.append({"file": filename, "error": message})
            continue
        chunks = list(passages(pages))
        rows.append(
            {
                "file": filename,
                "pages": len(pages),
                "matches": {
                    name: rank(chunks, query, limit, include_references)
                    for name, query in topics.items()
                },
            }
        )
    return {
        "topics": topics,
        "papers": rows,
        "note": "These are keyword matches. Read the context before you decide what the paper says.",
    }


def table(result: dict) -> str:
    """A compact preview. The full text and offsets are in the matching rows."""

    def cell(text: str) -> str:
        return html.escape(" ".join(text.split())).replace("|", "&#124;").replace("[", "&#91;")

    def preview(hits: list[dict]) -> str:
        if not hits:
            return "No match"
        passage = hits[0]
        text = " ".join(passage["excerpt"].split())
        if len(text) > 180:
            text = text[:180].rsplit(" ", 1)[0] + "…"
        return f"p. {passage['page']} · {cell(text)}"

    topics = result["topics"]
    lines = [
        "| Paper | " + " | ".join(map(cell, topics)) + " |",
        "| --- |" + " --- |" * len(topics),
    ]
    for row in result["papers"]:
        if "error" in row:
            cells = [cell(row["error"])] + ["—"] * (len(topics) - 1)
        else:
            cells = [preview(row["matches"][name]) for name in topics]
        lines.append("| " + cell(row["file"]) + " | " + " | ".join(cells) + " |")
    return "\n".join(lines)
