"""Build a list of citations without writing to the user's files."""

from collections import Counter, defaultdict

from .latex import KEY, SETUP, check, citation, free_key
from .library import Library, LibraryError, safe
from .manuscript import entries, paper_id
from .records import identifier
from .verify import title_text
from .zotero import Zotero, key


def lookup_id(raw: str) -> tuple[str, str]:
    raw = raw.strip()
    if raw.lower().startswith("zotero:"):
        return "zotero", key(raw.split(":", 1)[1])
    return identifier(raw)


async def fetch(library: Library, zotero: Zotero, source: str, value: str) -> dict:
    if source == "zotero":
        record = await safe(zotero.record(value))
        if "citation_error" in record:
            raise ValueError(record["citation_error"])
        return record["citation"] | {"title": record["title"], "year": record.get("year")}
    paper = await safe(library.lookup(value))
    return citation(paper) | {
        "title": paper.title,
        "year": paper.year,
        "retracted": paper.retracted,
    }


async def build(
    library: Library, zotero: Zotero, paper_ids: list[str], bibtex: str = "", latex: str = ""
) -> dict:
    bib = entries(bibtex)
    by_id = defaultdict(list)
    for name, group in bib.items():
        for fields in group:
            if identity := paper_id(fields):
                by_id[identity].append(name)
    counts = Counter(name.casefold() for name in bib)
    reserved = set(counts) | {k.casefold() for k in check(latex, bibtex)["missing"]}
    cache = {}
    selected = {}
    additions = []
    results = []
    for index, raw in enumerate(paper_ids, 1):
        row = {"index": index}
        results.append(row)
        try:
            lookup = lookup_id(raw)
        except ValueError as exc:
            row.update(status="error", message=str(exc))
            continue
        if lookup not in cache:
            try:
                cache[lookup] = await fetch(library, zotero, *lookup)
            except (LibraryError, ValueError) as exc:
                cache[lookup] = {"error": str(exc)}
        item = cache[lookup]
        if "error" in item:
            row.update(status="error", message=item["error"])
            continue

        base = item["key"]
        row.update({k: item[k] for k in ("source", "title", "year", "url", "notes")})
        row["preferred_key"] = base
        if item.get("retracted"):
            row.update(status="review", message="OpenAlex marks this paper as retracted.")
            continue
        # Use the version actually cited. An arXiv record may also list a journal DOI.
        fields = entries(item["bibtex"])[base][0]
        identity = paper_id(fields)
        matches = by_id.get(identity, [])
        if not identity:
            # A Zotero record can have no public ID. Never merge on title alone.
            matches = [
                name
                for name, group in bib.items()
                if fields in group and (name == base or len(fields) > 1)
            ]
        if matches:
            name = matches[0]
            if (
                len(matches) != 1
                or counts[name.casefold()] != 1
                or len(bib[name]) != 1
                or not KEY.fullmatch(name)
            ):
                row.update(status="review", message="Check repeated IDs or invalid BibTeX keys.")
                continue
            title = bib[name][0].get("title")
            if title and title_text(title) != title_text(fields["title"]):
                row.update(status="review", message="The same ID has a different title.")
                continue
            row["status"] = "duplicate" if name in selected else "reused"
        else:
            name = free_key(base, reserved)
            reserved.add(name.casefold())
            counts[name.casefold()] += 1
            bib[name] = [fields]
            if identity:
                by_id[identity].append(name)
            additions.append(item["bibtex"].replace("{" + base + ",", "{" + name + ",", 1))
            row["status"] = "added"
        row["key"] = name
        if name in selected:
            row["same_as"] = selected[name]
        else:
            selected[name] = index
    return {
        "results": results,
        "counts": dict(Counter(r["status"] for r in results)),
        "keys": list(selected),
        "latex": "\\cite{" + ",".join(selected) + "}" if selected else "",
        "append_bibtex": "\n\n".join(additions),
        "setup": SETUP,
    }
