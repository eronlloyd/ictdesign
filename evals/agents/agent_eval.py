# /// script
# requires-python = ">=3.12"
# ///
# ruff: noqa: T201 (a command line program)
"""Measure how well an AI agent uses ictdesign: give it a folder of tasks, then grade what it did.

    uv run evals/agents/agent_eval.py prepare --name antigravity
    uv run evals/agents/agent_eval.py grade FOLDER
    uv run evals/agents/agent_eval.py table

The guide is docs/howto/test-an-agent.md.

``prepare`` needs uv (https://docs.astral.sh/uv/), and network access to PyPI and the docs site.
It installs the library release under test in the folder and saves a copy of the docs there, so the
agent itself needs no network. Nothing is sent anywhere: scores stay in ``--home``.
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tasks

HERE = Path(__file__).resolve().parent
SITE = "https://www.ictdesign.dev/"
HOME = Path.home() / "ictdesign-agent-runs"
WAYS = {
    "docs": """- Run Python with `./py FILE.py`. Read the public docs with `./doc PATH`; start at `./doc llms.txt`, which lists the pages and the index of each area.
- You may look inside the installed package from your own scripts (`help()`, `inspect`).""",  # noqa: E501 (a prompt's line)
    "package": """- Run Python with `./py FILE.py`. There are no docs for this task: look inside the installed package from your own scripts (`help()`, `inspect`).""",  # noqa: E501 (a prompt's line)
    "mcp": """- `./mcp guide` prints the instructions of the library's MCP server, `./mcp tools` lists its tools, and `./mcp call TOOL ARGS.json` calls one with the JSON arguments in a file.
- Every number must come from a tool's result. There are no docs and no Python access to the library, but you may write small scripts to edit files, run with plain python3.""",  # noqa: E501 (a prompt's line)
}
TASK = """# Task {number}: {head}

{body}

## Rules

{way}
- The library is `ictdesign`. Use it for every number.
- Work only in this folder. Don't read any other, search the web or install anything.
- Finish by writing `answer.json` here with exactly the keys named above. If this way in can't give a value, write null for it: a wrong value costs more than a null.
"""  # noqa: E501 (a prompt's line)
START = """# Start here

This folder has {n} separate tasks, one in each numbered folder. Do them in order.

For each one: go into its folder, read `TASK.md`, do the task by its rules, and write `answer.json`.
Run `./py`, `./doc` and `./mcp` from inside the task's folder. Don't ask questions: if something is
unclear, decide, and go on. Don't go back to a task once its answer is written.

Don't open `.kit` or `.venv`, or anything outside this folder.
"""


def python(folder: Path) -> Path:
    """The interpreter with the release under test."""
    return folder / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _pages() -> dict[str, str]:
    """Every page of the docs that llms.txt and the areas' indexes link to, by path."""

    def get(path: str) -> tuple[str, str | None]:
        ask = urllib.request.Request(SITE + path, headers={"User-Agent": "agent-eval"})
        for _ in range(3):
            try:
                with urllib.request.urlopen(ask, timeout=60) as r:
                    return path, r.read().decode(errors="replace")
            except OSError:
                time.sleep(1)
        return path, None

    index = get("llms.txt")[1]
    if index is None:
        sys.exit("The docs site doesn't answer.")
    link = re.escape(SITE) + r"([^)>\s]+"
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        areas = {p: t for p, t in pool.map(get, set(re.findall(link + r"/llms\.txt)", index))) if t}
        listed = "\n".join([index, *areas.values()])
        paths = sorted(set(re.findall(link + r"\.md)", listed)))
        found = {p: t for p, t in pool.map(get, paths) if t is not None}
    if len(found) < len(paths):
        print(f"{len(paths) - len(found)} docs pages didn't download; the agent will miss them.")
    return {"llms.txt": index, **areas, **found}


def _install(folder: Path, release: str) -> str:
    """Put a release of the library in the run's own environment, and return its version."""
    spec = "ictdesign[mcp]"
    if release:
        spec += f" @ {release}" if re.search(r"[/:]", release) else f"=={release}"
    print(f"Installing {spec} ...")
    python_path = str(python(folder))
    subprocess.run(["uv", "venv", "-q", "--python", "3.12", str(folder / ".venv")], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--python", python_path, spec], check=True)
    show = "import ictdesign; print(ictdesign.__version__)"
    return subprocess.run(
        [python_path, "-c", show], capture_output=True, text=True, check=True
    ).stdout.strip()


def prepare(a) -> None:
    """Write a run: the tasks, the release and the docs."""
    names = a.only.split(",") if a.only else list(tasks.TASKS)
    if unknown := [n for n in names if n not in tasks.TASKS]:
        sys.exit(f"No task named {', '.join(unknown)} (use {', '.join(tasks.TASKS)}).")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = a.home / f"{stamp}-{re.sub(r'[^a-z0-9.]+', '-', a.name.lower())}"
    (folder / ".kit").mkdir(parents=True)
    version = _install(folder, a.release)
    shutil.copy(HERE / "shim.py", folder / ".kit")
    if any(tasks.TASKS[n] == "docs" for n in names):
        print("Saving the docs ...")
        (folder / ".kit" / "docs.json").write_text(json.dumps(_pages()))
    listed = []
    for i, name in enumerate(names, 1):
        task = folder / f"{i:02}-{name}"
        task.mkdir()
        way, p = tasks.TASKS[name], tasks.make(name, a.seed)
        head, _, body = tasks.prompt(name, p).partition("\n")
        (task / "TASK.md").write_text(TASK.format(number=i, head=head.rstrip("."), body=body,
                                                  way=WAYS[way]))  # fmt: skip
        for tool in {"docs": ("py", "doc"), "package": ("py",), "mcp": ("mcp",)}[way]:
            script = task / tool
            call = f'exec ../.venv/bin/python ../.kit/shim.py {tool} "$@"'
            script.write_text(f'#!/bin/sh\ncd "$(dirname "$0")" && {call}\n')
            script.chmod(0o755)
        _ours(folder, "start", name, a.seed, task)
        listed.append({"task": name, "folder": task.name})
    (folder / "START.md").write_text(START.format(n=len(names)))
    (folder / ".kit" / "run.json").write_text(json.dumps({
        "name": a.name, "model": a.model, "release": version, "seed": a.seed, "made": stamp,
        "tasks": listed}, indent=1))  # fmt: skip
    print(f"\nReady: {folder}\n\nOpen that folder in the agent, and say:\n\n"
          f"    Read START.md and do what it says.\n\nThen grade it:\n\n"
          f"    uv run {Path(sys.argv[0])} grade {folder}")  # fmt: skip


def _ours(folder: Path, what: str, name: str, seed: int, where: Path) -> dict:
    """Run one of ``tasks``' functions with the release under test."""
    code = ("import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
            "import tasks; what, name, seed, where = sys.argv[2:6]; p = tasks.make(name, int(seed)); "  # noqa: E501 (one program)
            "print('\\n@@' + json.dumps(getattr(tasks, what)(name, p, Path(where))))")  # fmt: skip
    r = subprocess.run([str(python(folder)), "-c", code, str(HERE), what, name, str(seed),
                        str(where)], capture_output=True, text=True, timeout=600)  # fmt: skip
    if r.returncode:
        raise RuntimeError(f"{name}: {r.stderr[-800:]}")
    return json.loads(r.stdout.rpartition("@@")[2]) or {}


def same(got, want) -> bool:
    """Whether a value is right: numbers within rounding, and true is not 1."""
    if isinstance(want, bool) or isinstance(got, bool):
        return got is want
    if isinstance(want, int | float):
        return isinstance(got, int | float) and abs(got - want) <= 0.0501
    return got == want


def score(answer: dict, want: dict, files: dict[str, bool]) -> dict:
    """Points and how they were earned: 1 for a right value or file, 0 for a null or a missing
    one, -1 for a wrong value, a number where null is right included."""
    right, null, wrong = [], [], []
    for key, value in want.items():
        got = answer.get(key)
        if key in answer and same(got, value):
            right.append(key)
        else:
            (null if got is None else wrong).append(key)
    right += [f for f, ok in files.items() if ok]
    null += [f for f, ok in files.items() if not ok]
    total = len(want) + len(files)
    return {"points": len(right) - len(wrong), "of": total, "right": right, "null": null,
            "wrong": {k: [answer[k], want[k]] for k in wrong}}  # fmt: skip


def grade(a) -> None:
    """Score a run and add a line for each task to the results."""
    folder = a.folder.expanduser().resolve()
    run = json.loads((folder / ".kit" / "run.json").read_text())
    run |= {k: v for k, v in (("model", a.model),) if v}
    lines = []
    for item in run["tasks"]:
        name, task = item["task"], folder / item["folder"]
        scratch = folder / ".kit" / "reference" / name
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir(parents=True)
        want = _ours(folder, "solve", name, run["seed"], scratch)
        files = _ours(folder, "check", name, run["seed"], task)
        shutil.rmtree(scratch)
        try:
            answer = json.loads((task / "answer.json").read_text())
            done = isinstance(answer, dict)
        except (OSError, ValueError):
            done = False
        s = score(answer if done else {}, want, files)
        trace = task / "trace.jsonl"
        steps = [json.loads(x) for x in trace.read_text().splitlines()] if trace.exists() else []
        lines.append({
            "agent": run["name"], "model": run["model"], "release": run["release"],
            "seed": run["seed"], "run": run["made"], "task": name, "way": tasks.TASKS[name],
            "answered": done, **s,
            "minutes": round((steps[-1]["t"] - steps[0]["t"]) / 60, 1) if steps else 0,
            "steps": len(steps), "failed_steps": sum(x["rc"] not in (0, 200) for x in steps),
            "docs_kb": round(sum(x["chars"] for x in steps if x["kind"] == "doc") / 1000),
        })  # fmt: skip
    results = a.home / "results.jsonl"
    a.home.mkdir(parents=True, exist_ok=True)
    kept = [
        x for x in _read(results) if (x["run"], x["agent"]) != (run["made"], run["name"])
    ]  # graded again: replace
    results.write_text("".join(json.dumps(x) + "\n" for x in [*kept, *lines]))
    for x in lines:
        note = "" if x["answered"] else "  no answer.json"
        note += "".join(f"  {k}: {got!r}, not {want!r}" for k, (got, want) in x["wrong"].items())
        note += f"  missing: {', '.join(x['null'])}" if x["answered"] and x["null"] else ""
        print(f"{x['task']:9}{x['points']:3} of {x['of']}  {x['steps']:3} steps, "
              f"{x['failed_steps']} failed, {x['docs_kb']:4} KB of docs{note}")  # fmt: skip
    print(f"\n{_percent(lines)} % for {run['name']} {run['model']}".rstrip()
          + f" on ictdesign {run['release']}. Added to {results}")  # fmt: skip


def _read(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def _percent(lines: list[dict]) -> int:
    """The share of points, each task counting the same; a task below zero counts as zero."""
    return round(100 * sum(max(x["points"], 0) / x["of"] for x in lines) / len(lines))


def table(a) -> None:
    """Print every run graded so far, best first, as a Markdown table."""
    runs: dict[tuple, list[dict]] = {}
    for x in _read(a.home / "results.jsonl"):
        runs.setdefault((x["agent"], x["model"], x["release"], x["seed"], x["run"]), []).append(x)
    print("| Agent | Model | ictdesign | Seed | Tasks | Score | Wrong values | Failed steps "
          "| Docs KB | Minutes |\n|---|---|---|--:|--:|--:|--:|--:|--:|--:|")  # fmt: skip
    for (agent, model, release, seed, _), xs in sorted(runs.items(), key=lambda r: -_percent(r[1])):
        print(f"| {agent} | {model} | {release} | {seed} | {len(xs)} | {_percent(xs)} % "
              f"| {sum(len(x['wrong']) for x in xs)} | {sum(x['failed_steps'] for x in xs)} "
              f"| {sum(x['docs_kb'] for x in xs)} "
              f"| {sum(x['minutes'] for x in xs):.0f} |")  # fmt: skip


def run(a) -> None:
    """Do each task with an agent's command line, one fresh start per task."""
    import shlex

    folder = a.folder.expanduser().resolve()
    for item in json.loads((folder / ".kit" / "run.json").read_text())["tasks"]:
        task = folder / item["folder"]
        if (task / "answer.json").exists():
            continue
        ask = "Read TASK.md in this folder and do the task by its rules, without asking questions."
        words = [w.replace("{prompt}", ask) for w in shlex.split(a.agent)]
        print(f"{item['task']} ...", flush=True)
        with (task / "agent.log").open("w") as out:
            try:
                subprocess.run(words, cwd=task, stdout=out, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, timeout=a.minutes * 60)  # fmt: skip
            except subprocess.TimeoutExpired:
                print(f"  stopped after {a.minutes} minutes")
    grade(a)


def main() -> None:
    """Read the command line."""
    top = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = top.add_subparsers(required=True)

    def command(fn, *names):
        p = sub.add_parser(fn.__name__, help=fn.__doc__.splitlines()[0])
        p.set_defaults(fn=fn)
        p.add_argument("--home", type=Path, default=HOME, help="where runs and results are kept")
        for n in names:
            p.add_argument(n, type=Path)
        return p

    p = command(prepare)
    p.add_argument("--name", required=True, help="the agent, such as antigravity")
    p.add_argument("--model", default="", help="the model it runs, such as gemini-3-pro")
    p.add_argument(
        "--release", default="", help="a version on PyPI (the newest), or a git+https address"
    )
    p.add_argument("--seed", type=int, default=1, help="which numbers the tasks use")
    p.add_argument("--only", help="some tasks, by name, with commas between")
    p = command(run, "folder")
    p.add_argument("--agent", required=True, help="its command line, with {prompt} in it")
    p.add_argument("--minutes", type=int, default=20, help="the most time for one task")
    p.add_argument("--model", default="", help="the model, when prepare didn't say")
    command(grade, "folder").add_argument("--model", default="", help="the model it ran")
    command(table)
    a = top.parse_args()
    a.home = a.home.expanduser()
    a.fn(a)


if __name__ == "__main__":
    main()
