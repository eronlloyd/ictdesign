"""A planned hall as the file ``ictutils tray-study`` reads (#980, #994): its racks, its trays, the
way every cable goes and the tray tier it is in, as ``routing.tray_records.TrayRecords``.

The tray study then draws what the hall's plan doesn't: every branch with a section through each
tray tier, node by node, the bottlenecks and what would clear them. It finds each length with the
routing engine, so a whole hall takes minutes. ``*names`` keeps the cables of some racks only, and
the file says that the rest are left out, since the trays then look emptier than they will be.

A hall with cables overhead and under its raised floor gives a file for each: a cable goes one way
or the other, and the engine would mix them. ``ictutils hall-plan --study`` writes them.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> hall = example()
>>> ask = hall.request()
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> files = study_files(hall, laid, "P01-SU01-*")
>>> study = files["overhead"]
>>> len(study.cables), study.trays[0].name
(8, 'Corridor 1 backbone tray')
>>> study.notes[0].partition(" The")[0]
'Only the cables of P01-SU01-* are here: 864 of the 56,064 in these trays.'
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Literal, cast

from ...precision import within
from ...routing.tray_records import (
    StudyAssembly,
    StudyCable,
    StudyEnd,
    StudyPod,
    StudyRack,
    StudyRoute,
    StudyTray,
    TrayRecords,
)
from .pod_cables import PodCabling, PodRoute
from .rules import RuleError

if TYPE_CHECKING:
    from ...spaces.floor import Pathway
    from .hall_file import HallAssembly, HallFile

__all__ = ["OVERHEAD", "UNDERFLOOR", "study_files"]

_Facing = Literal["north", "south", "east", "west"]
OVERHEAD, UNDERFLOOR = "overhead", "underfloor"


def study_files(
    hall: HallFile,
    cabling: PodCabling,
    *names: str,
    phase: Callable[[PodRoute], int] | None = None,
) -> dict[str, TrayRecords]:
    """A planned hall's cables as a tray study's records.

    An assembly the hall's file gives stock lengths for is listed once for each length the routes
    take, the shortest that reaches, so the study says what each cable has to spare.

    Parameters
    ----------
    hall
        The hall's file, for its name and its assemblies.
    cabling
        The cables: the ``cabling`` of one of the search's designs, which has those of the
        scenario it planned for.
    *names
        Only the cables that start or end at a cabinet so named, with ``*`` for any letters:
        ``P01-*`` is pod 1. All of them when none is given.
    phase
        The phase a route's cables go in with, for a hall that opens in phases
        (``planning.floor.phases.Buildout.of_route``).

    Returns
    -------
    dict[str, TrayRecords]
        The records of the cables ``overhead`` and of those ``underfloor``, either only where there
        are some.

    Raises
    ------
    RuleError
        No cable starts or ends at such a cabinet, or the hall's file has no such scenario.
    """
    kept = cabling
    if names:
        kept = cabling.only(lambda r: any(fnmatchcase(end, n) for end in (r.a, r.b) for n in names))
    if not kept.runs:
        raise RuleError(f"No cable starts or ends at {' or '.join(names) or 'any cabinet'}.")
    planned = hall.planned()
    levels = {r.under for r in kept.routes.values()}
    out = {}
    for under in sorted(levels):
        level = kept.level(under=under)
        notes = []
        if len({r.under for r in cabling.routes.values()}) > 1:
            here, other = ("under the floor", "overhead")[:: 1 if under else -1]
            notes.append(f"Only the trays {here} are here. The hall has cables {other} too.")
        if planned is not None and len(planned.fabrics) < len(hall.fabrics()):
            notes.append(f"The cables are those of the scenario {planned.name}.")
        if names:
            of = sum(x.quantity for x in cabling.level(under=under).runs)
            notes.append(f"Only the cables of {', '.join(names)} are here: "
                         f"{sum(x.quantity for x in level.runs):,} of the {of:,} in these trays. "
                         "The trays are fuller with the others in.")  # fmt: skip
        out[UNDERFLOOR if under else OVERHEAD] = _records(hall, level, notes, phase)
    return out


def _records(hall: HallFile, cabling: PodCabling, notes: Iterable[str],
             phase: Callable[[PodRoute], int] | None) -> TrayRecords:  # fmt: skip
    lay = cabling.layout
    x0, y0, x1, y1 = lay.floor.bounds
    made = _Assemblies(hall.assemblies(), hall.stock_lengths())
    cables = [StudyCable(made.of(x.assembly, cabling.routes[x.route]),
                         StudyEnd(rack=cabling.routes[x.route].a),
                         StudyEnd(rack=cabling.routes[x.route].b), quantity=x.quantity,
                         route=x.route, tray_tier=x.tray_tier,
                         phase=phase(cabling.routes[x.route]) if phase else 1)
              for x in cabling.runs]  # fmt: skip
    return TrayRecords(
        hall.name, tuple(made.used.values()), tuple(cables), x1 - x0, y1 - y0,
        tuple(StudyRack(p.rack.name, p.rack.rack_type.slug, p.x_mm - x0, p.y_mm - y0,
                        cast(_Facing, p.facing))
              for p in lay.racks),
        tuple(_tray(w, x0, y0) for w in lay.pathways if w.service != "power"),
        routes=tuple(StudyRoute(k, r.a, r.b, cabling.via(r)) for k, r in cabling.routes.items()),
        ceiling_mm=lay.floor.ceiling_mm, slack_mm=cabling.slack_mm, standard=cabling.standard,
        fill_limit_pct=cabling.fill_limit_pct, notes=tuple(notes),
        pods=_pods([p.rack.name for p in lay.racks]),
    )  # fmt: skip


def _pods(racks: Iterable[str]) -> tuple[StudyPod, ...]:
    """The hall's pods, by the number each of their cabinets' names starts with (``P01-``)."""
    found = sorted({m[1] for r in racks if (m := re.match(r"P(\d+)-", r))}, key=int)
    return tuple(StudyPod(f"Pod {int(n)}", (f"P{n}-*",)) for n in found)


def _tray(w: Pathway, x0: float, y0: float) -> StudyTray:
    return StudyTray(w.name, tuple((x - x0, y - y0) for x, y in w.points), w.product, w.width_mm,
                     w.elevation_mm, w.depth_mm, w.upper, w.carrier, w.bend_radius_mm,
                     w.kind == UNDERFLOOR)  # fmt: skip


class _Assemblies:
    """The assemblies the cables use, one for each stock length."""

    def __init__(self, given: Mapping[str, HallAssembly], stock_m: Mapping[str, Sequence[float]]):
        self._given, self._stock = given, {k: sorted(set(v)) for k, v in stock_m.items()}
        self.used: dict[str, StudyAssembly] = {}

    def of(self, name: str, route: PodRoute) -> str:
        """The name of the one that runs along a route: the hall's, with its stock length."""
        a, lengths = self._given[name], self._stock.get(name)
        build, called = a.build, name
        if lengths:
            need_m = round(route.length_mm / 1000, 6)
            stock_m = next((m for m in lengths if within(need_m, m)), lengths[-1])
            called = f"{name}, {stock_m:g} m"
            if called not in self.used:
                build = _as_long(build, stock_m)
        if called not in self.used:
            self.used[called] = StudyAssembly(called, build, a.od_mm, a.grip_od_mm,
                                              a.min_bend_radius_mm)  # fmt: skip
        return called


def _as_long(build: str, length_m: float) -> str:
    """The line of an assembly made to another length."""
    from ...cabling.build import describe, parse

    return describe(replace(parse(build), name="", length=length_m, length_unit="m"))
