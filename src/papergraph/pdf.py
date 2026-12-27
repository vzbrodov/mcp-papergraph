"""Read PDFs from the session or a folder chosen by the server owner."""

import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Lock, Timer

MAX_BYTES = 32 * 1024 * 1024
MAX_PAGES = 200
MAX_TEXT = 2_000_000
PAGE_SLICE = 8000
HEADING = re.compile(
    r"(?:\d{1,2}(?:\.\d{1,2})*\.?\s+[A-Z][^\n]{1,88}"
    r"|(?i:abstract|introduction|background|materials and methods|methods|data|results|"
    r"discussion|limitations|conclusions?|references|bibliography|acknowledg[e]?ments))"
)
EQUATION = re.compile(r"\((\d{1,3}[a-z]?)\)\s*$")


def document_env() -> dict[str, str]:
    """Pass only system, locale and resource settings to Poppler and TeX."""
    names = (
        "PATH",
        "HOME",
        "TMPDIR",
        "TMP",
        "TEMP",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "SOURCE_DATE_EPOCH",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "XDG_DATA_DIRS",
        "FONTCONFIG_FILE",
        "FONTCONFIG_PATH",
        "TEXMFHOME",
        "TEXMFLOCAL",
        "SYSTEMROOT",
        "WINDIR",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
    )
    return {name: os.environ[name] for name in names if name in os.environ}


def folder() -> Path:
    value = os.getenv("PAPERGRAPH_PDF_DIR")
    if not value or not Path(value).is_absolute() or not Path(value).is_dir():
        raise ValueError("Set PAPERGRAPH_PDF_DIR to the full path of a folder with PDFs.")
    return Path(value).resolve()


def valid_name(name: str) -> bool:
    return (
        name.lower().endswith(".pdf")
        and not name.startswith(".")
        and not re.search(r"[/\\:\x00-\x1f]", name)
    )


def list_files(offset: int, limit: int) -> dict:
    names = sorted(
        p.name
        for p in folder().iterdir()
        if valid_name(p.name) and not p.is_symlink() and p.is_file()
    )
    end = offset + limit
    return {
        "files": names[offset:end],
        "total": len(names),
        "next_offset": end if end < len(names) else None,
    }


@dataclass(frozen=True)
class Page:
    number: int
    printed: str | None
    text: str
    previous_section: str | None
    headings: list[tuple[int, str]]
    equations: list[dict]

    def location(self, offset: int) -> dict:
        section = next(
            (s for start, s in reversed(self.headings) if start <= offset), self.previous_section
        )
        return {
            "page": self.number,
            "printed_page": self.printed,
            "section": section,
            "offset": offset,
        }


def parse_pages(text: str) -> list[Page]:
    pages = []
    section = None
    parts = text.removesuffix("\f").split("\f")
    if len(parts) > MAX_PAGES:
        raise ValueError(f"Use a PDF with up to {MAX_PAGES} pages.")
    for number, raw in enumerate(parts, 1):
        body = raw.strip()
        footer = re.search(r"\bPage\s+(\d+)\s+of\s+\d+\s*$", body, re.IGNORECASE)
        previous = section
        headings = []
        equations = []
        offset = 0
        for line in body.splitlines(keepends=True):
            label = line.strip()
            if re.search(r"\s{3,}Abstract$", label):
                label = "Abstract"
            if HEADING.fullmatch(label) and not label.endswith((".", "?", "!")):
                section = label
                headings.append((offset, label))
            if (match := EQUATION.search(label)) and (
                label.startswith("(") or re.search(r"[=∼≈≤≥∝∑]|\s{4,}\(", label)
            ):
                equations.append({"label": match[1], "offset": offset})
            offset += len(line)
        pages.append(
            Page(number, footer[1] if footer else None, body, previous, headings, equations)
        )
    return pages


# Session handles use a colon, which is never valid in a local file name.
class SessionPDFs:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = Lock()

    def store(self, url: str, data: bytes) -> str:
        name = "open:" + sha256(data).hexdigest() + ".pdf"
        with self.lock:
            self.entries[name] = (url, data)
            self.entries.move_to_end(name)
            while (
                len(self.entries) > 5
                or sum(len(body) for _, body in self.entries.values()) > 64 * 1024 * 1024
            ):
                self.entries.popitem(last=False)
        return name

    def find(self, url: str) -> str | None:
        with self.lock:
            name = next((n for n, (u, _) in self.entries.items() if u == url), None)
            if name:
                self.entries.move_to_end(name)
            return name

    def read(self, name: str) -> bytes:
        with self.lock:
            if name not in self.entries:
                raise ValueError(
                    "This PDF is no longer in memory. Call open_paper or open_zotero_item again."
                )
            self.entries.move_to_end(name)
            return self.entries[name][1]


session_pdfs = SessionPDFs()


@contextmanager
def pdf_stream(filename: str):
    if filename.startswith("open:"):
        data = session_pdfs.read(filename)
        with tempfile.TemporaryFile() as stream:
            stream.write(data)
            stream.seek(0)
            yield stream
        return
    if not valid_name(filename):
        raise ValueError("Use a PDF file name from list_pdfs, with no folder or URL.")
    with local_stream(folder() / filename) as stream:
        yield stream


@contextmanager
def local_stream(path: Path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("PDF not found. Check the folder or download the file first.")
    # Pass the open file on stdin. No user value becomes a command or a flag.
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb", buffering=0) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError("Use a regular PDF file up to 32 MiB.")
        if b"%PDF-" not in stream.read(1024):
            raise ValueError("This file has no PDF header.")
        stream.seek(0)
        yield stream


def convert(filename: str, program: str, options: list[str]) -> bytes:
    executable = shutil.which(program)
    if executable is None:
        raise ValueError(f"Install Poppler with {program} to read PDFs.")

    with pdf_stream(filename) as stream:
        # Stop a large output before buffering the complete document in memory.
        limit = MAX_TEXT if program == "pdftotext" else 8 * 1024 * 1024
        with subprocess.Popen(
            [executable, *options],
            stdin=stream,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=document_env(),
        ) as process:
            timer = Timer(20, process.kill)
            timer.start()
            try:
                data = process.stdout.read(limit + 1)
                if len(data) > limit:
                    process.kill()
                    raise ValueError("The PDF output is too large. Try a smaller file.")
                status = process.wait()
            finally:
                timer.cancel()
    if status:
        raise ValueError("Could not read the PDF. Check the file, page number or 20 second limit.")
    return data


def page_png(filename: str, page: int) -> bytes:
    image = convert(
        filename,
        "pdftoppm",
        ["-f", str(page), "-l", str(page), "-singlefile", "-scale-to", "1500", "-png", "-"],
    )
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Could not show this page. Check the page number.")
    return image


def load_pdf(filename: str) -> list[Page]:
    data = convert(
        filename, "pdftotext", ["-layout", "-enc", "UTF-8", "-l", str(MAX_PAGES + 1), "-", "-"]
    )
    pages = parse_pages(data.decode("utf-8", errors="replace"))
    if not any(page.text for page in pages):
        raise ValueError("No text found. Run OCR on scanned pages first.")
    return pages


def read_page(filename: str, page: int, offset: int) -> dict:
    pages = load_pdf(filename)
    if not 1 <= page <= len(pages):
        raise ValueError(f"Choose a PDF page from 1 to {len(pages)}.")
    current = pages[page - 1]
    if offset > len(current.text):
        raise ValueError("The offset is past the end of the page.")
    end = offset + PAGE_SLICE
    return {
        "file": filename,
        "pages": len(pages),
        **current.location(offset),
        "text": current.text[offset:end],
        "next_offset": end if end < len(current.text) else None,
        "headings": [{"offset": pos, "name": title} for pos, title in current.headings],
        "equations": current.equations,
        "note": "Check formulas and tables in the PDF."
        if current.text
        else "No text on this page.",
    }
