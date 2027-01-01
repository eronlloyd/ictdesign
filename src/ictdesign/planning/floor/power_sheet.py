"""What a planned hall draws and how it is cooled, as plain data, as notes and on one sheet (#980).

``said`` and ``notes`` tell what ``planning.floor.hall_services`` worked out for the best layout.
``power_sheet`` draws it: each pod shaded by its heat density with its cooling units and services in
place, and under the plan the load, the heat and the coolant of every pod. Each number that rests on
something the hall's file doesn't give has a star, and what was assumed is listed with who confirms
it. ``ictutils hall-plan`` writes it as ``layout-1-power.svg``. The guide
[Power and cool a planned hall](https://www.ictdesign.dev/howto/power-and-cool-a-planned-hall/)
uses it.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.hall_services import HallPower
>>> from ictdesign.planning.floor.search import search
>>> hall = replace(example(), power=HallPower(it_kw={"GPU*": 40, "*": 10}, liquid_pct={"GPU*": 80}))
>>> best = finish(hall, search(**hall.request(), target_value=4).designs, joins=False)[0]
>>> pod = said(best.served, best.layout)["pods"][2]
>>> pod["pod"], pod["it_kw"], pod["liquid_kw"]
('Pod 1', 1400, 1024.0)
>>> power_sheet(best.served, best.layout, hall.name).title
'Hall 1: power and cooling'
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from ...draw import Component, Drawing, Group, Layer, Transform, Use
from ...draw.sheets import Column, Table
from ...precision import fmt
from ...spaces.floor import floor_plan
from ..power_cooling import add_heat
from .coolant_loops import coolant_loops
from .coolant_loops import said as loops_said
from .mv_sources import add_sources
from .rules import RuleError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ...spaces.capacity import Parameter
    from ...spaces.floor import Layout
    from ..power_cooling import PodService, PowerCooling
    from .hall_services import Served

__all__ = ["notes", "power_sheet", "said"]

_TEXT = 2.6  # the table's, in mm of a sheet its own size


def said(found: Served, layout: Layout) -> dict[str, Any]:
    """The power, cooling and services of a layout, as plain data.

    Parameters
    ----------
    found
        What ``hall_services.serve`` made of it.
    layout
        The layout as it is to be built.

    Returns
    -------
    dict
        ``services``: each busway, busbar, pipe and power tray with its ``row``, ``kind``, ``size``
        and the ``elevation_mm`` of its underside. ``connections``: how many hoses (``coolant``),
        whips (``power``) and bundles of cables (``telecom``) reach a cabinet. ``mains``: each
        coolant main with its ``pod``, ``kind``, ``size``, the ``flow_lpm`` in it, what its size is
        meant for (``nominal_lpm``) and the ``rows`` it joins. ``shutoff_valves``: how
        many of each size are where the rows' pipes join them. ``closer_hangers``: the ``runs`` that
        hang from trapezes ``at_most_mm`` apart because their ``usual_mm`` is over a rating, and
        how many ``trapezes`` that takes. ``tap_boxes``: how many of each
        size. ``air_handlers``: the ``heat_kw`` left to the air, what each takes (``each_kw``), how
        many that ``needed``, the ``spare`` ones and how many are ``placed``. ``rear_doors``: how
        many are ``placed`` and the ``heat_kw`` they take. ``loops``: each pod's coolant loops
        (``coolant_loops.said``). ``mv_sources``: the medium-voltage sources outside the
        ``wall``, which pods each one ``feeds`` and where the ``units`` stand. With a ``[power]`` in
        the hall's file also its ``it_kw``, all of it heat, the ``feed_kw`` it takes with its
        cooling units and power racks, the ``pods`` and the ``rows``, and what is ``assumed`` and
        whom to ``ask``.
    """
    runs = [{"name": r.name, "row": found.row_of[r.name], "kind": r.kind, "size": r.size,
             "elevation_mm": r.elevation_mm} for r in layout.service_runs
            if r.name in found.row_of]  # fmt: skip
    for w in layout.pathways:
        if row := found.row_of.get(w.name):
            catalog, _, size = w.product.partition(":")
            bus = catalog == "busway"
            runs.append({"name": w.name, "row": row, "kind": "ac-busway" if bus else "power-tray",
                         "size": size if bus else w.product,
                         "elevation_mm": w.elevation_mm})  # fmt: skip
    joins = Counter(c.service for c in layout.connections)
    out: dict[str, Any] = {"services": runs, "connections": dict(sorted(joins.items()))}
    if found.mains:
        out["mains"] = [{"name": m.name, "pod": m.pod, "kind": m.kind, "size": m.size,
                         "flow_lpm": m.flow_lpm, "nominal_lpm": m.nominal_lpm,
                         "rows": list(dict.fromkeys(j.row for j in m.joins))}
                        for m in found.mains]  # fmt: skip
    if layout.service_fittings:
        valves = Counter(f.size for f in layout.service_fittings if f.kind == "valve")
        out["shutoff_valves"] = dict(sorted(valves.items()))
    if found.closer:
        out["closer_hangers"] = [{"runs": list(c.runs), "at_most_mm": c.support_mm,
                                  "usual_mm": round(c.usual_mm), "trapezes_before": c.before,
                                  "trapezes": c.after} for c in found.closer]  # fmt: skip
    if layout.tap_boxes:
        out["tap_boxes"] = dict(sorted(Counter(b.size for b in layout.tap_boxes).items()))
    if a := found.air:
        out["air_handlers"] = {"heat_kw": a.heat_kw, "each_kw": a.each_kw, "needed": a.needed,
                               "spare": a.spare, "placed": len(a.units)}  # fmt: skip
        if found.power and found.power.air_handlers_kw:
            out["air_handlers"]["power_kw"] = found.power.air_handlers_kw
    if (m := found.sources) and m.units:
        out["mv_sources"] = {
            "source": m.feed.source.slug, "rating_mw": m.feed.rating_mw, "spare": m.feed.spare,
            "load_kw": m.feed.load_kw, "wall": m.wall, "clear_mm": m.clear_mm,
            "feeds": [{"name": b.name, "pods": list(b.loads_kw), "load_kw": b.load_kw,
                       "used_pct": b.used_pct, "input_a": b.input_a} for b in m.feed.blocks],
            "units": [{"name": u.name, "box_mm": list(u.box_mm)} for u in m.units]}  # fmt: skip
    if not (p := found.power):
        return out
    if found.doors:
        out["rear_doors"] = {"placed": len(found.doors),
                             "heat_kw": round(sum(x.door_kw for x in p.pods), 1)}  # fmt: skip
    if loops := coolant_loops(found):
        out["loops"] = loops_said(loops)
    flows = {f.row: f for f in found.flows()}
    water = {f.row: f for f in found.water_flows()}
    dense = {x.row: x for x in found.densities()}
    fed = {r.name: r for r in p.rows}
    rows = []
    for row in found.rows:
        one: dict[str, Any] = {"row": row}
        if r := fed.get(row):
            one |= {"load_kw": r.load_kw, "busways": r.paths * r.busways_per_path,
                    "feed_kw": r.feed_kw, "used_pct": r.used_pct}  # fmt: skip
        if f := flows.get(row):
            one |= {"liquid_kw": f.liquid_kw, "flow_lpm": f.flow_lpm, "supply_pipes": len(f.runs),
                    "each_lpm": f.each_lpm, "nominal_lpm": f.nominal_lpm}  # fmt: skip
        if wet := water.get(row):
            one |= {"water_kw": wet.liquid_kw, "water_lpm": wet.flow_lpm}
        if x := dense.get(row):
            one |= {"liquid_kw_per_m": x.liquid_kw_per_m, "air_kw_per_m": x.air_kw_per_m}
        rows.append(one)
    return out | {
        "it_kw": p.heat_kw,
        "feed_kw": p.feed_kw,
        "pods": [
            {"pod": x.name, "cabinets": x.racks, "it_kw": x.heat_kw, "liquid_kw": x.liquid_kw,
             **({"door_kw": x.door_kw} if x.door_kw else {}), "air_kw": x.air_kw,
             "feed_kw": x.feed_kw, "kw_per_m2": x.heat_kw_per_m2,
             "flow_lpm": x.flow_lpm, "cooling_units": x.cdus,
             "cooling_units_needed": x.cdus_needed, "power_racks": x.power_racks,
             "power_racks_needed": x.power_racks_needed, "positions": x.places_needed}
            for x in p.pods],
        "rows": rows,
        "assumed": [{"what": a.note, "ask": a.owner} for a in _open(p).values()],
    }  # fmt: skip


def _open(p: PowerCooling) -> dict[str, Parameter]:
    """What nobody has confirmed yet."""
    return {k: a for k, a in p.assumptions.items() if a.status != "confirmed"}


def notes(found: Served) -> list[str]:
    """What a layout draws and what of that is still assumed, in sentences.

    Parameters
    ----------
    found
        What ``hall_services.serve`` made of it.

    Returns
    -------
    list[str]
        Two sentences or more; none when the hall's file has no ``[power]``.
    """
    p = found.power
    if p is None:
        return []
    liquid = sum(x.liquid_kw for x in p.pods)
    doors = sum(x.door_kw for x in p.pods)
    units = sum(x.cdus for x in p.pods)
    rear = f", {_kw(doors)} to {len(found.doors):,} rear doors" if doors else ""
    said = [f"the cabinets draw {_kw(p.heat_kw)}, all of it heat: "
            f"{_kw(liquid)} to the coolant{rear} and "
            f"{_kw(p.heat_kw - liquid - doors)} to the room's air. With {units:,} "
            f"cooling unit{'' if units == 1 else 's'} the hall takes "
            f"{_kw(p.feed_kw)}."]  # fmt: skip
    if a := found.air:
        said.append(f"the room's air takes {a.needed} air handlers of {_kw(a.each_kw)} and "
                    f"{a.spare} spare; {len(a.units)} stand along its walls.")  # fmt: skip
        said[0] = said[0][:-1] + (
            f", {_kw(p.air_handlers_kw)} of it for the air handlers." if p.air_handlers_kw else
            ", without the air handlers' own power, which the hall's file doesn't give."
        )  # fmt: skip
    if m := found.sources:
        n = len(m.feed.blocks)
        said.append(f"{n} medium-voltage source{'' if n == 1 else 's'} of {m.feed.rating_mw:g} MW "
                    f"and {m.feed.spare} spare stand outside the {m.wall} wall and feed "
                    f"{_kw(m.feed.load_kw)} of DC load, with no power racks in the rows. Check "
                    "what is outside that wall: the plan doesn't show it.")  # fmt: skip
    if found.closer:
        least = min(c.support_mm for c in found.closer)
        rows = list(dict.fromkeys(found.row_of.get(n, n) for c in found.closer
                                  for n in c.runs if n in found.row_of))  # fmt: skip
        said.append(f"hangers stand closer together than usual over {_few(rows)}, "
                    f"{fmt(least, 'length_mm', places=0)} apart at the closest, so that each holds "
                    "its load.")  # fmt: skip
    if _open(p):
        said.append("power and cooling still assume "
                    + "; ".join(a.note for a in _open(p).values()) + ".")  # fmt: skip
    return said


def _few(names: Sequence[str]) -> str:
    """Up to three names, then how many more."""
    if len(names) > 3:
        return f"{names[0]}, {names[1]} and {len(names) - 2} more"
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _kw(v: float, unit: bool = True) -> str:
    return fmt(v, "load_kw", unit, commas=True, places=0)


def power_sheet(found: Served, layout: Layout, name: str = "") -> Drawing:
    """A layout's power and cooling on its plan, with a table of its pods under it.

    Parameters
    ----------
    found
        What ``hall_services.serve`` made of it.
    layout
        The layout as it is to be built.
    name
        The hall's name, for the title.

    Returns
    -------
    Drawing
        The plan of ``planning.power_cooling.add_heat``, and the table.

    Raises
    ------
    RuleError
        The hall's file has no ``[power]``.
    """
    if found.power is None:
        raise RuleError("The hall's file has no [power], so there is nothing to draw.")
    title = f"{name}: power and cooling" if name else "Power and cooling"
    d = floor_plan(replace(layout, connections=[]), clearances=False, problems=False, title=title)
    if found.sources:
        add_sources(d, found.sources)
    d = add_heat(d, replace(found.power, layout=layout, gear=found.gear))
    box = d.bounds()
    assert box is not None  # a plan has its room
    size = max((layout.floor.bounds[2] - layout.floor.bounds[0]) / 140, 150)
    d.layers.setdefault("power-table", Layer(label="Power and heat of each pod"))
    table = Component("power-table", tuple(_table(found).draw(0, 0)))
    k = size / _TEXT
    d.add(Group((Use(table, Transform(k, 0, 0, k, layout.floor.bounds[0], box[3] + size * 2)),),
                layer="power-table"))  # fmt: skip
    return d


def _table(found: Served) -> Table:
    """The power, heat and coolant of every pod, with a star at what rests on an assumption."""
    p = found.power
    assert p is not None
    assumed = set(_open(p))
    guessed = {k for k, kind in found.kinds.items() if (x := found.load(k)) and x.assumed}
    of = {r.rack.name: r.space.name if r.space else "" for r in p.layout.racks}
    pods = {of.get(k, "") for k in guessed}
    block = {s.name: s.block for s in p.layout.spaces}

    doors = sum(x.door_kw for x in p.pods)

    def star(value: str, on: bool) -> str:
        return f"{value} *" if on and value != "0" else value

    def row(x: PodService) -> tuple[str, ...]:
        own = x.name in pods
        units = "cdu_spare" in assumed or "rise_c" in assumed or own
        kind = f", {b}" if (b := block.get(x.name)) else ""
        return (x.name + kind, f"{x.racks:,}", star(_kw(x.heat_kw, False), own),
                star(_kw(x.liquid_kw, False), own),
                *((star(_kw(x.door_kw, False), own or "rear_door_kw" in assumed),)
                  if doors else ()),
                star(_kw(x.air_kw, False), own),
                star(fmt(x.flow_lpm, "flow_lpm", False, commas=True, places=0),
                     own or "rise_c" in assumed),
                star(f"{x.cdus} ({x.cdus_needed} needed)" if x.cdus_needed else "0", units),
                star(_kw(x.feed_kw, False), own or "power_rack_efficiency_pct" in assumed),
                star(fmt(x.heat_kw_per_m2, "kw_per_m2", False, places=1), own))  # fmt: skip

    first = 34.0 if any(block.values()) else 24.0 if p.air_handlers_kw else 20.0
    heads = (("Pod", first), ("Cabinets", 20.0),
             ("IT load, kW", 26.0), ("To coolant, kW", 28.0),
             *((("To rear doors, kW", 32.0),) if doors else ()), ("To air, kW", 26.0),
             ("Coolant, L/min", 28.0), ("Cooling units", 36.0),
             ("From the feed, kW", 30.0), ("Heat, kW/m²", 26.0))  # fmt: skip
    columns = [Column(h, w, align="start" if n == 0 else "end") for n, (h, w) in enumerate(heads)]
    rows: Sequence[tuple[str, ...]] = [
        *map(row, p.pods),
        *([("Air handlers", "", "", "", "", "", f"{len(found.air.units)}",
            _kw(p.air_handlers_kw, False), "")] if found.air and p.air_handlers_kw else []),
        ("Hall", f"{sum(x.racks for x in p.pods):,}", star(_kw(p.heat_kw, False), bool(pods)),
         star(_kw(sum(x.liquid_kw for x in p.pods), False), bool(pods)),
         *((star(_kw(doors, False), bool(pods) or "rear_door_kw" in assumed),) if doors else ()),
         star(_kw(sum(x.air_kw for x in p.pods), False), bool(pods)), "", "",
         star(_kw(p.feed_kw, False), bool(pods)), ""),
    ]  # fmt: skip
    return Table("Power and heat of each pod", columns, rows, _TEXT,
                 ["* rests on a value the hall's file doesn't give; those are listed under the "
                  "plan, to be confirmed."] * bool(assumed)
                 + ["The air handlers' own power isn't in it: the hall's file doesn't give it."]
                 * bool(found.air and not p.air_handlers_kw))  # fmt: skip
