"""The JSON Schema of a hall's file (#980, #994), for an editor that checks TOML as it is typed.

An editor that reads schemas marks a wrong field name or a value of the wrong kind, and offers the
fields a table can have. The first line of the file tells it where the schema is::

    #:schema https://www.ictdesign.dev/schemas/hall-layout-1.schema.json

A file may hold only what differs from the one it ``extends`` (``planning.floor.hall_source``), so
the schema asks a table for nothing, and one of several things with a name for its ``name`` alone.
``planning.floor.hall_file.load`` says what is missing, once the files are together.

>>> schema = hall_schema()
>>> schema["$defs"]["HallAssembly"]["required"], schema["$defs"]["HallCable"]["required"]
(['name'], ['assembly', 'a', 'b', 'quantity'])
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from ...serialize import json_schema_of
from .hall_file import _NOT_SAID, FORMAT, SCHEMA, HallFile

__all__ = ["hall_schema"]

_ID = "https://ictdesign.dev/schemas/hall-layout-{}.schema.json"


def hall_schema() -> dict[str, Any]:
    """The JSON Schema (draft 2020-12) of a hall's file.

    Returns
    -------
    dict[str, Any]
        The schema, as ``docs/schemas/hall-layout-1.schema.json`` has it.
    """
    body = json_schema_of(HallFile)
    fields = {k: v for k, v in body["properties"].items() if k not in _NOT_SAID}
    listed = set(_listed([fields, body["$defs"]]))
    for name, one in body["$defs"].items():
        if "name" in one["required"]:
            one["required"] = ["name"]
        elif name not in listed:
            one["required"] = []
    text = {"type": "string"}
    said: dict[str, Any] = _plain({
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": _ID.format(SCHEMA),
        "title": f"A hall to plan, schema {SCHEMA}",
        "description": "A data hall for ictutils hall-plan: its room, rules and what goes in it.",
        "type": "object",
        "properties": {
            "format": {"const": FORMAT},
            "schema": {"const": SCHEMA},
            "extends": {**text, "description": "The hall's file that this one differs from."},
            "leave_out": {"type": "array", "items": text, "description":
                          "What isn't wanted from the file it extends, such as racking."},
            **fields,
        },
        "required": ["format", "schema"],
        "anyOf": [{"required": ["extends"]}, {"required": body["required"]}],
        "additionalProperties": False,
        "$defs": body["$defs"],
    })  # fmt: skip
    return said


def _listed(x: Any) -> Iterator[str]:
    """The definitions that are used in a list, such as one of several cables."""
    if isinstance(x, dict):
        if (item := x.get("items")) and "$ref" in item:
            yield item["$ref"].rpartition("/")[2]
        x = list(x.values())
    if isinstance(x, list):
        for v in x:
            yield from _listed(v)


def _plain(x: Any) -> Any:
    """The schema without what TOML can't say (null), and its words without reST's marks."""
    if isinstance(x, list):
        return [_plain(v) for v in x if v != {"type": "null"}]
    if not isinstance(x, dict):
        return x.replace("``", "`") if isinstance(x, str) else x
    out = {k: _plain(v) for k, v in x.items()}
    if len(some := out.get("anyOf", [])) == 1:
        del out["anyOf"]
        out |= some[0]
    return out
