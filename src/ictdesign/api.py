"""The library as plain functions over JSON: what an agent, a web API or the MCP server calls.

Each function takes strings, numbers, lists and dicts, and returns a dict that ``json.dumps``
writes as it is, so the same call works from Python, over HTTP or through MCP
(``ictdesign.mcp``). Nothing here keeps state or touches files or the network: a design goes in
as text (the line forms of ``cabling.build``, ``cabling.chain``, ``cabling.patching`` and
``spaces.rackbuild``) or as plain data, and comes back checked.

Every result carries ``ok`` and ``problems``: each problem has a ``kind``, a ``message`` that
says what is wrong and how to fix it, ``refs``, a ``severity`` and a ``source`` (the shared
``ictdesign.problems.Problem``). A line that does not read is a problem of kind ``line`` with
its ``line`` number, the ``span`` of the words it is about and a ``hint``, so an agent can
correct its own text:

>>> r = assembly("2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m")
>>> r["ok"], r["problems"][0]["message"], r["problems"][0]["hint"]
(False, '“OM6” is not a cable type.', 'Did you mean OM5?')
>>> r = assembly("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m")
>>> r["ok"], r["part_number"]
(True, '2LCU-2LCU-OS2-3M-B')

Inputs are capped (``MAX_TEXT_CHARS``, ``MAX_ITEMS``) so that a call can't ask for unbounded
work, the MCP server stops waiting on a call after ``MAX_SECONDS``, and drawings come back
inline as SVG text (``render``).
"""

import json
import math
import re
from dataclasses import fields, is_dataclass
from typing import Any

from .errors import ICTDesignError
from .lines import LineError
from .problems import Problem, as_dict

__all__ = [
    "EDITS", "LAYOUT_EDITS", "MAX_FILE_CHARS", "MAX_HALL_M", "MAX_HALL_RACKS", "MAX_ITEMS",
    "MAX_SECONDS", "MAX_TEXT_CHARS", "RENDERS", "TABLES",
    "ApiError",
    "assembly", "campus_check", "campus_example", "channel", "cross_connect", "design_check",
    "design_edit", "design_from_drawing", "design_from_layout", "design_from_text",
    "design_into_layout", "hall_example", "hall_plan",
    "ip_check", "ip_plan", "layout_check", "layout_edit", "lookup", "pon_town",
    "power_budget", "rack", "render", "rules", "RULES",
]  # fmt: skip

MAX_TEXT_CHARS = 64_000  # a design's text: a few thousand lines
MAX_FILE_CHARS = 4_000_000  # a drawing file sent as text or base64: about 3 MB
MAX_ITEMS = 2_000  # rows in a list argument, and rows a lookup returns
MAX_SECONDS = 30.0  # the longest an MCP tool call may run before the server answers with an error


class ApiError(ICTDesignError):
    """A call the API can't take: an unknown table or drawing, or an input past its limit."""


# --- shared ------------------------------------------------------------------------------------


def _text(text: str, what: str) -> str:
    if not isinstance(text, str):
        raise ApiError(f"{what} is text.")
    if len(text) > MAX_TEXT_CHARS:
        raise ApiError(f"{what} is {len(text):,} characters; the limit is {MAX_TEXT_CHARS:,}.")
    return text


def _items(items: list, what: str) -> list:
    if not isinstance(items, list):
        raise ApiError(f"{what} is a list.")
    if len(items) > MAX_ITEMS:
        raise ApiError(f"{what} has {len(items):,} rows; the limit is {MAX_ITEMS:,}.")
    return items


def _line_problem(e: LineError) -> dict:
    """A line that does not read, as a problem: where it is and how to fix it."""
    out = {"kind": "line", "message": e.message, "refs": [], "severity": "error",
           "source": "", "text": e.text, "span": list(e.span) if e.span else None,
           "hint": e.hint}  # fmt: skip
    for key in ("line", "item"):
        if hasattr(e, key):
            out[key] = getattr(e, key)
    return out


def _problem(p: Problem | LineError | str) -> dict:
    if isinstance(p, LineError):
        return _line_problem(p)
    if isinstance(p, Problem):
        return _clean(as_dict(p))
    return {"kind": "check", "message": str(p), "refs": [], "severity": "error", "source": ""}


def _result(problems: list, **data: Any) -> dict:
    """``data`` with ``ok`` (no errors) and ``problems`` as dicts, warnings included."""
    out = [_problem(p) for p in problems]
    return {"ok": not any(p["severity"] == "error" for p in out), **data, "problems": out}


def _failed(e: Exception) -> dict:
    """A call whose input the library refused outright."""
    if isinstance(e, LineError):
        return _result([e])
    return _result([str(e)])


def _clean(value: Any) -> Any:
    """Plain JSON data: tuples as lists, non-finite numbers as None."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


# --- lookups -----------------------------------------------------------------------------------


def _tables() -> dict:
    """Each table by name: a function giving its rows by slug."""
    from .cabling.assemblies import assemblies
    from .cabling.cables import CABLE_TYPES
    from .cabling.connectors import connectors
    from .optical.budget import POWER_PRESETS
    from .parts.joins import joins
    from .power.conductors import materials, sizes
    from .spaces.racks import device_types, rack_types

    return {
        "rack-types": rack_types,
        "device-types": device_types,
        "assemblies": assemblies,
        "connectors": connectors,
        "joins": joins,
        "cable-types": lambda: CABLE_TYPES,
        "conductor-sizes": lambda: {s.slug: s for s in sizes()},
        "conductor-materials": lambda: {m.slug: m for m in materials()},
        "power-presets": lambda: POWER_PRESETS,
    }


TABLES = ("rack-types", "device-types", "assemblies", "connectors", "joins", "cable-types",
          "conductor-sizes", "conductor-materials", "power-presets")  # fmt: skip


def _scalars(obj: Any) -> dict:
    """A row's plain fields: strings, numbers and booleans, nothing nested."""
    if not is_dataclass(obj):
        return {}
    out = {}
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, str | int | float | bool) or v is None:
            out[f.name] = None if isinstance(v, float) and not math.isfinite(v) else v
    return out


def lookup(table: str, query: str = "", limit: int = 50) -> dict:
    """Rows of a data table (``TABLES``), each its ``slug`` and plain fields, those whose slug
    or name contain every word of ``query`` (case ignored), at most ``limit`` of them.

    Parameters
    ----------
    table
        The table, one of ``TABLES``.
    query
        Words every row's slug or name must contain.
    limit
        The most rows.

    Returns
    -------
    dict
        The rows, or the problems.

    Examples
    --------
    >>> r = lookup("rack-types", "42u 600x1070")
    >>> [row["slug"] for row in r["rows"]]
    ['generic-cabinet-42u-600x1070']
    """
    if table not in TABLES:
        raise ApiError(f"No table “{table}”: the tables are {', '.join(TABLES)}.")
    limit = max(1, min(int(limit), MAX_ITEMS))
    words = _text(query, "query").lower().split()
    rows: list[dict] = []
    found = 0
    for slug, obj in _tables()[table]().items():
        row = {"slug": slug, **_scalars(obj)}
        hay = " ".join(str(row.get(k, "")) for k in ("slug", "name", "model", "label", "text"))
        if all(w in hay.lower() for w in words):
            found += 1
            if len(rows) < limit:
                rows.append(row)
    return {"table": table, "count": found, "rows": rows}


# --- cabling -----------------------------------------------------------------------------------


def assembly(line: str) -> dict:
    """An assembly from its line (``cabling.build``) or part number: its canonical line, part
    number, name, spec sheet rows and NetBox cable fields, a hybrid cable's power pairs
    included; or the problems that stop it.

    Parameters
    ----------
    line
        The assembly's line or part number.

    Returns
    -------
    dict
        The assembly, or the problems.
    """
    from .cabling.assemblies import spec
    from .cabling.build import ARROWS, describe, diagnose, resolve

    text = _text(line, "line").strip()
    if any(a in text for a in ARROWS):
        found = diagnose(text)
        if found:
            return _result(found)
    try:
        asm = resolve(text)
    except ValueError as e:
        return _failed(e)
    return _result(list(asm.problems), line=describe(asm), part_number=asm.part_number,
                   name=asm.name, spec=[list(r) for r in spec(asm)],
                   netbox=_clean(asm.to_netbox()))  # fmt: skip


def channel(text: str, wavelengths_nm: list[int] | None = None, preset: str = "") -> dict:
    """A channel from its text (``cabling.chain``: one item a line, or items joined by ``|``):
    its length, its loss at each wavelength by TIA-568.3 maxima, item by item, and with an
    equipment ``preset`` (``lookup("power-presets")``) the power budget at the preset's
    wavelength.

    Parameters
    ----------
    text
        The channel's text.
    wavelengths_nm
        The wavelengths; the channel's by default.
    preset
        An equipment preset, for the power budget.

    Returns
    -------
    dict
        The channel, or the problems.
    """
    from .cabling import chain
    from .cabling.catalog import wavelengths_for

    text = _text(text, "text")
    found = chain.diagnose(text)
    if found:
        return _result(found)
    ch = chain.parse(text)
    waves = [int(w) for w in _items(wavelengths_nm or list(wavelengths_for(ch)), "wavelengths")]
    loss = [{"wavelength_nm": nm, "total_db": round(ch.total_loss(nm), 3),
             "rows": [{"what": r.what, "db": round(r.db, 3)} for r in ch.loss(nm)]}
            for nm in waves]  # fmt: skip
    problems: list = list(ch.problems())
    data: dict = {"name": ch.name, "line": chain.describe(ch), "length_m": round(ch.length_m, 3),
                  "loss": loss}  # fmt: skip
    if preset:
        from .optical.budget import POWER_PRESETS

        p = POWER_PRESETS.get(preset)
        nm = p.wavelength_nm if p is not None and p.wavelength_nm else None
        if nm is None:
            nm, loss_db = max(((w, ch.total_loss(w)) for w in waves), key=lambda w: w[1])
        else:
            loss_db = ch.total_loss(nm)
        budget = power_budget(preset, round(loss_db, 2))
        data["budget"] = {**{k: v for k, v in budget.items() if k != "problems"},
                          "wavelength_nm": nm}  # fmt: skip
        problems += [Problem(**{k: v for k, v in p.items() if k in ("kind", "message",
                                                                     "severity", "source")})
                     for p in budget["problems"]]  # fmt: skip
    return _result(problems, **data)


def cross_connect(text: str) -> dict:
    """A cross-connect from its text (``cabling.patching``: the racks, then a line for each
    cable): its racks, its cables with their ends, and every cabling problem.

    Parameters
    ----------
    text
        The cross-connect's text.

    Returns
    -------
    dict
        The cross-connect, or the problems.
    """
    from .cabling import patching

    text = _text(text, "text")
    found = patching.diagnose(text)
    if found:
        return _result(found)
    xc = patching.parse(text)
    cables = [{"line": patching.describe_cable(c), **_clean(c.to_netbox())}
              for c in xc.plant.cables]  # fmt: skip
    return _result(list(xc.plant.problems()), name=xc.name, line=patching.describe(xc),
                   racks=[r.name for r in xc.racks], cables=cables)  # fmt: skip


# --- spaces ------------------------------------------------------------------------------------


def rack(text: str) -> dict:
    """A rack from its text (``spaces.rackbuild``: the rack line, then a line for each device):
    units used and free, weight and power against the rack's limits, and every problem,
    airflow warnings included.

    Parameters
    ----------
    text
        The rack's text.

    Returns
    -------
    dict
        The rack, or the problems.
    """
    from .spaces import rackbuild
    from .spaces.racks import rack_report

    text = _text(text, "text")
    found = rackbuild.diagnose(text)
    errors = [e for e in found if "airflow" not in e.message.lower()]
    if errors:
        return _result(found)
    r = rackbuild.parse(text)
    rep = rack_report(r)
    return _result(list(rep.problems), name=r.name, line=rackbuild.describe(r),
                   u_total=rep.u_total, u_used=rep.u_used,
                   utilization_pct=round(rep.utilization_pct, 1),
                   largest_free=rep.largest_free, weight_kg=round(rep.weight_kg, 2),
                   max_weight_kg=rep.max_weight_kg, allocated_w=rep.allocated_w,
                   power_budget_w=rep.power_budget_w,
                   devices=[{"position": d.position, "face": d.face, "name": d.label,
                             "device_type": d.device_type.slug} for d in r.devices])  # fmt: skip


# --- designs -----------------------------------------------------------------------------------

EDITS = ("add-space", "add-rack", "place", "move", "connect", "disconnect", "remove-space",
         "remove-rack", "remove-device", "swap-device", "add-basis", "remove-basis")  # fmt: skip


def _design(data: dict | None):
    """A ``design.Design`` from its record (the header may be left out), or an empty one."""
    from . import serialize
    from .design import Design

    if data is None:
        return Design()
    if not isinstance(data, dict):
        raise ApiError("A design is an object, as design_edit returns it.")
    if isinstance(data.get("design"), dict):
        raise ICTDesignError("That is a tool's whole result: pass on what is under its “design”.")
    size = sum(len(r.get("devices", ())) for r in data.get("racks", ()) if isinstance(r, dict))
    size += len(data.get("spaces", ())) + len(data.get("racks", ())) + len(data.get("cables", ()))
    if size > MAX_ITEMS:
        raise ApiError(f"The design has {size:,} spaces, racks, devices and cables; the limit "
                       f"is {MAX_ITEMS:,}.")  # fmt: skip
    return serialize.from_dict(data, "design")


def _design_result(d, problems: list | None = None, **data: Any) -> dict:
    from . import serialize
    from .design import check, to_text

    found = check(d) if problems is None else problems
    return _result(found, design=serialize.to_dict(d), text=to_text(d), **data)


def design_check(design: dict) -> dict:
    """Check a design document (``ictdesign.design``): every problem at its ``path`` in the
    document (``racks[0].devices[2]``, ``cables[1]``), and the design's cross-connect ``text``,
    which ``render("cross-connect", text)`` draws.

    Parameters
    ----------
    design
        The design document.

    Returns
    -------
    dict
        The problems and the text.
    """
    try:
        d = _design(design)
    except ApiError:
        raise
    except ValueError as e:
        return _failed(e)
    return _design_result(d)


def _edit(d, edit: dict):
    from inspect import signature

    from . import design as D
    from ._edit_forms import DESIGN, wrong_type

    if not isinstance(edit, dict) or edit.get("op") not in EDITS:
        raise D.DesignError(f"An edit is an object with an op, one of {', '.join(EDITS)}.")
    fn = getattr(D, edit["op"].replace("-", "_"))
    args = {k: v for k, v in edit.items() if k != "op"}
    sig = list(signature(fn).parameters.values())[1:]
    params = [p.name for p in sig]
    if missing := [p.name for p in sig if p.default is p.empty and p.name not in args]:
        raise D.DesignError(f"{edit['op']} needs {', '.join(missing)}.")
    if unknown := set(args) - set(params):
        raise D.DesignError(f"{edit['op']} takes {', '.join(params)}, not "
                            f"{', '.join(sorted(unknown))}.")  # fmt: skip
    # null for a key that can be left out is the same as leaving it out
    optional = {p.name for p in sig if p.default is not p.empty}
    args = {k: v for k, v in args.items() if v is not None or k not in optional}
    if wrong := wrong_type(DESIGN[edit["op"]], args):
        raise D.DesignError(f"{edit['op']}: {wrong}.")
    return fn(d, **args)


def design_edit(design: dict | None, edits: list[dict]) -> dict:
    """Apply edits to a design document and check the result. ``design`` is a design as this
    returns it, or None to start one; each edit is an object with an ``op`` (one of ``EDITS``)
    and the arguments of the ``ictdesign.design`` function of that name, such as ``{"op":
    "place", "rack": "A", "device_type": "switch-48-1u", "position": 40}``. The edits apply
    all or none: one that can't apply returns the design unchanged with a problem of kind
    ``edit`` at its index (``edits[2]``), and a ``hint`` with a line that fits when a key is
    missing, unknown or holds the wrong kind of value. Otherwise the changed design comes back, one
    ``revision`` on for each edit, with its problems and its cross-connect ``text``.

    Parameters
    ----------
    design
        The design document, or None to start one.
    edits
        The edits, each with an ``op``.

    Returns
    -------
    dict
        The edited design and its problems.

    Examples
    --------
    >>> r = design_edit(None, [
    ...     {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u"},
    ...     {"op": "place", "rack": "A", "device_type": "switch-48-1u", "position": 40}])
    >>> r["ok"], r["design"]["revision"], r["text"]
    (True, 3, 'rack A, generic-4-post-42u\\nU40 switch-48-1u')
    >>> p = design_edit(r["design"], [{"op": "move", "device": "SW-1"}])["problems"][0]
    >>> p["message"], p["hint"]
    ('move needs position.', 'Such as {"op": "move", "device": "SW-1", "position": 38}')
    """
    from ._edit_forms import DESIGN, hint

    edits = _items(edits, "edits")
    try:
        start = _design(design)
    except ApiError:
        raise
    except ValueError as e:
        return _failed(e)
    from .design import Problem

    d = start
    for i, edit in enumerate(edits):
        try:
            d = _edit(d, edit)
        except ValueError as e:
            p = Problem("edit", str(e), (f"edits[{i}]",), path=f"edits[{i}]",
                        hint=hint(DESIGN, edit))  # fmt: skip
            return _design_result(start, [p], applied=0)
    return _design_result(d, applied=len(edits))


# --- layouts -----------------------------------------------------------------------------------

LAYOUT_EDITS = ("start", "add", "add-row", "change", "move", "remove")


def _layout(data: Any):
    """A ``spaces.floor.Layout`` from its record (the header may be left out)."""
    from . import serialize

    if not isinstance(data, dict):
        raise ApiError("A layout is an object, as layout_edit returns it.")
    if isinstance(data.get("layout"), dict):
        raise ICTDesignError("That is a tool's whole result: pass on what is under its “layout”.")
    size = sum(len(v) for v in data.values() if isinstance(v, list))
    size += sum(len(r["rack"].get("devices") or ()) for r in data.get("racks") or ()
                if isinstance(r, dict) and isinstance(r.get("rack"), dict))  # fmt: skip
    if size > MAX_ITEMS:
        raise ApiError(f"The layout has {size:,} parts; the limit is {MAX_ITEMS:,}.")
    return serialize.from_dict(data, "layout")


def _layout_result(layout, **data: Any) -> dict:
    from . import serialize

    found = layout.review()
    return _result(found.problems, layout=serialize.to_dict(layout),
                   checked=[r.name for r in found.ran],
                   not_checked=[{"check": s.name, "needs": s.needs}
                                for s in found.skipped if s.needs], **data)  # fmt: skip


def layout_check(layout: dict) -> dict:
    """Check a floor layout's record (``ictdesign.layout``) with every check that applies to what
    is on it (``spaces.review``): racks, clearances, trays, outlets, bonding and the rest.

    Parameters
    ----------
    layout
        The layout's record.

    Returns
    -------
    dict
        The layout and its problems. A problem on the floor itself has the ``keys`` of the parts
        it concerns (``rack:A01``), which ``layout_edit`` takes. ``checked`` names the checks that
        ran, and ``not_checked`` those that need more than a layout holds.
    """
    try:
        found = _layout(layout)
    except ApiError:
        raise
    except ValueError as e:
        return _failed(e)
    return _layout_result(found)


def layout_edit(layout: dict | None, edits: list[dict]) -> dict:
    """Apply edits to a floor layout's record and check the result. ``layout`` is a layout as this
    returns it, or None to begin one; each edit is an object with an ``op`` (one of
    ``LAYOUT_EDITS``) and the arguments of the ``ictdesign.spaces.layout_edits`` function of that
    name. The first edit of a new layout is ``start``. The edits apply all or none: one that can't
    apply returns the layout unchanged, None if there was none, with a problem of kind ``edit``
    at its index, and a ``hint`` as ``design_edit`` gives.

    Parameters
    ----------
    layout
        The layout's record, or None to begin one.
    edits
        The edits, each with an ``op``.

    Returns
    -------
    dict
        The edited layout and its problems, as ``layout_check`` gives them, and how many edits
        were ``applied``.

    Examples
    --------
    >>> r = layout_edit(None, [
    ...     {"op": "start", "name": "TR", "width_mm": 3600, "depth_mm": 3000},
    ...     {"op": "add-row", "names": ["A", "B"], "rack_type": "generic-4-post-42u",
    ...      "x_mm": 2700, "y_mm": 600}])
    >>> r["applied"], [(p["kind"], p["keys"]) for p in r["problems"] if p["severity"] == "error"]
    (2, [('floor', ['rack:B'])])
    """
    from ._edit_forms import LAYOUT, hint
    from .design import Problem as DesignProblem
    from .spaces.layout_edits import edit

    edits = _items(edits, "edits")
    try:
        start = None if layout is None else _layout(layout)
    except ApiError:
        raise
    except ValueError as e:
        return _failed(e)
    try:
        done = edit(start, edits)
    except ValueError as e:
        at = re.match(r"edits\[(\d+)\]", str(e))  # which one: edit() begins its message with it
        path, tip = (at[0], hint(LAYOUT, edits[int(at[1])])) if at else ("", "")
        p = DesignProblem("edit", str(e), (path,) if path else (), path=path, hint=tip)
        return _result([p], layout=layout, checked=[], not_checked=[], applied=0)
    return _layout_result(done, applied=len(edits))


def design_from_layout(layout: dict) -> dict:
    """The racks of a floor layout as a design document (``design.from_layout``): short enough to
    read and edit with ``design_edit``, and put back with ``design_into_layout``.

    Parameters
    ----------
    layout
        The layout's record.

    Returns
    -------
    dict
        The ``design``, its ``text`` and the problems of its cables, read onto the layout's own
        devices with the modules in them, which a design doesn't show.
    """
    from dataclasses import replace

    from .design import check_patching, from_layout

    try:
        made = _layout(layout)
        d = from_layout(made)
    except ApiError:
        raise
    except ValueError as e:
        return _failed(e)
    found = [replace(p, path=(at := p.path.removeprefix("patch_")), refs=(at,) if at else ())
             for p in check_patching(made)]  # fmt: skip
    return _design_result(d, found)


def design_into_layout(design: dict, layout: dict) -> dict:
    """A design's racks, devices, cables and basis put back into the floor layout it was written
    from (``design.into_layout``). Everything else in the layout stays as it is.

    Parameters
    ----------
    design
        The design document, as ``design_from_layout`` or ``design_edit`` returns it.
    layout
        The layout's record.

    Returns
    -------
    dict
        The layout and its problems, as ``layout_check`` gives them. A design that needs a place on
        the floor, such as for a new rack, returns the layout unchanged with a problem of kind
        ``edit``.

    Examples
    --------
    >>> room = layout_edit(None, [
    ...     {"op": "start", "name": "TR", "width_mm": 3600, "depth_mm": 3000},
    ...     {"op": "add", "part": "rack", "name": "A", "rack_type": "generic-4-post-42u",
    ...      "x_mm": 1200, "y_mm": 900}])["layout"]
    >>> d = design_from_layout(room)["design"]
    >>> d = design_edit(d, [{"op": "place", "rack": "A", "device_type": "switch-48-1u",
    ...                      "position": 40, "name": "SW-1"}])["design"]
    >>> design_into_layout(d, room)["layout"]["racks"][0]["rack"]["devices"]
    [{'device_type': 'switch-48-1u', 'position': 40, 'name': 'SW-1'}]
    """
    from .design import into_layout

    try:
        start, d = _layout(layout), _design(design)
    except ApiError:
        raise
    except ValueError as e:
        return _failed(e)
    try:
        done = into_layout(d, start)
    except ValueError as e:
        return _result([Problem("edit", str(e))], layout=layout, checked=[], not_checked=[])
    return _layout_result(done)


def design_from_text(text: str, name: str = "") -> dict:
    """A design document from a cross-connect's text (``cabling.patching``), checked.

    Parameters
    ----------
    text
        The cross-connect's text.
    name
        The design's name; the text's own by default.

    Returns
    -------
    dict
        The design and its problems.
    """
    from .design import from_text

    text = _text(text, "text")
    try:
        d = from_text(text, name=name)
    except ValueError as e:
        return _failed(e)
    return _design_result(d)


def design_from_drawing(data: str) -> dict:
    """The design a drawing carries (``draw.embed``), checked: from a PDF, SVG, DXF or PNG that
    was written with its design inside.

    Parameters
    ----------
    data
        The file: an SVG as its text, any other as base64.

    Returns
    -------
    dict
        The ``design`` document, which ``design_check`` and ``design_edit`` take, its ``text``
        and its problems, with the ``id`` a design stamp prints, the ``library`` version that
        wrote it, and whether the drawing still ``matches`` it (None when that can't be told).
        An edited drawing gives a warning of kind ``drawing``. ``records`` names what else the
        file carries, and ``version`` the saved version or issue the drawing shows, when it
        says.
    """
    import base64
    import binascii

    from .design import Design, check
    from .draw.embed import EmbedError, read_designs
    from .serialize import model_name

    if not isinstance(data, str):
        raise ApiError("data is text: an SVG, or another file as base64.")
    if len(data) > MAX_FILE_CHARS:
        raise ApiError(f"The file is {len(data):,} characters; the limit is {MAX_FILE_CHARS:,}.")
    try:
        if data.lstrip("\ufeff \t\r\n").startswith("<"):
            source = data.encode("utf-8")
        else:
            source = base64.b64decode("".join(data.split()), validate=True)
    except (binascii.Error, ValueError):
        return _failed(ApiError("The file is neither an SVG's text nor base64."))
    try:
        found = read_designs(source, max_bytes=MAX_FILE_CHARS)
    except (EmbedError, ValueError) as e:
        return _failed(e)
    except ImportError as e:
        raise ApiError(str(e)) from None
    if not found:
        return _failed(ApiError("The file carries no design: it was drawn without one, or a "
                                "program that saved it since left it out."))  # fmt: skip
    if len(found) > 1:
        ids = ", ".join(e.id for e in found)
        return _failed(ApiError(f"The file carries {len(found)} designs ({ids}): send the page "
                                "or drawing of one at a time."))  # fmt: skip
    one = found[0]
    said: dict[str, Any] = {"id": one.id, "library": one.library, "matches": one.matches}
    if (v := one.version) is not None:
        said["version"] = {"name": v.name, "kind": v.kind, "purpose": v.purpose, "date": v.date,
                           "by": v.by, "note": v.note}  # fmt: skip
    designs = [r for r in one.records if isinstance(r, Design)]
    others = [model_name(r) for r in one.records if not isinstance(r, Design) and r is not v]
    if len(designs) != 1:
        what = f"{len(designs)} designs" if designs else "no design document"
        return _result([f"The file carries {what}, but one is needed; it holds "
                        f"{', '.join(model_name(r) for r in one.records if r is not v)}."],
                       records=others, **said)  # fmt: skip
    problems: list[Any] = list(check(designs[0]))
    if one.matches is False:
        said_so = ("The drawing is not as it was when the design went in: it was edited, or a "
                   "program redrew it. Check it against the design before you rely on "
                   "either.")  # fmt: skip
        problems.append(Problem("drawing", said_so, severity="warning"))
    return _design_result(designs[0], problems, records=others, **said)


# --- rules -------------------------------------------------------------------------------------

RULES = ("identifiers", "polarity", "conventions")


def _identifier_rules() -> dict:
    from . import identifiers as ids

    port = ids.Port(ids.Panel(ids.Rack("AD", "02", ids.Space("1DC")), "35"), "01")
    far = ids.Port.parse("1DC.AG13-07:A1")
    return {
        "standard": "ANSI/TIA-606-B, table 1 and annex A (606-C and 606-D keep the delimiters)",
        "forms": {
            "space": {"form": "[[c-]b-]fs", "example": str(port.panel.rack.space)},
            "rack": {"form": "fs.xy", "example": str(port.panel.rack)},
            "panel": {"form": "fs.xy-r", "example": str(port.panel)},
            "port": {"form": "fs.xy-r:p", "example": str(port)},
            "cable": {"form": "near / far", "example": str(ids.Cable(port, far).short())},
            "cord": {"form": "near \\ far", "example": "AD07-37:01 \\ AD07-07:A1"},
        },
        "fields": {
            "c": "campus (administration class 4)", "b": "building (class 3 and 4)",
            "f": "floor, left out in a one-floor building", "s": "space code, such as DC or TR",
            "x, y": "the rack's floor-grid coordinates, letters then digits",
            "r": "the panel's top-most unit from the bottom of the usable space; _r2 for a "
                 "module inside it",
            "p": "the port; -p2 closes a range",
        },
        "characters": "ASCII letters and digits, and - . : _ / \\; I, O and Q are not used "
                      "as panel unit letters",
        "administration_classes": {str(k): v for k, v in ids.ADMINISTRATION_CLASSES.items()},
    }  # fmt: skip


def _polarity_rules() -> dict:
    from .cabling import polarity as pol

    methods = {}
    for name, m in pol.METHODS.items():
        ch = pol.method(name)
        methods[name] = {"trunk": f"Type-{m.trunk}", "adapters": f"{pol.KEYINGS[m.keying]}, "
                         f"{m.keying}", "transition": f"Type-{m.transition}",
                         "cords": list(m.cords), "descriptor": ch.descriptor(),
                         "pairs": [list(p) for p in ch.pairs()[:6]],
                         "apc_problems": [p.kind for p in pol.method(name, polish="apc")
                                          .problems()]}  # fmt: skip
    return {
        "standard": "ANSI/TIA-568.3-E duplex polarity methods",
        "methods": methods,
        "lanes": {"Type-A": "keeps position k", "Type-B": "turns k to n-1-k",
                  "Type-C": "swaps each pair", "KU-KD adapter": "keeps the positions facing",
                  "KU-KU adapter": "turns them over", "A-to-B cord": "crosses its pair"},
        "problems": {"polarity": "a transmit lane that does not land on a receive lane",
                     "gender": "two pinned or two unpinned plugs meeting in an adapter",
                     "polish": "APC and UPC plugs meeting, or APC plugs in a KU-KU adapter"},
    }  # fmt: skip


def rules(topic: str) -> dict:
    """The rules the checks apply, as data: ``identifiers`` (the ANSI/TIA-606 forms with an
    example of each), ``polarity`` (the TIA-568.3 methods, how each part moves a lane, and the
    problems a channel can have) or ``conventions`` (the design conventions, what enforces
    each, and the profiles that change them: ``ictdesign.conventions``).

    Parameters
    ----------
    topic
        ``identifiers``, ``polarity`` or ``conventions``.

    Returns
    -------
    dict
        The rules.

    Examples
    --------
    >>> rules("identifiers")["forms"]["port"]
    {'form': 'fs.xy-r:p', 'example': '1DC.AD02-35:01'}
    >>> rules("polarity")["methods"]["U2"]["apc_problems"]
    ['polish', 'polish']
    >>> rules("conventions")["conventions"]["pathways"][0]["slug"]
    'swept-fittings'
    """
    if topic not in RULES:
        raise ApiError(f"No rules “{topic}”: the topics are {', '.join(RULES)}.")
    if topic == "conventions":
        from . import conventions

        return conventions.rules()
    return _identifier_rules() if topic == "identifiers" else _polarity_rules()


# --- optical -----------------------------------------------------------------------------------


def power_budget(preset: str, loss_db: float, margin_db: float | None = None,
                 penalty_db: float | None = None) -> dict:  # fmt: skip
    """Whether an equipment ``preset`` (``lookup("power-presets")``) works over a path of
    ``loss_db``: the received power, the margin to sensitivity and overload, and the share
    of the budget used.

    Parameters
    ----------
    preset
        The equipment preset.
    loss_db
        The path's loss.
    margin_db
        The margin to keep; the preset's by default.
    penalty_db
        A penalty to add; the preset's by default.

    Returns
    -------
    dict
        The budget, or the problems.
    """
    from .optical.budget import PowerInput, calculate_power

    try:
        inp = PowerInput.from_preset(preset, attenuation_max_db=float(loss_db),
                                     margin_db=margin_db, path_penalty_db=penalty_db)  # fmt: skip
    except ValueError as e:
        return _failed(e)
    r = calculate_power(inp)

    def rnd(v, n=3):
        return None if v is None else round(v, n)

    problems = [] if r.passes else [Problem("budget", r.problem or "", source="ictdesign.optical")]
    return _result(problems, preset=preset, label=r.preset.label, loss_db=float(loss_db),
                   max_attenuation_db=rnd(r.max_attenuation_db),
                   min_attenuation_db=rnd(r.min_attenuation_db),
                   rx_power_min_dbm=rnd(r.rx_power_min_dbm),
                   rx_power_max_dbm=rnd(r.rx_power_max_dbm),
                   sensitivity_margin_db=rnd(r.sensitivity_margin_db),
                   overload_headroom_db=rnd(r.overload_headroom_db),
                   used_pct=rnd(r.used_pct, 1), passes=r.passes)  # fmt: skip


# --- network -----------------------------------------------------------------------------------


def _subnet_dict(s) -> dict:
    return _clean({f.name: getattr(s, f.name) for f in fields(s)})


def ip_plan(parent: str, needs: list[dict], growth_pct: float = 25,
            gateway: str = "first") -> dict:  # fmt: skip
    """An address plan (``network.ipam.allocate``): ``needs`` are dicts with ``name`` and
    ``hosts``, and optionally ``vlan``, ``site``, ``reserved``, ``growth_pct``, ``prefixlen`` or
    an existing ``network``; the subnets come back placed in ``parent``, checked.

    Parameters
    ----------
    parent
        The parent block.
    needs
        The subnets needed.
    growth_pct
        The headroom on each subnet's hosts, in percent.
    gateway
        ``first`` or ``last`` usable address.

    Returns
    -------
    dict
        The plan, or the problems.

    Examples
    --------
    >>> r = ip_plan("10.20.0.0/22", [{"name": "Staff", "hosts": 180, "vlan": 10}])
    >>> r["ok"], [(s["name"], s["network"]) for s in r["subnets"]]
    (True, [('Staff', '10.20.0.0/24')])
    """
    from .network.ipam import Need, allocate, check

    keys = {f.name for f in fields(Need)}
    needs, parent = _items(needs, "needs"), _text(parent, "parent")
    try:
        wanted = [Need(**{k: v for k, v in n.items() if k in keys})
                  for n in needs]  # fmt: skip
        plan = allocate(parent, wanted, growth_pct=float(growth_pct),
                        gateway=gateway)  # type: ignore[arg-type]  # fmt: skip  # allocate checks it
    except (ValueError, TypeError) as e:
        return _failed(e)
    return _result(check(plan, parent=parent), parent=plan.parent,
                   subnets=[_subnet_dict(s) for s in plan.subnets], free=list(plan.free),
                   utilization_pct=plan.utilization_pct)  # fmt: skip


def ip_check(subnets: list[dict], parent: str = "") -> dict:
    """Problems in subnets you bring (``network.ipam.check``): dicts with ``name`` and
    ``network``, and optionally ``vlan``, ``site``, ``gateway``, ``hosts`` and ``reserved``.

    Parameters
    ----------
    subnets
        The subnets.
    parent
        The block they should fall in.

    Returns
    -------
    dict
        The problems.
    """
    from .network.ipam import Subnet, check

    keys = {f.name for f in fields(Subnet)}
    subnets, parent = _items(subnets, "subnets"), _text(parent, "parent")
    try:
        given = [Subnet(**{k: v for k, v in s.items() if k in keys})
                 for s in subnets]  # fmt: skip
        found = check(given, parent=parent)
    except (ValueError, TypeError) as e:
        return _failed(e)
    return _result(found, subnets=[_subnet_dict(s) for s in given])


# --- hall plans --------------------------------------------------------------------------------

MAX_HALL_M = 150  # the longest side of a hall to plan in one call
MAX_HALL_RACKS = 800  # the most cabinets a plan is drawn for in one call
_MAX_JOINED_RACKS = 150  # the most cabinets that services are joined to in one call
_MAX_MOVE_M2 = 3_000  # the largest room whose estimated columns are moved to fit more pods
SEARCH_SECONDS = 15.0  # how long a hall's search may go on; the rest of the call takes what is left


def hall_example() -> dict:
    """A small made-up hall to change and give to ``hall_plan``.

    Returns
    -------
    dict
        ``hall``, the text of its hall file, and ``rules``, the text of its rule file. Comments
        in both say what each part is.

    Examples
    --------
    >>> hall_example()["hall"].splitlines()[4]
    'format = "ictdesign.hall-layout"'
    """
    from .planning.floor.hall_file import example_texts

    hall, rules = example_texts()
    return _result([], hall=hall, rules=rules)


def hall_plan(hall: str, rules: str, svg: bool = False) -> dict:
    """The best layouts of a data hall: pods, MDAs, trays and corridors fitted around its columns
    and doors, under a rule file (``planning.floor.search``). ``hall_example`` gives a hall and its
    rules to start from.

    It reads no files, so the hall's own text has the room's size, columns and doors, and not a
    building model. For a model, a large hall or advice on which rule to change, use the command
    ``ictutils hall-plan``.

    Parameters
    ----------
    hall
        The hall, as TOML (``planning.floor.hall_file``).
    rules
        What a layout must meet and what makes one better, as TOML (``planning.floor.rules``).
    svg
        Whether to draw the best layout too.

    Returns
    -------
    dict
        The layouts, best first, with what each goal and limit measures; the most pods the room
        could hold; how many plans broke each limit; notes on the best layout; and whether the
        search ``finished`` in its time. A hall that can't be read, or no layout that meets the
        rules, is a problem.

    Examples
    --------
    >>> e = hall_example()
    >>> r = hall_plan(e["hall"].replace("sus = 8", "sus = 80"), e["rules"])
    >>> r["ok"], r["problems"][0]["message"][:27]
    (False, "The room can't hold a pod: ")
    """
    from time import monotonic

    from .geometry.plan import polygon_area
    from .planning.floor.hall_file import loads
    from .planning.floor.hall_results import finish, plan, results
    from .planning.floor.rules import loads as rules_from
    from .planning.floor.search import search
    from .precision import fmt

    hall, rules = _text(hall, "hall"), _text(rules, "rules")
    try:
        file = loads(hall)
        room = file.room
        if room.ifc:
            raise ApiError(
                "This call reads no files, so it can't open a building model (room.ifc): give "
                "the room's size, columns and doors, or use ictutils hall-plan."
            )
        if file.template:
            raise ApiError("This call reads no files, so it can't start from a saved layout: leave "
                           "[template] out, or use ictutils hall-plan.")  # fmt: skip
        if room.saved:
            raise ApiError(
                "This call reads no files, so it can't open a saved room (room.saved): give the "
                "room's size, columns and doors, or use ictutils hall-plan."
            )
        if file.fabric_maps:
            raise ApiError(
                "This call reads no files, so it can't open fabric maps: put their assemblies and "
                "cables in the hall's own text, each cable with its fabric, or use ictutils "
                "hall-plan."
            )
        sides = [[p[k] for p in room.corners] for k in (0, 1)]
        longest_m = max(max(s) - min(s) for s in sides) / 1000
        if not longest_m <= MAX_HALL_M:
            raise ApiError(f"The hall is {longest_m:g} m long; the limit is {MAX_HALL_M} m. "
                           "Use ictutils hall-plan for a larger one.")  # fmt: skip
        area_m2 = polygon_area(room.corners) / 1e6
        if room.column_grid and room.column_grid.move and area_m2 > _MAX_MOVE_M2:
            size = fmt(area_m2, "area_m2", commas=True, places=0)
            raise ApiError(f"room.column_grid: moving the columns of a room of {size} takes too "
                           f"long here; the limit is {_MAX_MOVE_M2:,} m². Leave move out, or use "
                           "ictutils hall-plan.")  # fmt: skip
        if room.column_grid and longest_m * 1000 / room.column_grid.longest_span_mm > 50:
            raise ApiError("room.column_grid: the longest span leaves more than 50 columns in a "
                           "line: give a longer one.")  # fmt: skip
        _items([*room.column, *room.door], "The columns and doors")
        _items(list(file.cable), "cable")
        _items(list(file.scenario), "scenario")
        _items(list(file.area), "area")
        by = rules_from(rules)
        until = monotonic() + SEARCH_SECONDS
        found = search(**file.request(by), stop=lambda: monotonic() > until)
        cabinets = len(found.designs[0].layout.racks) if found.designs else 0
        joins = cabinets <= _MAX_JOINED_RACKS or not (file.power or file.service)
        made = finish(file, found.designs, by, joins=joins)
        said = results(file, by, found, made)
    except ApiError:
        raise
    except (ICTDesignError, ValueError) as e:
        return _failed(e)
    wrong: list = []
    if not found.finished and not found.designs:
        wrong.append(f"The search found no layout in the {SEARCH_SECONDS:g} s it has here: use "
                     "ictutils hall-plan, or plan a part of the hall.")  # fmt: skip
    elif not found.finished:
        wrong.append(Problem("search", f"The search stopped after {SEARCH_SECONDS:g} s, with "
                             f"{found.done} of {found.total} starts done: ictutils hall-plan "
                             "searches them all.", severity="warning"))  # fmt: skip
    elif not found.designs:
        wrong.append(f"No layout found meets every limit. {found.reason}".rstrip())
    if not joins:
        wrong.append(Problem("joins", f"The best layout has {cabinets:,} cabinets, and a call "
                             f"joins services to {_MAX_JOINED_RACKS:,} at most: ictutils hall-plan "
                             "works out every one.", severity="warning"))  # fmt: skip
    if svg and found.designs:
        racks = len(made[0].layout.racks)
        if racks > MAX_HALL_RACKS:
            wrong.append(Problem("drawing", f"The best layout has {racks:,} cabinets, and a call "
                                 f"draws {MAX_HALL_RACKS:,} at most: ictutils hall-plan draws it.",
                                 severity="warning"))  # fmt: skip
        else:
            from .draw.svg import to_svg

            said["svg"] = to_svg(plan(file, made[0].design, made[0]), standalone=True)
            if len(said["svg"]) > MAX_SVG_CHARS:
                raise ApiError(f"The drawing is {len(said['svg']):,} characters, past "
                               f"{MAX_SVG_CHARS:,}: leave svg out.")  # fmt: skip
    return _result(wrong, finished=found.finished, **_clean(said))


# --- trays -------------------------------------------------------------------------------------

TRAY_DRAWINGS = ("", "plan", "diagram")


def tray_study_example() -> dict:
    """A small made-up hall's trays and cables to change and give to ``tray_branches``.

    Returns
    -------
    dict
        ``study``, a tray study document (``routing.tray_records``).

    Examples
    --------
    >>> tray_study_example()["study"]["racks"][0]["name"]
    'HDA'
    """
    from .routing.tray_records import example_text

    return _result([], study=json.loads(example_text()))


def tray_branches(study: dict, start: list[str] | None = None, point: dict | None = None,
                  phase: int | None = None, drawing: str = "") -> dict:  # fmt: skip
    """How full each tray is as cables branch out from racks, or from a point on a tray
    (``routing.branches``). ``tray_study_example`` gives a study to start from.

    Parameters
    ----------
    study
        The racks, trays, assemblies, routes and cables: a tray study document
        (``routing.tray_records``).
    start
        The racks to follow cables from, by name; the study's own ``starts`` by default.
    point
        A point on a tray to start from instead: ``{"tray": "Row A", "x_mm": 4000, "y_mm": 1935}``.
        Every cable that passes it is followed both ways.
    phase
        The trays as this phase leaves them; with everything in by default.
    drawing
        ``plan`` to draw the flows over the floor plan, ``diagram`` by distance; none by default.

    Returns
    -------
    dict
        The ``branches`` in order of distance, each with its cables by flow, its fill step by step,
        where racks join it and where its cables leave; the fill ``rule``; the study's ``notes``;
        and its problems, such as a tray over its limit or a cable too short.

    Examples
    --------
    >>> r = tray_branches(tray_study_example()["study"], ["MDA"])
    >>> [(b["tray"], b["cables"], b["status"]) for b in r["branches"]][:2]
    [('MDA feed', 764, 'over'), ('West avenue', 254, 'ok')]
    """
    from .draw.svg import to_svg
    from .routing.branch_views import branch_diagram, branch_plan
    from .routing.branches import TrayPoint, worst
    from .routing.tray_records import TrayRecords, run

    if drawing not in TRAY_DRAWINGS:
        raise ApiError(f"drawing is plan or diagram, or empty for none, not {drawing!r}.")
    if start and point:
        raise ApiError("Give start or point, not both.")
    for what in ("racks", "trays", "assemblies", "routes", "cables", "coils"):
        if isinstance(rows := study.get(what), list):
            _items(rows, what)
    if point and (missing := {"tray", "x_mm", "y_mm"} - point.keys()):
        raise ApiError(f"point needs a tray, x_mm and y_mm: {', '.join(sorted(missing))} missing.")
    try:
        case = run(TrayRecords.from_dict(study))
        at: Any = start or list(case.starts)
        if point:
            at = TrayPoint(str(point["tray"]), float(point["x_mm"]), float(point["y_mm"]))
        tree = case.study.branches(at, phase=phase)
    except (ICTDesignError, ValueError, TypeError) as e:
        return _failed(e)

    def shares(x: Any) -> list[dict]:
        return [{"flow": s.flow, "cables": s.count, "fill_pct": s.fill_pct} for s in x.shares]

    def meters(mm: float) -> float:
        return round(mm / 1000, 2)

    out = [{
        "branch": b.number, "from": b.parent, "tray": b.pathway, "heading": b.heading,
        "width_mm": b.width_mm, "depth_mm": b.depth_mm, "tray_tiers": b.tiers,
        "cables": b.count, "flows": shares(b), "status": worst(b),
        "steps": [{"from_m": meters(s.start_mm), "to_m": meters(s.end_mm), "cables": s.count,
                   "other_cables": s.others, "fill_pct": s.fill_pct, "limit_pct": s.limit_pct,
                   "target_pct": s.target_pct, "status": s.status} for s in b.steps],
        "joins": [{"rack": tree.name(j.rack), "at_m": meters(j.at_mm), "cables": j.count}
                  for j in b.joins],
        "exits": [{"to": tree.name(x.to), "branch": x.branch, "at_m": meters(x.at_mm),
                   "cables": x.count} for x in b.exits],
    } for b in tree.branches]  # fmt: skip
    said: dict[str, Any] = {"start": tree.name(tree.start), "rule": tree.rule, "branches": out,
                            "notes": list(case.notes)}  # fmt: skip
    if drawing:
        d = (branch_plan(case.study.layout, tree, title=f"{case.records.name}: {said['start']}")
             if drawing == "plan" else branch_diagram(tree))  # fmt: skip
        said["svg"] = to_svg(d, standalone=True)
        if len(said["svg"]) > MAX_SVG_CHARS:
            raise ApiError(f"The drawing is {len(said['svg']):,} characters, past "
                           f"{MAX_SVG_CHARS:,}: leave drawing out.")  # fmt: skip
    return _result(list(case.problems), **_clean(said))


# --- campuses and towns ------------------------------------------------------------------------

MAX_TOWN_HOMES = 2_000


def campus_example() -> dict:
    """A small made-up campus that keeps every rule, to change and give to ``campus_check``.

    Returns
    -------
    dict
        ``campus``, a campus record (``spaces.campus``).

    Examples
    --------
    >>> campus_example()["campus"]["zero_vaults"]
    ['ZV-1', 'ZV-2', 'ZV-3']
    """
    from .spaces.campus import example_text

    return _result([], campus=json.loads(example_text()))


def campus_check(campus: dict, svg: bool = False) -> dict:
    """A campus's outside plant checked: how fiber reaches it, how each building is fed, what its
    ducts keep clear of, its rings, and the checks of its ducts, vaults and cables
    (``spaces.campus``). ``campus_example`` gives one to start from.

    Parameters
    ----------
    campus
        The buildings, yards, streets, vaults, ducts and cables: a campus record.
    svg
        Whether to draw the plan too.

    Returns
    -------
    dict
        Each building's ``laterals`` (the vault each comes from and the duct routes it takes), and
        the problems. The rules of ``spaces.campus`` are design conventions, so what breaks one is
        a warning: ``ok`` says only that there is no error.

    Examples
    --------
    >>> c = campus_example()["campus"]
    >>> r = campus_check(c)
    >>> r["problems"], r["laterals"]["DC-1"][0]
    ([], {'vault': 'MH-17', 'route': ['L-1']})
    >>> [p["kind"] for p in campus_check({**c, "zero_vaults": ["ZV-1"]})["problems"]]
    ['boundary', 'boundary', 'boundary', 'boundary', 'zero-vaults']
    """
    from .draw.svg import to_svg
    from .spaces.campus import Campus, laterals
    from .spaces.site_plan import site_plan

    for what in ("buildings", "yards", "streets", "vaults", "ducts", "cables"):
        if isinstance(rows := campus.get(what), list):
            _items(rows, what)
    try:
        site = Campus.from_dict(campus).site()
        found = site.check()
        fed = {b.name: [{"vault": x.vault, "route": list(x.route)}
                        for x in laterals(site, b.name)] for b in site.buildings}  # fmt: skip
    except (ICTDesignError, ValueError, TypeError) as e:
        return _failed(e)
    said: dict[str, Any] = {"laterals": fed}
    if svg:
        said["svg"] = to_svg(site_plan(site), standalone=True)
        if len(said["svg"]) > MAX_SVG_CHARS:
            raise ApiError(f"The drawing is {len(said['svg']):,} characters, past "
                           f"{MAX_SVG_CHARS:,}: leave svg out.")  # fmt: skip
    return _result(list(found), **_clean(said))


def pon_town(homes: int = 500, seed: int = 0, pon_class: str = "xgs-pon-n1",
             spare_pct: float = 15.0) -> dict:  # fmt: skip
    """Fiber to every home of a made-up town, routed along its streets: what it takes, and its
    check (``spaces.towns`` and ``network.pon.ftth``).

    Parameters
    ----------
    homes
        How many lots to serve, from about 250 to ``MAX_TOWN_HOMES``.
    seed
        Which town: the same seed gives the same one.
    pon_class
        The optical path loss class (``data/pon.toml``).
    spare_pct
        The share of every stage kept spare, in percent.

    Returns
    -------
    dict
        How many lots, terminals (FATs), hubs (FDHs), splitters and OLTs there are, the length of
        each level of cable, the worst loss to a home, and the problems: of the town's street
        pattern and of the design.

    Examples
    --------
    >>> r = pon_town(300, seed=1)
    >>> r["ok"], r["served"], r["splitters"], r["olts"]
    (True, 300, 12, 1)
    """
    from .network.pon.ftth import design
    from .spaces.towns import check, town

    if not homes <= MAX_TOWN_HOMES:
        raise ApiError(f"homes is {homes:,}; the limit is {MAX_TOWN_HOMES:,}.")
    try:
        site = town(homes, seed=seed)
        d = design(site, pon_class=pon_class, spare_pct=spare_pct)
        found = [*check(site), *d.check()]
        budgets = d.budgets()
    except (ICTDesignError, ValueError) as e:
        return _failed(e)
    cable_m: dict[str, float] = {}
    for c in d.cables:
        cable_m[c.level] = cable_m.get(c.level, 0.0) + c.length_m
    return _result(found, **_clean({
        "streets": [s.name for s in site.streets], "served": len(d.onts), "fats": len(d.fats),
        "fdhs": len(d.fdhs), "splice_cases": len(d.splice_cases), "splitters": len(d.splitters),
        "olts": d.olts, "cable_m": {k: round(v) for k, v in cable_m.items()},
        "worst_loss_db": max(b.max_loss_db for b in budgets.values()),
    }))  # fmt: skip


# --- drawings ----------------------------------------------------------------------------------

RENDERS = ("assembly", "channel", "rack", "cross-connect")
MAX_SVG_CHARS = 4_000_000


def render(kind: str, text: str, detail: str = "detailed") -> dict:
    """A drawing as SVG text, inline: an ``assembly`` from its line or part number, a
    ``channel``, a ``rack`` elevation or a ``cross-connect`` from their text. ``detail`` is
    ``detailed`` or ``simple`` for an assembly. A text with problems returns them instead.

    Parameters
    ----------
    kind
        ``assembly``, ``channel``, ``rack`` or ``cross-connect``.
    text
        The line or text.
    detail
        ``detailed`` or ``simple``, for an assembly.

    Returns
    -------
    dict
        The SVG text, or the problems.

    Examples
    --------
    >>> r = render("assembly", "2 × LC/UPC → 2 × LC/UPC, OS2, 3 m")
    >>> r["ok"], r["svg"].startswith("<svg")
    (True, True)
    """
    from .draw.svg import to_svg

    if kind not in RENDERS:
        raise ApiError(f"No drawing “{kind}”: the drawings are {', '.join(RENDERS)}.")
    text = _text(text, "text")
    reader: dict[str, Any] = {"assembly": assembly, "channel": channel, "rack": rack,
                              "cross-connect": cross_connect}  # fmt: skip
    checked: dict = reader[kind](text)
    if not checked["ok"]:
        return _result(_back(checked["problems"]))
    if kind == "assembly":
        from .cabling.assemblies import assembly_drawing
        from .cabling.build import resolve

        d = assembly_drawing(resolve(text.strip()), detail)
    elif kind == "channel":
        from .cabling import chain
        from .cabling.channels import channel_drawing

        d = channel_drawing(chain.parse(text))
    elif kind == "rack":
        from .spaces import rackbuild
        from .spaces.racks import elevation

        d = elevation(rackbuild.parse(text))
    else:
        from .cabling import patching

        d = patching.parse(text).drawing()
    svg = to_svg(d, standalone=True)
    if len(svg) > MAX_SVG_CHARS:
        raise ApiError(f"The drawing is {len(svg):,} characters, past {MAX_SVG_CHARS:,}.")
    return _result(_back(checked["problems"]), svg=svg, title=d.title)


def _back(problems: list[dict]) -> list:
    """Problem dicts back as problems, to carry into another result."""
    out: list = []
    for p in problems:
        if p["kind"] == "line":
            e = LineError(p["message"], p.get("text", ""), tuple(p["span"]) if p.get("span")
                          else None, p.get("hint", ""))  # fmt: skip
            for key in ("line", "item"):
                if key in p:
                    setattr(e, key, p[key])
            out.append(e)
        else:
            out.append(Problem(p["kind"], p["message"], tuple(p.get("refs", ())),
                               p["severity"], p.get("source", "")))  # fmt: skip
    return out
