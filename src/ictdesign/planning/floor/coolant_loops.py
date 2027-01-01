"""The coolant loops of a planned hall: what carries each pod's heat out of it (#937).

A pod that liquid cools has two loops, and a third when its cabinets have rear doors:

* ``coolant``: from the cooling units (CDUs) to the cabinets' cold plates and back. The pipes over
  the rows and the mains between them carry it.
* ``unit``: the building's water, which takes that heat from the cooling units. The two never mix.
* ``door``: the building's chilled water straight to the rear doors. It doesn't go through a cooling
  unit, and it is often colder than what the units get, so it has pipes of its own.

``coolant_loops`` gives the heat and the flow of each, with the smallest pipe meant for it and how
fast the liquid runs in that. ``loops_sheet`` draws them as a diagram, and ``ictutils hall-plan``
writes that as ``layout-1-loops.svg``. Where the building's pipes come into the hall isn't planned,
nor are the hoses from them to a unit or a door. The heat of the units' own pumps is left out.

The guide
[Cool a planned hall with rear doors](https://www.ictdesign.dev/howto/rear-doors-and-coolant-loops/)
uses it.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_services import HallPower
>>> from ictdesign.planning.floor.search import search
>>> power = HallPower({"GPU*": "dgx-gb200"}, {"*": 10}, rear_door=("GPU*",))
>>> hall = replace(example(), power=power)
>>> best = search(**hall.request(), target_value=4).best
>>> loops = coolant_loops(hall.serve(best.plan, best.layout))
>>> for x in loops[:3]:
...     print(x.pod, x.kind, x.heat_kw, x.flow_lpm, x.size)
Pod 1 coolant 3264.0 4837.0 dn200
Pod 1 unit 3264.0 4699.3 dn200
Pod 1 door 576.0 1382.1 dn150
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ...data import LENGTH_MM, by_slug, required
from ...draw import Drawing, Layer, Line, Rect, Text, fit_size
from ...precision import fmt
from ...spaces.cooling import flow_lpm, fluid
from .mains import pipe_for
from .rules import RuleError

if TYPE_CHECKING:
    from .hall_services import Served

__all__ = ["Loop", "coolant_loops", "loops_sheet", "pipe_speed_m_per_s", "said"]


@dataclass(frozen=True, slots=True)
class Loop:
    """One loop of a ``pod``, by its ``kind`` (``coolant``, ``unit`` or ``door``): the ``heat_kw``
    it carries, its ``flow_lpm`` of the ``fluid`` of ``data/cooling.toml``, how much warmer that
    comes back (``rise_c``), and how many cabinets, units or doors it ``serves``. ``size`` is the
    smallest pipe that is meant for the flow, and ``speed_m_per_s`` the speed in it; empty and 0
    when one pipe of no size is enough."""

    pod: str
    kind: str
    heat_kw: float
    flow_lpm: float
    rise_c: float
    fluid: str
    serves: int
    size: str
    speed_m_per_s: float


def pipe_speed_m_per_s(flow_lpm: float, size: str) -> float:
    """How fast a liquid runs in a pipe of ``data/row_services.toml``.

    >>> pipe_speed_m_per_s(3000, "dn150")
    2.44

    Parameters
    ----------
    flow_lpm
        The flow.
    size
        The pipe, by its slug.

    Returns
    -------
    float
        The speed.
    """
    row = by_slug("row_services", "pipe")[size]
    bore_mm = required(row, "od", LENGTH_MM) - 2 * required(row, "wall", LENGTH_MM)
    return round(flow_lpm / 60_000 / (math.pi / 4 * (bore_mm / 1000) ** 2), 2)


def coolant_loops(found: Served) -> tuple[Loop, ...]:
    """The loops of every pod.

    Parameters
    ----------
    found
        What ``hall_services.serve`` made of the hall.

    Returns
    -------
    tuple[Loop, ...]
        Pod by pod: the coolant, the cooling units' water and the rear doors' water, each where the
        pod has it. None without a ``[power]``.
    """
    if not (p := found.power):
        return ()
    s = p.services
    assert s.rise_c is not None
    liquid: dict[str, int] = {}
    for r in p.layout.racks:
        if (x := found.load(r.rack.name)) and x.liquid_kw:
            pod = r.space.name if r.space else p.layout.floor.name
            liquid[pod] = liquid.get(pod, 0) + 1
    doors: dict[str, int] = {}
    for g in found.doors:
        pod = g.pod or p.layout.floor.name
        doors[pod] = doors.get(pod, 0) + 1

    def loop(pod: str, kind: str, kw: float, rise: float, by: str, n: int) -> Loop:
        flow = flow_lpm(kw, rise, fluid(by))
        size = pipe_for(flow)
        return Loop(pod, kind, round(kw, 1), flow, rise, by, n, size,
                    pipe_speed_m_per_s(flow, size) if size else 0.0)  # fmt: skip

    out = []
    for y in p.pods:
        if y.liquid_kw:
            out += [loop(y.name, "coolant", y.liquid_kw, s.rise_c, s.coolant, liquid[y.name]),
                    loop(y.name, "unit", y.liquid_kw, found.building_rise_c, "water",
                         y.cdus)]  # fmt: skip
        if y.door_kw and y.name in doors:
            out.append(loop(y.name, "door", y.door_kw, found.door_rise_c, "water", doors[y.name]))
    return tuple(out)


def said(loops: Iterable[Loop]) -> list[dict[str, Any]]:
    """The loops as plain data.

    Parameters
    ----------
    loops
        From ``coolant_loops``.

    Returns
    -------
    list[dict]
        One for each, with the names of ``Loop``.
    """
    return [{"pod": x.pod, "kind": x.kind, "heat_kw": x.heat_kw, "flow_lpm": x.flow_lpm,
             "rise_c": x.rise_c, "fluid": x.fluid, "serves": x.serves, "size": x.size,
             "speed_m_per_s": x.speed_m_per_s} for x in loops]  # fmt: skip


# --- the diagram ---------------------------------------------------------------------------------

_WATER, _COOLANT, _DOOR = "#2b8a3e", "#1c5aa3", "#0b7285"
_INK, _MUTED, _SOFT = "#1b1f24", "#5b6470", "#f4f6f8"
_TEXT, _HIGH, _GAP = 3.2, 18.0, 8.0  # in mm on paper
_AT = (0.0, 102.0, 204.0)  # where the building, the units or doors, and the cabinets stand
_WIDE = 44.0


def _group(loops: Sequence[Loop], found: Served) -> list[tuple[list[str], list[Loop], float]]:
    """The pods whose loops are the same, with those and the heat their rooms' air takes."""
    air = {x.name: x.air_kw for x in found.power.pods} if found.power else {}
    alike: dict[tuple[Any, ...], tuple[list[str], list[Loop], float]] = {}
    for pod in dict.fromkeys(x.pod for x in loops):
        mine = [x for x in loops if x.pod == pod]
        key = (*(replace(x, pod="") for x in mine), air[pod])
        alike.setdefault(key, ([], mine, air[pod]))[0].append(pod)
    return list(alike.values())


def _names(pods: Sequence[str]) -> str:
    from .phase_sheet import numbered

    numbers = [p.removeprefix("Pod ") for p in pods]
    if all(n.isdecimal() for n in numbers):
        said = numbered("pod", map(int, numbers))
        return said[0].upper() + said[1:]
    return ", ".join(pods)


def _kw(v: float) -> str:
    return fmt(v, "heat_kw", commas=True, places=0)


def _box(d: Drawing, x: float, y: float, high: float, color: str, lines: Sequence[str]) -> None:
    d.add(Rect(x, y, _WIDE, high, fill=_SOFT, stroke=color, width=0.5, layer="loops"))
    top = y + high / 2 - (len(lines) - 1) * _TEXT * 0.7
    for n, t in enumerate(lines):
        size = fit_size(t, _TEXT, _WIDE - 3) or _TEXT
        d.add(Text(x + _WIDE / 2, top + n * _TEXT * 1.4, t, size,
                   color=_INK if n == 0 else _MUTED, layer="loops"))  # fmt: skip


def _pipes(d: Drawing, a: float, b: float, y: float, color: str, x: Loop) -> None:
    """A supply and a return between two boxes, with the flow over them and the rise under."""
    d.add(Line(a, y - 2, b, y - 2, stroke=color, width=0.7, arrow="end", layer="loops",
               title=f"{x.pod}: supply"),
          Line(b, y + 2, a, y + 2, stroke=color, width=0.7, dash=True, arrow="end", layer="loops",
               title=f"{x.pod}: return"))  # fmt: skip
    flow = f"{fmt(x.flow_lpm, 'flow_lpm', False, commas=True, places=0)} L/min"
    flow += f", {x.size} at {x.speed_m_per_s:.1f} m/s" if x.size else ", over one pipe"
    for text, at in ((flow, y - 2 - _TEXT * 0.9), (f"{x.rise_c:g} °C warmer", y + 2 + _TEXT)):
        size = fit_size(text, _TEXT * 0.9, b - a - 2) or _TEXT
        d.add(Text((a + b) / 2, at, text, size, color=_MUTED, layer="loops"))


def loops_sheet(found: Served, name: str = "") -> Drawing:
    """A diagram of the loops, in millimeters on paper: pods with the same loops are drawn once.

    Parameters
    ----------
    found
        What ``hall_services.serve`` made of the hall.
    name
        The hall's name, for the title.

    Returns
    -------
    Drawing
        The building's water on the left, the cooling units and the rear doors in the middle and the
        cabinets on the right. A full line is the supply, and a dashed one the return.

    Raises
    ------
    RuleError
        The hall's file has no ``[power]``, or nothing in it is cooled by a liquid.
    """
    loops = coolant_loops(found)
    if not loops:
        raise RuleError("Nothing in the hall is cooled by a liquid, so there are no loops to draw.")
    title = f"{name}: coolant loops" if name else "Coolant loops"
    d = Drawing(units="mm", title=title)
    d.layers.setdefault("loops", Layer(label="Coolant loops"))
    d.add(Text(0, 0, title, _TEXT * 1.6, anchor="start", layer="loops"))
    y = _TEXT * 3.5
    for pods, mine, air in _group(loops, found):
        by = {x.kind: x for x in mine}
        each = ", each" if len(pods) > 1 else ""
        left = f"{_kw(air)} left to the room's air"
        d.add(Text(0, y, f"{_names(pods)}{each}", _TEXT * 1.2, anchor="start", layer="loops"),
              Text(_AT[2] + _WIDE, y, left, _TEXT, anchor="end", color=_MUTED,
                   layer="loops"))  # fmt: skip
        y += _TEXT * 1.5
        high = (len(by) > 1) * _HIGH + ("door" in by and "unit" in by) * (_HIGH + _GAP / 2)
        _box(d, _AT[0], y, high or _HIGH, _WATER, ("Building's water",))
        if unit := by.get("unit"):
            units = f"{unit.serves} cooling unit{'s' * (unit.serves != 1)}"
            cabinets = f"{by['coolant'].serves} cabinets' cold plates"
            _box(d, _AT[1], y, _HIGH, _COOLANT, (units, _kw(unit.heat_kw)))
            _box(d, _AT[2], y, _HIGH, _COOLANT, (cabinets, _kw(unit.heat_kw)))
            _pipes(d, _AT[0] + _WIDE, _AT[1], y + _HIGH / 2, _WATER, unit)
            _pipes(d, _AT[1] + _WIDE, _AT[2], y + _HIGH / 2, _COOLANT, by["coolant"])
            y += _HIGH + _GAP / 2
        if door := by.get("door"):
            several = "s" * (door.serves != 1)
            _box(d, _AT[1], y, _HIGH, _DOOR, (f"{door.serves} rear door{several}",
                                              _kw(door.heat_kw)))  # fmt: skip
            _pipes(d, _AT[0] + _WIDE, _AT[1], y + _HIGH / 2, _WATER, door)
            y += _HIGH + _GAP / 2
        y += _GAP
    d.add(Text(0, y - _GAP / 2, "A full line is the supply and a dashed one the return. Each pipe "
               "is the smallest meant for the whole flow.", _TEXT * 0.9, anchor="start",
               color=_MUTED, layer="loops"))  # fmt: skip
    d.fit(4)
    return d
