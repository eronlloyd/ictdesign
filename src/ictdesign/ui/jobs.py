"""One run of a command from the local page: its files, its process and its results.

A job has a folder of its own in the page's temporary folder. The files picked in the browser
are copied there, the command runs in its own process with that folder as its working folder,
and what it wrote is offered for download. The copies are deleted when the command ends, the
results when the page starts another job or stops.
"""

import contextlib
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from .forms import OFFERED, RESULTS, FormError, arguments

_SHOWN_BYTES = 1_000_000  # as much of a command's text as the page shows
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)  # on Windows


class _Source(Protocol):
    def read(self, size: int, /) -> bytes: ...


def safe_path(name: str) -> str:
    """A browser's name for a file, as a path that stays inside the folder it is joined to.

    Parameters
    ----------
    name
        The name, with the folders above it when a folder was picked.

    Returns
    -------
    str
        The path, with forward slashes.

    >>> safe_path("sets/Building 1.pdf"), safe_path("../../etc/passwd"), safe_path("C:\\\\a?.pdf")
    ('sets/Building 1.pdf', 'etc/passwd', 'C_/a_.pdf')
    """
    parts = []
    for part in re.split(r"[\\/]", name):
        part = re.sub(r'[<>:"|?*\x00-\x1f]', "_", part).rstrip(". ")
        if part:
            parts.append(f"_{part}" if _RESERVED.fullmatch(part) else part)
    if not parts:
        raise FormError(f"{name!r} is not a file name")
    return "/".join(parts)


class Job:
    """One run of ``command`` in a new folder under ``parent``."""

    def __init__(self, command: str, parent: Path) -> None:
        if command not in OFFERED:
            raise FormError(f"the page can't run {command!r}")
        self.id = secrets.token_hex(8)
        self.command = command
        self.folder = parent / self.id
        self.work = self.folder / "work"
        (self.work / RESULTS).mkdir(parents=True)
        self.uploads: dict[str, list[str]] = {}
        self.state = "new"
        self.code: int | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()

    def add_file(self, dest: str, name: str, source: _Source, size_bytes: int) -> None:
        """Copy ``size_bytes`` of a picked file from ``source`` into the job's folder.

        Parameters
        ----------
        dest
            The field it was picked for.
        name
            Its name in the browser.
        source
            Where to read it from.
        size_bytes
            How long it is.
        """
        slot = OFFERED[self.command].files.get(dest)
        if slot is None or slot.kind == "write" or self.state != "new":
            raise FormError(f"{dest!r} takes no file")
        given = self.uploads.setdefault(dest, [])
        path = f"{dest}/{safe_path(name)}"
        if slot.kind == "file" and given:
            raise FormError(f"{dest!r} takes one file")
        target = self.work / path
        if target.exists():
            raise FormError(f"two files are named {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as f:
            left = size_bytes
            while left and (chunk := source.read(min(left, 1 << 20))):
                f.write(chunk)
                left -= len(chunk)
        if left:
            raise FormError(f"{name} did not arrive whole")
        given.append(path)

    def start(self, answers: Mapping[str, Any]) -> None:
        """Run the command as its form was answered.

        Parameters
        ----------
        answers
            The answers by field, as :func:`ictdesign.ui.forms.arguments` takes them.
        """
        with self._lock:
            if self.state != "new":
                raise FormError("this has been run already")
            argv = arguments(self.command, answers, self.uploads)
            # -P: the working folder holds the user's files, so nothing is imported from it
            args = [sys.executable, "-P", "-X", "utf8", "-m", "ictdesign", *argv]
            quiet = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            with self._log("out").open("wb") as out, self._log("err").open("wb") as err:
                self._process = subprocess.Popen(
                    args, cwd=self.work, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                    creationflags=quiet, start_new_session=True)  # fmt: skip
            self.state = "running"
        threading.Thread(target=self._wait, args=(self._process,), daemon=True).start()

    def _log(self, name: str) -> Path:
        return self.folder / f"{name}.txt"

    def _wait(self, process: "subprocess.Popen[bytes]") -> None:
        code = process.wait()
        for dest in self.uploads:
            shutil.rmtree(self.work / dest, ignore_errors=True)
        with self._lock:
            self.code = code
            if self.state == "running":
                self.state = "done"

    def cancel(self) -> None:
        """Stop the command, and any process it started."""
        with self._lock:
            process = self._process
            if self.state != "running" or process is None:
                return
            self.state = "canceled"
        if sys.platform == "win32":  # pragma: no cover - Windows only
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                           capture_output=True, check=False)  # fmt: skip
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        process.wait()

    def discard(self) -> None:
        """Stop the command if it runs, and delete the job's folder."""
        self.cancel()
        self.state = "gone"
        shutil.rmtree(self.folder, ignore_errors=True)

    def results(self) -> dict[str, Path]:
        """The files the command wrote, by their path in the results.

        Returns
        -------
        dict[str, Path]
            The files, sorted; empty until the command has ended.
        """
        if self.state != "done":
            return {}
        top = self.work / RESULTS
        return {p.relative_to(top).as_posix(): p for p in sorted(top.rglob("*")) if p.is_file()}

    def archive(self) -> Path:
        """Every result in one ZIP file.

        Returns
        -------
        Path
            The file, in the job's folder.
        """
        path = self.folder / "all.zip"
        with self._lock:
            if not path.exists():
                with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                    for name, file in self.results().items():
                        z.write(file, name)
        return path

    def _text(self, name: str) -> str:
        try:
            with self._log(name).open("rb") as f:
                text = f.read(_SHOWN_BYTES + 1)
        except OSError:
            return ""
        cut = "\n… and more: the rest is not shown" if len(text) > _SHOWN_BYTES else ""
        shown = text[:_SHOWN_BYTES].decode("utf-8", "replace") + cut
        # a line rewritten in place, as progress is, reads as it was last
        return "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1] for line in shown.split("\n"))

    def report(self) -> dict[str, Any]:
        """What the page shows of the job.

        Returns
        -------
        dict[str, Any]
            Its state, its text, its problems and the files it wrote. ``outcome`` is ``pass``,
            ``fail`` for a failed check, or ``error``.
        """
        outcome = ""
        if self.state == "done":
            outcome = {0: "pass", 1: "fail"}.get(self.code or 0, "error")
        problems = self._text("err").strip()
        if "Traceback (most recent call last)" in problems:  # not an answer: a missing package
            outcome, problems = "error", problems.splitlines()[-1]
        if self.state != "running":
            problems = re.sub(r"^\d+/\d+ files$", "", problems, flags=re.MULTILINE).strip()
        problems = re.sub(r"^ictutils [\w-]+: error: ", "", problems, flags=re.MULTILINE)
        return {"id": self.id, "state": self.state, "outcome": outcome, "problems": problems,
                "text": self._text("out"),
                "files": [{"name": n, "size_bytes": p.stat().st_size}
                          for n, p in self.results().items()]}  # fmt: skip


__all__ = ["Job", "safe_path"]
