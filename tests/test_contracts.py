"""Published contracts (docs/contributing.md#testing): the MCP server's tools, resources and
prompts as a client sees them, and the table, rule and model names its resources take. A change
here breaks agents that call the server, so it fails until the snapshot is rewritten on purpose:

    ICTDESIGN_UPDATE_CONTRACTS=1 uv run pytest tests/test_contracts.py

and the pull request adds a changelog fragment that says what changed for users. Descriptions
are left out, so rewording a tool's help doesn't count as a change. The JSON schemas of the
saved models are their own snapshot: ``src/ictdesign/schemas``, checked by
``tests/test_serialize.py``.
"""

import json
import os
from pathlib import Path

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client

from ictdesign import api, mcp, serialize

SNAPSHOT = Path(__file__).parent / "contracts" / "mcp.json"
UPDATE = os.environ.get("ICTDESIGN_UPDATE_CONTRACTS") == "1"


def _strip(schema):
    """A JSON Schema without its descriptions and titles, which are help text, not shape."""
    if isinstance(schema, dict):
        return {k: _strip(v) for k, v in schema.items() if k not in ("description", "title")}
    if isinstance(schema, list):
        return [_strip(v) for v in schema]
    return schema


def surface() -> dict:
    """What a client can call: every tool's schemas and hints, every resource and prompt."""

    async def go():
        async with Client(mcp.server()) as c:
            tools = (await c.list_tools()).tools
            templates = (await c.list_resource_templates()).resource_templates
            statics = (await c.list_resources()).resources
            prompts = (await c.list_prompts()).prompts
        return {
            "tools": {
                t.name: {
                    "input": _strip(t.input_schema),
                    "output": _strip(t.output_schema),
                    "read_only": t.annotations.read_only_hint,
                    "idempotent": t.annotations.idempotent_hint,
                }
                for t in tools
            },
            "resources": sorted(str(r.uri) for r in statics),
            # The names the resource templates take, which agents pass back as they are.
            "tables": sorted(api.TABLES),
            "rules": sorted(api.RULES),
            "models": sorted(serialize.MODELS),
            "resource_templates": sorted(t.uri_template for t in templates),
            "prompts": {
                p.name: [{"name": a.name, "required": bool(a.required)} for a in p.arguments or ()]
                for p in prompts
            },
        }

    return anyio.run(go)


def test_the_mcp_surface_matches_its_snapshot():
    text = json.dumps(surface(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if UPDATE or not SNAPSHOT.exists():
        SNAPSHOT.write_text(text, encoding="utf-8")
        if not UPDATE:
            pytest.fail(f"Wrote {SNAPSHOT.name}; review it and commit it.")
    assert text == SNAPSHOT.read_text(encoding="utf-8"), (
        "The MCP server's tools, resources or prompts changed. If that is meant, rewrite the "
        "snapshot with ICTDESIGN_UPDATE_CONTRACTS=1 and add a changelog fragment."
    )


def test_the_snapshot_names_every_tool():
    names = set(json.loads(SNAPSHOT.read_text(encoding="utf-8"))["tools"])
    assert names == set(mcp.TOOLS)
