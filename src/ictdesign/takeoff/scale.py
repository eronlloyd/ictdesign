"""The scale of a view on a bare sheet, from every piece of evidence the sheet gives (#717).

``evidence`` collects it, each piece with the ratio it says (model mm in a paper mm):

* ``text``: the scale written under the view's title. It is what the drafter meant, and it is
  wrong on a print made at another size;
* ``dimension``: each dimension's stated length against the length drawn between its ticks. It
  is measured, so it holds at any print size;
* ``bar``: the graphic scale, measured the same way;
* ``object``: an object of known size, such as a cabinet whose footprint matches a rack type in
  the library at a standard scale. It is a guess from two numbers, used when nothing can be read.

``settle`` picks the ratio. Measured evidence wins over the text where they disagree, and the
disagreement is a ``Problem`` (``kind="scale"``), as on a half-size set.

>>> from ictdesign.takeoff.scale import length_mm
>>> length_mm("3' - 6 1/8\\""), length_mm("1070"), length_mm("A-101")
(1069.975, 1070.0, None)
"""

import math
import re
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..draw.sheets import IMPERIAL, METRIC
from ..problems import Problem
from ..underlay.calibrate import parse_scale
from .detect import Linework, TakeoffError
from .page import Label, Segment, Sheet

__all__ = ["Calibration", "Evidence", "evidence", "length_mm", "settle"]

_TICK_LEAN_SHARE = 0.2  # how far from 45° a tick may lean, as a share of its length
_TICK_MM = 0.5  # middles this near are one tick's
Point = tuple[float, float]
Box = tuple[float, float, float, float]

_AGREE_SHARE = 0.01  # two ratios within 1% say the same scale
# The scales a plan of a room is drawn at.
_PLAN_SCALES = tuple(s for s in (*METRIC, *IMPERIAL) if 10 <= s.ratio <= 200)

_FEET = re.compile(r"(\d+)\s*'\s*(?:-\s*)?(?:(\d+)?\s*(?:(\d+)/(\d+))?\s*\")?")
_INCHES = re.compile(r"(\d+)(?:\s+(\d+)/(\d+))?\s*\"")
_MM = re.compile(r"\d{3,5}")


@dataclass(frozen=True, slots=True)
class Evidence:
    """One thing the sheet says about a view's scale: its ``kind`` (``text``, ``dimension``,
    ``bar`` or ``object``), the ``ratio`` and what it was read from."""

    kind: str
    ratio: float
    detail: str


@dataclass(frozen=True, slots=True)
class Calibration:
    """The scale settled on: its ``ratio`` (model mm in a paper mm), the ``basis`` (the kind of
    evidence it rests on), the ``spread_share`` of the evidence that agrees with it, all
    the ``evidence`` and the ``problems`` found settling it."""

    ratio: float
    basis: str
    spread_share: float
    evidence: tuple[Evidence, ...]
    problems: tuple[Problem, ...] = ()


def length_mm(text: str) -> float | None:
    """The length a dimension states, in mm: feet and inches with a fraction, inches alone, or
    a bare whole number of mm. None for anything else.

    Parameters
    ----------
    text
        The dimension's text.

    Returns
    -------
    float | None
        The length.
    """
    text = text.strip().replace("’", "'").replace("”", '"')
    if m := _FEET.fullmatch(text):
        feet, inches, num, den = (int(g) if g else 0 for g in m.groups())
        return round((feet * 12 + inches + (num / den if den else 0)) * 25.4, 3)
    if m := _INCHES.fullmatch(text):
        inches, num, den = (int(g) if g else 0 for g in m.groups())
        return round((inches + (num / den if den else 0)) * 25.4, 3)
    return float(text) if _MM.fullmatch(text) else None


def _in(p: Point, box: Box) -> bool:
    return box[0] <= p[0] <= box[0] + box[2] and box[1] <= p[1] <= box[1] + box[3]


def ticks(sheet: Sheet) -> list[Point]:
    """The middles of short strokes near 45°: a dimension's tick marks, as Revit draws them. A
    thick tick is plotted as a sliver's edges, whose middles are taken together."""
    found = []
    for s in sheet.segments:
        dx, dy = abs(s.a[0] - s.b[0]), abs(s.a[1] - s.b[1])
        if 0.8 <= s.length_mm <= 6 and abs(dx - dy) <= _TICK_LEAN_SHARE * s.length_mm:
            found.append(((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2))
    groups: list[list[Point]] = []
    for p in sorted(found):
        for g in reversed(groups):
            if p[0] - g[0][0] > _TICK_MM:
                continue
            if math.dist(p, g[0]) <= _TICK_MM:
                g.append(p)
                break
        else:
            groups.append([p])
    return [((min(p[0] for p in g) + max(p[0] for p in g)) / 2,
             (min(p[1] for p in g) + max(p[1] for p in g)) / 2) for g in groups]  # fmt: skip


def _dimensions(sheet: Sheet, work: Linework, region: Box) -> list[Evidence]:
    marks = ticks(sheet)
    out = []
    for t in sheet.words:
        stated = length_mm(t.text)
        level = abs(t.angle_deg) < 1
        if not stated or not _in(t.center_mm, region) or not (level or abs(t.angle_deg - 90) < 1):
            continue
        k = 0 if level else 1  # the axis the dimension runs along
        base = t.y_mm if level else t.x_mm
        on = [p for p in marks if -0.2 <= p[1 - k] - base <= 2 * t.size_mm]
        before = [p for p in on if p[k] <= t.center_mm[k]]
        after = [p for p in on if p[k] > t.center_mm[k]]
        if not before or not after:
            continue
        a, b = max(before, key=lambda p: p[k]), min(after, key=lambda p: p[k])
        if abs(a[1 - k] - b[1 - k]) > 0.2:
            continue
        if work.covered(Segment(a, b, 0.1, ""), look=False) < 0.95:
            continue  # nothing drawn between the ticks: not one dimension
        drawn = abs(b[k] - a[k])
        out.append(Evidence("dimension", stated / drawn, f"{t.text} drawn {drawn:.2f} mm long"))
    return out


def stated(sheet: Sheet, view: Box) -> list[Evidence]:
    """The scale text of the view's title: the nearest one under it."""
    best: tuple[float, Evidence] | None = None
    x, y, w, h = view
    for t in sheet.words:
        s = parse_scale(t.text)
        if s is None or t.y_mm < y + h:
            continue
        tx = t.center_mm[0]
        away = math.hypot(max(x - tx, tx - x - w, 0), t.y_mm - y - h)
        if best is None or away < best[0]:
            best = (away, Evidence("text", s.ratio, t.text))
    return [best[1]] if best else []


def _bars(sheet: Sheet, view: Box) -> list[Evidence]:
    """Graphic scales: numbers from 0 at even steps on one line, with a unit after the last,
    each under the edge of a block."""
    per = {"m": 1000.0, "ft": 304.8, "FT": 304.8, "M": 1000.0}
    uprights = [s for s in sheet.segments if abs(s.a[0] - s.b[0]) < 0.05 and s.length_mm < 6]
    out = []
    for unit in (t for t in sheet.words if t.text in per):
        row = sorted(
            (t for t in sheet.words
             if re.fullmatch(r"\d+(\.\d+)?", t.text) and t.size_mm == unit.size_mm
             and 0 <= t.y_mm - unit.y_mm < 4 * t.size_mm and 0 < unit.x_mm - t.x_mm < 150),
            key=lambda t: t.x_mm,
        )  # fmt: skip
        if len(row) < 3 or float(row[0].text) != 0 or unit.y_mm < view[1] + view[3]:
            continue

        def edge(t: Label) -> float:
            x = t.center_mm[0]
            near = [s.a[0] for s in uprights
                    if abs(s.a[0] - x) < 1.5 and 0 < t.y_mm - max(s.a[1], s.b[1]) < 6]  # fmt: skip
            return min(near, key=lambda e: abs(e - x)) if near else x

        drawn = edge(row[-1]) - edge(row[0])
        out.append(
            (
                abs(unit.y_mm - view[1] - view[3]) + abs(unit.x_mm - view[0] - view[2] / 2),
                Evidence(
                    "bar",
                    float(row[-1].text) * per[unit.text] / drawn,
                    f"0 to {row[-1].text} {unit.text} drawn {drawn:.2f} mm long",
                ),
            )
        )
    return [min(out, key=lambda e: e[0])[1]] if out else []


def _objects(sizes: Iterable[tuple[float, float]]) -> list[Evidence]:
    """The scale at which a rack symbol's footprint is a rack type's, when only one standard
    scale fits any of them."""
    from ..spaces.racks import rack_types

    fits: dict[float, str] = {}
    for a, b in sizes:
        for s in _PLAN_SCALES:
            for r in rack_types().values():
                if not r.outer_width_mm or not r.outer_depth_mm:
                    continue
                if (abs(a * s.ratio / r.outer_width_mm - 1) < _AGREE_SHARE
                        and abs(b * s.ratio / r.outer_depth_mm - 1) < _AGREE_SHARE):  # fmt: skip
                    fits.setdefault(s.ratio, f"{r.model} at {s.label}")
    if len(fits) != 1:
        return []
    [(ratio, detail)] = fits.items()
    return [Evidence("object", ratio, detail)]


def evidence(sheet: Sheet, view: Box, *, racks: Iterable[tuple[float, float]] = (),
             margin_mm: float = 45.0) -> list[Evidence]:  # fmt: skip
    """Everything the sheet says about the scale of the view in a box.

    Parameters
    ----------
    sheet
        The sheet.
    view
        The view's box on the sheet (x, y, width, height, mm).
    racks
        The width and depth on paper (mm) of the rack symbols found in it.
    margin_mm
        How far outside the box its dimensions may stand.

    Returns
    -------
    list[Evidence]
        The evidence: text, dimensions, graphic scale and known objects.
    """
    x, y, w, h = view
    m = margin_mm
    region = (x - m, y - m, w + 2 * m, h + 2 * m)
    return [*stated(sheet, view), *_dimensions(sheet, Linework(sheet.segments), region),
            *_bars(sheet, view), *_objects(racks)]  # fmt: skip


def settle(found: Sequence[Evidence]) -> Calibration:
    """The scale the evidence agrees on.

    Parameters
    ----------
    found
        The evidence.

    Returns
    -------
    Calibration
        The scale: the stated one when the measured evidence bears it out (or there is none),
        else the measured one. A known object decides only when there is nothing else.

    Raises
    ------
    TakeoffError
        If there is no evidence at all.
    """
    by = {k: [e.ratio for e in found if e.kind == k]
          for k in ("text", "dimension", "bar", "object")}  # fmt: skip
    if not any(by.values()):
        raise TakeoffError("Nothing on the sheet gives this view's scale: no scale text, "
                           "dimensions, graphic scale or known object. Pass ratio=.")  # fmt: skip
    problems: list[Problem] = []
    basis = "dimension" if by["dimension"] else "bar"
    measured = by[basis]
    if not measured:
        basis = "text" if by["text"] else "object"
        ratio = by[basis][0]
        problems.append(Problem("scale", f"The scale rests on the {basis} alone (1:{ratio:g}): "
                                "check one known length before relying on a measurement.",
                                severity="warning"))  # fmt: skip
        return Calibration(ratio, basis, _AGREE_SHARE, tuple(found), tuple(problems))
    ratio = statistics.median(measured)
    odd = [
        e for e in found if e.kind == "dimension" and abs(e.ratio / ratio - 1) > 2 * _AGREE_SHARE
    ]
    for e in odd:
        problems.append(Problem("scale", f"Dimension {e.detail} doesn't fit the others: "
                                f"1:{e.ratio:.1f}, not 1:{ratio:.1f}. It may be overridden or "
                                "out of date.", severity="warning"))  # fmt: skip
    # Two that disagree may leave none near their median: all of them then say how sure it is.
    good = [r for r in measured if abs(r / ratio - 1) <= 2 * _AGREE_SHARE] or measured
    if by["text"]:
        stated = by["text"][0]
        if abs(stated / ratio - 1) <= _AGREE_SHARE:
            ratio, basis = stated, f"text and {basis}"
        else:
            label = next(e.detail for e in found if e.kind == "text")
            problems.append(Problem("scale", f"The sheet says {label} (1:{stated:g}) but its "
                                    f"{basis}s measure 1:{ratio:.1f}: printed at "
                                    f"{stated / ratio:.0%} of its size, most likely. The "
                                    "measured scale is used.", severity="warning"))  # fmt: skip
    off = abs(statistics.median(good) / ratio - 1)
    error = (
        statistics.stdev(good) / math.sqrt(len(good)) / ratio if len(good) > 1 else _AGREE_SHARE / 2
    )
    return Calibration(ratio, basis, round(max(off, error), 6), tuple(found), tuple(problems))
