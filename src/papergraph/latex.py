"""Make a BibTeX entry from one record and check simple LaTeX citations."""

import re
import unicodedata
from collections import Counter

from .records import Paper

KEY = re.compile(r"[A-Za-z][A-Za-z0-9:_.-]{0,79}")
SETUP = "\\bibliographystyle{plain}\n\\bibliography{references}"
SPECIAL = {
    "\\": r"\textbackslash{}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    **{c: "\\" + c for c in "#$%&_{}"},
}


def tex(value: str) -> str:
    return "".join(SPECIAL.get(c, c) for c in " ".join(value.split()))


def default_key(paper: Paper) -> str:
    name = paper.authors[0] if paper.authors else ""
    family = name.split(",")[0] if "," in name else (name.split() or [""])[-1]
    ascii_name = unicodedata.normalize("NFKD", family).encode("ascii", "ignore").decode()
    stem = re.sub("[^a-zA-Z]", "", ascii_name)[:24] or "Paper"
    identity = (
        paper.arxiv
        if paper.source == "arxiv"
        else paper.doi or paper.bibcode or paper.openalex or paper.arxiv
    )
    tail = re.sub("[^a-zA-Z0-9]", "", identity or "")[-10:]
    return f"{stem}{paper.year or ''}{tail}"


def citation(paper: Paper, key: str | None = None) -> dict:
    key = key or default_key(paper)
    if not KEY.fullmatch(key):
        raise ValueError("Start the key with a letter. Use letters, digits, dots, colons, _ or -.")
    if paper.authors_cut:
        raise ValueError("The author list is incomplete. Check the full record before you cite it.")
    if not paper.title:
        raise ValueError("The record has no title. Check the source before you cite it.")
    notes = []
    for field in ("authors", "year"):
        if not getattr(paper, field):
            notes.append(f"The source has no {field}. Check the entry.")
    if paper.retracted:
        notes.append("OpenAlex marks this paper as retracted.")
    fields = {
        "author": " and ".join(tex(author) for author in paper.authors),
        "title": "{" + tex(paper.title) + "}",
        "year": str(paper.year or ""),
    }
    kind = "misc"
    if paper.source == "arxiv" or (
        paper.arxiv and (paper.source, paper.kind) in {("ads", "eprint"), ("zotero", "preprint")}
    ):
        fields.update(
            eprint=tex(paper.arxiv), archivePrefix="arXiv", howpublished="arXiv:" + tex(paper.arxiv)
        )
        if paper.doi:
            notes.append(
                f"This cites the preprint. Use DOI {paper.doi} to check the linked version."
            )
    else:
        if paper.kind in {"journal-article", "article"} and paper.venue:
            kind = "article"
            fields["journal"] = tex(paper.venue)
        elif paper.kind in {"proceedings-article", "inproceedings"} and paper.venue:
            kind = "inproceedings"
            fields["booktitle"] = tex(paper.venue)
        elif paper.venue:
            fields["howpublished"] = tex(paper.venue)
        fields.update(
            volume=tex(paper.volume or ""),
            number=tex(paper.issue or ""),
            pages=tex(re.sub(r"(?<=\d)[–-](?=\d)", "--", paper.pages or "")),
            doi=tex(paper.doi or ""),
        )
        if paper.source == "openalex":
            notes.append(
                "Check the author names and the version. OpenAlex can group several versions."
            )
    fields["url"] = tex(paper.url)
    lines = [f"  {name} = {{{value}}}" for name, value in fields.items() if value]
    return {
        "key": key,
        "source": paper.source,
        "url": paper.url,
        "type": kind,
        "bibtex": f"@{kind}{{{key},\n" + ",\n".join(lines) + "\n}",
        "latex": "\\cite{" + key + "}",
        "setup": SETUP,
        "notes": notes,
    }


def free_key(base: str, used: set[str]) -> str:
    """Choose a key outside the set of case-folded keys, within the 80 character limit."""
    key = base
    suffix = 2
    while key.casefold() in used:
        digits = str(suffix)
        key = base[: 80 - len(digits)] + digits
        suffix += 1
    return key


def page_cite(key: str, hit: dict) -> str:
    label = f"p.~{hit['printed_page']}" if hit["printed_page"] else f"PDF p.~{hit['page']}"
    return r"\cite[" + label + "]{" + key + "}"


CITE = re.compile(
    r"\\(?:cite[pt]?|nocite|autocite|parencite|textcite|footcite|citeauthor|citeyear)"
    r"\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^{}]+)\}"
)
ENTRY = re.compile(
    r"@\s*(?!comment\b|string\b|preamble\b)[a-z]+\s*[{(]\s*([^,\s{}()]+)\s*,", re.IGNORECASE
)


def check(latex: str, bibtex: str) -> dict:
    text = re.sub(r"(?<!\\)%[^\n]*", "", latex)
    text = re.sub(
        r"\\begin\{(verbatim|lstlisting|minted)\}.*?\\end\{\1\}", "", text, flags=re.DOTALL
    )
    keys = {k.strip() for group in CITE.findall(text) for k in group.split(",") if k.strip()}
    entries = Counter(ENTRY.findall(re.sub(r"(?m)^\s*%[^\n]*", "", bibtex)))
    all_used = "*" in keys
    keys.discard("*")
    return {
        "missing": sorted(keys - entries.keys()),
        "unused": [] if all_used else sorted(entries.keys() - keys),
        "duplicates": sorted(k for k, count in entries.items() if count > 1),
    }
