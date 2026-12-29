"""Reading how high racks are from an elevation on the same sheet (#717).

A plan doesn't say how high anything is, but an enlarged telecom plan often has the racks'
elevation beside it. ``rack_heights`` looks for a rack's name outside the plan with a closed
outline under, over or round it, and measures that outline by the elevation's own scale text.

The elevation proves itself: at its scale the outline has to be as wide as the rack is on the
plan (seen from the front) or as deep (from the side). One that is neither, or has no scale
text, isn't used.

>>> from ictdesign.takeoff import read_sheet, revit_sheet
>>> s = revit_sheet(5)
>>> plan = s.part_map.pages[0].views[0].box_mm
>>> for h in rack_heights(read_sheet(s.pdf), {"A01": (600, 1070), "A03": (600, 1070)}, plan):
...     print(h.rack, h.height_mm, h.side, h.scale)
A01 2000 front 3/4" = 1'-0"
"""

from collections.abc import Mapping
from dataclasses import dataclass

from .detect import Linework
from .page import Label, Segment, Sheet
from .scale import stated
from .trays import spans_along

__all__ = ["RackHeight", "rack_heights"]

Box = tuple[float, float, float, float]

SAME_SIZE_SHARE = 0.02  # how near the outline has to be to the plan's width or depth
HEIGHT_MM = (400.0, 4000.0)
LEVEL_MM = 0.3  # how far apart on paper the ends of the two sides may be


@dataclass(frozen=True, slots=True)
class RackHeight:
    """The height of a ``rack`` read from its elevation: ``height_mm`` to the nearest 5 mm, the
    ``side`` it is seen from (``front``, which may be the rear, or ``side``), the ``scale`` text
    it was measured by and the outline's ``box_mm`` on the sheet."""

    rack: str
    height_mm: int
    side: str
    scale: str
    box_mm: Box


def _outline(word: Label, sides: list[tuple[float, float, float]], work: Linework) -> Box | None:
    """The smallest closed upright outline a word names: round it, or just under or over it."""
    x, y = word.center_mm
    reach = 3 * word.size_mm
    best: Box | None = None
    left = [s for s in sides if s[0] < x and s[1] - reach <= y <= s[2] + reach]
    right = [s for s in sides if s[0] > x and s[1] - reach <= y <= s[2] + reach]
    for x0, top, foot in left:
        for x1, top1, foot1 in right:
            if abs(top - top1) > LEVEL_MM or abs(foot - foot1) > LEVEL_MM:
                continue
            if best is not None and x1 - x0 >= best[2]:
                continue
            closed = all(work.covered(Segment((x0, at), (x1, at), 0.1, ""), look=False) >= 0.95
                         for at in (top, foot))  # fmt: skip
            if closed:
                best = (x0, top, x1 - x0, foot - top)
    return best


def rack_heights(sheet: Sheet, racks: Mapping[str, tuple[float, float]], plan_mm: Box,
                 *, print_scale: float = 1.0) -> list[RackHeight]:  # fmt: skip
    """The heights of the racks that have an elevation on the sheet.

    Parameters
    ----------
    sheet
        The sheet.
    racks
        Each rack's width and depth on the plan, in model mm, by the name the sheet gives it.
    plan_mm
        The plan's box on the sheet: names in it are not an elevation's.
    print_scale
        The size of the print, 0.5 for a half-size set, whose scale texts are all wrong by it.

    Returns
    -------
    list[RackHeight]
        A height for each rack with an elevation that agrees with the plan.
    """
    px, py, pw, ph = plan_mm
    sides = [(at, lo, hi) for at, spans in spans_along(sheet.segments, 1)
             for lo, hi in spans if hi - lo > 5]  # fmt: skip
    work = Linework(sheet.segments)
    out: dict[str, RackHeight] = {}
    for word in sheet.words:
        cx, cy = word.center_mm
        if word.text not in racks or word.text in out:
            continue
        if px <= cx <= px + pw and py <= cy <= py + ph:
            continue
        box = _outline(word, sides, work)
        if box is None or not (found := stated(sheet, box)):
            continue
        ratio = found[0].ratio / print_scale
        width, depth = racks[word.text]
        for side, size, other in (("front", width, depth), ("side", depth, width)):
            if abs(box[2] * ratio / size - 1) <= SAME_SIZE_SHARE:
                if abs(box[3] * ratio / other - 1) <= SAME_SIZE_SHARE:
                    break  # as wide and as deep as on the plan: the same rack on another plan
                high = round(box[3] * ratio / 5) * 5
                if HEIGHT_MM[0] <= high <= HEIGHT_MM[1]:
                    out[word.text] = RackHeight(word.text, high, side, found[0].detail, box)
                break
    return [out[name] for name in racks if name in out]
