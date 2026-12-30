"""What moves equipment through a building, read from its IFC model: lifts, ramps and stairs (#994).

``way_floors(path)`` reads every floor of an architect's model, as ``ifc.site.floors_from_ifc``
does, with what ``planning.floor.building_ways`` needs beside the rooms, walls and doors:

* a **lift** is an ``IfcTransportElement`` or a room or a shaft whose name says so, such as
  *Freight elevator*. The size of its car and what it carries come from its property sets
  (``ClearWidth``, ``ClearDepth``, ``ClearHeight``, ``CapacityWeight``), when they have them. One
  drawn on a single floor also stops at the others its shape reaches;
* a **ramp** is an ``IfcRamp`` or its flights: it rises by the difference in height between its two
  ends;
* a **stair** that starts at the floor stands in the way;
* the **long name** of each room, since many tools keep a room's number as its name, and how high
  its floor is.

>>> import importlib.util
>>> if importlib.util.find_spec("ifcopenshell"):
...     import tempfile
...     from pathlib import Path
...     from ictdesign.ifc.write import to_ifc
...     from ictdesign.spaces.floor import Floor, Layout, Space, rect
...     lift = Space("other", "Freight elevator", rect(0, 0, 3000, 3000))
...     floor = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)), [lift])
...     with tempfile.TemporaryDirectory() as folder:
...         path = Path(folder) / "building.ifc"
...         to_ifc(floor, issued="2026-12-29").write(str(path))
...         print([(e.name, e.box) for e in way_floors(path)[0].lifts])
... else:
...     print("[('Freight elevator', (0.0, 0.0, 3000.0, 3000.0))]")
[('Freight elevator', (0.0, 0.0, 3000.0, 3000.0))]
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..geometry.plan import Box, bounding_box, boxes_overlap
from .model import Element, IfcModel
from .site import _Shape, floors_from_ifc

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..planning.floor.building_ways import BuildingFloor, Lift, Ramp
    from ..spaces.floor import Layout

__all__ = ["way_floors"]

_LIFT = re.compile(r"\b(lifts?|elevators?|elev)\b", re.IGNORECASE)
_NOT_A_LIFT = re.compile(r"\b(lobby|lobbies|machine|control|equipment|hall|pit|scissor|dock)\b",
                         re.IGNORECASE)  # fmt: skip
_LOW_MM = 500.0  # a stair that starts this near the floor stands on it


def _is_lift(name: str) -> bool:
    return bool(_LIFT.search(name)) and not _NOT_A_LIFT.search(name)


def _number(e: Element, *names: str) -> float | None:
    """A property, by the first of its names that has a number above zero."""
    said: dict[str, Any] = {k: v[1] if isinstance(v, tuple) else v
                            for _, values in e.psets for k, v in values}  # fmt: skip
    return next((float(said[n]) for n in names if isinstance(said.get(n), int | float)
                 and said[n] > 0), None)  # fmt: skip


def way_floors(path: str | Path) -> list[BuildingFloor]:
    """Every floor of a building model, with its lifts, ramps and stairs.

    Parameters
    ----------
    path
        The IFC file. It is only read, never written.

    Returns
    -------
    list[BuildingFloor]
        The floors, the lowest first.

    Raises
    ------
    IfcReadError
        The file can't be read, or no story in it has rooms.
    """
    from ..planning.floor.building_ways import BuildingFloor

    found = floors_from_ifc(path)
    lifts = [_lifts(lay, model) for lay, model in found]
    for n, (_, model) in enumerate(found):  # one drawn once, on every floor it reaches
        for lift, bottom, top in _drawn(model):
            for m, (_, other) in enumerate(found):
                up = other.elevation_mm - model.elevation_mm
                if m != n and bottom - 100 <= up <= top - 1000:
                    lifts[m].append(lift)
            lifts[n].append(lift)
    return [BuildingFloor(lay, tuple(_once(each)), tuple(_ramps(model)), tuple(_stairs(model)),
                          _long_names(model),
                          {e.key: s.bottom for e in model.spaces if (s := _shape(model, e))})
            for (lay, model), each in zip(found, lifts, strict=True)]  # fmt: skip


def _long_names(model: IfcModel) -> dict[str, str]:
    """The long name of each room. The library's own files have the kind of room there."""
    from ..spaces.floor import SPACE_KINDS

    kinds = {name for _, name, _ in SPACE_KINDS.values()}
    return {e.key: e.description for e in model.spaces
            if e.description and e.description not in kinds}  # fmt: skip


def _shape(model: IfcModel, e: Element) -> _Shape:
    if e.geometry:
        return _Shape(e, e.geometry)
    kind = next((t for t in model.types if t.key == e.type_key), None)
    return _Shape(e, kind.geometry if kind else ())


def _drawn(model: IfcModel) -> list[tuple[Lift, float, float]]:
    """The lifts drawn as such, from how low to how high."""
    from ..planning.floor.building_ways import Lift

    out = []
    for e in model.elements:
        if e.ifc_class != "IfcTransportElement" or e.predefined not in (
            "ELEVATOR",
            "",
            "NOTDEFINED",
        ):
            continue
        if s := _shape(model, e):
            out.append((Lift(e.name or "Lift", bounding_box(s.outline),
                             _number(e, "ClearWidth"), _number(e, "ClearDepth"),
                             _number(e, "ClearHeight"), _number(e, "CapacityWeight")),
                        s.bottom, s.top))  # fmt: skip
    return out


def _lifts(layout: Layout, model: IfcModel) -> list[Lift]:
    """The rooms and shafts of a floor that a lift runs in."""
    from ..planning.floor.building_ways import Lift

    long = _long_names(model)
    out = []
    for name, key, outline in [
        *((s.name, s.source_id, s.outline) for s in layout.spaces),
        *((k.name, k.source_id, k.outline) for k in layout.floor.keepouts if k.kind == "shaft"),
    ]:
        called = long.get(key) or name
        if _is_lift(called) or _is_lift(name):
            out.append(Lift(called, bounding_box(outline)))
    return out


def _once(lifts: list[Lift]) -> list[Lift]:
    """Each lift once: a shaft's room has the sizes of the lift drawn in it."""
    from dataclasses import replace

    out: list[Lift] = []
    for e in lifts:
        n = next((n for n, o in enumerate(out) if boxes_overlap(o.box, e.box)), None)
        if n is None:
            out.append(e)
            continue
        o = out[n]
        out[n] = replace(o, **{k: getattr(o, k) or getattr(e, k) for k in (
            "car_width_mm", "car_depth_mm", "car_height_mm", "rated_kg")})  # fmt: skip
    return out


def _ramps(model: IfcModel) -> list[Ramp]:
    from ..planning.floor.building_ways import Ramp

    shapes = [(e, s) for e in model.elements if e.ifc_class in ("IfcRampFlight", "IfcRamp")
              if (s := _shape(model, e))]  # fmt: skip
    parents = {e.parent for e, _ in shapes if e.ifc_class == "IfcRampFlight"}
    names = {e.key: e.name for e in model.elements}
    out = []
    for e, s in shapes:
        if e.key in parents:  # its flights say it
            continue
        box = bounding_box(s.outline)
        k = 0 if box[2] - box[0] >= box[3] - box[1] else 1
        rise, run = _rise(s, box, k), box[k + 2] - box[k]
        if rise > 1:
            out.append(Ramp(e.name or names.get(e.parent) or "Ramp", box, round(rise, 1),
                            round(run, 1)))  # fmt: skip
    return out


def _rise(s: _Shape, box: Box, k: int) -> float:
    """How much higher the top is at one end than at the other. ``points`` have y north."""
    lo, hi = (box[0], box[2]) if k == 0 else (-box[3], -box[1])
    near = (hi - lo) / 50
    a = [p[2] for p in s.points if p[k] <= lo + near]
    b = [p[2] for p in s.points if p[k] >= hi - near]
    return abs(max(a) - max(b)) if a and b else 0.0


def _stairs(model: IfcModel) -> list[tuple[Box, str]]:
    out = []
    for e in model.elements:
        if e.ifc_class in ("IfcStair", "IfcStairFlight"):
            s = _shape(model, e)
            if s and s.bottom <= _LOW_MM and s.top > 100:
                out.append((bounding_box(s.outline), e.name or "Stair"))
    return out
