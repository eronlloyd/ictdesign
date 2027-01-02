"""The form of each edit ``api.design_edit`` and ``api.layout_edit`` take: its keys, what each
holds and an example that works.

The MCP server shows the forms as JSON Schema, its guide lists the examples, and an edit that
doesn't fit its form gets the message and the hint made here.
"""

import json
import math
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

type _Schema = dict[str, Any]  # a JSON Schema

TEXT: _Schema = {"type": "string"}
NUMBER: _Schema = {"type": "number"}


def _or_null(schema: _Schema) -> _Schema:
    return {"anyOf": [schema, {"type": "null"}]}


class Form(NamedTuple):
    """One op: what it does, its ``fields`` as JSON Schema, those it needs, an ``example``, and
    whether it is ``open`` to other fields, which are then a part's own."""

    does: str
    fields: dict[str, _Schema]
    needs: tuple[str, ...]
    example: dict[str, Any]
    open: bool = False


def _field(schema: _Schema, says: str) -> _Schema:
    return {**schema, "description": says}


_FACE = {"type": "string", "enum": ["front", "rear"]}
_UNIT = _or_null(NUMBER)
_UNIT_SAYS = "The unit its bottom sits in, such as 40; null for a device off the rails."
_PAIR = {"type": "array", "items": NUMBER, "minItems": 2, "maxItems": 2}
_TYPE = {"anyOf": [TEXT, {"type": "object"}]}

DESIGN: dict[str, Form] = {
    "add-space": Form(
        "Add a room or area.",
        {
            "name": _field(TEXT, "The space's name."),
            "kind": _field(TEXT, "Its kind, such as equipment-room, mda or hda; "
                           "telecommunications-room by default."),
        },
        ("name",),
        {"name": "TR-1"},
    ),
    "add-rack": Form(
        "Add an empty rack.",
        {
            "name": _field(TEXT, "The rack's name."),
            "rack_type": _field(TEXT, 'A slug from lookup("rack-types").'),
            "space": _field(TEXT, "The space it stands in, added before."),
            "power_budget_w": _field(_or_null(NUMBER), "Its power budget, in watts."),
        },
        ("name", "rack_type"),
        {"name": "A", "rack_type": "generic-4-post-42u", "space": "TR-1"},
    ),
    "place": Form(
        "Put a device in a rack.",
        {
            "rack": _field(TEXT, "The rack's name."),
            "device_type": _field(TEXT, 'A slug from lookup("device-types").'),
            "position": _field(_UNIT, _UNIT_SAYS),
            "face": _field(_FACE, "The side it is mounted on; front by default."),
            "name": _field(TEXT, "Its name. Cables, move and remove-device need one."),
        },
        ("rack", "device_type", "position"),
        {"rack": "A", "device_type": "fiber-enclosure-1u", "position": 40, "name": "FP-A1"},
    ),
    "move": Form(
        "Move a named device.",
        {
            "device": _field(TEXT, "The device's name."),
            "position": _field(_UNIT, _UNIT_SAYS),
            "rack": _field(TEXT, "The rack to move it to; its own by default."),
            "face": _field(_or_null(_FACE), "The side to mount it on; its own by default."),
        },
        ("device", "position"),
        {"device": "FP-A1", "position": 38},
    ),
    "connect": Form(
        "Add a cable.",
        {"line": _field(TEXT, "DEVICE PORTS to DEVICE PORTS, then the assembly: its slug, its "
                        "part number or its line. A cord with 2 plugs an end takes 2 ports.")},
        ("line",),
        {"line": "FP-A1 1-2 to FP-A1 3-4, 2 x LC/UPC -> 2 x LC/UPC, OM4, 1.5 m"},
    ),
    "disconnect": Form(
        "Take out a cable.",
        {"cable": _field({"type": "integer"}, "Its place in the design's cables, from 0. The "
                         "cables after it move down one, for the next edit too.")},
        ("cable",),
        {"cable": 0},
    ),
    "swap-device": Form(
        "Give a named device another type, in the same place. Takes out its cables that don't fit.",
        {
            "device": _field(TEXT, "The device's name."),
            "device_type": _field(TEXT, 'A slug from lookup("device-types").'),
        },
        ("device", "device_type"),
        {"device": "FP-A1", "device_type": "patch-panel-24-1u"},
    ),
    "remove-device": Form(
        "Take out a named device. Its cables stay until they are disconnected.",
        {"name": _field(TEXT, "The device's name.")},
        ("name",),
        {"name": "FP-A1"},
    ),
    "remove-rack": Form(
        "Take out a rack and its devices. Their cables stay until they are disconnected.",
        {"name": _field(TEXT, "The rack's name.")},
        ("name",),
        {"name": "A"},
    ),
    "remove-space": Form(
        "Take out a space that holds no racks.",
        {"name": _field(TEXT, "The space's name.")},
        ("name",),
        {"name": "TR-1"},
    ),
    "add-basis": Form(
        "Pin the edition of a code or standard the design is held to.",
        {
            "reference": _field(TEXT, "The document's slug, such as nfpa-70."),
            "edition": _field(TEXT, "The edition, such as 2023; the current one by default."),
            "reason": _field(TEXT, "Why that edition, such as who adopted it."),
        },
        ("reference",),
        {"reference": "nfpa-70", "edition": "2023", "reason": "Adopted by the state"},
    ),
    "remove-basis": Form(
        "Take out the pin to a document.",
        {"reference": _field(TEXT, "The document's slug.")},
        ("reference",),
        {"reference": "nfpa-70"},
    ),
}  # fmt: skip
"""The forms of ``ictdesign.design``'s edits, in an order in which their examples apply."""

_KEY = _field(TEXT, "The part's key: what it is and its name, such as rack:A01 or "
              "pathway:Ladder A.")  # fmt: skip

LAYOUT: dict[str, Form] = {
    "start": Form(
        "Begin a layout with an empty rectangular floor. The first edit of a new one.",
        {
            "name": _field(TEXT, "The floor's name."),
            "width_mm": _field(NUMBER, "Its size from west to east."),
            "depth_mm": _field(NUMBER, "Its size from north to south."),
            "ceiling_mm": _field(NUMBER, "The clear height; 3000 by default."),
            "code": _field(TEXT, "Its TIA-606 floor and space, such as 2TR."),
            "tile_mm": _field(_or_null(NUMBER), "The pitch of its tile grid, 600 by default; "
                              "null for no grid."),
        },
        ("name", "width_mm", "depth_mm"),
        {"name": "Level 2", "width_mm": 12000, "depth_mm": 9000},
    ),
    "add": Form(
        "Add a part, with its own fields beside part: ictdesign://schemas/layout has them.",
        {"part": _field(TEXT, "What it is.")},
        ("part",),
        {"part": "pathway", "name": "Ladder A", "points": [[500, 500], [9000, 500]],
         "width_mm": 300},
        open=True,
    ),
    "add-row": Form(
        "Add a row of racks side by side. Other fields, such as space, go to each rack.",
        {
            "names": _field({"type": "array", "items": TEXT}, "The racks' names: eastward when "
                            "they face north or south, southward when east or west."),
            "rack_type": _field(_TYPE, 'A slug from lookup("rack-types"), or the whole record '
                                "of a type of your own."),
            "x_mm": _field(NUMBER, "The row's north-west corner, from the floor's west side."),
            "y_mm": _field(NUMBER, "The same corner, from the floor's north side."),
            "facing": _field({"type": "string", "enum": ["north", "south", "east", "west"]},
                             "The way the fronts face; south by default."),
            "gap_mm": _field(NUMBER, "The gap between two racks; 0 by default."),
        },
        ("names", "rack_type", "x_mm", "y_mm"),
        {"names": ["A01", "A02"], "rack_type": "generic-4-post-42u", "x_mm": 3000, "y_mm": 3000},
        open=True,
    ),
    "change": Form(
        "Change fields of a part, given beside key. Null puts a field back to its default.",
        {"key": _field(TEXT, "The part's key, such as rack:A01; floor for the floor, layout "
                       "for the layout's own fields.")},
        ("key",),
        {"key": "pathway:Ladder A", "width_mm": 450},
        open=True,
    ),
    "move": Form(
        "Move a part. Give by_mm or to_mm, one of them.",
        {
            "key": _KEY,
            "by_mm": _field(_or_null(_PAIR), "How far: east, then south."),
            "to_mm": _field(_or_null(_PAIR), "Its new x_mm and y_mm, for a part that has them."),
        },
        ("key",),
        {"key": "pathway:Ladder A", "by_mm": [0, 200]},
    ),
    "remove": Form(
        "Take out a part that nothing else names. A rack goes with its devices.",
        {"key": _KEY},
        ("key",),
        {"key": "pathway:Ladder A"},
    ),
}  # fmt: skip
"""The forms of ``ictdesign.spaces.layout_edits``' edits."""


def schema(forms: Mapping[str, Form], enums: Mapping[tuple[str, str], Iterable[str]]) -> _Schema:
    """The JSON Schema of one edit: one of the ops, each with its own keys. ``enums`` gives the
    values an op's field can take, where another module has the list."""

    def fields(op: str) -> dict[str, _Schema]:
        lists = {k: {**s, "enum": [*enums[op, k]]} for k, s in forms[op].fields.items()
                 if (op, k) in enums}  # fmt: skip
        return {**forms[op].fields, **lists}

    return {
        "anyOf": [
            {
                "type": "object",
                "description": f"{form.does} Such as {line(op, form.example)}",
                "properties": {"op": {"type": "string", "enum": [op]}, **fields(op)},
                "required": ["op", *form.needs],
                "additionalProperties": form.open,
            }
            for op, form in forms.items()
        ]
    }


def line(op: str, fields: Mapping[str, Any]) -> str:
    """An edit as the JSON an agent sends."""
    return json.dumps({"op": op, **fields}, ensure_ascii=False)


def examples(forms: Mapping[str, Form]) -> str:
    """The example of each op, a line each."""
    return "\n".join(f"    {line(op, form.example)}" for op, form in forms.items())


def _fits(value: Any, schema: Mapping[str, Any]) -> bool:
    """Whether a value is of a field's type: the few JSON Schema words the forms use."""
    if "anyOf" in schema:
        return any(_fits(value, s) for s in schema["anyOf"])
    kind = schema["type"]
    if kind in ("number", "integer"):
        right: Any = int if kind == "integer" else int | float
        return isinstance(value, right) and not isinstance(value, bool)
    if kind == "array":
        least, most = schema.get("minItems", 0), schema.get("maxItems", math.inf)
        return (
            isinstance(value, list | tuple)
            and least <= len(value) <= most
            and all(_fits(v, schema["items"]) for v in value)
        )
    types: dict[str, type] = {"string": str, "object": dict, "null": type(None)}
    return isinstance(value, types[kind]) and value in schema.get("enum", (value,))


def _wants(schema: Mapping[str, Any]) -> str:
    """What a field holds, in words."""
    if "anyOf" in schema:
        return " or ".join(_wants(s) for s in schema["anyOf"])
    if "enum" in schema:
        return " or ".join(schema["enum"])
    return {"string": "text", "number": "a number", "integer": "a whole number", "null": "null",
            "array": "a list", "object": "an object"}[schema["type"]]  # fmt: skip


def wrong_type(form: Form, given: Mapping[str, Any]) -> str:
    """What is wrong with the first field that holds the wrong kind of value, or nothing."""
    for name, value in given.items():
        if name in form.fields and not _fits(value, form.fields[name]):
            said = json.dumps(value, ensure_ascii=False, default=str)
            return f"{name} is {_wants(form.fields[name])}, not {said[:60]}"
    return ""


def hint(forms: Mapping[str, Form], edit: Any) -> str:
    """How to write an edit that doesn't fit its form: the closest op, or a line that fits, with
    what the edit has right kept. Empty when the form isn't what is wrong."""
    from difflib import get_close_matches

    op = edit.get("op") if isinstance(edit, dict) else None
    if not isinstance(op, str) or op not in forms:
        near = get_close_matches(str(op).lower().replace("_", "-"), forms, 1, 0.5) if op else []
        if near:
            return f"Did you mean {near[0]}? Such as {_like(near[0], forms[near[0]], edit)}"
        first = next(iter(forms))
        return f"Such as {line(first, forms[first].example)}"
    form = forms[op]
    given = {k: v for k, v in edit.items() if k != "op"}
    strange = not form.open and set(given) - set(form.fields)
    if not (strange or set(form.needs) - set(given) or wrong_type(form, given)):
        return ""
    return f"Such as {_like(op, form, edit)}"


def _like(op: str, form: Form, edit: Mapping[str, Any]) -> str:
    """The op's example with what an edit has right in place of the example's own."""
    right = {k: v for k, v in edit.items() if k != "op"
             and (_fits(v, form.fields[k]) if k in form.fields else form.open)}  # fmt: skip
    base = form.example if form.open else {k: form.example[k] for k in form.needs}
    return line(op, {**base, **right})
