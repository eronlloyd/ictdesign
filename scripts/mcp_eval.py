"""Grade design tasks done through the MCP server (#58), from ``evals/mcp-tasks.json``.

Each task has a prompt, a known-good solution as tool calls and what the named tool's last
result must show. This replays every solution through the server, in-process, and grades it;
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
    return out


async def _replay(task: dict) -> list[tuple[str, dict]]:
    from mcp import Client

    from ictdesign.mcp import server

    calls = []
    async with Client(server()) as client:
        for step in task["solution"]:
            r = await client.call_tool(step["tool"], step["arguments"])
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
