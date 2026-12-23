"""The pulling head on a pre-connectorized assembly: how wide the grip over its plugs is, what
that needs of the tray or sleeve it is pulled through, and a drawing of it.

An assembly pulled in with its connectors on is as wide as its **pulling head**, not its jacket:
a 144-fiber trunk of 10.7 mm carries twelve MPO plugs at each end, in a head of about 51 mm.
``Assembly.head`` (``assemblies.PullingHead``) records which end it is on and the maker's
diameter. Without one, ``pulling_head`` estimates it with ``pathways.grips.grip_od_mm``:

    ``area = cable area + (plugs / stations) x plug area / 0.75``

    ``diameter = sqrt(4 area / pi) + 2 x 2 mm wall``

The plug's area is its housing's (``data/plugs.toml``; a module's, its form factor's), and an
MPO's is the 104 mm² envelope the estimate was checked with. A head over MPO or MMC plugs is
never taken under 41 mm, the smallest a maker publishes for a 12-fiber MTP trunk in the
largest line (``data/pulling_grips.toml``). For those plugs the estimate is at or above every
published grip; for other plugs no maker's sizes back it, and ``HeadSize.checked`` is False.
It is an estimate to plan by: order by the maker's figure.

>>> from ictdesign.cabling.build import parse
>>> trunk = parse("12 × MPO-12/APC/unpinned → 12 × MPO-12/APC/unpinned, OS2, 20 m, "
...               "od 10.7 mm, head A")
>>> h = pulling_head(trunk)
>>> h.od_mm, h.estimated, round(h.clear_mm, 1), [g.grip_od_mm for g in h.published]
(51.3, True, 68.4, [50.8, 63.5])

Staggering the plugs along the head makes it narrower:

>>> pulling_head(trunk, stations=3).od_mm
41.0
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from ..draw import (
    INK,
    MUTED,
    Circle,
    Dim,
    Drawing,
    Line,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    Use,
    translate,
)
from ..draw.route import s_curve
from ..draw.text import text_width
from ..pathways import grips
from .assemblies import Assembly, AssemblyError, End
from .catalog import _is_mt

STATION_MM = 51.0
"""How far apart the stations of a staggered head are drawn: the 2 in steps one maker uses."""
_NOTE = 2.4


@dataclass(frozen=True, slots=True)
class HeadSize:
    """How wide the pulling head on ``end`` is: ``od_mm``, ``estimated`` or the maker's; the
    ``plugs`` in it (each kind and how many) in ``stations`` steps; the cable's diameter,
    where known; and the ``published`` grips for as many fibers on MPO plugs."""

    end: str
    od_mm: float
    estimated: bool
    plugs: tuple[tuple[End, int], ...]
    stations: int
    cable_od_mm: float | None
    published: tuple[grips.Grip, ...] = ()
    checked: bool = False

    @property
    def clear_mm(self) -> float:
        """The clear height over the cables in a tray, or the clear bore of a sleeve, that the
        head needs (``pathways.grips.CLEARANCE_RATIO``)."""
        return self.od_mm * grips.CLEARANCE_RATIO

    @property
    def count(self) -> int:
        """The plugs in the head."""
        return sum(n for _, n in self.plugs)


def plug_mm(end: End) -> tuple[float, float]:
    """A plug's width and height as it lies in a pulling head: its housing, or a module's
    body, in mm.

    >>> plug_mm(End("lc", "upc"))
    (4.5, 4.5)
    """
    if end.module:
        from ..parts.formfactors import form_factor

        f = form_factor(end.module)
        return f.width_mm, f.height_mm
    from ..parts.plugs import plug, plugs

    if end.connector not in plugs():
        raise AssemblyError(f"There are no dimensions for a {end.label()} plug: give the pulling "
                            "head's diameter.")  # fmt: skip
    p = plug(end.connector)
    return p.housing_w_mm, p.housing_h_mm


def _area_mm2(end: End) -> float:
    w, h = plug_mm(end)
    return max(w * h, grips.CONNECTOR_MM2) if end.connector == "mpo" else w * h


def pulling_head(asm: Assembly, *, end: str = "", stations: int | None = None) -> HeadSize:
    """The pulling head on an assembly: the maker's diameter when the assembly has one, an
    estimate otherwise.

    Parameters
    ----------
    asm
        The assembly.
    end
        The end it is on, ``A`` or ``B``; by default the one its ``head`` names, or A.
    stations
        The steps its plugs are staggered in, to size another arrangement than the
        assembly's own.

    Returns
    -------
    HeadSize
        The head's size.

    Raises
    ------
    AssemblyError
        The head has to be estimated and the cable's diameter or a plug's size is not known.
    """
    own = asm.head
    side = end or (own.end if own else "A")
    if side not in ("A", "B"):
        raise AssemblyError("A pulling head is on end A or end B.")
    mine = own if own and own.end == side else None
    steps = stations or (mine.stations if mine else 1)
    if steps < 1:
        raise AssemblyError("A pulling head has its plugs in one station or more.")
    found: dict[End, int] = {}
    for e in asm.ends(side):
        found[e] = found.get(e, 0) + 1
    kinds = tuple(found.items())
    n = sum(found.values())
    mt = all(not e.module and _is_mt(e.connector) for e, _ in kinds)
    published = grips.published_grips(asm.profile.lanes) if mt else ()
    if mine and mine.od_mm is not None and stations is None:
        return HeadSize(side, mine.od_mm, False, kinds, steps, asm.od_mm, published, True)
    if asm.od_mm is None:
        raise AssemblyError(f"{asm.name}: estimating a pulling head needs the cable's diameter "
                            "(od 10.7 mm).")  # fmt: skip
    each = sum(_area_mm2(e) * k for e, k in kinds) / n
    od = grips.grip_od_mm(n, asm.od_mm, connector_fibers=1, stations=min(steps, n),
                          connector_mm2=each, floor_mm=grips.FLOOR_MM if mt else 0.0)  # fmt: skip
    return HeadSize(side, round(od, 1), True, kinds, steps, asm.od_mm, published, mt)


def head_rows(asm: Assembly) -> list[tuple[str, str]]:
    """The pulling head as a spec sheet's rows: its diameter, and the clear way it needs.

    Parameters
    ----------
    asm
        The assembly.

    Returns
    -------
    list[tuple[str, str]]
        The rows, as (field, value).
    """
    h = pulling_head(asm)
    how = "estimated" if h.estimated else "maker's"
    steps = f", {h.stations} stations" if h.stations > 1 else ""
    return [(f"Pulling head, end {h.end}", f"{h.od_mm:g} mm, {how}{steps}"),
            ("Clear way to pull it", f"{h.clear_mm:.0f} mm")]  # fmt: skip


# --- the drawing ---------------------------------------------------------------------------------


def head_styles() -> dict[str, Style]:
    """The styles the head is drawn with."""
    from ..parts.plugs import PART_STYLES

    return {
        **PART_STYLES,
        "head-grip": Style(fill="#f8c37a", stroke="#b35900", width=0.35, opacity=0.35),
        "head-wall": Style(stroke="#b35900", width=0.5),
        "head-mesh": Style(stroke="#b35900", width=0.12),
        "head-plug": Style(fill="#f1f0ec", stroke=INK, width=0.25),
        "head-leg": Style(stroke="#5f5e58", width=0.9),
        "head-cable": Style(fill="#5f5e58"),
        "head-clear": Style(stroke="#c92a2a", width=0.3, dash=True),
        "label": Style(color=INK),
        "quiet": Style(color=MUTED),
    }


def head_height_mm(asm: Assembly) -> float:
    """How much height the drawing takes: the clear circle and the lines over and under it."""
    return pulling_head(asm).clear_mm + 30.0


def _packed(plugs: list[tuple[float, float]], across_mm: float) -> tuple[list, float]:
    """The plugs in rows across a circle, as (x, y, w, h) from its center, and how much of
    full size they are drawn at: 1 unless whole rows need a little more room than the
    estimate, which counts areas."""
    k = 1.0
    while True:
        for turned in (False, True):
            left = [(h, w) if turned else (w, h) for w, h in plugs]
            left = [(w * k, h * k) for w, h in left]
            tall = max(h for _, h in left)
            for rows in range(1, len(left) + 1):
                out, rest = [], list(left)
                for r in range(rows):
                    y = (r - (rows - 1) / 2) * tall
                    edge = abs(y) + tall / 2
                    if edge >= across_mm / 2:
                        continue
                    chord = 2 * math.sqrt((across_mm / 2) ** 2 - edge**2)
                    row, used = [], 0.0
                    while rest and used + rest[0][0] <= chord:
                        row.append(rest.pop(0))
                        used += row[-1][0]
                    x = -used / 2
                    for w, h in row:
                        out.append((x + w / 2, y, w, h))
                        x += w
                if not rest:
                    return out, k
        k *= 0.97


def _draw_head(d: Drawing, asm: Assembly, x: float, y: float, width: float) -> float:
    """The assembly's pulling head at 1:1 from ``y`` down in ``width``: from the side, the
    grip over its plugs and the eye it is pulled by, and end on, the plugs in it, with its
    diameter and the clear way it needs; returns the y under it. ``d`` needs ``head_styles``.

    Parameters
    ----------
    d
        The drawing to draw on.
    asm
        The assembly.
    x
        The left edge.
    y
        The top edge.
    width
        The width to draw in.

    Returns
    -------
    float
        The y under the head.
    """
    from ..parts.plugs import plug, plug_side, plugs, tone_for

    h = pulling_head(asm)
    r, clear = h.od_mm / 2, h.clear_mm
    about = "about " if h.estimated else ""
    title = f"Pulling head, end {h.end}, 1:1: {about}{h.od_mm:g} mm across"
    how = "Estimated from its plugs and cable" if h.estimated else "The maker's size"
    if h.estimated and h.published:
        low, high = h.published[0].grip_od_mm, h.published[-1].grip_od_mm
        span = f"{low:g}" if low == high else f"{low:g} to {high:g}"
        how += f"; makers publish {span} mm for {asm.profile.lanes} fibers"
    d.add(Text(x, y + 2, title, 3.2, anchor="start", style="label"),
          Text(x, y + 6.5, f"{how}. Dashed: the {clear:.0f} mm clear way it needs. Lengths and "
               "packing are schematic.", _NOTE, anchor="start", style="quiet"))  # fmt: skip
    mid = y + 13 + clear / 2

    # end on, at the right
    cx = x + width - clear / 2 - 2
    d.add(Circle(cx, mid, clear / 2, style="head-clear"),
          Circle(cx, mid, r, style="head-grip"))  # fmt: skip
    sizes = [plug_mm(e) for e, k in h.plugs for _ in range(k)]
    shown = sizes[: math.ceil(len(sizes) / h.stations)]
    placed, _ = _packed(shown, max(h.od_mm - 2 * grips.WALL_MM, 1.0))
    for px, py, w, t in placed:
        d.add(Rect(cx + px - w / 2, mid + py - t / 2, w, t, rx=0.4, style="head-plug"))
    d.add(Circle(cx, mid, r, style="head-wall"))
    low = mid + clear / 2 + 3
    d.add(Dim(cx - r, low, cx + r, low, f"{h.od_mm:g} mm", -4))

    # from the side: cable, shoulder, plugs under the grip, shoulder, eye, pulled to the left
    first = h.plugs[0][0]
    fine = first.connector in plugs()
    body = plug(first.connector).body_mm + plug(first.connector).boot_mm if fine else 20.0
    x0, x1 = x + 10, cx - clear / 2 - 8
    # as long as its stations and the legs behind them, where the width has the room
    x1 = min(x1, x0 + 1.4 * r + body + (h.stations - 1) * STATION_MM + 45)
    cord = (h.cable_od_mm or 3.0) / 2
    slope = min(0.7 * r, (x1 - x0) / 8)
    a, b = x0 + slope, x1 - slope - 12
    grip = ((x0, mid - 2), (a, mid - r), (b, mid - r), (b + slope, mid - cord),
            (b + slope, mid + cord), (b, mid + r), (a, mid + r), (x0, mid + 2))  # fmt: skip
    d.add(Rect(b, mid - cord, x1 - b, 2 * cord, style="head-cable"))
    rows = sorted({round(py, 3) for _, py, _, _ in placed})
    steps = min(h.stations, max(1, int((b - a) // (body + 3))))
    for s in range(steps):
        px = a + 1 + s * min(STATION_MM, (b - a - body - 8) / steps)
        for py in rows:
            end_x = max(b, px + body)
            d.add(Polyline(tuple(s_curve((px + body, mid + py), (end_x, mid))),
                           style="head-leg"))  # fmt: skip
            if fine:
                part = plug_side(first.connector, tone_for(asm.type, first.polish))
                d.add(Use(part, translate(px, mid + py), title=f"{first.label()} in the head"))
            else:
                t = sizes[0][1]
                d.add(Rect(px, mid + py - t / 2, body, t, style="head-plug"))
    d.add(Polygon(grip, style="head-grip"))
    n = max(4, int((b - a) / 7))
    for i in range(n):  # the grip's weave
        u, v = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        d.add(Line(u, mid - r, v, mid + r, style="head-mesh"),
              Line(u, mid + r, v, mid - r, style="head-mesh"))  # fmt: skip
    d.add(Circle(x0 - 4, mid, 4, style="head-wall"))
    d.add(Line(x0 - 8, mid - clear / 2, x1, mid - clear / 2, style="head-clear"),
          Line(x0 - 8, mid + clear / 2, x1, mid + clear / 2, style="head-clear"))  # fmt: skip
    note = f"{h.count} plugs" + (f" in {h.stations} stations" if h.stations > 1 else "")
    if text_width(note, _NOTE) < x1 - x0:
        d.add(Text((x0 + x1) / 2, mid + clear / 2 + 4, note, _NOTE, style="quiet"))
    d.add(Text(cx, low + 11, "End on", _NOTE, style="quiet"))
    return y + head_height_mm(asm)


def head_drawing(asm: Assembly, *, end: str = "", width_mm: float | None = None) -> Drawing:
    """The pulling head of ``asm`` on its own at 1:1: the one its record names,
    or one estimated for ``end`` when it has none.

    Parameters
    ----------
    asm
        The assembly.
    end
        The end to draw it on, ``A`` or ``B``; by default its record's, or A.
    width_mm
        The drawing's width; by default as wide as the head is long.

    Returns
    -------
    Drawing
        The drawing, in mm.
    """
    from .assemblies import PullingHead

    side = "B" if (end or (asm.head.end if asm.head else "A")) == "B" else "A"
    if end not in ("", "A", "B"):
        raise AssemblyError("A pulling head is on end A or end B.")
    if asm.head is None or asm.head.end != side:
        asm = replace(asm, head=PullingHead(side))  # type: ignore[arg-type]
    h = pulling_head(asm)
    room = max(1.7 * h.od_mm + h.clear_mm + (h.stations - 1) * STATION_MM + 115, 175.0)
    d = Drawing(title=f"{asm.name}: pulling head", units="mm", stroke=0.35, font=3.0,
                styles=head_styles())  # fmt: skip
    _draw_head(d, asm, 0, 0, room if width_mm is None else width_mm)
    return d.fit(margin=3)


__all__ = ["STATION_MM", "HeadSize", "head_drawing", "head_height_mm", "head_rows",
           "head_styles", "plug_mm", "pulling_head"]  # fmt: skip
