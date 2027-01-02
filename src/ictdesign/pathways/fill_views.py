"""A conduit or a cable tray cut across with its cables in it, to scale, from the results of
``conduit.calculate`` and ``tray.calculate_lanes``: every cable at its size, lettered and colored
by kind, the subducts or lanes they lie in, and how many of them don't fit.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import conduit
>>> result = conduit.calculate("emt", 53, [CableLine.of("cat6", 12), CableLine.of("cat6a", 4)])
>>> cut = conduit_section(result)
>>> cut.drawing.title
'Cross-section of a 53 (2) EMT'
>>> [(k.letter, k.line.count) for k in cut.key], cut.unplaced
([('A', 12), ('B', 4)], 0)
"""

from __future__ import annotations

import itertools
import math
import string
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ..cabling.cables import CableLine, Compartment, FillError, merge_lines
from ..draw import Circle, Drawing, Group, Line, Polygon, Rect, Style, Text, standard_layers
from ..draw.graph import PALETTE
from ..geometry.packing import CircleContainer, RectContainer, pack
from ..precision import EPS, fmt
from ..units import MM_PER_IN, mm_to_in
from .conduit import ConduitFillResult
from .microducts import MicroCableLine
from .tray import TrayFillResult

__all__ = ["MAX_DRAWN", "FillSection", "KeyEntry", "conduit_section", "tray_section"]

MAX_DRAWN = 1000  # past this many cables the picture is noise: a fill level is drawn instead
UNITS = ("mm", "in")
_OTHER = "#898781"  # the kinds of cable past the palette share it
_INK, _MUTED, _SURFACE = "#0b0b0b", "#52514e", "#f4f3ef"
_WALL, _SUBDUCT, _SUBDUCT_BORE = "#c3c2b7", "#8f8e84", "#fbfbf9"
_BAND, _UNUSED = "#c9c8c1", "#e1e0da"
_LETTER_SHARE = 0.05  # a conduit's cable is lettered from this share of the bore's radius up
_LETTER_WIDTH = 1 / 112  # and a tray's from this share of the drawing's width
_MESH_WALL_MM = 1.0  # the wall drawn for a mesh subduct, whose own is thinner than a line
_BAR_STEPS = {"mm": (1, 2, 5, 10, 20, 50, 100, 200), "in": (0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10)}
# The dashes of a tray's floor and of its sides, in rail thicknesses: a ladder's rungs leave gaps
# between solid rails, a basket is open all round, and a solid tray is closed.
_DASHED, _DOTTED = (4.0, 1.5), (1.0, 1.2)
_TRAY_LINES = {"ladder": (_DASHED, None), "basket": (_DOTTED, _DOTTED), "solid": (None, None)}

Spot = tuple[float, float, float, int]  # a cable's center and radius in mm, and its kind


@dataclass(frozen=True, slots=True)
class KeyEntry:
    """One kind of cable in the drawing's key: its letter, the drawing's style and color for it,
    and the cables, counted together wherever they lie."""

    letter: str
    style: str
    color: str
    line: CableLine | MicroCableLine


@dataclass(frozen=True, slots=True)
class FillSection:
    """A cross-section and what a page or a sheet says beside it: the key to its letters, how
    many cables and subducts don't fit and so aren't drawn, and whether the cables are shown as
    a fill level (``level``) because there are too many to draw one by one."""

    drawing: Drawing
    key: tuple[KeyEntry, ...]
    unplaced: int = 0
    unplaced_subducts: int = 0
    level: bool = False


def _unit(units: str) -> float:
    """What a millimeter is in the drawing's units."""
    if units not in UNITS:
        raise FillError(f"A section is drawn in {' or '.join(UNITS)}, not {units!r}.")
    return 1.0 if units == "mm" else 1 / MM_PER_IN


def _size(value_mm: float, units: str) -> str:
    """A tray's size for a dimension: ``305 mm`` or ``12"``."""
    if units == "mm":
        return fmt(value_mm, "value_mm", places=0)
    return f'{fmt(mm_to_in(value_mm), "value_in", False, places=2)}"'


def _od(value_mm: float, units: str) -> str:
    if units == "mm":
        return fmt(value_mm, "od_mm", places=2)
    return fmt(mm_to_in(value_mm), "od_in", places=3)


def _slot(kind: int) -> str:
    return f"c{kind}" if kind < len(PALETTE) else "cx"


def _color(kind: int) -> str:
    return PALETTE[kind] if kind < len(PALETTE) else _OTHER


def _letter(kind: int) -> str:
    return string.ascii_uppercase[kind % 26]


def _key(lines: Sequence[CableLine]) -> tuple[KeyEntry, ...]:
    return tuple(KeyEntry(_letter(i), _slot(i), _color(i), ln) for i, ln in enumerate(lines))


def _styles() -> dict[str, Style]:
    """The looks, by what is drawn in them, so a page can restyle each (``classes=True``)."""
    styles = {
        "bore": Style(fill=_SURFACE), "wall": Style(stroke=_WALL), "band": Style(fill=_BAND),
        "sub-bore": Style(fill=_SUBDUCT_BORE), "sub-wall": Style(stroke=_SUBDUCT),
        "sub-wall-mesh": Style(stroke=_SUBDUCT, dash=True),
        "usable": Style(fill=_SURFACE), "unused": Style(fill=_UNUSED), "rail": Style(stroke=_WALL),
        "divider": Style(stroke=_SUBDUCT), "calc-depth": Style(stroke=_MUTED, dash=True),
        "note": Style(color=_MUTED), "scale": Style(stroke=_MUTED, color=_MUTED),
        "dim": Style(stroke=_MUTED, color=_MUTED),
    }  # fmt: skip
    for kind in range(len(PALETTE) + 1):
        styles[_slot(kind)] = Style(fill=_color(kind), stroke=_SURFACE)
        light = kind == 3  # yellow: the one color that dark letters read better on
        styles[f"{_slot(kind)}-letter"] = Style(color=_INK if light else "#ffffff")
    return styles


def _drawing(view: tuple[float, float, float, float], title: str,
             result: ConduitFillResult | TrayFillResult, level: bool, units: str,
             stroke: float, font: float) -> Drawing:  # fmt: skip
    n = result.total_count
    drawn = f"{n} cables shown as a fill level" if level else \
        f"{n} cable{'' if n == 1 else 's'} drawn to scale"  # fmt: skip
    desc = f"{drawn}, {result.fill_pct:.1f} percent full."
    return Drawing(view=view, title=title, desc=desc, units=units, stroke=stroke, font=font,
                   layers=standard_layers("pathways", "cabling", "labels", "dimensions"),
                   styles=_styles())  # fmt: skip


def _radii(lines: Sequence[CableLine], kinds: Sequence[int]) -> tuple[tuple[float, int], ...]:
    return tuple((round(line.od_mm / 2, 5), kinds[i])
                 for i, line in enumerate(lines) for _ in range(line.count))  # fmt: skip


def _cables(spots: Sequence[Spot], lines: Sequence[CableLine], units: str,
            smallest: float) -> Iterator[Circle | Group]:  # fmt: skip
    """The cables, lettered from a radius of ``smallest`` mm up when there are several kinds."""
    k = _unit(units)
    for x, y, r, kind in spots:
        line = lines[kind]
        circle = Circle(x * k, y * k, r * k, layer="cabling", style=_slot(kind),
                        title=f"{line.label} · {_od(line.od_mm, units)} OD")  # fmt: skip
        if len(lines) > 1 and r >= smallest:
            yield Group((circle, Text(x * k, y * k, _letter(kind), r * 1.1 * k, layer="labels",
                                      style=f"{_slot(kind)}-letter")))  # fmt: skip
        else:
            yield circle


def _half_angle(fraction: float) -> float:
    """Half the angle of the arc under a level chord that cuts ``fraction`` of a circle's area
    off its bottom; pi for a full circle."""
    if fraction >= 1:
        return math.pi
    lo, hi = 0.0, math.pi
    for _ in range(60):
        mid = (lo + hi) / 2
        under = (2 * mid - math.sin(2 * mid)) / 2  # of a circle of radius 1
        lo, hi = (mid, hi) if under < math.pi * fraction else (lo, mid)
    return (lo + hi) / 2


def _level(cx: float, cy: float, r: float, fill_pct: float) -> Polygon:
    """The bottom of a circle, holding ``fill_pct`` of its area."""
    half, steps = _half_angle(fill_pct / 100), 72
    points = tuple((cx + r * math.sin(a), cy + r * math.cos(a))
                   for a in (-half + 2 * half * i / steps for i in range(steps + 1)))  # fmt: skip
    return Polygon(points, layer="pathways", style="band")


def _scale_bar(longest: float, y: float, font: float, units: str) -> Iterator[Line | Text]:
    """A scale bar about x = 0, the longest round length that is no longer than ``longest``."""
    steps = _BAR_STEPS[units]
    length = max((n for n in steps if n <= longest), default=steps[0])
    half, tick = length / 2, font * 0.4
    for line in ((-half, y, half, y), (-half, y - tick, -half, y + tick),
                 (half, y - tick, half, y + tick)):  # fmt: skip
        yield Line(*line, layer="dimensions", style="scale")
    yield Text(0, y + font * 1.15, f"{length:g} {units}", font, layer="labels", style="scale")


def conduit_section(result: ConduitFillResult, *, units: str = "mm",
                    max_drawn: int = MAX_DRAWN) -> FillSection:  # fmt: skip
    """A conduit cut across, to scale: its bore, the subducts in it, and the cables packed in each
    and around them. The bore is a circle of the conduit's internal area, as its fill is figured.

    Parameters
    ----------
    result
        The filled conduit, from ``conduit.calculate``.
    units
        What the drawing and its labels are in: ``mm`` or ``in``.
    max_drawn
        Past this many cables, a fill level stands in for them.

    Returns
    -------
    FillSection
        The drawing, centered on the conduit, its key, and what doesn't fit.

    Raises
    ------
    FillError
        For other units.
    """
    k = _unit(units)
    bore = result.bore_mm / 2
    lines = result.all_lines
    _, kinds = merge_lines([result.lines, *(c.lines for c in result.subducts)])
    level = result.total_count > max_drawn

    # The subducts are the big circles, so they are packed first and the loose cables around them.
    first = len(lines)  # a subduct's number in the packing follows the kinds of cable
    circles = tuple((round(c.outer_mm / 2, 5), first + i) for i, c in enumerate(result.subducts))
    loose = () if level else _radii(result.lines, kinds[0])
    placed, _ = pack(CircleContainer(round(bore, 5)), circles + loose)
    spots: list[Spot] = [spot for spot in placed if spot[3] < first]
    subducts = {n - first: (x, y, r) for x, y, r, n in placed if n >= first}
    unplaced = len(loose) - len(spots)

    bodies: list[Group] = []
    for i, comp in enumerate(result.subducts):
        if i not in subducts:
            unplaced += 0 if level else comp.total_count  # its cables stay out with it
            continue
        x, y, r = subducts[i]
        bodies.append(_subduct(comp, x, y, r, units, level))
        if not level:
            inside, out = pack(CircleContainer(round(comp.inner_mm / 2, 5)),
                               _radii(comp.lines, kinds[i + 1]))  # fmt: skip
            spots += [(x + cx, y + cy, cr, kind) for cx, cy, cr, kind in inside]
            unplaced += out

    wall = bore * 0.07
    half = bore * 1.11  # the bore, its wall and a margin
    footer = half * 0.26  # for the scale bar
    size = result.trade_size
    name = f"{size} inch" if units == "in" else f"{result.size} ({size})"
    d = _drawing((-half * k, -half * k, 2 * half * k, (2 * half + footer) * k),
                 f"Cross-section of a {name} {result.conduit_label}", result, level, units,
                 stroke=bore * 0.012 * k, font=bore * 0.12 * k)  # fmt: skip
    d.add(Circle(0, 0, bore * k, layer="pathways", style="bore"))
    if level and not result.subducts:
        d.add(_level(0, 0, bore * k, result.fill_pct))
    d.add(Circle(0, 0, (bore + wall / 2) * k, layer="pathways", style="wall", width=wall * k))
    d.add(*bodies)
    d.add(*_cables(spots, lines, units, bore * _LETTER_SHARE))
    d.add(*_scale_bar(0.8 * bore * k, (half + footer * 0.4) * k, bore * 0.1 * k, units))
    return FillSection(d, _key(lines), unplaced, len(result.subducts) - len(subducts), level)


def _subduct(comp: Compartment, x: float, y: float, r: float, units: str, level: bool) -> Group:
    """A subduct's bore and wall about (x, y), in mm, with its fill level when its cables aren't
    drawn."""
    k = _unit(units)
    mesh = comp.kind == "mesh"
    wall = max((comp.outer_mm - comp.inner_mm) / 2, _MESH_WALL_MM if mesh else 0.0)
    inner = (r - wall) * k
    parts: list[Circle | Polygon] = [Circle(x * k, y * k, inner, layer="pathways",
                                            style="sub-bore")]  # fmt: skip
    if level:
        parts.append(_level(x * k, y * k, inner, comp.fill_pct))
    parts.append(Circle(x * k, y * k, (r - wall / 2) * k, layer="pathways", width=wall * k,
                        style="sub-wall-mesh" if mesh else "sub-wall"))  # fmt: skip
    return Group(tuple(parts), title=f"{comp.label} · {_od(comp.inner_mm, units)} inside, "
                 f"{_od(comp.outer_mm, units)} outside")  # fmt: skip


def _dashes(x1: float, y1: float, x2: float, y2: float, pattern: tuple[float, float] | None,
            width: float) -> Iterator[Line]:  # fmt: skip
    """A rail or a floor, its dashes drawn one by one so they are the same in every output."""
    if pattern is None:
        yield Line(x1, y1, x2, y2, layer="pathways", style="rail", width=width)
        return
    dash, gap = (v * width for v in pattern)
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    at = 0.0
    while at < length:
        end = min(at + dash, length)
        yield Line(x1 + ux * at, y1 + uy * at, x1 + ux * end, y1 + uy * end, layer="pathways",
                   style="rail", width=width)  # fmt: skip
        at += dash + gap


def _across(x1: float, x2: float, y: float, edge: float, font: float,
            text: str) -> Iterator[Line | Text]:  # fmt: skip
    """A level dimension at ``y``, its extension lines from ``edge``, its text under it."""
    t = font * 0.3
    yield Line(x1, y, x2, y, layer="dimensions", style="dim")
    for x in (x1, x2):
        yield Line(x - t, y + t, x + t, y - t, layer="dimensions", style="dim")
        yield Line(x, edge, x, y + t, layer="dimensions", style="dim")
    yield Text((x1 + x2) / 2, y + font, text, font, layer="labels", style="dim")


def _upright(x: float, y1: float, y2: float, edge: float, font: float,
             text: str) -> Iterator[Line | Text]:  # fmt: skip
    """An upright dimension at ``x``, its extension lines from ``edge``, its text beside it."""
    t = font * 0.3
    yield Line(x, y1, x, y2, layer="dimensions", style="dim")
    for y in (y1, y2):
        yield Line(x - t, y + t, x + t, y - t, layer="dimensions", style="dim")
        yield Line(edge, y, x + t, y, layer="dimensions", style="dim")
    yield Text(x + font * 0.7, (y1 + y2) / 2, text, font, anchor="start", layer="labels",
               style="dim")  # fmt: skip


def tray_section(result: TrayFillResult, *, units: str = "mm",
                 max_drawn: int = MAX_DRAWN) -> FillSection:  # fmt: skip
    """A cable tray cut across, to scale: its rails and floor, its lanes, and the cables lying on
    the floor of each, no higher than the depth the fill is figured to. The lanes' widths, the
    tray's width and its depth are dimensioned.

    Parameters
    ----------
    result
        The filled tray, from ``tray.calculate_lanes`` or ``tray.calculate``.
    units
        What the drawing and its labels are in: ``mm`` or ``in``.
    max_drawn
        Past this many cables, each lane's fill level stands in for them.

    Returns
    -------
    FillSection
        The drawing, with x = 0 at the middle of the tray and y = 0 at the top of its rails, its
        key, and what doesn't fit.

    Raises
    ------
    FillError
        For other units.
    """
    k = _unit(units)
    width, depth = result.width_mm, result.depth_mm
    half, top = width / 2, depth - result.calc_depth_mm  # the top of the depth that counts
    lines = result.all_lines
    _, kinds = merge_lines([lane.lines for lane in result.lanes])
    level = result.total_count > max_drawn

    edges = list(itertools.accumulate(result.lane_widths_mm, initial=-half))
    spots: list[Spot] = []
    bands: list[Rect] = []
    unplaced = 0
    for lane, mine, (a, b) in zip(result.lanes, kinds, itertools.pairwise(edges), strict=True):
        if level:
            high = min(lane.fill_pct / 100, 1.0) * result.calc_depth_mm
            bands.append(Rect(a * k, (depth - high) * k, (b - a) * k, high * k, layer="pathways",
                              style="band"))  # fmt: skip
            continue
        box = RectContainer(round((b - a) / 2, 5), round(top, 5), round(depth, 5))
        placed, out = pack(box, _radii(lane.lines, mine))
        spots += [(x + (a + b) / 2, y, r, kind) for x, y, r, kind in placed]
        unplaced += out
    spare = result.unused_width_mm > EPS
    dividers = edges[1:] if spare else edges[1:-1]

    rail, margin = max(3.0, width * 0.012), max(7.5, width * 0.03)
    font = (width + 2 * (rail + margin)) * 0.03
    dims: list[Line | Text] = []
    widths = [*edges, half] if spare else edges
    row = depth + rail + font * 1.2
    for a, b in itertools.pairwise(widths):
        dims += _across(a * k, b * k, row * k, (depth + rail + font * 0.2) * k, font * k,
                        _size(b - a, units))  # fmt: skip
    if result.subdivided:
        edge, row = row + font * 0.3, row + font * 2.6
        dims += _across(-half * k, half * k, row * k, edge * k, font * k, _size(width, units))
    bottom = row + font * 1.9

    outside = half + rail
    column = outside + font * 1.6
    edge = outside + font * 0.2
    text = _size(depth, units)
    dims += _upright(column * k, 0.0, depth * k, edge * k, font * k, text)
    right = max(outside + margin, column + font * (1.0 + 0.62 * len(text)))
    if result.depth_capped:
        column += font * (1.6 + 0.62 * len(text))
        text = f"{_size(result.calc_depth_mm, units)} calc."
        dims += _upright(column * k, top * k, depth * k, edge * k, font * k, text)
        right = max(right, column + font * (1.0 + 0.62 * len(text)))
    left = -(outside + margin)
    above = margin + (font * 1.6 if result.subdivided else 0.0)

    size = f"{fmt(mm_to_in(width), 'width_in', False, places=2)} by " \
           f"{fmt(mm_to_in(depth), 'depth_in', False, places=2)} inch" if units == "in" else \
           f"{fmt(width, 'width_mm', False, places=0)} by " \
           f"{fmt(depth, 'depth_mm', places=0)}"  # fmt: skip
    d = _drawing((left * k, -above * k, (right - left) * k, (above + bottom) * k),
                 f"Cross-section of a {size} {result.tray_label.lower()} cable tray", result, level,
                 units, stroke=rail * 0.25 * k, font=rail * 2.5 * k)  # fmt: skip
    counts = result.calc_depth_mm * k
    d.add(Rect(-half * k, top * k, width * k, counts, layer="pathways", style="usable"))
    if spare:
        d.add(Rect(edges[-1] * k, top * k, result.unused_width_mm * k, counts, layer="pathways",
                   style="unused"))  # fmt: skip
    d.add(*bands)
    if result.depth_capped:
        d.add(Line(-half * k, top * k, half * k, top * k, layer="pathways", style="calc-depth"))
    floor, side = _TRAY_LINES[result.tray_slug]
    for x in (-half - rail / 2, half + rail / 2):
        d.add(*_dashes(x * k, 0.0, x * k, depth * k, side, rail * k))
    low = (depth + rail / 2) * k
    d.add(*_dashes(-outside * k, low, outside * k, low, floor, rail * k))
    for x in dividers:
        d.add(Line(x * k, top * k, x * k, depth * k, layer="pathways", style="divider",
                   width=rail / 2 * k))  # fmt: skip
    if result.subdivided:
        for lane, (a, b) in zip(result.lanes, itertools.pairwise(edges), strict=True):
            d.add(Text((a + b) / 2 * k, -(margin * 0.4 + font * 0.35) * k, lane.label, font * k,
                       layer="labels", style="note"))  # fmt: skip
    d.add(*_cables(spots, lines, units, (right - left) * _LETTER_WIDTH))
    d.add(*dims)
    if result.depth_capped:
        text = f"{_size(result.calc_depth_mm, units)} calculation depth"
        d.add(Text(-half * k, (top - font * 0.75) * k, text, font * k, anchor="start",
                   layer="labels", style="note"))  # fmt: skip
    return FillSection(d, _key(lines), unplaced, level=level)
