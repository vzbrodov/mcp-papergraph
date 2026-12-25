"""Follow literal LaTeX file names without running a TeX engine."""

import asyncio
import os
import re
import stat
from bisect import bisect_right
from contextlib import ExitStack
from pathlib import Path

from .evidence import SearchMode
from .library import Library
from .manuscript import IGNORE, blank, entries
from .submission import plan, run_checks

MAX_FILES = 100
MAX_BYTES = 2_000_000
MAX_EXPANDED = 1_000_000
MAX_INPUTS = 250
MAX_DEPTH = 20
COMMAND = re.compile(
    r"(?<!\\)\\(input|include|includeonly|bibliography|addbibresource|bibliographystyle|"
    r"printbibliography|endinput)\b|(?<!\\)\\end\s*\{document\}"
)
ARGUMENT = re.compile(r"\s*\{([^{}]*)\}")
OPTIONS = re.compile(r"\s*\[[^]]*\]")
BARE = re.compile(r"\s+([^\s{}%\\]+)")


def filename(raw: str, extension: str) -> str:
    name = re.sub(r"^(?:\./)+", "", raw.strip())
    if (
        not name
        or len(name) > 255
        or re.search(r"[\\:~$#%{}\x00-\x1f]", name)
        or any(
            not part or part.startswith(".") or part.endswith((" ", "."))
            for part in name.split("/")
        )
    ):
        raise ValueError(
            "Use a relative file name inside the project. Avoid hidden files and macros."
        )
    if not name.endswith(extension):
        name += extension
    return name


def read_file(root: Path, name: str, remaining: int) -> bytes:
    """Walk from the selected directory. Never follow a link in an input path."""
    parts = name.split("/")
    try:
        with ExitStack() as stack:
            if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                directory = os.open(root, flags)
                stack.callback(os.close, directory)
                for part in parts[:-1]:
                    directory = os.open(part, flags, dir_fd=directory)
                    stack.callback(os.close, directory)
                fd = os.open(
                    parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory
                )
                stream = stack.enter_context(os.fdopen(fd, "rb"))
            else:
                path = root
                for part in parts:
                    path = path / part
                    if path.is_symlink() or path.is_junction():
                        raise ValueError("Links are not allowed in the project.")
                if not path.is_file() or not path.resolve().is_relative_to(root):
                    raise ValueError(f"Check the project file {name}.")
                stream = stack.enter_context(path.open("rb"))
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Use regular files in the project.")
            return stream.read(remaining + 1)
    except OSError:
        raise ValueError(f"Cannot read {name}. Check the file name and avoid links.") from None


class Project:
    def __init__(self, root: Path | None, files: dict[str, str] | None):
        self.files = files
        self.root = None
        if files is None:
            if root is None:
                value = os.getenv("PAPERGRAPH_TEX_DIR")
                if not value or not Path(value).is_absolute():
                    raise ValueError("Pass files or set PAPERGRAPH_TEX_DIR to the project folder.")
                root = Path(value)
            try:
                self.root = root.resolve(strict=True)
            except (OSError, RuntimeError):
                raise ValueError("Check the LaTeX project folder.") from None
        self.texts = {}
        self.newlines = {}
        self.remaining = MAX_BYTES
        self.parts = []
        self.positions = []
        self.origins = []
        self.length = 0
        self.includes = 0
        self.only = None
        self.skipped = []
        self.bibliography = {}
        self.locations = {}

    def read(self, name):
        if name in self.texts:
            return self.texts[name]
        if len(self.texts) >= MAX_FILES:
            raise ValueError(f"Use up to {MAX_FILES} files in a project.")
        if self.files is not None:
            if name not in self.files:
                raise ValueError(f"Add {name} to files.")
            data = self.files[name].encode("utf-8")
        else:
            data = read_file(self.root, name, self.remaining)
        self.remaining -= len(data)
        if self.remaining < 0:
            raise ValueError("Use up to 2 MB of source files.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError(f"Save {name} as UTF-8.") from None
        if "\0" in text:
            raise ValueError(f"Use a plain text file for {name}.")
        self.texts[name] = text
        self.newlines[name] = [m.start() for m in re.finditer("\n", text)]
        return text

    def bibliography_file(self, name):
        if name in self.texts:
            return
        numbers = {}
        try:
            groups = entries(self.read(name), locations=numbers)
        except ValueError as exc:
            raise ValueError(f"{name} — {exc}") from None
        for key, group in groups.items():
            self.bibliography.setdefault(key, []).extend(group)
            self.locations.setdefault(key, []).extend(
                {"file": name, "line": line} for line in numbers[key]
            )

    def append(self, name, pos, text):
        if not text:
            return
        self.positions.append(self.length)
        self.origins.append((name, pos))
        self.parts.append(text)
        self.length += len(text)
        if self.length > MAX_EXPANDED:
            raise ValueError("Use up to one million characters after expanding inputs.")

    def expand(self, name, stack=()):
        if name in stack:
            raise ValueError(f"Input cycle at {name}.")
        self.includes += 1
        if len(stack) >= MAX_DEPTH or self.includes > MAX_INPUTS:
            raise ValueError("Too many nested or repeated inputs.")
        text = self.read(name)
        visible = IGNORE.sub(blank, text)
        pos = 0
        while match := COMMAND.search(visible, pos):
            command = match[1]
            self.append(name, pos, text[pos : match.start()])
            if command is None:
                self.append(name, match.start(), r"\end{document}")
                return True
            if command == "endinput":
                return False
            pos = match.end()
            if command in ("addbibresource", "printbibliography") and (
                options := OPTIONS.match(visible, pos)
            ):
                pos = options.end()
            if command == "printbibliography":
                self.append(name, match.start(), "\n\n")
                continue
            arg = ARGUMENT.match(visible, pos)
            if not arg and command == "input":
                arg = BARE.match(visible, pos)
            line = bisect_right(self.newlines[name], match.start()) + 1
            if not arg:
                raise ValueError(f"{name}, line {line} — Use a literal file name for {command}.")
            pos = arg.end()
            value = arg[1].strip()
            try:
                if command in ("input", "include"):
                    target = filename(value, ".tex")
                    if command == "include":
                        self.append(name, match.start(), "\n\n")
                        if self.only is not None and target not in self.only:
                            self.skipped.append(target)
                            continue
                    if self.expand(target, (*stack, name)):
                        return True
                    if command == "include":
                        self.append(name, match.start(), "\n\n")
                elif command == "includeonly":
                    self.only = {filename(v, ".tex") for v in value.split(",") if v.strip()}
                elif command in ("bibliography", "addbibresource"):
                    for raw in value.split(",") if command == "bibliography" else [value]:
                        self.bibliography_file(filename(raw, ".bib"))
                    self.append(name, match.start(), "\n\n")
            except ValueError as exc:
                raise ValueError(f"{name}, line {line} — {exc}") from None
        self.append(name, pos, text[pos:])
        return False

    def locate(self, pos):
        index = bisect_right(self.positions, pos) - 1
        name, start = self.origins[index]
        return name, start + pos - self.positions[index]

    def locate_row(self, row):
        if "line" in row:
            gap = row["kind"] == "gap"
            pos = row["start"] if gap else row.pop("citation_start")
            name, local = self.locate(pos)
            row.update(tex_file=name, line=bisect_right(self.newlines[name], local) + 1)
            if gap:
                end = row["insert_at"]
                if bisect_right(self.positions, pos) == bisect_right(self.positions, end - 1):
                    row.update(start=local, insert_at=local + end - pos)
                else:
                    del row["start"], row["insert_at"]
        if locations := self.locations.get(row.get("key")):
            row["bib_locations"] = locations[:10]
            if len(locations) > 10:
                row["more_bib_locations"] = len(locations) - 10

    def load(self, main_file):
        main = filename(main_file, ".tex")
        self.expand(main)
        tasks = plan("".join(self.parts), self.bibliography, track=True)
        for row in tasks:
            self.locate_row(row)
        summary = {
            "main_file": main,
            "tex_files": [n for n in self.texts if n.endswith(".tex")],
            "bib_files": [n for n in self.texts if n.endswith(".bib")],
            "skipped": self.skipped,
        }
        return self.bibliography, tasks, summary


async def check_project(
    library: Library,
    main_file: str,
    *,
    root: Path | None = None,
    files: dict[str, str] | None = None,
    pdfs: dict[str, str] | None = None,
    online: bool = False,
    mode: SearchMode = "auto",
    offset: int = 0,
    limit: int | None = None,
) -> dict:
    def load():
        return Project(root, files).load(main_file)

    bibliography, tasks, summary = await asyncio.to_thread(load)
    return await run_checks(
        library, bibliography, tasks, pdfs, online, mode, offset, limit, summary
    )
