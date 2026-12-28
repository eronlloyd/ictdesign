"""The server of the local page, on this computer's own address only.

Any page open in the browser can send a request to a server on the same computer, so three
things are checked on every one: the address holds a key made anew each time the server starts,
the ``Host`` is the server's own (a name that is pointed at this computer is not), and a request
that does something comes from the page itself (``Origin``).
"""

import json
import secrets
import shutil
import sys
import tempfile
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .. import __version__
from .forms import FormError, all_forms
from .jobs import Job

HOST = "127.0.0.1"
_MAX_JSON_BYTES = 1_000_000
_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
           "connect-src 'self'; base-uri 'none'; form-action 'none'; "
           "frame-ancestors 'none'")  # fmt: skip
_PAGE = {"": ("page.html", "text/html"), "page.js": ("page.js", "text/javascript"),
         "page.css": ("page.css", "text/css")}  # fmt: skip


class _RefusedError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class LocalPage(ThreadingHTTPServer):
    """The page's server. Use it as a context manager: leaving it stops what runs and deletes
    the files.

    Parameters
    ----------
    port
        The port to listen on; 0 takes a free one.

    Examples
    --------
    >>> with LocalPage() as page:
    ...     page.url.startswith("http://127.0.0.1:")
    True
    """

    daemon_threads = True
    # on Windows it would let another program take the same port
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, port: int = 0) -> None:
        self.jobs: dict[str, Job] = {}
        self.key = secrets.token_urlsafe(24)
        self.folder = Path(tempfile.mkdtemp(prefix="ictutils-"))
        super().__init__((HOST, port), _Handler)

    @property
    def url(self) -> str:
        """The page's address, with its key."""
        return f"http://{HOST}:{self.server_port}/{self.key}/"

    def server_close(self) -> None:
        """Stop listening, stop what runs and delete every file."""
        super().server_close()
        for job in list(self.jobs.values()):
            job.discard()
        shutil.rmtree(self.folder, ignore_errors=True)


class _Handler(BaseHTTPRequestHandler):
    server: LocalPage
    server_version = f"ictdesign/{__version__}"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        """Say nothing: the terminal shows the address, and the log would show the key."""

    # --- answers ---

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self._head(status, kind, len(body))
        self.wfile.write(body)

    def _head(self, status: int, kind: str, size_bytes: int, name: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size_bytes))
        if name:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name)}")
        self.send_header("Content-Security-Policy", _POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _file(self, path: Path, name: str) -> None:
        with path.open("rb") as f:
            self._head(200, "application/octet-stream", path.stat().st_size, name)
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    # --- questions ---

    def _place(self) -> list[str]:
        """The path after the key, once the request is found to be the page's own."""
        port = self.server.server_port
        hosts = (f"{HOST}:{port}", f"localhost:{port}")
        if self.headers.get("Host", "") not in hosts:
            raise _RefusedError(403, "this address is not the page's")
        origin = self.headers.get("Origin")
        if self.command != "GET" and origin not in [f"http://{h}" for h in hosts]:
            raise _RefusedError(403, "only the page itself may ask this")
        key, _, rest = urlsplit(self.path).path.lstrip("/").partition("/")
        if not secrets.compare_digest(key.encode(), self.server.key.encode()):
            raise _RefusedError(403, "open the address that ictutils ui printed when it started")
        return [unquote(p) for p in rest.split("/")]

    def _length(self) -> int:
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if size < 0:
            raise _RefusedError(411, "the request does not say how long it is")
        return size

    def _data(self) -> dict[str, Any]:
        size = self._length()
        if size > _MAX_JSON_BYTES:
            raise _RefusedError(413, "the answers are too long")
        try:
            data = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise _RefusedError(400, "the request can't be read")
        return data

    def _job(self, job_id: str) -> Job:
        try:
            return self.server.jobs[job_id]
        except KeyError:
            raise _RefusedError(404, "this run is gone; run it again") from None

    def _take(self, job: Job, dest: str, name: str) -> None:
        size = self._length()
        try:
            job.add_file(dest, name, self.rfile, size)
        except FormError:
            # read what is left, or the browser sees a broken connection and not the reason
            while size > 0 and (chunk := self.rfile.read(min(size, 1 << 20))):
                size -= len(chunk)
            raise

    def _answer(self) -> None:
        try:
            place = self._place()
            match self.command, place:
                case "GET", [name] if name in _PAGE:
                    file, kind = _PAGE[name]
                    body = files(__package__).joinpath(file).read_bytes()
                    self._send(200, body, f"{kind}; charset=utf-8")
                case "GET", ["logo.svg" | "logo-dark.svg" as name]:
                    from ..draw import to_svg
                    from ..draw.logos import ictdesign_logo

                    svg = to_svg(ictdesign_logo(dark=name == "logo-dark.svg"), standalone=True)
                    self._send(200, svg.encode(), "image/svg+xml")
                case "GET", ["forms"]:
                    self._json({"version": __version__, "forms": [asdict(f) for f in all_forms()]})
                case "GET", ["jobs", job_id]:
                    self._json(self._job(job_id).report())
                case "GET", ["jobs", job_id, "all.zip"]:
                    job = self._job(job_id)
                    self._file(job.archive(), f"{job.command}.zip")
                case "GET", ["jobs", job_id, "files", *parts]:
                    path = self._job(job_id).results().get("/".join(parts))
                    if path is None:
                        raise _RefusedError(404, "there is no such file")
                    self._file(path, path.name)
                case "POST", ["jobs"]:
                    job = Job(str(self._data().get("command")), self.server.folder)
                    self.server.jobs[job.id] = job
                    self._json({"id": job.id})
                case "PUT", ["jobs", job_id, "files", dest]:
                    name = parse_qs(urlsplit(self.path).query).get("name", [""])[0]
                    self._take(self._job(job_id), dest, name)
                    self._json({})
                case "POST", ["jobs", job_id, "run"]:
                    self._job(job_id).start(self._data())
                    self._json({})
                case "POST", ["jobs", job_id, "cancel"]:
                    self._job(job_id).cancel()
                    self._json({})
                case "POST", ["jobs", job_id, "discard"]:
                    self._job(job_id).discard()
                    self.server.jobs.pop(job_id, None)
                    self._json({})
                case "POST", ["quit"]:
                    self._json({})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                case _:
                    raise _RefusedError(404, "there is nothing here")
        except _RefusedError as e:
            self._json({"error": str(e)}, e.status)
        except FormError as e:
            self._json({"error": str(e)}, 400)
        except ConnectionError:
            pass  # the browser left
        except OSError as e:
            self._json({"error": f"{e.strerror}: free some disk space, or try again"}, 507)

    def do_GET(self) -> None:
        self._answer()

    do_POST = do_PUT = do_GET  # noqa: N815 (http.server's names)


__all__ = ["HOST", "LocalPage"]
