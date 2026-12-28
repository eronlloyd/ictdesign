"""One SQLite database for the markups of many PDFs (#725 phases 1 and 2).

``Store`` keeps every file a scan has seen (path, SHA-256, size, pages, whether it was read
or why not), every markup read from it with its replies, and a row for each run. A file is
known by its path; read again, its markups are replaced. ``changed`` tells a scan whether a
file needs reading, so a rerun reads only new or changed files and an interrupted run picks
up where it stopped. ``markups`` gives back ``Markup`` objects, and ``rows`` / ``to_csv`` /
``to_jsonl`` give the punch list across every file.

The database is a plain file that any SQLite tool opens. Python's own ``sqlite3`` writes it,
so it needs nothing installed.

>>> from ictdesign.markups import Store, read_markups, sample_pdf
>>> store = Store(":memory:")
>>> run = store.start_run({"paths": ["sample.pdf"]})
>>> fid = store.put_file("sets/sample.pdf", sha256="ab12", size_bytes=1000, pages=1,
...                      markups=read_markups(sample_pdf()), run=run)
>>> [(m.sheet, m.kind, m.status) for m in store.markups()]
[('T-101', 'cloud', 'Accepted')]
>>> store.changed("sets/sample.pdf", "ab12"), store.changed("sets/sample.pdf", "cd34")
(False, True)
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .read import Markup, MarkupError, Reply
from .report import COLUMNS, rows, to_json

__all__ = ["SCHEMA_VERSION", "FileRecord", "Store", "markup_from_json"]

SCHEMA_VERSION = 2  # 2: markups.flattened

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, started TEXT NOT NULL, finished TEXT, version TEXT NOT NULL,
    args TEXT NOT NULL, seen INTEGER DEFAULT 0, read INTEGER DEFAULT 0,
    cached INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, markups INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL, pages INTEGER, status TEXT NOT NULL, error TEXT DEFAULT '',
    read_s REAL, run INTEGER REFERENCES runs(id), flattened INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS markups (
    id INTEGER PRIMARY KEY, file INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    page INTEGER NOT NULL, sheet TEXT, number INTEGER, nm TEXT, kind TEXT, subtype TEXT,
    subject TEXT, author TEXT, created TEXT, modified TEXT, status TEXT, open INTEGER,
    layer TEXT, color TEXT, text TEXT, x_mm REAL, y_mm REAL, width_mm REAL, height_mm REAL,
    data TEXT NOT NULL, flattened INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY, markup INTEGER NOT NULL REFERENCES markups(id) ON DELETE CASCADE,
    author TEXT, text TEXT, created TEXT, state TEXT);
CREATE INDEX IF NOT EXISTS markups_file ON markups(file);
CREATE INDEX IF NOT EXISTS markups_sheet ON markups(sheet);
CREATE INDEX IF NOT EXISTS markups_author ON markups(author);
CREATE INDEX IF NOT EXISTS markups_status ON markups(status, open);
CREATE INDEX IF NOT EXISTS replies_markup ON replies(markup);
"""
_INDEXES = "CREATE INDEX IF NOT EXISTS markups_flattened ON markups(flattened);"


_FILE = ("SELECT id, path, sha256, size_bytes, pages, status, error, read_s, run, flattened "
         "FROM files")  # fmt: skip


def _record(r) -> FileRecord:
    fid, path, sha256, size_bytes, pages, status, error, read_s, run, flattened = r
    return FileRecord(fid, path, sha256, size_bytes, pages, status, error, read_s, run,
                      bool(flattened))  # fmt: skip


@dataclass(frozen=True, slots=True)
class FileRecord:
    """A file the store knows: its ``path``, ``sha256``, size, page count, ``status``
    (``read``, or ``failed`` with the ``error``), how long it took and the run that read
    it."""

    id: int
    path: str
    sha256: str
    size_bytes: int
    pages: int | None
    status: str
    error: str
    read_s: float | None
    run: int | None
    flattened: bool = False  # whether the read also looked for flattened markups


def _when(text) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def markup_from_json(d: dict) -> Markup:
    """A ``Markup`` back from its JSON form (``report.to_json``).

    Parameters
    ----------
    d
        One markup as ``to_json`` gives it.

    Returns
    -------
    Markup
        The markup.
    """
    return Markup(
        id=d["id"], page=d["page"], sheet=d["sheet"], kind=d["kind"], subtype=d["subtype"],
        box_pt=tuple(d["box_pt"]), box_mm=tuple(d["box_mm"]), text=d["text"],
        subject=d["subject"], author=d["author"], created=_when(d["created"]),
        modified=_when(d["modified"]), status=d["status"], layer=d["layer"], color=d["color"],
        intent=d["intent"], label=d["label"],
        points_mm=tuple(tuple(p) for p in d["points_mm"]), columns=tuple(d["columns"]),
        replies=tuple(Reply(r["author"], r["text"], _when(r["created"]), r["state"],
                            r["state_model"], r.get("id", "")) for r in d["replies"]),
        number=d["number"], flattened=bool(d.get("flattened", False)),
        leaders_mm=tuple(tuple(tuple(p) for p in q) for q in d.get("leaders_mm", ())),
        raw=tuple(d["raw"].items()),
    )  # fmt: skip


class Store:
    """The markups of many PDFs in one SQLite database at ``path`` (``":memory:"`` for one
    in memory), made on first use.

    Parameters
    ----------
    path
        The database file.

    Raises
    ------
    MarkupError
        If the file isn't a store this version can read.
    """

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self.db = sqlite3.connect(self.path)
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.executescript(_SCHEMA)
            got = self.db.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        except sqlite3.DatabaseError as e:
            raise MarkupError(f"{self.path} is not a markup store: {e}.") from None
        if got is None:
            self.db.execute("INSERT INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
        elif int(got[0]) > SCHEMA_VERSION:
            raise MarkupError(f"{self.path} was written by a newer ictdesign (schema {got[0]}).")
        elif int(got[0]) < 2:  # schema 1 had no flattened column: every markup was live
            for table in ("files", "markups"):
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN flattened INTEGER NOT NULL "
                                "DEFAULT 0")  # fmt: skip
            self.db.execute("UPDATE meta SET value = ? WHERE key = 'schema'",
                            (str(SCHEMA_VERSION),))  # fmt: skip
        self.db.executescript(_INDEXES)
        self.db.commit()

    def close(self) -> None:
        """Close the database."""
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # runs
    def start_run(self, args: dict) -> int:
        """Record a run starting, with the ``args`` it was given; returns its id."""
        from .. import __version__

        now = datetime.now(UTC).isoformat(timespec="seconds")
        cur = self.db.execute("INSERT INTO runs (started, version, args) VALUES (?, ?, ?)",
                              (now, __version__, json.dumps(args, sort_keys=True)))  # fmt: skip
        self.db.commit()
        return int(cur.lastrowid or 0)

    def finish_run(self, run: int, *, seen: int, read: int, cached: int, failed: int,
                   markups: int) -> None:  # fmt: skip
        """Record a run's end and its counts."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self.db.execute(
            "UPDATE runs SET finished = ?, seen = ?, read = ?, cached = ?, failed = ?, "
            "markups = ? WHERE id = ?",
            (now, seen, read, cached, failed, markups, run),
        )
        self.db.commit()

    def runs(self) -> list[dict]:
        """Every run, oldest first, as dicts."""
        cur = self.db.execute("SELECT * FROM runs ORDER BY id")
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r, strict=True)) for r in cur]

    # files
    def file(self, path: str) -> FileRecord | None:
        """The record of the file at ``path``, or None."""
        r = self.db.execute(_FILE + " WHERE path = ?", (path,)).fetchone()
        return _record(r) if r else None

    def files(self, status: str | None = None) -> list[FileRecord]:
        """Every file, by path, or only those with ``status`` (``read`` or ``failed``)."""
        cur = (self.db.execute(_FILE + " WHERE status = ? ORDER BY path", (status,)) if status
               else self.db.execute(_FILE + " ORDER BY path"))  # fmt: skip
        return [_record(r) for r in cur]

    def changed(self, path: str, sha256: str, *, retry_failed: bool = False,
                flattened: bool = False) -> bool:  # fmt: skip
        """Whether the file at ``path`` needs reading: new, or changed since it was last
        read (another ``sha256``); with ``retry_failed``, also one that failed last time; with
        ``flattened``, also one read last time without looking for flattened markups."""
        f = self.file(path)
        return (f is None or f.sha256 != sha256 or (retry_failed and f.status != "read")
                or (flattened and f.status == "read" and not f.flattened))  # fmt: skip

    def put_file(self, path: str, *, sha256: str, size_bytes: int, pages: int | None = None,
                 markups: list[Markup] | None = None, error: str = "",
                 read_s: float | None = None, run: int | None = None,
                 flattened: bool = False) -> int:  # fmt: skip
        """Record the file at ``path`` as read with its ``markups``, or, with an ``error``,
        as failed. Markups from an earlier read are replaced. Returns the file's id.

        Parameters
        ----------
        path
            The file's path, as the scan found it.
        sha256
            Its SHA-256, in hex.
        size_bytes
            Its size.
        pages
            Its page count.
        markups
            The markups read from it.
        error
            Why it couldn't be read; empty when it was.
        read_s
            How long reading took.
        run
            The run that read it.
        flattened
            Whether the read also looked for flattened markups.

        Returns
        -------
        int
            The file's id.
        """
        status = "failed" if error else "read"
        with self.db:
            old = self.db.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()
            if old:
                fid = old[0]
                self.db.execute("DELETE FROM markups WHERE file = ?", (fid,))
                self.db.execute(
                    "UPDATE files SET sha256 = ?, size_bytes = ?, pages = ?, status = ?, "
                    "error = ?, read_s = ?, run = ?, flattened = ? WHERE id = ?",
                    (sha256, size_bytes, pages, status, error, read_s, run, int(flattened),
                     fid))  # fmt: skip
            else:
                cur = self.db.execute(
                    "INSERT INTO files (path, sha256, size_bytes, pages, status, error, read_s,"
                    " run, flattened) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (path, sha256, size_bytes, pages, status, error, read_s, run,
                     int(flattened)))  # fmt: skip
                fid = int(cur.lastrowid or 0)
            for m, d in zip(markups or [], to_json(markups or []), strict=True):
                x, y, w, h = m.box_mm
                cur = self.db.execute(
                    "INSERT INTO markups (file, page, sheet, number, nm, kind, subtype, "
                    "subject, author, created, modified, status, open, layer, color, text, "
                    "x_mm, y_mm, width_mm, height_mm, data, flattened) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (fid, m.page, m.sheet, m.number, m.id, m.kind, m.subtype, m.subject,
                     m.author, d["created"], d["modified"], m.status, int(m.open), m.layer,
                     m.color, m.text, x, y, w, h, json.dumps(d, sort_keys=True),
                     int(m.flattened)))  # fmt: skip
                mid = cur.lastrowid
                self.db.executemany(
                    "INSERT INTO replies (markup, author, text, created, state) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [(mid, r.author, r.text, r.created.isoformat() if r.created else "",
                      r.state) for r in m.replies])  # fmt: skip
        return fid

    # markups
    def markups(self, *, path: str | None = None, sheet: str | None = None,
                author: str | None = None, open: bool | None = None,
                flattened: bool | None = None) -> list[Markup]:  # fmt: skip
        """The markups, by file path, page and number, narrowed to one file's ``path``,
        ``sheet`` or ``author``, to those still ``open`` (True) or closed (False), or to the
        ``flattened`` (True) or live (False) ones.

        Parameters
        ----------
        path
            Only this file's.
        sheet
            Only this sheet's.
        author
            Only this author's.
        open
            Only open (True) or closed (False) markups.
        flattened
            Only flattened (True) or live (False) markups.

        Returns
        -------
        list[Markup]
            The markups.
        """
        return [m for _, m in self._query(path=path, sheet=sheet, author=author, open=open,
                                          flattened=flattened)]  # fmt: skip

    def _query(self, **where) -> list[tuple[str, Markup]]:
        sql = "SELECT f.path, m.data FROM markups m JOIN files f ON f.id = m.file"
        clauses, values = [], []
        for key, column in (("path", "f.path"), ("sheet", "m.sheet"), ("author", "m.author")):
            if where.get(key) is not None:
                clauses.append(f"{column} = ?")
                values.append(where[key])
        for key in ("open", "flattened"):
            if where.get(key) is not None:
                clauses.append(f"m.{key} = ?")
                values.append(int(where[key]))
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY f.path, m.page, m.number, m.id"
        return [(p, markup_from_json(json.loads(d))) for p, d in self.db.execute(sql, values)]

    def count(self) -> int:
        """How many markups the store holds."""
        return int(self.db.execute("SELECT COUNT(*) FROM markups").fetchone()[0])

    def rows(self, **where: Any) -> list[dict[str, object]]:
        """The punch list across every file: ``report.rows`` with the file's path first.
        Takes the filters ``markups`` takes."""
        out = []
        for path, m in self._query(**where):
            row = rows([m])[0]
            out.append({"file": path, **row})
        return out

    def to_csv(self, **where: Any) -> str:
        """The punch list across every file as CSV, a ``file`` column first."""
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=("file", *COLUMNS), lineterminator="\n")
        w.writeheader()
        w.writerows(self.rows(**where))
        return buf.getvalue()

    def to_jsonl(self, **where: Any) -> str:
        """Every markup in full, one JSON object a line, with its file's ``path``."""
        lines = []
        for path, m in self._query(**where):
            lines.append(json.dumps({"file": path, **to_json([m])[0]}, sort_keys=True,
                                    ensure_ascii=False))  # fmt: skip
        return "".join(line + "\n" for line in lines)
