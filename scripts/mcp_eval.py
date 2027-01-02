"""Grade design tasks done through the MCP server (#58), from ``evals/mcp-tasks.json``.

Each task has a prompt, a known-good solution as tool calls and what the named tool's last
result must show. The checks grade: ``kinds`` lists every kind of problem the result may have, so
an empty list means that no rule or design convention is broken, and ``found_first`` the kinds an
earlier call must have found. In a solution, ``{"$from": "tool.key"}`` stands for what an earlier
call returned, with the keys under ``$set`` changed.

This replays every solution through the server, in-process, and grades it;
``grade`` grades an agent's own calls the same way, given the results they returned.

    uv run python scripts/mcp_eval.py         # replay and grade every solution
"""

import json
import sys
from pathlib import Path

import anyio

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "evals/mcp-tasks.json"


def tasks() -> list[dict]:
    return json.loads(TASKS.read_text(encoding="utf-8"))["tasks"]


def grade(task: dict, calls: list[tuple[str, dict]]) -> list[str]:
    """What the task's last result from its named tool fails to show; empty when it passes.
    ``calls`` are (tool, result) pairs in the order they were made."""
    want = task["expect"]
    results = [r for tool, r in calls if tool == want["tool"]]
    if not results:
        return [f"no call to {want['tool']}"]
    r = results[-1]
    out = []
    if r.get("ok") is not want["ok"]:
        out.append(f"ok is {r.get('ok')}, not {want['ok']}")
    design = r.get("design", {})
    racks = design.get("racks", [])
    devices = sum(len(x.get("devices", ())) for x in racks)
    counts = {"racks": len(racks), "devices": devices, "cables": len(design.get("cables", ()))}
    for key, n in counts.items():
        if key in want and n != want[key]:
            out.append(f"{n} {key}, not {want[key]}")
    if "space" in want and any(x.get("space") != want["space"] for x in racks):
        out.append(f"a rack is not in {want['space']}")
    for key, text in want.get("contains", {}).items():
        if text not in str(r.get(key, "")):
            out.append(f"{key} has no {text!r}")
    p = want.get("problem")
    if p and not any(all(q.get(k) == v for k, v in p.items()) for q in r.get("problems", ())):
        out.append(f"no problem {p}")
    kinds = {q.get("kind") for q in r.get("problems", ())}
    if "kinds" in want and (extra := kinds - set(want["kinds"])):
        out.append(f"problems of kind {', '.join(sorted(extra))}")
    if bad := kinds & set(want.get("no_kinds", ())):
        out.append(f"problems of kind {', '.join(sorted(bad))}")
    before = {q.get("kind") for one in results[:-1] for q in one.get("problems", ())}
    if missed := set(want.get("found_first", ())) - before:
        out.append(f"never found {', '.join(sorted(missed))}")
    out += [f"no {key}" for key in want.get("has", ()) if not r.get(key)]
    out += [f"{key} is {r.get(key)}, not {v}" for key, v in want.get("values", {}).items()
            if r.get(key) != v]  # fmt: skip
    return out


def _filled(value, calls: list[tuple[str, dict]]):
    """A solution's argument with each ``{"$from": "tool.key"}`` filled in from ``calls``."""
    if isinstance(value, dict) and "$from" in value:
        tool, key = value["$from"].split(".")
        found = [r for t, r in calls if t == tool][-1][key]
        return {**found, **value["$set"]} if "$set" in value else found
    if isinstance(value, dict):
        return {k: _filled(v, calls) for k, v in value.items()}
    return value


async def _replay(task: dict) -> list[tuple[str, dict]]:
    from mcp import Client

    from ictdesign.mcp import server

    calls = []
    async with Client(server()) as client:
        for step in task["solution"]:
            r = await client.call_tool(step["tool"], _filled(step["arguments"], calls))
            if r.is_error:
                raise RuntimeError(f"{task['id']}: {step['tool']} refused: {r.content[0].text}")
            calls.append((step["tool"], r.structured_content))
    return calls


def replay(task: dict) -> list[tuple[str, dict]]:
    """The task's solution run through the server: (tool, result) for each call."""
    return anyio.run(_replay, task)


def main() -> int:
    failed = 0
    for task in tasks():
        found = grade(task, replay(task))
        print(f"{'FAIL' if found else 'pass'}  {task['id']}" + (f": {'; '.join(found)}"
                                                              if found else ""))  # fmt: skip
        failed += bool(found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
