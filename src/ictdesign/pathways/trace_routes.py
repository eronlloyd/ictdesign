"""A TRACE record's cables with the way each one takes through the trays.

A `TRACE <https://www.ictdesign.dev/standards/trace/>`_ record (``cabling.trace``) says what is
plugged into what. ``pathways.routing`` finds each cable's way between its racks. This module puts
the two together, so the patching schedule and the rack sheets say which trays a cable is in, and
whether the assembly ordered is long enough:

* ``trace_routes(doc, plan)`` gives each routed connection's ``TraceRoute``, by its identifier: its
  pathways in order, its length with slack, and what the assembly has to spare.
* ``breakouts_from_trace(doc, layout)`` places every breakout that serves other racks
  (``pathways.breakouts``), its legs going where the record plugs them. Pass the result to
  ``trace_routes`` and each says where it fans out.
* ``route_schedule`` and ``route_schedule_csv`` are the patching schedule with ``ROUTE_COLUMNS``
  more, and ``check_lengths`` warns of every assembly too short for its way.
* ``breakout_schedule`` lists each breakout's trunk and legs, a row apiece in
  ``BREAKOUT_COLUMNS``, for a cable schedule.
* ``cabling.racksheet.rack_sheet(doc, racks, routes=...)`` writes each route on its cable's badge
  or flag and in the sheet's schedule.

>>> from ictdesign.cabling import trace
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import cables_from_trace, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> doc = trace.loads('''{"trace": "0.1", "racks": [
...   {"id": "AA01", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
...     {"name": "FE-1", "device_type": "fiber-enclosure-1u", "position": 42}]},
...   {"id": "AA02", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
...     {"name": "FE-2", "device_type": "fiber-enclosure-1u", "position": 42}]}],
...  "connections": [{"a": ["FE-1 rear MPO 1"], "b": ["FE-2 rear MPO 1"],
...                   "assembly": "mpo12-trunk-om4-15m"}]}''')
>>> lay = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3500))
>>> for name, x in (("AA01", 1000), ("AA02", 7000)):
...     p = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=name), x, 465)
>>> lay.pathways.append(Pathway("Row", ((600, 1000), (8400, 1000)), 304.8, 2700))
>>> trunk = CableLine.custom(8.0, 1, label="OM4 trunk")
>>> plan = route_cables(lay, cables_from_trace(doc, lay, lines={"multimode": trunk}, slack_m=3))
>>> routes = trace_routes(doc, plan)
>>> for name, r in routes.items():
...     print(name, "|", r, "|", r.spare_m)
AA01-42:MPO1 / AA02-42:MPO1 | via Row · 13.7 m | 1.31
>>> route_schedule(doc, routes)[0]["route"]
'Row'
"""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import groupby
from typing import TYPE_CHECKING, Any

from ..cabling.trace import SCHEDULE_COLUMNS, is_power, port
from ..precision import EPS, fmt
from ..problems import Problem
from .breakouts import PlacedBreakout, _name, place_breakout
from .routing import CablePlan, RoutingError, _trace_rack

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.trace import Trace
    from ..spaces.floor import Layout

__all__ = ["BREAKOUT_COLUMNS", "ROUTE_COLUMNS", "TraceRoute", "breakout_schedule",
           "breakouts_from_trace", "check_lengths", "route_schedule", "route_schedule_csv",
           "trace_routes"]  # fmt: skip

ROUTE_COLUMNS = ("route", "routed_m", "spare_m", "fans_out")
"""What ``route_schedule`` adds to the patching schedule's columns."""
BREAKOUT_COLUMNS = ("cable", "part", "from", "to", "connectors", "pathways", "length_m",
                    "needs_m", "spare_m")  # fmt: skip
"""The columns of ``breakout_schedule``."""


@dataclass(frozen=True, slots=True)
class TraceRoute:
    """A connection's way through the trays: its TRACE identifier (``id``), the ``pathways`` it
    runs in, in order, how long it has to be with its slack (``routed_m``), and what its assembly
    has left over that (``spare_m``, less than 0 when it is short, None where the record gives no
    length). A breakout has the pathway its body lies in (``fan_out``) and how far along the trunk
    that is (``trunk_m``); its length is to its farthest leg's port and its spare the least of any
    leg's. ``segments`` are the keys of the trays and fittings it was routed through; for a
    breakout, those on the way to its first leg. As text, it is what a badge says."""

    id: str
    pathways: tuple[str, ...]
    routed_m: float
    spare_m: float | None = None
    fan_out: str = ""
    trunk_m: float | None = None
    segments: tuple[str, ...] = ()

    def __str__(self) -> str:
        said = f"via {', '.join(self.pathways)} · {fmt(self.routed_m, 'm', places=1)}"
        if self.trunk_m is not None:
            said += f" · fans out at {fmt(self.trunk_m, 'm', places=1)}"
        return said


def breakouts_from_trace(doc: Trace, layout: Layout, *, slack_m: float = 0.0,
                         trunk_slack_m: float = 0.0) -> dict[str, PlacedBreakout]:  # fmt: skip
    """Place the record's breakouts in the trays: each connection whose assembly has legs, and
    whose legs plug into other racks than its trunk's.

    Parameters
    ----------
    doc
        The TRACE record. A breakout's ``b`` names its legs' ports in leg order.
    layout
        The floor layout with the record's racks placed.
    slack_m
        The slack to leave on each leg at its rack, in meters.
    trunk_slack_m
        The slack to leave on the trunk at its rack, in meters.

    Returns
    -------
    dict
        Each ``PlacedBreakout`` by its connection's identifier.

    Raises
    ------
    RoutingError
        Some of a breakout's legs stay in its trunk's rack and others leave it, its legs can't
        be shared out evenly among the ports named, or there is no way between two racks.
    """
    from ..cabling.build import resolve

    rack_of = {p.name: r.id for r in doc.racks for p in r.devices}
    out = {}
    for i, c in enumerate(doc.connections):
        if is_power(c) or not c.a or not c.b or not c.assembly:
            continue
        made = resolve(c.assembly)
        if c.length_m:  # the record's own length, over the assembly's
            made = replace(made, length=c.length_m, length_unit="m")
        a = rack_of.get(port(c.a[0]).device)
        ends = [rack_of.get(port(t).device) for t in c.b]
        if made.legs is None or a is None or None in ends or set(ends) == {a}:
            continue
        name = c.label or doc.label(i)
        to = [_trace_rack(layout, e) for e in ends if e is not None]
        runs = [(rack, len(list(group))) for rack, group in groupby(to)]
        if len({n for _, n in runs}) == 1:  # as many legs to each: one row a rack
            to = [rack for rack, _ in runs]
        try:
            out[name] = place_breakout(layout, _trace_rack(layout, a), to, made,
                                       slack_m=slack_m, trunk_slack_m=trunk_slack_m)  # fmt: skip
        except RoutingError as e:
            raise RoutingError(f"Connection {name}: {e}") from None
    return out


def trace_routes(doc: Trace, plan: CablePlan, *,
                 breakouts: Mapping[str, PlacedBreakout] | None = None,
                 ) -> dict[str, TraceRoute]:  # fmt: skip
    """The way each of the record's connections takes, by its identifier.

    Parameters
    ----------
    doc
        The TRACE record.
    plan
        Its cables routed: ``route_cables`` of ``cables_from_trace``.
    breakouts
        Its breakouts placed (``breakouts_from_trace``).

    Returns
    -------
    dict
        A ``TraceRoute`` for each connection that the plan routed, in the record's order. Cords
        within one rack and power cables have none.
    """
    routed = {c.cable.name: c for c in plan.cables}
    fans = breakouts or {}
    out = {}
    for row in doc.schedule():
        name = row["id"]
        cable = routed.get(name)
        if cable is None:
            continue
        ways = tuple(cable.route.pathways)
        if fan := fans.get(name):
            far = max(leg.needs_m for leg in fan.legs)
            every = (*fan.trunk_pathways, *(p for leg in fan.legs for p in leg.pathways))
            ways = tuple(dict.fromkeys(every))
            out[name] = TraceRoute(name, ways, round(fan.trunk_m + far, 2),
                                   round(min(leg.spare_m for leg in fan.legs), 2),
                                   fan.pathway, fan.trunk_m, cable.segments)  # fmt: skip
            continue
        given = row["length_m"]
        spare = None if given is None else round(given - cable.length_m, 2)
        out[name] = TraceRoute(name, ways, round(cable.length_m, 2), spare,
                               segments=cable.segments)  # fmt: skip
    return out


def route_schedule(doc: Trace, routes: Mapping[str, TraceRoute]) -> list[dict[str, Any]]:
    """The patching schedule (``Trace.schedule``) with each cable's route.

    Parameters
    ----------
    doc
        The TRACE record.
    routes
        Its routes (``trace_routes``).

    Returns
    -------
    list of dict
        A row for each connection, with ``ROUTE_COLUMNS`` after the schedule's own. They are empty
        where a connection has no route.
    """
    out = []
    for row in doc.schedule():
        r = routes.get(row["id"])
        out.append({
            **row,
            "route": ", ".join(r.pathways) if r else "",
            "routed_m": r.routed_m if r else None,
            "spare_m": r.spare_m if r else None,
            "fans_out": f"{r.fan_out}, {fmt(r.trunk_m, 'm')}" if r and r.trunk_m is not None
                        else "",
        })  # fmt: skip
    return out


def route_schedule_csv(doc: Trace, routes: Mapping[str, TraceRoute]) -> str:
    """The schedule of ``route_schedule`` as CSV, with a header row.

    Parameters
    ----------
    doc
        The TRACE record.
    routes
        Its routes (``trace_routes``).

    Returns
    -------
    str
        The CSV.
    """
    out = io.StringIO()
    w = csv.DictWriter(out, (*SCHEDULE_COLUMNS, *ROUTE_COLUMNS), lineterminator="\n")
    w.writeheader()
    for row in route_schedule(doc, routes):
        w.writerow({k: "" if v is None else v for k, v in row.items()})
    return out.getvalue()


def breakout_schedule(layout: Layout, breakouts: Mapping[str, PlacedBreakout],
                      ) -> list[dict[str, Any]]:  # fmt: skip
    """Each breakout's trunk and legs, a row apiece, for a cable schedule.

    Parameters
    ----------
    layout
        The floor layout they are placed in.
    breakouts
        The breakouts by name (``breakouts_from_trace``).

    Returns
    -------
    list of dict
        Rows in ``BREAKOUT_COLUMNS``: the trunk, from its rack to the pathway it fans out in,
        then each leg, from there to its rack. ``length_m`` is what the assembly has and
        ``needs_m`` what the way takes with its slack.
    """
    out = []
    for name, b in breakouts.items():
        fan = f"fan-out in {b.pathway}"
        out.append(
            dict(
                zip(
                    BREAKOUT_COLUMNS,
                    (
                        name,
                        "trunk",
                        _name(layout, b.a),
                        fan,
                        b.assembly.profile.a_connectors,
                        ", ".join(b.trunk_pathways),
                        round(b.trunk_m + b.trunk_spare_m, 3),
                        b.trunk_m,
                        b.trunk_spare_m,
                    ),
                    strict=True,
                )
            )
        )
        out += [dict(zip(BREAKOUT_COLUMNS, (
            name, f"leg {n}", fan, leg.name, leg.connectors, ", ".join(leg.pathways),
            leg.length_m, leg.needs_m, leg.spare_m), strict=True))
            for n, leg in enumerate(b.legs, 1)]  # fmt: skip
    return out


def check_lengths(routes: Mapping[str, TraceRoute]) -> list[Problem]:
    """A ``cable-length`` error for each assembly too short for its way.

    Parameters
    ----------
    routes
        The routes (``trace_routes``). A breakout's legs are checked by ``place_breakout``, each
        against its own way, so they are left out here.

    Returns
    -------
    list of Problem
        The problems, in order.
    """
    return [
        Problem("cable-length", f"{r.id} is {fmt(-r.spare_m, 'm')} too short for its way through "
                f"{', '.join(r.pathways)}, which takes {fmt(r.routed_m, 'm')} with its slack.",
                (r.id,))
        for r in routes.values()
        if r.trunk_m is None and r.spare_m is not None and r.spare_m < -EPS
    ]  # fmt: skip
