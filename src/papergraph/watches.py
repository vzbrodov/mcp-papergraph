"""Keep saved searches and the IDs seen by each search on this computer."""

import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import authors
from .library import ARXIV, Library, LibraryError, arxiv_query, safe
from .records import base_id, identifier

WINDOW = 20


def database() -> Path:
    root = Path(os.environ.get("PAPERGRAPH_WATCH_DIR") or Path.home() / ".papergraph")
    path = root / "watches.sqlite3"
    if not root.is_absolute() or root.is_symlink() or path.is_symlink():
        raise ValueError("Choose an absolute watch folder without symbolic links.")
    return path


@contextmanager
def connect(*, create=False, write=False):
    """Never create a file for a list, preview or missing watch."""
    path = database()
    try:
        if create:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                path.touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                pass
        elif not path.exists() or not path.stat().st_size:
            yield None
            return
        access = "rw" if write else "ro"
        with (
            closing(sqlite3.connect(f"{path.as_uri()}?mode={access}", uri=True, timeout=1)) as db,
            db,
        ):
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if create:
                db.execute("""CREATE TABLE IF NOT EXISTS watches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,
                    spec TEXT NOT NULL, checked TEXT NOT NULL, revision INTEGER DEFAULT 0
                )""")
                db.execute("""CREATE TABLE IF NOT EXISTS seen (
                    watch INTEGER REFERENCES watches(id) ON DELETE CASCADE,
                    paper TEXT NOT NULL, version INTEGER NOT NULL,
                    PRIMARY KEY (watch, paper)
                )""")
            yield db
    except (sqlite3.Error, OSError, json.JSONDecodeError):
        raise ValueError("Cannot open the watch list. Check the folder and try again.") from None


def label(value: str) -> str:
    name = value.strip()
    if not re.fullmatch(r"[\w][\w .-]{0,59}", name):
        raise ValueError("Use a short watch name with letters, numbers, spaces, dots, _ or -.")
    return name


def list_watches() -> dict:
    with connect() as db:
        if db is None:
            return {"watches": []}
        rows = db.execute("""SELECT name, spec, checked,
            (SELECT count(*) FROM seen WHERE watch=watches.id) AS total
            FROM watches ORDER BY name""")
        return {
            "watches": [
                {
                    "name": r["name"],
                    **json.loads(r["spec"]),
                    "last_checked": r["checked"],
                    "seen": r["total"],
                }
                for r in rows
            ]
        }


def find(name: str) -> sqlite3.Row | None:
    with connect() as db:
        return db.execute("SELECT * FROM watches WHERE name=?", (name,)).fetchone() if db else None


def remove(name: str) -> dict:
    name = label(name)
    with connect(write=True) as db:
        if not db or not db.execute("DELETE FROM watches WHERE name=?", (name,)).rowcount:
            raise ValueError("No watch with this name. Use list_watches.")
    return {"removed": name}


def split_version(raw: str) -> tuple[str, int]:
    source, value = identifier(raw)
    if source != "arxiv":
        raise ValueError("Give arXiv IDs to track preprints.")
    base = base_id(value)
    version = int(value[len(base) + 1 :]) if base != value else 0
    if version > 2**63 - 1:
        raise ValueError("Check the arXiv version number.")
    return base, version


def criteria(query, author_id, arxiv_ids, source) -> dict:
    if query is not None and not query.strip():
        raise ValueError("Enter search words or leave out query.")
    source = source or ("openalex" if author_id is not None else "arxiv")
    if arxiv_ids is not None:
        if query or author_id is not None or source != "arxiv" or not arxiv_ids:
            raise ValueError("Use arxiv_ids alone to track specific preprints.")
        versions = {}
        for raw in arxiv_ids:
            base, version = split_version(raw)
            if base in versions:
                raise ValueError("Give each preprint only once.")
            versions[base] = version
        return {"source": source, "arxiv_ids": list(versions)}
    if author_id is not None and (source != "openalex" or not author_id.strip()):
        raise ValueError("Use an OpenAlex author ID or ORCID with OpenAlex.")
    if not query and not author_id:
        raise ValueError("Give a topic, an author ID or a list of arXiv IDs.")
    return {"source": source, "query": query.strip() if query else None, "author_id": author_id}


async def recent(library: Library, spec: dict) -> dict[str, tuple[int, dict]]:
    """Return one row per work, keeping the highest revision in an arXiv response."""
    result = {}
    if spec["source"] == "arxiv":
        ids = spec.get("arxiv_ids")
        params = (
            {"id_list": ",".join(ids)}
            if ids
            else {
                "search_query": arxiv_query(spec["query"]),
                "sortBy": "lastUpdatedDate",
                "sortOrder": "descending",
            }
        )
        papers = await library.fetch(ARXIV, max_results=WINDOW, **params)
        for paper in papers:
            base, version = split_version(paper.arxiv)
            if not version:
                raise LibraryError("arXiv did not return a version. Try again later.")
            if base not in result or result[base][0] < version:
                result[base] = version, paper.summary()
        if ids and set(result) != set(ids):
            raise LibraryError("arXiv did not return all requested IDs. Check the IDs and retry.")
    else:
        if spec.get("author_id"):
            found = await authors.publications(
                library, spec["author_id"], spec["query"], None, None, "newest", WINDOW, 1, False
            )
            # Keep following this profile even if an ORCID later matches a second profile.
            spec["author_id"] = found["author_id"]
            rows = found["papers"]
        else:
            works = await library.works(WINDOW, search=spec["query"], sort="publication_date:desc")
            rows = [paper.summary() for paper in works]
        for row in rows:
            kind, value = identifier(row["openalex"])
            if kind != "openalex":
                raise LibraryError("Check the OpenAlex work ID.")
            result[value] = 0, row
    return result


def record(
    name: str,
    spec: dict,
    previous: sqlite3.Row | None,
    papers: dict[str, tuple[int, dict]],
    pinned: dict[str, int],
    preview: bool,
) -> dict:
    """Save one complete response only if the same watch is still current."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    initial = previous is None
    changes = []
    baseline = []
    with connect(create=initial, write=not preview) as db:
        if initial:
            if db.execute("SELECT 1 FROM watches WHERE name=?", (name,)).fetchone():
                raise ValueError("This watch already exists. Use check_watch.")
            watch_id = db.execute(
                "INSERT INTO watches(name,spec,checked) VALUES(?,?,?)",
                (name, json.dumps(spec), now),
            ).lastrowid
        else:
            watch_id = previous["id"]
            if (
                db is None
                or not db.execute(
                    "SELECT 1 FROM watches WHERE id=? AND revision=?",
                    (watch_id, previous["revision"]),
                ).fetchone()
            ):
                raise ValueError("This watch changed during the check. Use list_watches and retry.")
        for identity, (version, row) in papers.items():
            seen = db.execute(
                "SELECT version FROM seen WHERE watch=? AND paper=?", (watch_id, identity)
            ).fetchone()
            old = seen["version"] if seen else pinned.get(identity)
            if seen and old >= version:
                continue
            item = {"paper_id": row["arxiv"] if version else identity, "paper": row}
            if old and version > old:
                changes.append(item | {"status": "updated", "previous_id": f"{identity}v{old}"})
            elif initial:
                baseline.append(item)
            else:
                changes.append(item | {"status": "new"})
            if not preview:
                db.execute(
                    """INSERT INTO seen(watch,paper,version) VALUES(?,?,?)
                              ON CONFLICT(watch,paper) DO UPDATE SET version=excluded.version""",
                    (watch_id, identity, version),
                )
        if not preview and not initial:
            db.execute(
                "UPDATE watches SET revision=revision+1, checked=? WHERE id=?", (now, watch_id)
            )
    return {
        "name": name,
        **spec,
        "previous_check": previous["checked"] if previous else None,
        "checked_at": now,
        "preview": preview,
        "scanned": len(papers),
        "window_full": len(papers) >= WINDOW,
        "changes": changes,
        "paper_ids": [c["paper_id"] for c in changes],
        **({"baseline": baseline} if initial else {}),
    }


async def save(
    library: Library, name: str, query=None, author_id=None, arxiv_ids=None, source=None
) -> dict:
    name = label(name)
    spec = criteria(query, author_id, arxiv_ids, source)
    if find(name):
        raise ValueError("This watch already exists. Use check_watch.")
    pinned = dict(split_version(raw) for raw in arxiv_ids or [])
    papers = await safe(recent(library, spec))
    if any(papers[base][0] < version for base, version in pinned.items()):
        raise LibraryError("arXiv returned an older revision. Check the version and retry.")
    return record(name, spec, None, papers, pinned, False)


async def check(library: Library, name: str, preview=False) -> dict:
    name = label(name)
    previous = find(name)
    if not previous:
        raise ValueError("No watch with this name. Use list_watches.")
    try:
        spec = json.loads(previous["spec"])
    except json.JSONDecodeError:
        raise ValueError("Cannot read this watch. Check the local database.") from None
    papers = await safe(recent(library, spec))
    return record(name, spec, previous, papers, {}, preview)
