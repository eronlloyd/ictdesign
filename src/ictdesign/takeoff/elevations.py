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
_LEVEL_MM = 0.3  # how far apart on paper the ends of the two sides may be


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


def _outlines(word: Label, sides: list[tuple[float, float, float]], work: Linework) -> list[Box]:
    """The closed upright outlines a word may name, round it or just under or over it: the
    narrowest first, and the lowest first of those. A name often sits in a panel of its own
    inside the rack's outline."""
    x, y = word.center_mm
    reach = 3 * word.size_mm
    near = [s for s in sides if s[1] - reach <= y <= s[2] + reach]
    out = []
    for x0, top, foot in (s for s in near if s[0] < x):
        for x1, top1, foot1 in (s for s in near if s[0] > x):
            if abs(top - top1) > _LEVEL_MM or abs(foot - foot1) > _LEVEL_MM:
                continue
            if all(work.covered(Segment((x0, at), (x1, at), 0.1, ""), look=False) >= 0.95
                   for at in (top, foot)):  # fmt: skip
                out.append((x0, top, x1 - x0, foot - top))
    return sorted(out, key=lambda b: (b[2], b[3]))


def _height(sheet: Sheet, word: Label, box: Box, size_mm: tuple[float, float],
            print_scale: float) -> RackHeight | None:  # fmt: skip
    """The height an outline shows, if it is the rack's: as wide as the plan has it wide or
    deep, at the outline's own scale."""
    found = stated(sheet, box)
    if not found:
        return None
    ratio = found[0].ratio / print_scale
    width, depth = size_mm
    for side, size, other in (("front", width, depth), ("side", depth, width)):
        if abs(box[2] * ratio / size - 1) <= SAME_SIZE_SHARE:
            if abs(box[3] * ratio / other - 1) <= SAME_SIZE_SHARE:
                return None  # as wide and as deep as on the plan: the same rack on another plan
            high = round(box[3] * ratio / 5) * 5
            if HEIGHT_MM[0] <= high <= HEIGHT_MM[1]:
                return RackHeight(word.text, high, side, found[0].detail, box)
    return None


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
        # An outline with another rack's name beside this one is round them both.
        beside = [w.center_mm[0] for w in sheet.words if w.text in racks and w.text != word.text
                  and abs(w.center_mm[1] - cy) <= word.size_mm]  # fmt: skip
        read = [h for box in _outlines(word, sides, work)
                if not any(box[0] < at < box[0] + box[2] for at in beside)
                and (h := _height(sheet, word, box, racks[word.text], print_scale))]  # fmt: skip
        if read:
            out[word.text] = read[0]
    return [out[name] for name in racks if name in out]
