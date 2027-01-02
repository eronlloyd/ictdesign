"""Trays made too narrow where they go on past a tee or a cross.

A tray keeps one width through its run and changes only at a tee or a cross (the convention
``one-tray-width``; ``pathways.components.check_widths`` finds the changes anywhere else). A change
there still has to leave room for the cables that go on. ``check_narrowed`` finds each tray that is
over its fill limit in a study (``routing.tray_study``) and goes straight on from a wider one.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_study
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> hall = Layout(Floor("Hall", rect(0, 0, 14000, 9000)))
>>> for name, x in (("MDA", 1000), ("A1", 11000)):
...     cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
...     hall.place(cabinet, x, 800, facing="south").facility_id = name
>>> hall.pathways += [
...     Pathway("Main", ((500, 1000), (6000, 1000)), 600),
...     Pathway("On", ((6000, 1000), (13000, 1000)), 300),
...     Pathway("Branch", ((6000, 1000), (6000, 8000)), 300),
... ]
>>> cat = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))
>>> study = tray_study(hall, [cat], [TrayRoute("Row", "MDA", "A1")], [Load("Cat 6A", "Row", 400)])
>>> for p in check_narrowed(study):
...     print(p.message)
On narrows from 600 to 300 mm where it goes on from Main, and is 60.8 % full against a limit of \
50 %: at 600 mm it would be about 30.4 %.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from ..precision import EPS, fmt
from ..problems import Problem
from .tray_study import worst_fills

if TYPE_CHECKING:
    from ..geometry.plan import Point
    from ..spaces.floor import Pathway
    from .tray_study import TrayStudy

__all__ = ["check_narrowed"]

_NEAR_MM = 1.0  # trays drawn to meet do so within this
_STRAIGHT = math.cos(math.radians(5))  # a tray goes straight on within 5 degrees


def check_narrowed(study: TrayStudy, *, phase: int | None = None) -> list[Problem]:
    """The trays over their fill limit that go straight on from a wider tray, as warnings of kind
    ``tray-narrowed``: kept at the wider tray's width, they would be less full.

    Parameters
    ----------
    study
        The study.
    phase
        The trays as this phase leaves them, or with everything in.

    Returns
    -------
    list
        A warning for each tray tier, with its fill at the wider width by proportion.
    """
    ways = [w for w in study.layout.pathways if w.carrier not in ("conduit", "jhook", "raceway")]
    by_name = {w.name: w for w in ways}
    out = []
    for (name, tier), f in sorted(worst_fills(study.fills(phase=phase)).items()):
        limit_pct = f.limit_pct
        if f.status != "over" or name not in by_name:
            continue
        if limit_pct is None or f.fill_pct <= limit_pct:  # over by the depth of its cables
            continue
        tray = by_name[name].tray_tier(tier)
        before = [(w.tray_tier(tier).width_mm, w.name) for w in ways
                  if w.name != name and _goes_on(w, by_name[name])]  # fmt: skip
        wide_mm, other = max(before, default=(0.0, ""))
        if wide_mm <= tray.width_mm + EPS:
            continue
        less_pct = f.fill_pct * tray.width_mm / wide_mm
        label = name if tier == 1 and not tray.upper else f"{name}, tray tier {tier}"
        still = ", still over" if less_pct > limit_pct + EPS else ""
        out.append(Problem(
            "tray-narrowed",
            f"{label} narrows from {wide_mm:g} to {tray.width_mm:g} mm where it goes on from "
            f"{other}, and is {fmt(f.fill_pct, 'pct')} full against a limit of "
            f"{fmt(limit_pct, 'pct')}: at {wide_mm:g} mm it would be about "
            f"{fmt(less_pct, 'pct')}{still}.",
            (name, other), "warning"))  # fmt: skip
    return out


def _goes_on(a: Pathway, b: Pathway) -> bool:
    """Whether the two meet end to end in one line: in the middle of each, or to one side by no
    more than what one is narrower than the other, as with one side kept straight."""
    if a.kind != b.kind or a.service != b.service:
        return False
    side_mm = abs(a.width_mm - b.width_mm) / 2 + _NEAR_MM
    for (ax, ay), (px, py) in _ends(a):
        for (bx, by), (qx, qy) in _ends(b):
            long_a, long_b = math.hypot(ax - px, ay - py), math.hypot(qx - bx, qy - by)
            if min(long_a, long_b) < _NEAR_MM:
                continue
            ux, uy = (ax - px) / long_a, (ay - py) / long_a
            along, aside = (bx - ax) * ux + (by - ay) * uy, (by - ay) * ux - (bx - ax) * uy
            ahead = ((qx - bx) * ux + (qy - by) * uy) / long_b
            if abs(along) <= _NEAR_MM and abs(aside) <= side_mm and ahead >= _STRAIGHT:
                return True
    return False


def _ends(w: Pathway) -> tuple[tuple[Point, Point], tuple[Point, Point]]:
    """Each end of a pathway and the point before it."""
    return (w.points[0], w.points[1]), (w.points[-1], w.points[-2])
