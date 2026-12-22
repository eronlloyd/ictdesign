"""Check that every JSON Schema's ``$id`` serves that schema, and that the old docs domain
redirects to ictdesign.dev.

    uv run python scripts/check_schema_ids.py                      # after deploying
    uv run python scripts/check_schema_ids.py --attempts 6 --wait 120

Each schema in ``src/ictdesign/schemas`` names its own address in ``$id``
(``https://ictdesign.dev/schemas/<model>-<n>.schema.json``); the docs site serves the copies in
``docs/schemas``. A tool that resolves ``$id`` (a validator, an editor) must get the same JSON
back, after any redirect (the apex domain redirects to ``www``). The Docs workflow runs this
after each deploy, retrying while the CDN still serves what it had before.

The old docs domain (``docs.ictdesign.tools``, from before the 0.5 rename) should redirect to
ictdesign.dev. That is a DNS setting, not something a deploy changes, so a missing redirect is
a warning, not a failure.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = ROOT / "src/ictdesign/schemas"
OLD_DOMAIN = "https://docs.ictdesign.tools/"
NEW_HOSTS = ("ictdesign.dev", "www.ictdesign.dev")

Fetch = Callable[[str], tuple[int, str, str]]


def fetch(url: str) -> tuple[int, str, str]:
    """The status, final URL (after redirects) and body of a GET of ``url``; status 0 when the
    host can't be reached."""
    request = urllib.request.Request(url, headers={"User-Agent": "check_schema_ids"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.geturl(), response.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, url, ""
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, url, ""


def schemas(folder: Path = SCHEMAS) -> dict[str, dict]:
    """Each schema's ``$id`` and its contents."""
    found = {}
    for path in sorted(folder.glob("*.schema.json")):
        schema = json.loads(path.read_text(encoding="utf-8"))
        found[schema["$id"]] = schema
    return found


def schema_problems(found: dict[str, dict], get: Fetch = fetch) -> list[str]:
    """What is wrong with how each ``$id`` resolves: not found, not JSON, or other JSON."""
    out = []
    for url, schema in found.items():
        status, _, body = get(url)
        if status != 200:
            out.append(f"{url}: HTTP {status or 'unreachable'}")
            continue
        try:
            served = json.loads(body)
        except json.JSONDecodeError:
            out.append(f"{url}: not JSON")
            continue
        if served != schema:
            out.append(f"{url}: serves a different schema than the package's")
    return out


def old_domain_problem(get: Fetch = fetch) -> str:
    """Why the old docs domain doesn't redirect to ictdesign.dev, or "" when it does."""
    status, final, _ = get(OLD_DOMAIN)
    host = final.split("//", 1)[-1].split("/", 1)[0]
    if status == 200 and host in NEW_HOSTS:
        return ""
    return f"{OLD_DOMAIN} ends at {final} (HTTP {status or 'unreachable'}), not ictdesign.dev"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--attempts", type=int, default=1, help="tries before failing")
    parser.add_argument("--wait", type=float, default=60.0, help="seconds between tries")
    args = parser.parse_args(argv)
    found = schemas()
    for attempt in range(1, args.attempts + 1):
        problems = schema_problems(found)
        if not problems:
            break
        if attempt < args.attempts:
            time.sleep(args.wait)
    for p in problems:
        print(f"::error::{p}")
    old = old_domain_problem()
    if old:
        print(f"::warning::{old} (a DNS redirect for the maintainer)")
    print(f"{len(found) - len(problems)} of {len(found)} schema $ids serve their schema.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
