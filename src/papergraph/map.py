"""Map direct citation links recorded by OpenAlex."""

import re
from collections import Counter
from textwrap import wrap

from .library import OPENALEX, Library, LibraryError, safe
from .records import identifier, openalex


def work_id(raw: str) -> str:
    source, value = identifier(raw)
    if source != "openalex":
        raise LibraryError("OpenAlex sent an invalid work ID.")
    return value


def references(record: dict) -> set[str]:
    return {work_id(ref) for ref in record["referenced_works"]}


def diagrams(nodes: list[dict], edges: list[dict]) -> dict:
    """Keep user code, style commands and links out of graph labels."""
    mermaid = ["flowchart LR"]
    dot = [
        "digraph papers {",
        "  rankdir=LR",
        (
            '  graph [bgcolor="white", pad=0.35, nodesep=0.35, ranksep=0.8, '
            'label="Arrows point to the cited paper", labelloc=b, fontname="Helvetica", '
            'fontsize=11, fontcolor="#536575"]'
        ),
        (
            '  node [shape=box, style="rounded,filled", color="#b3c5ce", fillcolor="#f4f8fa", '
            'fontname="Helvetica", fontsize=12, margin="0.18,0.13"]'
        ),
        '  edge [color="#557481", arrowsize=0.75]',
        "  { rank=same " + " ".join(n["openalex"] for n in nodes if n["seed"]) + " }",
    ]
    for node in nodes:
        ref = node["openalex"]
        title = " ".join(re.sub(r"[^\w .,:?-]", " ", node["title"]).split())
        if len(title) > 48:
            title = title[:45].rstrip() + "..."
        label = f"{node.get('year') or 'n.d.'} - {title or ref}"
        lines = [f"{node.get('year') or 'n.d.'}  /  {ref}", *wrap(title, width=26)]
        caption = "\\n".join(lines)
        style = ""
        if node["seed"]:
            mermaid.append(f'  {ref}(["{label}"])')
            style = ', fillcolor="#153757", color="#153757", fontcolor="white"'
        else:
            mermaid.append(f'  {ref}["{label}"]')
            if node["shared"]:
                style = ', fillcolor="#d4f5e6", color="#408567", fontcolor="#124936"'
        dot.append(f'  {ref} [label="{caption}"{style}]')
    for edge in edges:
        mermaid.append(f"  {edge['from']} --> {edge['to']}")
        dot.append(f"  {edge['from']} -> {edge['to']}")
    return {"mermaid": "\n".join(mermaid), "dot": "\n".join([*dot, "}"])}


async def citation_map(library: Library, paper_ids: list[str], limit: int) -> dict:
    records = {}
    seeds = []
    for raw in dict.fromkeys(paper_ids):
        data = await library.work(raw)
        ref = work_id(data["id"])
        source, requested = identifier(raw)
        if source == "openalex" and requested != ref:
            raise LibraryError("OpenAlex returned a different work ID. Check the paper.")
        if ref not in records:
            records[ref] = data
            seeds.append(ref)

    # Prefer references shared by several seeds. Break ties in source order.
    counts = Counter()
    for ref in seeds:
        seen = set(seeds)
        for link in records[ref]["referenced_works"]:
            target = work_id(link)
            if target not in seen:
                counts[target] += 1
                seen.add(target)
    chosen = [ref for ref, _ in counts.most_common(limit)]
    warnings = []
    if len(seeds) < len(paper_ids):
        warnings.append("Some input IDs point to the same OpenAlex work. Check the versions.")
    if chosen:
        try:
            data = await safe(
                library.fetch(OPENALEX, filter="openalex:" + "|".join(chosen), per_page=len(chosen))
            )
            matches = {work_id(r["id"]): r for r in data["results"]}
            for ref in chosen:
                if ref in matches:
                    records[ref] = matches[ref]
            if not set(chosen).issubset(records):
                warnings.append("OpenAlex did not return every selected reference.")
        except LibraryError as exc:
            warnings.append(f"Could not load references. {exc}")

    try:
        data = await safe(
            library.fetch(
                OPENALEX,
                filter="cites:" + "|".join(seeds),
                sort="publication_date:desc",
                per_page=limit + len(seeds),
            )
        )
        added = 0
        for record in data["results"]:
            ref = work_id(record["id"])
            if ref in records or not references(record).intersection(seeds):
                continue
            records[ref] = record
            added += 1
            if added == limit:
                break
    except LibraryError as exc:
        warnings.append(f"Could not load recent citations. {exc}")

    nodes = []
    edges = []
    for ref, record in records.items():
        row = openalex(record).summary()
        row.update(openalex=ref, seed=ref in seeds, shared=counts[ref] > 1)
        nodes.append(row)
        for target in sorted(references(record).intersection(records) - {ref}):
            edges.append({"from": ref, "to": target})
    return {
        "seeds": seeds,
        "nodes": nodes,
        "edges": edges,
        "shared_references": [ref for ref in chosen if counts[ref] > 1 and ref in records],
        "reference_count": len(counts),
        "warnings": warnings,
        "note": "Each arrow points to a paper the first paper cites. This is a sample. OpenAlex can miss links.",
        **diagrams(nodes, edges),
    }
