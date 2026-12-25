"""Read common LaTeX citations and literal BibTeX fields without running TeX."""

import re
from bisect import bisect_right

from .latex import CITE
from .records import identifier

IGNORE = re.compile(
    r"(?<!\\)%[^\n]*|\\begin\{(verbatim|lstlisting|minted|comment)\}.*?\\end\{\1\}"
    r"|\\verb\*?([^\w\s]).*?\2",
    re.DOTALL,
)
BREAK = re.compile(
    r"\n[ \t]*\n|\\(?:par\b|(?:sub)*section\*?\{[^{}]*\}|chapter\*?\{[^{}]*\})"
    r"|(?<!\bet al)(?<!\bFig)(?<!\be\.g)(?<!\bi\.e)[.!?;](?=\s|$)"
)
BIB_START = re.compile(r"@([a-zA-Z]+)\s*([{(])")
FIELD = re.compile(r"\s*([a-zA-Z][\w-]*)\s*=\s*(.*)", re.DOTALL)


def blank(match: re.Match) -> str:
    return re.sub(r"[^\n]", " ", match[0])


def spans(latex: str):
    """Keep original line numbers even when skipping notes, comments and code."""
    text = IGNORE.sub(blank, latex)
    start = text.find(r"\begin{document}")
    start = start + len(r"\begin{document}") if start >= 0 else 0
    end = text.find(r"\end{document}", start)
    text = text[:end] if end >= 0 else text
    lines = [m.start() for m in re.finditer("\n", text)]
    # Hide periods in optional notes and keys before looking for sentence ends.
    masked = CITE.sub(lambda m: "X" * len(m[0]), text)
    for boundary in BREAK.finditer(masked, start):
        yield text, start, boundary.start(), lines
        start = boundary.end()
    yield text, start, len(text), lines


def claims(latex: str):
    for text, start, end, lines in spans(latex):
        if CITE.search(text, start, end):
            yield from sentence(text, start, end, lines)


def sentence(text: str, start: int, end: int, lines: list[int], *, track: bool = False):
    raw = text[start:end]
    claim = CITE.sub(" ", raw)
    claim = re.sub(r"\\(?:emph|textbf|textit|mathrm|text)\{([^{}]*)\}", r"\1", claim)
    claim = " ".join(claim.replace("~", " ").replace(r"\%", "%").split()).strip(" ,()")
    first = len(raw) - len(raw.lstrip())
    for cite in CITE.finditer(raw):
        if cite[0].startswith((r"\nocite", r"\citeauthor", r"\citeyear")):
            continue
        for key in dict.fromkeys(k.strip() for k in cite[1].split(",")):
            if key and key != "*":
                row = {
                    "line": bisect_right(lines, start + cite.start()) + 1,
                    "key": key,
                    "claim": claim[:1000],
                    "citation": cite[0][:300],
                    "truncated": len(claim) > 1000,
                }
                if track:
                    row["citation_start"] = start + cite.start()
                if locator := re.search(r"\[(PDF\s+)?p\.[~\s]*(\d+)\]", cite[0], re.IGNORECASE):
                    row["locator"] = {
                        "field": "page" if locator[1] else "printed_page",
                        "number": locator[2],
                    }
                if cite.start() == first and cite[0].startswith(
                    (r"\cite{", r"\citep", r"\parencite")
                ):
                    row["warnings"] = ["Check which sentence this citation belongs to."]
                yield row


def entries(bibtex: str, *, locations: dict[str, list[int]] | None = None) -> dict[str, list[dict]]:
    """Split only on top-level commas. Skip comments, macros and nested field text."""
    text = re.sub(r"(?m)^[ \t]*%[^\n]*", "", bibtex)
    lines = [m.start() for m in re.finditer("\n", text)] if locations is not None else []
    result = {}
    pos = 0
    while match := BIB_START.search(text, pos):
        close = "}" if match[2] == "{" else ")"
        pos = start = match.end()
        depth = 0
        quoted = False
        parts = []
        while pos < len(text):
            char = text[pos]
            pos += 1
            if char == "\\":
                pos += 1
            elif char == "{":
                depth += 1
            elif char == "}" and depth:
                depth -= 1
            elif not depth and char == '"':
                quoted = not quoted
            elif not depth and not quoted and char in (",", close):
                parts.append(text[start : pos - 1].strip())
                start = pos
                if char == close:
                    break
        else:
            raise ValueError("Check the braces or quotes in the BibTeX entry.")
        if match[1].lower() in {"comment", "string", "preamble"} or not parts[0]:
            continue
        fields = {}
        for part in parts[1:]:
            if not (field := FIELD.fullmatch(part)):
                continue
            name, value = field[1].lower(), field[2].strip()
            if value.startswith(("{", '"')):
                value = value[1:-1].strip()
            fields[name] = re.sub(r"\\([_%&#$])", r"\1", value)
        if locations is not None:
            locations.setdefault(parts[0], []).append(bisect_right(lines, match.start()) + 1)
        result.setdefault(parts[0], []).append(fields)
    return result


def paper_id(fields: dict) -> str | None:
    """Prefer the journal DOI. Only pass known identifiers to online tools."""
    accepted = {
        "doi": ("crossref", "arxiv"),
        "eprint": ("arxiv",),
        "bibcode": ("ads",),
        "url": ("crossref", "arxiv", "ads", "openalex"),
    }
    for field, sources in accepted.items():
        value = fields.get(field, "")
        if not value or len(value) > 512:
            continue
        if field == "eprint":
            archive = fields.get("archiveprefix") or fields.get("eprinttype") or "arxiv"
            if archive.casefold() != "arxiv":
                continue
        try:
            source, canonical = identifier(value)
        except ValueError:
            continue
        if source in sources:
            return canonical
    return None
