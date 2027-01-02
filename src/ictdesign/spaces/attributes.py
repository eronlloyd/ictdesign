"""The attributes of everything on a floor layout, by key, for style and label rules to test.

QGIS gives every feature a row in an attribute table, and its style and label rules are expressions
over that row. ``attributes(layout)`` is that table for a layout: a row for each rack, device in a
rack, space, keepout, pathway, outlet and device at an outlet, for each piece of a pathway (its
sections, fittings and supports), and for each cable once the cables are routed. Drawings and models
name their parts by the same keys (``spaces.keys``), so one table serves every view of the layout:

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
>>> lay.pathways.append(Pathway("Main", ((500, 1500), (8000, 1500)), 304.8, 2700,
...                             product="generic:ladder-12x4"))
>>> table = attributes(lay)
>>> row = table["pathway:Main:1"]
>>> row["part"], row["pathway"], row["carrier"], row["width_mm"], row["length_m"]
('segment', 'Main', 'ladder', 304.8, 7.5)

``part`` says what a row is about: ``rack``, ``equipment`` (a device in a rack), ``space``,
``pathway``, ``segment``, ``bend``, ``tee``, ``support``, ``outlet``, ``device``, ``cable`` and so
on. It is the same in every view, where a drawing or a model has a ``kind`` of its own. Every
quantity's name ends in its unit. A field that says nothing about a part isn't in its row, and reads
as ``null`` in an expression.

**What fills it**: the layout itself, always. ``cables``, a routed ``pathways.routing.CablePlan``,
adds a row for each cable and the fill of each section. ``problems``, the results of any checks,
adds ``problem`` (the worst: ``error`` or ``warning``), ``problems`` (how many) and
``problem_kinds`` to the parts they are about. ``own`` adds attributes of your own, by a part's key
or by its name.

``draw.styles.apply_style``, ``draw.label_rules.label`` and ``ifc.view.model_view`` take the table.
``draw.label_rules.fields`` lists what is in it. ``rack_attributes`` is the table of one rack on its
own, for its elevation.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM
from .keys import (
    device_keys,
    keepout_key,
    outlet_key,
    pathway_key,
    rack_key,
    rack_name,
    run_key,
    served_device_key,
    space_key,
)

if TYPE_CHECKING:
    from ..cabling.devices import Device
    from ..cabling.horizontal import Outlet
    from ..pathways.components import Component
    from ..pathways.routing import CablePlan, RoutedCable
    from ..pathways.systems import PathwaySystem
    from ..problems import Problem
    from .floor import Keepout, Layout, Pathway, PlacedRack, Space
    from .racks import Device as RackDevice
    from .racks import Rack

__all__ = ["AttributesError", "attributes", "rack_attributes", "where"]

Row = dict[str, object]
BEND_RISKS = ("square", "tight", "unknown", "near", "ok")  # the worst first


class AttributesError(ICTDesignError, ValueError):
    """Attributes given for something that isn't on the layout."""


def attributes(layout: Layout, *, cables: CablePlan | None = None,
               problems: Iterable[Problem] = (),
               own: Mapping[str, Mapping[str, object]] | None = None
               ) -> dict[str, Row]:  # fmt: skip
    """The table of a layout's attributes.

    Parameters
    ----------
    layout
        The floor layout.
    cables
        Its routed cables (``pathways.routing.route_cables``).
    problems
        What checks found, to mark the parts they are about.
    own
        Attributes of your own, by a part's key or name. They win over the library's.

    Returns
    -------
    dict[str, dict[str, object]]
        A row for each part, by its key.

    Raises
    ------
    AttributesError
        ``own`` names something that isn't on the layout.
    """
    from ..pathways.components import components

    table: dict[str, Row] = {}
    for p in layout.racks:
        table[rack_key(layout, p)] = _rack(layout, p)
    for p, keys in zip(layout.racks, device_keys([p.rack for p in layout.racks]), strict=True):
        for d, key in zip(p.rack.devices, keys, strict=True):
            table[key] = _equipment(key, d, rack_name(layout, p))
    for s in layout.spaces:
        table[space_key(s)] = _space(s)
    for k in layout.floor.keepouts:
        table[keepout_key(k)] = _keepout(k)
    for o in layout.outlets:
        table[outlet_key(o)] = _outlet(o)
    for served in layout.devices:
        table[served_device_key(served)] = _device(served)
    named = {m: s for s in layout.systems for m in s.pathways}
    sums = {s.name: _system(layout, s) for s in layout.systems}
    whole: dict[str, Row] = {}
    for w in layout.pathways:
        whole[w.name] = _pathway(w)
        if (system := named.get(w.name)) is not None:
            whole[w.name] |= {"system": system.name, **sums[system.name]}
        table[pathway_key(w)] = {**_is(pathway_key(w), "pathway"), **whole[w.name],
                                 "length_m": _m(_length(w)),
                                 "total_bend_deg": _bends(w)}  # fmt: skip
        for n, (a, b) in enumerate(zip(w.points, w.points[1:], strict=False), 1):
            table[run_key(w, n)] = {**_is(run_key(w, n), "segment"), **whole[w.name],
                                    "length_m": _m(math.dist(a, b))}  # fmt: skip
    parts = components(layout) if layout.pathways else []
    _pieces(table, layout, parts, whole)
    if cables is not None:
        _fill(table, cables, parts)
        for c in cables.cables:
            table[f"cable:{c.name}"] = _cable(layout, c)
    for key, row in table.items():
        if row["part"] == "segment":  # stock lengths end in s1, s2: one stretch between branches
            row["stretch"] = re.sub(r":s\d+$", "", key)
    _found(table, problems)
    _own(table, own or {})
    return table


def rack_attributes(rack: Rack) -> dict[str, Row]:
    """The table of one rack on no layout: its row and one for each of its devices, by the ids
    ``spaces.racks.elevation`` and ``spaces.rack_views`` give them.

    >>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
    >>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A1")
    >>> rack.devices.append(Device(device_type("switch-48-1u"), 40, name="SW-1"))
    >>> row = rack_attributes(rack)["device:SW-1"]
    >>> row["part"], row["rack"], row["role"], row["position_u"], row["units"], row["power_w"]
    ('equipment', 'A1', 'Network', 40, 1, 150)

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    dict[str, dict[str, object]]
        A row for the rack, when it has a name, and for each of its devices, by key.
    """
    table: dict[str, Row] = {}
    if rack.name:
        key = f"rack:{rack.name}"
        table[key] = _said({**_is(key, "rack"), "name": rack.name, **_holds(rack)})
    for d, key in zip(rack.devices, device_keys([rack])[0], strict=True):
        table[key] = _equipment(key, d, rack.name)
    return table


def where(table: Mapping[str, Mapping[str, object]], condition: str) -> list[str]:
    """The keys of the parts a condition holds for, as QGIS selects features by expression.

    >>> table = {"rack:A1": {"units": 42}, "rack:A2": {"units": 48}}
    >>> where(table, "units > 42")
    ['rack:A2']

    Parameters
    ----------
    table
        The attributes (``attributes``).
    condition
        An expression over them (``draw.expressions``).

    Returns
    -------
    list[str]
        The keys, in the table's order.
    """
    from ..draw.expressions import parse

    test = parse(condition)
    return [key for key, row in table.items() if test.test(row)]


def _is(key: str, part: str) -> Row:
    """What a row is about."""
    return {"id": key, "kind": part, "part": part}


def _m(mm: float) -> float:
    return round(mm / 1000, 3)


def _length(w: Pathway) -> float:
    return sum(math.dist(a, b) for a, b in zip(w.points, w.points[1:], strict=False))


def _bends(w: Pathway) -> float:
    """What a pathway's own bends come to, with the one up from the floor if it starts there."""
    from ..pathways.bends import turn_deg

    turns = [turn_deg(*w.points[i : i + 3]) for i in range(len(w.points) - 2)]
    return round(sum(turns) + (90.0 if w.foot_mm is not None else 0.0), 1)


def _system(layout: Layout, s: PathwaySystem) -> Row:
    """What a whole system comes to, for one label on it. One that branches has no bend total."""
    from ..pathways.bends import BendError, bends

    row: Row = {"system_length_m": _m(sum(_length(w) for w in layout.pathways
                                          if w.name in s.pathways))}  # fmt: skip
    try:
        found = bends(layout, s.name)
    except BendError:
        return row
    return {**row, "system_bends": len(found),
            "system_bend_deg": round(found[-1].total_deg, 1) if found else 0.0}  # fmt: skip


def _said(row: Row) -> Row:
    """A row without the fields that say nothing."""
    return {k: v for k, v in row.items() if v is not None and v != ""}


def _rack(layout: Layout, p: PlacedRack) -> Row:
    x0, y0, x1, y1 = p.box_mm
    return _said({
        **_is(rack_key(layout, p), "rack"), "name": rack_name(layout, p),
        **_holds(p.rack), "status": p.status, "tenant": p.tenant,
        "role": p.role.name if p.role is not None else "",
        "row": p.group.name if p.group is not None else "",
        "space": p.space.name if p.space is not None else "", "facing": p.facing,
        "width_mm": x1 - x0 if p.facing in ("north", "south") else y1 - y0,
        "depth_mm": y1 - y0 if p.facing in ("north", "south") else x1 - x0,
        "tags": ", ".join(p.tags),
    })  # fmt: skip


def _holds(rack: Rack) -> Row:
    """What a rack is and what is in it, wherever it stands."""
    from .racks import rack_height

    t, devices = rack.rack_type, rack.devices
    return {"type": t.model, "units": t.u_height, "height_mm": rack_height(t).mm,
            "devices": len(devices),
            "power_w": sum(d.device_type.draw_w for d in devices) or None,
            "power_budget_w": rack.power_budget_w}  # fmt: skip


def _equipment(key: str, d: RackDevice, rack: str) -> Row:
    t = d.device_type
    return _said({**_is(key, "equipment"), "name": d.label, "type": t.model,
                  "maker": t.manufacturer, "role": t.role.name if t.role is not None else "",
                  "rack": rack, "position_u": d.position, "face": d.face, "units": t.u_height,
                  "power_w": t.draw_w or None, "weight_kg": t.weight_kg})  # fmt: skip


def _keepout(k: Keepout) -> Row:
    return _said({**_is(keepout_key(k), "keepout"), "name": k.name, "use": k.kind,
                  "on_floor": k.on_floor, "elevation_mm": k.z_min_mm,
                  "top_mm": k.z_max_mm})  # fmt: skip


def _space(s: Space) -> Row:
    from ..geometry.plan import area_and_centroid

    return _said({**_is(space_key(s), "space"), "name": s.name, "abbreviation": s.abbreviation,
                  "use": s.kind, "block": s.block,
                  "area_m2": round(abs(area_and_centroid(s.outline)[0]) / 1e6, 2)})  # fmt: skip


def _outlet(o: Outlet) -> Row:
    return _said({**_is(outlet_key(o), "outlet"), "name": o.tag, "tag": o.tag, "use": o.use,
                  "type": o.type.name, "mounting": o.mounting, "jacks": len(o.jacks),
                  "space": o.space, "served_from": o.served_from})  # fmt: skip


def _device(d: Device) -> Row:
    return _said({**_is(served_device_key(d), "device"), "name": d.tag, "tag": d.tag,
                  "use": d.kind, "type": d.device_type.name, "outlet": d.outlet,
                  "space": d.space, "switch": d.switch, "network": d.network})  # fmt: skip


def _pathway(w: Pathway) -> Row:
    from ..pathways.components import carrier_of, material_key
    from .floor_plan import _size_label

    carrier, made = carrier_of(w)
    return _said({"name": w.name, "pathway": w.name, "carrier": carrier, "product": w.product,
                  "material": material_key(made), "service": w.service,
                  "under_floor": w.kind == "underfloor", "elevation_mm": w.elevation_mm,
                  "foot_mm": w.foot_mm, "size": _size_label(w),
                  "width_mm": made.width_mm, "outer_mm": made.outer_mm,
                  "depth_mm": made.depth_mm})  # fmt: skip


def _pieces(table: dict[str, Row], layout: Layout, parts: list[Component],
            whole: Mapping[str, Row]) -> None:  # fmt: skip
    """The rows of what each pathway is built from, and what a section of conduit comes to."""
    from ..pathways.pull_status import pull_data

    pulls = pull_data(layout, parts)
    for c in parts:
        row = {**whole.get(c.pathway, {}), **_is(c.key, c.kind)}
        if c.kind == "segment":
            row["length_m"] = _m(c.length_mm)
        elif c.points:
            row["elevation_mm"] = c.points[0][2]
        row |= _said({"angle_deg": c.angle_deg, "radius_mm": c.radius_mm, "mount": c.mount,
                      "joins": ", ".join(c.pathways) if len(c.pathways) > 1 else "",
                      "fitted": ", ".join(c.fitted)})  # fmt: skip
        if (p := pulls.get(c.key)) is not None:
            row |= {"pull_status": p.status, "pull_bends_deg": p.bends_deg,
                    "pull_length_m": p.length_m, "pull_from": p.start,
                    "pull_to": p.end}  # fmt: skip
        table[c.key] = row
        if c.kind == "segment":  # and the straight it is part of, as a floor plan draws it
            for key in _within(c.key, table):
                table[key] = {**{k: v for k, v in row.items() if k.startswith("pull_")},
                              **table[key]}  # fmt: skip


def _within(key: str, table: Mapping[str, Row]) -> list[str]:
    """The keys of the straights a section is a piece of, nearest first: ``pathway:Main:1:2:s1``
    is a piece of ``pathway:Main:1:2`` and of ``pathway:Main:1``."""
    out = []
    while key := key.rpartition(":")[0]:
        if key in table and table[key]["part"] == "segment":
            out.append(key)
    return out


FILL = ("cables", "fill_pct", "limit_pct", "fill_status")


def _fill(table: dict[str, Row], cables: CablePlan, parts: list[Component]) -> None:
    """How full each piece is. A straight and a fitting are as full as the fullest piece they are
    made of or join, and a piece no cable runs along is empty."""
    own: dict[str, Row] = {}
    for s in cables.segments:
        own[s.key] = _said({"cables": s.count, "fill_pct": _round(s.fill_pct),
                            "limit_pct": _round(s.limit_pct),
                            "fill_status": s.status})  # fmt: skip
        if s.key not in table:  # a stretch between two branches
            whole = next(iter(_within(s.key, table)), "")
            table[s.key] = {**table.get(whole, {}), **_is(s.key, "segment"),
                            "length_m": _m(s.component.length_mm)}  # fmt: skip
    rolled: dict[str, Row] = {}
    for key, said in own.items():
        for k in (key, *_within(key, table)):
            rolled[k] = _fuller(rolled.get(k), said)
    empty: Row = {"cables": 0, "fill_pct": 0.0, "fill_status": "ok"}
    for key, row in table.items():
        if row["part"] == "segment":
            piece_of = next((own[k] for k in _within(key, table) if k in own), empty)
            row.update(rolled.get(key, piece_of))
    straights: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "segment":
            straights.setdefault(c.pathway, []).append(c)
    for c in parts:
        said = {}
        for key in _joined(c, straights):
            said = _fuller(said, {f: v for f, v in table[key].items() if f in FILL})
        table[c.key].update(said)


def _fuller(a: Row | None, b: Row) -> Row:
    return a if a and _number(a.get("fill_pct")) > _number(b.get("fill_pct")) else b


def _joined(c: Component, straights: Mapping[str, list[Component]]) -> list[str]:
    """The pieces a fitting joins: on each of its pathways, those that end nearest it."""
    if not c.key.startswith("fitting:") or not c.points:
        return []
    out = []
    for name in dict.fromkeys((c.pathway, *c.pathways)):
        near = [(min(math.dist(e, c.points[0]) for e in p.points), p.key)
                for p in straights.get(name, ())]  # fmt: skip
        reach = min((d for d, _ in near), default=0.0) * 1.05 + COINCIDENT_MM
        out += [key for d, key in near if d <= reach]
    return out


def _round(v: float | None) -> float | None:
    return None if v is None else round(v, 1)


def _number(v: object) -> float:
    return float(v) if isinstance(v, int | float) else -1.0


def _cable(layout: Layout, c: RoutedCable) -> Row:
    line = c.cable.line
    row: Row = {**_is(f"cable:{c.name}", "cable"), "name": c.name,
                "type": line.label, "count": line.count, "od_mm": line.od_mm,
                "a": rack_name(layout, layout.racks[c.route.a]),
                "b": rack_name(layout, layout.racks[c.route.b]),
                "length_m": round(c.length_m, 2)}  # fmt: skip
    if c.path is not None:
        found = c.bend_points()
        radii = [b.radius_mm for b in found if b.radius_mm is not None]
        risks = {b.risk for b in found}
        row |= _said({
            "bends": len(found), "total_bend_deg": c.total_bend_deg(),
            "tightest_mm": min(radii, default=None),
            "least_mm": max((b.need_mm for b in found), default=None) or None,
            "bend_risk": next((r for r in BEND_RISKS
                               if r in risks), "ok"),
        })  # fmt: skip
    return row


def _found(table: dict[str, Row], problems: Iterable[Problem]) -> None:
    """Mark the parts that checks found something about."""
    for p in problems:
        for ref in dict.fromkeys(str(r) for r in p.refs):
            for key in _keys(table, ref):
                row = table[key]
                row["problems"] = int(_number(row.get("problems", 0))) + 1
                if row.get("problem") != "error":
                    row["problem"] = p.severity
                kinds = str(row["problem_kinds"]).split(", ") if "problem_kinds" in row else []
                row["problem_kinds"] = ", ".join(dict.fromkeys([*kinds, p.kind]))


def _keys(table: Mapping[str, Row], ref: str) -> list[str]:
    """The parts a key or a name stands for: a pathway's name is its sections too."""
    if ref in table:
        return [ref]
    return [k for k, row in table.items()
            if row.get("name") == ref and row["kind"] in ("rack", "equipment", "space", "keepout",
                                                          "pathway", "segment", "cable",
                                                          "outlet", "device")]  # fmt: skip


def _own(table: dict[str, Row], own: Mapping[str, Mapping[str, object]]) -> None:
    for ref, values in own.items():
        keys = _keys(table, ref)
        if not keys:
            raise AttributesError(f"Nothing on the layout is called {ref!r}.")
        for key in keys:
            table[key].update(values)
