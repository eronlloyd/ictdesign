"""Read the markups of many PDFs into one store (#725 phase 1).

``scan`` walks folders and globs for PDFs and reads each into a ``Store``, several at a time
(``jobs``). A file is known by its path and its SHA-256: one already read and unchanged is
skipped, so a rerun reads only new or changed files, and a run that stops part way picks up
where it left off, since each file is saved as soon as it is read. A file that can't be read
(encrypted, broken, over ``max_mb`` or over ``timeout_s``) is recorded with the reason and
the run carries on; it is read again once it changes, or with ``retry_failed``. Nothing
leaves the machine.

>>> import tempfile
>>> from pathlib import Path
>>> from ictdesign.markups import sample_pdf, scan
>>> folder = Path(tempfile.mkdtemp())
>>> _ = (folder / "T-101.pdf").write_bytes(sample_pdf())
>>> _ = (folder / "notes.pdf").write_bytes(b"not a pdf")
>>> run = scan([folder], folder / "markups.sqlite")
>>> run.read, run.failed, run.markups
(2, 1, 1)
>>> again = scan([folder], folder / "markups.sqlite")
>>> again.read, again.cached, again.failed
(0, 1, 1)
"""

import fnmatch
import glob
import hashlib
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from .store import Store

__all__ = ["FileResult", "Run", "find_pdfs", "read_file", "scan"]


@dataclass(frozen=True, slots=True)
class FileResult:
    """What reading one file gave: its ``path``, ``sha256``, size, page count and markups,
    or the ``error`` that stopped it, and how long it took."""

    path: str
    sha256: str
    size_bytes: int
    pages: int | None = None
    markups: tuple = ()
    error: str = ""
    read_s: float = 0.0


@dataclass
class Run:
    """A scan's counts: files ``seen``; ``read`` this run (those that failed included);
    skipped as ``cached``, read before and unchanged; ``failed``, those that couldn't be read,
    this run or, unchanged, before; and ``markups`` read; with the store's run id and the
    failures as (path, error)."""

    id: int = 0
    seen: int = 0
    read: int = 0
    cached: int = 0
    failed: int = 0
    markups: int = 0
    failures: list[tuple[str, str]] = field(default_factory=list)
    seconds: float = 0.0


def _excluded(path: Path, exclude: Iterable[str]) -> bool:
    text = path.as_posix()
    return any(fnmatch.fnmatch(text, pat) or fnmatch.fnmatch(path.name, pat) for pat in exclude)


def find_pdfs(paths: Iterable[str | Path], *, exclude: Iterable[str] = ()) -> list[Path]:
    """The PDFs under ``paths``: a file as given, every ``.pdf`` in a folder and its
    subfolders, and the files a glob pattern (``sets/**/*.pdf``) matches; less those matching
    an ``exclude`` pattern (on the whole path or the name), once each, sorted.

    Parameters
    ----------
    paths
        Files, folders and glob patterns.
    exclude
        Patterns to leave out, such as ``*superseded*``.

    Returns
    -------
    list[Path]
        The PDFs.
    """
    exclude = tuple(exclude)
    found: set[Path] = set()
    for p in paths:
        p = Path(p)
        if p.is_dir():
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                found.update(Path(root) / f for f in files if f.lower().endswith(".pdf"))
        elif p.is_file():
            found.add(p)
        else:
            found.update(Path(g) for g in glob.glob(str(p), recursive=True)
                         if Path(g).is_file() and g.lower().endswith(".pdf"))  # fmt: skip
    return sorted(f for f in found if not _excluded(f, exclude))


def _sha256(path: Path) -> tuple[str, int]:
    h, size = hashlib.sha256(), 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def read_file(path: str | Path, *, sha256: str = "", max_mb: float = 200.0,
              flattened: bool = False) -> FileResult:  # fmt: skip
    """Read one PDF's markups, catching what stops it: the result carries the error instead
    of raising, so a batch carries on.

    Parameters
    ----------
    path
        The PDF.
    sha256
        Its SHA-256, if already known.
    max_mb
        Files larger than this are not read.
    flattened
        Also look for flattened markups, by color (``find_flattened`` with no clean copy);
        they come after the live ones, ``flattened`` True. Needs ``ictdesign[markups]``.

    Returns
    -------
    FileResult
        The markups, or the error.
    """
    import logging

    from .read import MarkupError, _open, read_markups

    logging.getLogger("pypdf").setLevel(logging.ERROR)  # the error goes in the result instead
    path = Path(path)
    start = time.perf_counter()
    try:
        digest, size = (sha256, path.stat().st_size) if sha256 else _sha256(path)
    except OSError as e:
        return FileResult(str(path), "", 0, error=f"cannot open: {e.strerror}")
    if size > max_mb * 1e6:
        return FileResult(str(path), digest, size,
                          error=f"larger than {max_mb:g} MB ({size / 1e6:.0f} MB)")  # fmt: skip
    try:
        reader, data = _open(path)
        if reader.is_encrypted:
            return FileResult(str(path), digest, size, error="encrypted")
        pages = len(reader.pages)
        ms = read_markups(data)
        if flattened:
            from dataclasses import replace

            from .flat import find_flattened

            last: dict[int, int] = {}  # numbered on after the page's live markups
            for m in ms:
                last[m.page] = max(last.get(m.page, 0), m.number)
            ms += [replace(f, number=f.number + last.get(f.page, 0)) for f in find_flattened(data)]
    except MarkupError as e:
        return FileResult(str(path), digest, size, error=str(e), read_s=_since(start))
    except Exception as e:
        return FileResult(str(path), digest, size, error=f"{type(e).__name__}: {e}",
                          read_s=_since(start))  # fmt: skip
    return FileResult(str(path), digest, size, pages, tuple(ms), read_s=_since(start))


def _since(start: float) -> float:
    return round(time.perf_counter() - start, 3)


def _worker(
    path: str, sha256: str, max_mb: float, flattened: bool, queue
) -> None:  # pragma: no cover  (runs in a child process)
    queue.put(read_file(path, sha256=sha256, max_mb=max_mb, flattened=flattened))


def _in_processes(todo: list[tuple[Path, str]], jobs: int, timeout_s: float, max_mb: float,
                  flattened: bool = False):  # fmt: skip
    """Read ``todo`` in up to ``jobs`` child processes, a process a file, so one that hangs
    is stopped at ``timeout_s`` without stopping the rest. Yields results as they finish."""
    import multiprocessing as mp
    import queue as queues

    ctx = mp.get_context()
    pending = list(reversed(todo))
    running: dict[str, tuple] = {}  # path -> (process, queue, started, sha256, size)
    while pending or running:
        while pending and len(running) < jobs:
            path, digest = pending.pop()
            q = ctx.Queue()
            proc = ctx.Process(target=_worker, args=(str(path), digest, max_mb, flattened, q),
                               daemon=True)  # fmt: skip
            proc.start()
            running[str(path)] = (proc, q, time.perf_counter(), digest)
        done = []
        for key, (proc, q, started, digest) in running.items():
            try:
                yield q.get(timeout=0.02)
                proc.join()
                done.append(key)
                continue
            except queues.Empty:
                pass
            if not proc.is_alive():  # died without a result
                done.append(key)
                yield FileResult(key, digest, _size(key), error=f"reader stopped ({proc.exitcode})",
                                 read_s=_since(started))  # fmt: skip
            elif timeout_s and time.perf_counter() - started > timeout_s:
                proc.terminate()
                proc.join()
                done.append(key)
                yield FileResult(key, digest, _size(key), error=f"over {timeout_s:g} s",
                                 read_s=_since(started))  # fmt: skip
        for key in done:
            running.pop(key)


def _size(path: str) -> int:
    try:
        return Path(path).stat().st_size
    except OSError:
        return 0


def scan(paths: Iterable[str | Path], db: str | Path | Store, *, exclude: Iterable[str] = (),
         jobs: int = 1, timeout_s: float = 0.0, max_mb: float = 200.0, force: bool = False,
         retry_failed: bool = False, flattened: bool = False,
         progress: Callable[[int, int, FileResult | None], None] | None = None) -> Run:  # fmt: skip
    """Read the markups of every PDF under ``paths`` into the store ``db``.

    Parameters
    ----------
    paths
        Files, folders (walked with their subfolders) and glob patterns.
    db
        The store, or the path of its database file.
    exclude
        Patterns of paths or names to leave out.
    jobs
        How many files to read at once, each in a process of its own.
    timeout_s
        Stop reading a file after this long (0: no limit). A limit reads each file in a
        process of its own, even with one job.
    max_mb
        Leave files larger than this unread, recorded as failed.
    force
        Read every file again, changed or not.
    retry_failed
        Read again the unchanged files that failed last time (left alone by default, so a
        file that times out doesn't cost the limit on every run).
    flattened
        Also look for flattened markups in each file, by color (``read_file``). Files read
        before without looking are read again.
    progress
        Called after each file with (files done, files to do, its result; None for one
        skipped as unchanged).

    Returns
    -------
    Run
        The counts and the failures.
    """
    start = time.perf_counter()
    store = db if isinstance(db, Store) else Store(db)
    try:
        files = find_pdfs(paths, exclude=exclude)
        run = Run(seen=len(files))
        run.id = store.start_run({"paths": [str(p) for p in paths], "exclude": list(exclude),
                                  "jobs": jobs, "timeout_s": timeout_s, "max_mb": max_mb,
                                  "force": force, "flattened": flattened})  # fmt: skip
        todo: list[tuple[Path, str]] = []
        done = 0
        for f in files:
            try:
                digest, _ = _sha256(f)
            except OSError:
                digest = ""
            if (
                not force
                and digest
                and not store.changed(
                    str(f), digest, retry_failed=retry_failed, flattened=flattened
                )
            ):
                record = store.file(str(f))
                if record is not None and record.status == "failed":
                    run.failed += 1  # still failed: unchanged since it failed
                    run.failures.append((str(f), record.error))
                else:
                    run.cached += 1
                done += 1
                if progress:
                    progress(done, len(files), None)
            else:
                todo.append((f, digest))
        if jobs > 1 or timeout_s:
            results = _in_processes(todo, max(1, jobs), timeout_s, max_mb, flattened)
        else:
            results = (read_file(f, sha256=d, max_mb=max_mb, flattened=flattened)
                       for f, d in todo)  # fmt: skip
        for r in results:
            store.put_file(r.path, sha256=r.sha256, size_bytes=r.size_bytes, pages=r.pages,
                           markups=list(r.markups), error=r.error, read_s=r.read_s,
                           run=run.id, flattened=flattened)  # fmt: skip
            run.read += 1
            run.markups += len(r.markups)
            if r.error:
                run.failed += 1
                run.failures.append((r.path, r.error))
            done += 1
            if progress:
                progress(done, len(files), r)
        run.failures.sort()
        run.seconds = _since(start)
        store.finish_run(run.id, seen=run.seen, read=run.read, cached=run.cached,
                         failed=run.failed, markups=run.markups)  # fmt: skip
        return run
    finally:
        if not isinstance(db, Store):
            store.close()
