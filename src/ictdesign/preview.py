"""See a design in the browser while you write it: ``ictutils preview library.py``.

The page shows every SVG the design file writes and what it prints. Each time the file is saved it
is run again and the page redraws by itself. When a run fails, the page shows the error and keeps
the last good drawings, so a half-typed line never leaves you with nothing to look at.

``Preview`` runs the file and holds its result; ``serve`` puts it on a page of this computer only
(``127.0.0.1``). The file runs in a Python of its own, in its own folder, exactly as
``python library.py`` would run it.

>>> import tempfile
>>> folder = Path(tempfile.mkdtemp())
>>> _ = (folder / "hello.py").write_text("print('one floor')")
>>> preview = Preview(folder / "hello.py")
>>> preview.refresh().text
'one floor\\n'
>>> preview.changed()  # nothing was saved since
False
"""

import json
import os
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .errors import ICTDesignError

HOST = "127.0.0.1"  # this computer only: a design is not for the network
PORT = 8321
SOURCES = (".py", ".toml", ".json", ".csv", ".ifc")  # what a design is written in or reads
WAIT_S = 20.0  # how long the page's question waits for news before it asks again
_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class PreviewError(ICTDesignError):
    """A design file that can't be previewed."""


@dataclass(frozen=True, slots=True)
class Run:
    """One run of the design file: its number ``n``, whether it finished (``ok``), the ``text`` it
    printed, its ``error`` and how long it took. ``drawings`` holds each SVG it wrote, by name; a
    run that failed keeps those of the last good one."""

    n: int = 0
    ok: bool = True
    text: str = ""
    error: str = ""
    seconds: float = 0.0
    drawings: tuple[tuple[str, bytes], ...] = ()


class Preview:
    """A design file, run again whenever it or a file beside it changes.

    Files the design itself writes don't start another run: only what is saved between runs
    counts.

    Parameters
    ----------
    path
        The design file, a Python script that writes SVG files.
    timeout_s
        How long one run may take.

    Raises
    ------
    PreviewError
        There is no Python file at ``path``.
    """

    def __init__(self, path: str | Path, *, timeout_s: float = 120.0) -> None:
        self.path = Path(path).resolve()
        if self.path.suffix != ".py" or not self.path.is_file():
            raise PreviewError(f"{path} is not a Python file.")
        self.timeout_s = timeout_s
        self.last = Run()
        self._seen: dict[Path, tuple[int, int]] = {}
        self._news = threading.Condition()

    def _files(self, *suffixes: str) -> dict[Path, tuple[int, int]]:
        found = {}
        for f in self.path.parent.iterdir():
            if f.suffix.lower() in suffixes and not f.name.startswith("."):
                try:
                    s = f.stat()
                except OSError:  # an editor replaces a file as it saves
                    continue
                found[f] = (s.st_mtime_ns, s.st_size)
        return found

    def changed(self) -> bool:
        """Whether a source file was saved, added or removed since the last run."""
        return self._files(*SOURCES) != self._seen

    def refresh(self) -> Run:
        """Run the design file now.

        Returns
        -------
        Run
            What it wrote and printed, which is also ``last``.
        """
        sources, before = self._files(*SOURCES), self._files(".svg")
        start = time.monotonic()
        try:
            done = subprocess.run(
                [sys.executable, "-X", "utf8", str(self.path)], cwd=self.path.parent,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, stdin=subprocess.DEVNULL,
                capture_output=True, encoding="utf-8", errors="replace", timeout=self.timeout_s,
                check=False)  # fmt: skip
            ok, text, error = done.returncode == 0, done.stdout, done.stderr
        except subprocess.TimeoutExpired:
            ok, text = False, ""
            error = f"{self.path.name} was stopped: it ran for more than {self.timeout_s:g} s."
        seconds = time.monotonic() - start
        after = self._files(".svg")
        drawings = tuple(
            (f.name, f.read_bytes())
            for f in sorted(after, key=lambda f: after[f]) if after[f] != before.get(f)
        )  # fmt: skip
        # Saved during the run counts as news, but not a file that only the run can have written
        now = self._files(*SOURCES)
        self._seen = now | {f: sources[f] for f in sources if f.suffix == ".py" and f in now}
        run = Run(self.last.n + 1, ok, text, error, seconds, drawings if ok else self.last.drawings)
        with self._news:
            self.last = run
            self._news.notify_all()
        return run

    def wait(self, n: int, timeout_s: float = WAIT_S) -> Run:
        """The last run, as soon as it is a later one than ``n``.

        Parameters
        ----------
        n
            The number of the run already seen.
        timeout_s
            How long to wait for a later one.

        Returns
        -------
        Run
            The last run, which is still ``n`` when nothing came in time.
        """
        with self._news:
            self._news.wait_for(lambda: self.last.n != n, timeout_s)
            return self.last

    def watch(self, stop: threading.Event, every_s: float = 0.3) -> None:
        """Run the file each time it changes, until ``stop`` is set.

        Parameters
        ----------
        stop
            Set it to end the watch.
        every_s
            How often to look.
        """
        while not stop.wait(every_s):
            if self.changed():
                self.refresh()


_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Preview</title><style nonce="NONCE">
body{margin:0;font:15px/1.5 system-ui,sans-serif;color:#1f2933;background:#fff}
header{position:sticky;top:0;display:flex;gap:1em;padding:.5em 1em;background:#0e2a47;color:#fff}
header.bad{background:#b42318}
main{padding:1em}
figure{margin:0 0 1.5em}
figcaption{color:#52514e;font-size:13px}
img{display:block;width:100%;max-height:88vh;object-fit:contain;object-position:left top}
pre{margin:0 0 1em;padding:.8em 1em;background:#f3f6fa;white-space:pre-wrap;overflow-wrap:anywhere}
#error{border-left:4px solid #b42318}
pre:empty{display:none}
</style></head><body>
<header id="bar"><strong id="name"></strong><span id="state" role="status">Running</span></header>
<main><pre id="error"></pre><div id="drawings"></div><pre id="text"></pre></main>
<script nonce="NONCE">
const at = (id) => document.getElementById(id);
function show(run) {
  document.title = at("name").textContent = run.name;
  at("bar").className = run.ok ? "" : "bad";
  const took = run.seconds.toFixed(1) + " s";
  at("state").textContent = run.ok ? "Run " + run.n + ", " + took
    : "Error. The drawings are from the last good run.";
  at("error").textContent = run.error;
  at("text").textContent = run.text;
  const box = at("drawings");
  while (box.children.length > run.drawings.length) box.lastChild.remove();
  run.drawings.forEach((name, i) => {
    let figure = box.children[i];
    if (!figure) {
      figure = document.createElement("figure");
      figure.append(document.createElement("img"), document.createElement("figcaption"));
      box.append(figure);
    }
    const [image, caption] = figure.children;
    image.src = "drawing?i=" + i + "&n=" + run.n;
    image.alt = caption.textContent = name;
  });
}
async function follow() {
  let n = 0;
  for (;;) {
    try {
      const run = await (await fetch("run?after=" + n)).json();
      if (run.n !== n) { n = run.n; show(run); }
    } catch {
      at("state").textContent = "The preview has stopped. Start it again in the terminal.";
      await new Promise((again) => setTimeout(again, 2000));
      n = 0;
    }
  }
}
follow();
</script></body></html>
"""


def _handler(preview: Preview) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            """Print nothing for each request."""

        def _send(self, body: bytes, kind: str, policy: str) -> None:
            self.send_response(200)
            for name, value in _HEADERS.items():
                self.send_header(name, value)
            self.send_header("Content-Security-Policy", policy)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            port = self.connection.getsockname()[1]
            # A site elsewhere can point its own name here: answer only to this computer's
            if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
                self.send_error(403)
                return
            url = urlsplit(self.path)
            asked = {k: v[-1] for k, v in parse_qs(url.query).items()}
            number = {k: int(v) if v.isdecimal() else 0 for k, v in asked.items()}
            nothing = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
            try:
                if url.path == "/":
                    nonce = secrets.token_urlsafe(16)
                    self._send(
                        _PAGE.replace("NONCE", nonce).encode(), "text/html; charset=utf-8",
                        f"default-src 'none'; img-src 'self'; connect-src 'self'; "
                        f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                        "frame-ancestors 'none'; base-uri 'none'")  # fmt: skip
                elif url.path == "/run":
                    run = preview.wait(number.get("after", 0))
                    answer = {"name": preview.path.name, "n": run.n, "ok": run.ok,
                              "text": run.text, "error": run.error, "seconds": run.seconds,
                              "drawings": [name for name, _ in run.drawings]}  # fmt: skip
                    self._send(json.dumps(answer).encode(), "application/json", nothing)
                elif url.path == "/drawing" and number.get("i", 0) < len(preview.last.drawings):
                    svg = preview.last.drawings[number.get("i", 0)][1]
                    self._send(svg, "image/svg+xml", nothing)
                else:
                    self.send_error(404)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the page was closed or reloaded while it waited

    return Handler


def serve(preview: Preview, *, port: int = PORT) -> ThreadingHTTPServer:
    """A server for the preview's page, on this computer only.

    Call ``serve_forever`` on it, and ``Preview.watch`` in a thread of its own.

    Parameters
    ----------
    preview
        The preview to show.
    port
        The port, or 0 for any that is free.

    Returns
    -------
    ThreadingHTTPServer
        The server, listening; its ``server_address`` holds the port.

    Raises
    ------
    PreviewError
        The port is in use.
    """
    try:
        server = ThreadingHTTPServer((HOST, port), _handler(preview))
    except OSError as e:
        raise PreviewError(f"port {port} can't be used ({e.strerror}); try another.") from None
    server.daemon_threads = True
    return server


__all__ = ["HOST", "PORT", "Preview", "PreviewError", "Run", "serve"]
