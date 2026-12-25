"""Compare two PDF texts and keep the page coordinates of each passage."""

import asyncio
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property
from typing import Literal

from .audit import NEGATION
from .latex import page_cite
from .library import Library, LibraryError
from .literature import plain
from .open_paper import open_copy
from .pdf import EQUATION, Page, load_pdf
from .watches import split_version

Focus = Literal["all", "numbers", "equations", "sections", "conclusions", "negation"]
SECTION_NUMBER = re.compile(r"^\d+(?:\.\d+)*\.?\s+")
VALUE = re.compile(r"[+-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?%?")
SENTENCE = re.compile(r"\S.*?(?:[.!?](?=\s|$)|\Z)", re.DOTALL)
MAX_UNITS = 8000


@dataclass
class Passage:
    kind: str
    text: str
    location: dict
    label: str | None = None

    def key(self):
        body = " ".join(self.text.split())
        if self.kind == "sections":
            body = SECTION_NUMBER.sub("", body)
        elif self.label:
            body = EQUATION.sub("", body).strip()
        return self.kind, body

    @cached_property
    def tokens(self):
        body = VALUE.sub("#", self.key()[1].lower())
        return set(re.findall(r"\w+|[^\w\s]", body))

    def values(self):
        if self.kind == "sections":
            return []
        return VALUE.findall(self.key()[1].replace("−", "-").replace(" %", "%"))

    def hit(self, source):
        result = self.location | {"text": self.text}
        if values := self.values():
            result["values"] = values
        if self.label:
            result["equation"] = self.label
        if "url" in source:
            result["page_url"] = f"{source['url']}#page={result['page']}"
        if "citation" in source:
            result["latex"] = page_cite(source["citation"]["key"], result)
        return result


def collect_page(page: Page, result: list[Passage], include_references: bool, skip: bool) -> bool:
    headings = dict(page.headings)
    equations = {eq["offset"]: eq["label"] for eq in page.equations}
    start = None

    def add(kind, begin, end, label=None):
        # Keep the original text so read_pdf can find it at this exact offset.
        while begin < end:
            stop = min(begin + 600, end)
            if stop < end:
                space = page.text.rfind(" ", begin + 300, stop)
                if space > 0:
                    stop = space
            text = page.text[begin:stop].rstrip()
            if text:
                result.append(Passage(kind, text, page.location(begin), label))
                if len(result) > MAX_UNITS:
                    raise ValueError("Too many passages. Compare shorter PDFs.")
            begin = stop
            while begin < end and page.text[begin].isspace():
                begin += 1

    def flush(end):
        if start is not None:
            for match in SENTENCE.finditer(page.text, start, end):
                add("text", match.start(), match.end())

    offset = 0
    for raw in page.text.splitlines(keepends=True):
        pos = offset
        offset += len(raw)
        line = raw.strip()
        heading = headings.get(pos)
        label = equations.get(pos)
        footer = offset == len(page.text) and re.fullmatch(
            r"(?:Page\s+)?\d+(?:\s+of\s+\d+)?", line, re.IGNORECASE
        )
        if heading:
            skip = not include_references and SECTION_NUMBER.sub("", heading).lower() in {
                "references",
                "bibliography",
            }
        equation = label or (
            len(line) <= 120 and re.search(r"[=≈≤≥∝]", line) and not line.endswith((".", "!", "?"))
        )
        stamp = re.fullmatch(r"arXiv:\S+v\d+\s+\[[^]]+\]\s+\d+\s+\w+\s+\d{4}", line)
        if line and not (skip or stamp or footer or heading or equation):
            if start is None:
                start = pos
            continue
        flush(pos)
        start = None
        if not skip and (heading or equation):
            begin = pos + len(raw) - len(raw.lstrip())
            add("sections" if heading else "equations", begin, begin + len(line), label)
    flush(offset)
    return skip


def passages(pages: list[Page], include_references: bool) -> list[Passage]:
    result = []
    skip = False
    for page in pages:
        skip = collect_page(page, result, include_references, skip)
    if not result:
        raise ValueError("No text to compare. Check the PDF or run OCR first.")
    return result


def similarity(a, b):
    if a.kind != b.kind:
        return 0
    if a.label and a.label == b.label:
        return 1
    left, right = a.key()[1], b.key()[1]
    if left == right:
        return 1
    if a.kind == "sections":
        return 0.5
    return 2 * len(a.tokens & b.tokens) / max(1, len(a.tokens) + len(b.tokens))


def align(old, new):
    matcher = SequenceMatcher(None, [p.key() for p in old], [p.key() for p in new])
    for tag, i, end, j, stop in matcher.get_opcodes():
        if tag == "equal":
            continue
        # Match nearby edits without comparing every sentence to every other one.
        while i < end and j < stop:
            score, negative_index = max(
                (similarity(old[i], new[k]), -k) for k in range(j, min(j + 5, stop))
            )
            if score < 0.5:
                yield old[i], None
            else:
                while j < -negative_index:
                    yield None, new[j]
                    j += 1
                if old[i].key() != new[j].key():
                    yield old[i], new[j]
                j += 1
            i += 1
        for p in old[i:end]:
            yield p, None
        for p in new[j:stop]:
            yield None, p


def flags(before, after):
    parts = [p for p in (before, after) if p]
    tags = []
    if parts[0].kind != "text":
        tags.append(parts[0].kind)
    if any(
        re.search(r"\bconclusions?\b", p.location["section"] or "", re.IGNORECASE) for p in parts
    ):
        tags.append("conclusions")
    if (before.values() if before else []) != (after.values() if after else []):
        tags.append("numbers")
    if bool(before and NEGATION.search(before.text)) != bool(after and NEGATION.search(after.text)):
        tags.append("negation")
    return tags


def markdown(result):
    lines = ["# Version changes", ""]
    for name in ("previous", "current"):
        source = result[name]
        lines.append(f"- {name.title()} PDF — {plain(source.get('paper_id', source['file']))}")
    lines.extend(["", f"Showing {len(result['changes'])} of {result['total']} matches.", ""])
    for number, change in enumerate(result["changes"], result["offset"] + 1):
        title = change["status"].title()
        if change["flags"]:
            title += " — " + ", ".join(change["flags"])
        lines.extend([f"## {number}. {title}", ""])
        for side in ("before", "after"):
            if hit := change[side]:
                page = f"PDF p. {hit['page']}"
                if "page_url" in hit:
                    page = f"[{page}]({hit['page_url']})"
                if hit["section"] and "sections" not in change["flags"]:
                    page += ", " + plain(hit["section"])
                lines.append(f"- **{side.title()}** ({page}) — {plain(hit['text'])}")
        lines.append("")
    return "\n".join([*lines, result["note"]])


def compare(previous, current, focus: Focus, offset: int, limit: int, include_references: bool):
    try:
        old, new = [passages(load_pdf(s["file"]), include_references) for s in (previous, current)]
    except OSError:
        raise ValueError("Could not read a PDF. Check both files.") from None
    counts = Counter(added=0, removed=0, changed=0)
    totals = Counter()
    changes = []
    total = 0
    for a, b in align(old, new):
        status = "changed" if a and b else "added" if b else "removed"
        tags = flags(a, b)
        counts[status] += 1
        totals.update(tags)
        if focus != "all" and focus not in tags:
            continue
        if offset <= total < offset + limit:
            changes.append(
                {
                    "status": status,
                    "flags": tags,
                    "before": a.hit(previous) if a else None,
                    "after": b.hit(current) if b else None,
                }
            )
        total += 1
    result = {
        "previous": previous,
        "current": current,
        "counts": dict(counts),
        "flag_counts": dict(totals),
        "focus": focus,
        "total": total,
        "offset": offset,
        "changes": changes,
        "next_offset": offset + limit if offset + limit < total else None,
        "include_references": include_references,
        "note": "This compares PDF text. Layout changes can move words or hide symbols. "
        "Check equations and results on the original pages.",
    }
    return result | {"markdown": markdown(result)}


async def arxiv(library: Library, previous_id: str, paper_id: str, **options):
    base, first = split_version(previous_id)
    other, last = split_version(paper_id)
    if base != other or not 0 < first < last:
        raise ValueError("Use two versions of the same arXiv paper, with the older version first.")
    sources = []
    for version in (first, last):
        value = f"{base}v{version}"
        opened = await open_copy(library, value, None, None, "keyword", 1)
        if opened["status"] != "ready":
            raise LibraryError(f"Could not open {value}. {opened['message']}")
        sources.append(
            {
                "paper_id": value,
                **{
                    k: opened[k]
                    for k in ("file", "url", "citation", "citation_error")
                    if k in opened
                },
            }
        )
    return await asyncio.to_thread(compare, *sources, **options)
