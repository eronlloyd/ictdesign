"""Floor-supported racking drawn to scale (#1110): its posts and beams in plan, and an elevation
along each direction.

``drawing`` takes a ``racking.Racking``, and with a ``RackingResult`` writes the load each post puts
on the floor beside it, for the slab or raised floor and the structural engineer.

>>> from ictdesign.supports.racking import Carried, Racking, analyze_racking
>>> r = Racking("Pod 1", xs_mm=(0, 2400), ys_mm=(0, 1200), levels_mm=(2700,))
>>> tray = Carried("Tray", (0, 600), (2400, 600), 2700, kg_per_m=100, width_mm=610)
>>> d = drawing(r, analyze_racking(r, [tray]), carried=[tray])
>>> d.title
'Racking Pod 1'
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from ..draw import Dim, Drawing, Line, Rect, Text
from ..draw.drawing import INK
from .racking import Carried, Racking, RackingResult, Resting, tube

__all__ = ["drawing"]

STEEL, LOAD = "#8d99a6", "#dbe4ff"


def drawing(racking: Racking, result: RackingResult | None = None, *,
            carried: Iterable[Carried | Resting] = (), title: str = "",
            text_mm: float = 110.0) -> Drawing:  # fmt: skip
    """The racking in plan, with an elevation along x below it and one along y to its right.

    Parameters
    ----------
    racking
        The racking.
    result
        Its result: writes the load under each post in the plan, in kilograms.
    carried
        What it carries, shown as shaded strips in the plan.
    title
        The drawing's title; the racking's name when left out.
    text_mm
        The text size, at full size.

    Returns
    -------
    Drawing
        The drawing, in the racking's own plan coordinates.
    """
    title = title or f"Racking {racking.name}"
    t = text_mm
    d = Drawing(title=title, units="mm", stroke=t * 0.05, font=t)
    x0, y0, x1, y1 = racking.box_mm
    high = racking.levels_mm[-1]
    d.add(Text(x0, y0 - t * 7, title, t * 1.4, anchor="start"))
    _plan(d, racking, result, carried, t)
    _elevation(d, racking, racking.xs_mm, y1 + t * 9 + high, "Along x", t,
               racking.xs_mm[0], racking.plate[0])  # fmt: skip
    _elevation(d, racking, racking.ys_mm, y1 + t * 9 + high, "Along y", t,
               x1 + t * 14, racking.plate[1])  # fmt: skip
    d.fit(t * 1.5)
    return d


def _plan(d: Drawing, r: Racking, result: RackingResult | None,
          carried: Iterable[Carried | Resting], t: float) -> None:  # fmt: skip
    x0, y0, _, _ = r.box_mm
    for c in carried:
        half = c.width_mm / 2
        if isinstance(c, Carried):
            (ax, ay), (bx, by) = sorted((c.start, c.end))
            box = (ax, ay - half, bx, by + half) if ay == by else (ax - half, ay, bx + half, by)
        else:
            x, y = c.at
            deep = tube(r.beam).side_mm / 2
            box = ((x - half, y - deep, x + half, y + deep) if c.axis == 0
                   else (x - deep, y - half, x + deep, y + half))  # fmt: skip
        d.add(Rect(box[0], box[1], box[2] - box[0], box[3] - box[1], fill=LOAD, stroke="none",
                   title=c.name))  # fmt: skip
    wide = tube(r.beam).side_mm
    for (ax, ay), (bx, by) in dict.fromkeys((a, b) for a, b, _ in r.pieces):
        d.add(Rect(ax - wide / 2, ay - wide / 2, bx - ax + wide, by - ay + wide, fill="none",
                   stroke=STEEL, title="Beams overhead"))  # fmt: skip
    side, (px, py) = tube(r.post).side_mm, r.plate
    down = {(p.x_mm, p.y_mm): p.down_kg for p in result.posts} if result else {}
    for x, y in r.posts:
        d.add(Rect(x - px / 2, y - py / 2, px, py, fill="#ffffff", stroke=INK, width=t * 0.03,
                   title="Base plate"))  # fmt: skip
        d.add(Rect(x - side / 2, y - side / 2, side, side, fill=INK, title=r.label((x, y))))
        if down:
            d.add(Text(x + side * 0.8, y - side / 2 - t * 0.7, f"{down[x, y]:.0f} kg", t * 0.8,
                       anchor="start"))  # fmt: skip
    for a, b in zip(r.xs_mm, r.xs_mm[1:], strict=False):
        d.add(Dim(a, y0, b, y0, f"{b - a:.0f}", t * 3))
    for a, b in zip(r.ys_mm, r.ys_mm[1:], strict=False):
        d.add(Dim(x0, a, x0, b, f"{b - a:.0f}", -t * 3, vertical=True))


def _elevation(d: Drawing, r: Racking, posts: Sequence[float], floor: float,
               name: str, t: float, left: float, plate: float) -> None:  # fmt: skip
    """The posts and beams seen from the side, the first post's center at ``left``."""
    post, beam = tube(r.post).side_mm, tube(r.beam).side_mm
    at = [left + v - posts[0] for v in posts]
    d.add(Line(at[0] - post * 2, floor, at[-1] + post * 2, floor, stroke=INK, width=t * 0.12))
    for z in r.levels_mm:
        d.add(Rect(at[0], floor - z, at[-1] - at[0], beam, fill="#ffffff", stroke=STEEL))
        d.add(Text(at[-1] + post * 1.2, floor - z + beam / 2, f"+{z:g}", t * 0.8, anchor="start"))
    for x in at:
        d.add(Rect(x - post / 2, floor - r.levels_mm[-1], post, r.levels_mm[-1], fill=STEEL,
                   stroke=INK))  # fmt: skip
        d.add(Rect(x - plate / 2, floor - 13, plate, 13, fill=INK, title="Base plate"))
    d.add(Text((at[0] + at[-1]) / 2, floor + t * 1.5, name, t))
