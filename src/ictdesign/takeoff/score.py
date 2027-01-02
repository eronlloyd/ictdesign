"""Scoring a takeoff against a synthetic sheet's known answer (#717).

``score(takeoff, answer)`` pairs each object found with the object of the answer whose box it
overlaps most (by half or more, on the sheet), then counts what was found, missed and made up,
and says how far off the rest is: the scale, positions in the model, facings, names, the door,
and whether the clearance test gives the same outcome on the recreated layout as on the true
one.

>>> from ictdesign.takeoff import Example, recreate, revit_sheet
>>> s = revit_sheet(3)
>>> r = score(recreate(s.pdf, [Example("rack", s.example)]), s)
>>> r.racks, r.racks_found, r.racks_wrong, r.facings_right, r.outcomes_agree
(6, 6, 0, 6, 12)
"""

import math
from dataclasses import dataclass

from ..spaces.floor import Pathway
from .clearance import DEFAULT, clear
from .recreate import Takeoff
from .revit import RevitSheet

__all__ = ["Score", "score"]

Box = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class Score:
    """How a takeoff compares with the answer: ``racks`` in the answer, how many were found and
    how many were ``wrong`` (found where there is none); the same for the other ``objects``;
    of the racks found, how many face and are named right; the largest distance a rack is out
    of place; the scale's error as a share; whether the door is right; and, of the clearance
    tests on the true layout (``outcomes``), how many come out the same on the recreated one,
    how many are ``unknown`` there, and how many say ``met`` where the truth is ``missed``
    (``false_met``, the error that matters most). A tray of the ``trays`` is found when its width
    is within 10 mm, its line within 25 mm and its ends within 50 mm."""

    racks: int
    racks_found: int
    racks_wrong: int
    objects: int
    objects_found: int
    objects_wrong: int
    facings_right: int
    names_right: int
    position_error_mm: float
    scale_error_share: float
    door_right: bool
    outcomes: int
    outcomes_agree: int
    outcomes_unknown: int
    false_met: int
    trays: int = 0
    trays_found: int = 0
    trays_wrong: int = 0

    @property
    def perfect(self) -> bool:
        """Everything found, nothing made up, every facing and clearance outcome right."""
        return (self.racks_found == self.racks == self.facings_right and not self.racks_wrong
                and self.objects_found == self.objects and not self.objects_wrong
                and self.trays_found == self.trays and not self.trays_wrong
                and self.door_right and self.outcomes_agree == self.outcomes)  # fmt: skip


def _iou(a: Box, b: Box) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / (a[2] * a[3] + b[2] * b[3] - w * h)


def _same_tray(a: Pathway, b: Pathway) -> bool:
    """Whether two straight trays are one: along the page's axes, and drawn either way."""
    (a0, a1), (b0, b1) = sorted(a.points), sorted(b.points)
    along = 0 if abs(a1[0] - a0[0]) > abs(a1[1] - a0[1]) else 1
    return abs(a.width_mm - b.width_mm) <= 10 and all(
        abs(p[along] - q[along]) <= 50 and abs(p[1 - along] - q[1 - along]) <= 25
        for p, q in ((a0, b0), (a1, b1)))  # fmt: skip


def _same_wall(takeoff: Takeoff, mine: int, answer: RevitSheet, true: int) -> bool:
    """Whether two wall numbers mean one wall: a turned sheet's outline may start at another
    corner, which numbers its walls from there."""
    a, b = takeoff.layout.floor.outline, answer.layout.floor.outline
    if not a or not b:
        return mine == true
    ends = [(r[n - 1], r[n % len(r)]) for r, n in ((a, mine), (b, true))]
    return all(math.dist(p, q) <= 60 for p, q in zip(*ends, strict=True))


def score(takeoff: Takeoff, answer: RevitSheet) -> Score:
    """How the takeoff of a synthetic sheet compares with its answer.

    Parameters
    ----------
    takeoff
        The takeoff.
    answer
        The sheet it was made from.

    Returns
    -------
    Score
        The comparison.
    """
    parts = [p for p in answer.part_map.pages[0].parts if p.view == "1"]
    pairs: dict[str, str] = {}  # the answer's id to the name found
    for p in parts:
        near = [
            (_iou(p.box_mm, d.box_mm), d)
            for d in takeoff.detections
            if (d.kind == "rack") == (p.kind == "rack") and d.name not in pairs.values()
        ]
        overlap, best = max(near, key=lambda n: n[0], default=(0.0, None))
        if best is not None and overlap >= 0.5:
            pairs[p.id] = best.name
    racks = [p.id for p in parts if p.kind == "rack"]
    objects = [p.id for p in parts if p.kind != "rack"]
    true = {r.rack.name: r for r in answer.layout.racks}
    mine = {r.rack.name: r for r in takeoff.layout.racks}
    matched = [(true[i], mine[pairs[i]]) for i in racks if i in pairs]
    off = max((max(abs(a.x_mm - b.x_mm), abs(a.y_mm - b.y_mm)) for a, b in matched), default=0.0)
    door = answer.openings[0]
    door_right = any(_same_wall(takeoff, o.wall, answer, door.wall)
                     and o.hinge == door.hinge and o.swing == door.swing
                     and abs((o.offset_mm or 0) - (door.offset_mm or 0)) <= 50
                     and abs(o.width_mm - door.width_mm) <= 25
                     for o in takeoff.openings) and len(takeoff.openings) == 1  # fmt: skip
    want = {(c.rack, c.side): c.outcome for c in clear(answer.layout, DEFAULT)}
    got = {(c.rack, c.side): c.outcome for c in takeoff.clearances(DEFAULT)}
    read = {k: got.get((pairs.get(k[0], ""), k[1]), "missing") for k in want}
    found = sum(d.kind == "rack" for d in takeoff.detections)
    ways = takeoff.layout.pathways
    trays_found = sum(any(_same_tray(a, b) for b in ways) for a in answer.layout.pathways)
    return Score(
        racks=len(racks), racks_found=len(matched), racks_wrong=found - len(matched),
        objects=len(objects), objects_found=sum(i in pairs for i in objects),
        objects_wrong=len(takeoff.detections) - found - sum(i in pairs for i in objects),
        facings_right=sum(a.facing == b.facing for a, b in matched),
        names_right=sum(pairs.get(i) == i for i in racks),
        position_error_mm=round(off, 1),
        scale_error_share=round(abs(takeoff.calibration.ratio / answer.ratio - 1), 6),
        door_right=door_right, outcomes=len(want),
        outcomes_agree=sum(read[k] == v for k, v in want.items()),
        outcomes_unknown=sum(v == "unknown" for v in read.values()),
        false_met=sum(v == "missed" and read[k] == "met" for k, v in want.items()),
        trays=len(answer.layout.pathways), trays_found=trays_found,
        trays_wrong=len(ways) - trays_found,
    )  # fmt: skip
