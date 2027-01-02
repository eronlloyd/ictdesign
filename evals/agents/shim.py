# ruff: noqa: T201 (prints what the agent reads)
"""What ``./py``, ``./doc`` and ``./mcp`` run in a task's folder: one step for the agent under
test, logged to ``trace.jsonl``. ``prepare`` copies this file into each run."""

import json
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SITE = "https://www.ictdesign.dev/"
HERE = Path.cwd()
CACHE = Path(__file__).resolve().parent / "docs.json"


def log(**step) -> None:
    """Add a step to the task's trace."""
    with (HERE / "trace.jsonl").open("a") as f:
        f.write(json.dumps({"t": round(time.time(), 1), **step}) + "\n")


def py(args: list[str]) -> int:
    """Run a Python file with the release under test."""
    if not args or not (HERE / args[0]).is_file():
        print("usage: ./py FILE.py (a file in this folder)", file=sys.stderr)
        return 2
    try:
        r = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=300,
                           cwd=HERE)  # fmt: skip
        code, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        code, out, err = 124, "", "Stopped after 300 s."
    log(kind="py", file=args[0], code=(HERE / args[0]).read_text(errors="replace")[:6000],
        rc=code, err=err[-1200:])  # fmt: skip
    print(out[-20000:], flush=True)
    print(err[-5000:], file=sys.stderr)
    return code


def doc(args: list[str]) -> int:
    """Print a page of the docs site: the copy saved with the run, else the live page."""
    path = (args[0] if args else "llms.txt").removeprefix(SITE).lstrip("/").partition("#")[0]
    if path.startswith("http"):
        print("Only pages of www.ictdesign.dev.", file=sys.stderr)
        return 2
    saved = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    tries = [path, path.rstrip("/") + "/index.md", path.replace(".html", ".md")]
    text = next((saved[p] for p in tries if p in saved), None)
    code = 200
    if text is None:
        try:
            ask = urllib.request.Request(SITE + path, headers={"User-Agent": "agent-eval"})
            text = urllib.request.urlopen(ask, timeout=60).read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            text, code = f"HTTP {e.code}: no such page. ./doc llms.txt lists them.", e.code
        except OSError:
            text, code = "No such page here. ./doc llms.txt lists them.", 404
    log(kind="doc", path=path, rc=code, chars=len(text))
    print(text)
    return 0 if code == 200 else 1


def mcp(args: list[str]) -> int:
    """List the MCP server's tools, print its guide, or call a tool."""
    import asyncio

    from mcp import Client

    from ictdesign.mcp import GUIDE, server

    if args[:1] not in (["guide"], ["tools"]) and (len(args) != 3 or args[0] != "call"):
        print("usage: ./mcp guide | ./mcp tools | ./mcp call TOOL ARGS.json", file=sys.stderr)
        return 2

    async def go() -> tuple[str, bool]:
        if args[0] == "guide":
            return GUIDE, False
        async with Client(server()) as c:
            if args[0] == "tools":
                found = (await c.list_tools()).tools
                return json.dumps([t.model_dump(mode="json", by_alias=True, exclude_none=True)
                                   for t in found], indent=1), False  # fmt: skip
            r = await c.call_tool(args[1], json.loads((HERE / args[2]).read_text()))
            return "\n".join(getattr(x, "text", "") for x in r.content), bool(r.is_error)

    try:
        out, failed = asyncio.run(go())
    except Exception as e:  # whatever went wrong is the agent's to read
        out, failed = repr(e), True
    log(kind="mcp", call=args[:2], rc=int(failed), chars=len(out), err=out[:1200] if failed else "")
    print(out)
    return int(failed)


if __name__ == "__main__":
    if hasattr(signal, "SIGPIPE"):  # so "./doc llms.txt | head" ends quietly
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"py": py, "doc": doc, "mcp": mcp}[sys.argv[1]](sys.argv[2:]))
