"""Reference marks on a sheet's views: section cuts, detail callouts and elevation markers
that point to the view they refer to, and north arrows.

A ``Reference`` is placed on a ``draw.sheets.View`` in the view drawing's own units, and names
the view it refers to by that view's ``ref``. The sheet set resolves it when it draws the
sheet: the mark's bubble reads the target's view number over the number of the sheet it is on
(``3`` over ``T-301``), and links to that sheet, so the bubble is never typed and can't go stale
when a view moves to another sheet. ``SheetSet.check()`` reports a mark whose target is not in
the set.

Three kinds, as US construction drawings draw them (after the US National CAD Standard's
symbols; sizes are provisional until checked against it, #490):

* ``"section"``: a cut line from ``at`` to ``to``, heavy and dashed, with a bubble at each end
  and an arrow on each bubble pointing the way the section looks (``side``: to the
  ``"left"`` or ``"right"`` of the line from ``at`` to ``to``, as seen on the page).
* ``"detail"``: a dashed circle of ``radius`` round ``at`` (the area enlarged) with a leader to
  a bubble outside it.
* ``"elevation"``: a bubble at ``at`` with an arrow pointing the way the elevation looks
  (``look_deg``).

Marks are drawn at paper size, whatever the view's scale, on the ``notes`` layer.
``north_arrow`` draws the north arrow a plan view shows (``View.north_deg``).

>>> r = Reference("section", "S1", at=(0, 0), to=(4000, 0))
>>> r.kind, r.target, r.side
('section', 'S1', 'right')
"""

import math
from dataclasses import dataclass
from typing import Literal

from ..errors import ICTDesignError
from .drawing import INK, PAPER
from .shapes import Circle, Group, Line, Meta, Polygon, Text

Point = tuple[float, float]

ReferenceKind = Literal["section", "detail", "elevation"]
KINDS = ("section", "detail", "elevation")

BUBBLE_MM = 4.5  # bubble radius on paper, as the view title's
CUT_MM = 0.7  # section cut line width on paper
LAYER = "notes"


class MarkError(ICTDesignError, ValueError):
    """A reference mark that can't be drawn as asked: an unknown kind, a cut of no length."""


@dataclass(frozen=True, slots=True)
class Reference:
    """A mark on a view that refers to another view of the set, by that view's ``ref``.

    ``at`` (and ``to`` for a section) are in the view drawing's units. ``side`` is the way a
    section looks, to the left or right of ``at`` to ``to`` as seen on the page; ``look_deg``
    the way an elevation marker looks, counterclockwise from the page's right; ``radius`` the
    detail boundary's radius in drawing units, and ``bubble_deg`` the direction from ``at`` to
    a detail's bubble. ``title`` is the mark's hover text."""

    kind: ReferenceKind
    target: str
    at: Point
    to: Point | None = None
    side: Literal["left", "right"] = "right"
    look_deg: float = 90.0
    radius: float = 0.0
    bubble_deg: float = 45.0
    title: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise MarkError(f"No reference kind {self.kind!r}; use one of {', '.join(KINDS)}.")
        if not self.target:
            raise MarkError("A reference needs the ref of the view it points to (target).")
        if self.kind == "section":
            if self.to is None:
                raise MarkError("A section mark needs both ends of its cut: at and to.")
            if math.dist(self.at, self.to) == 0:
                raise MarkError("A section cut has no length: at and to are the same point.")
        if self.kind == "detail" and self.radius <= 0:
            raise MarkError("A detail mark needs the radius of the area it enlarges.")
        if self.side not in ("left", "right"):
            raise MarkError(f"A section looks left or right, not {self.side!r}.")


def _dir(deg: float) -> Point:
    """A unit vector on the page (y down) for an angle counterclockwise from the right."""
    a = math.radians(deg)
    return (math.cos(a), -math.sin(a))


def bubble(x: float, y: float, number: str, sheet: str, href: str = "", title: str = "",
           look: Point | None = None, r: float = BUBBLE_MM) -> list:  # fmt: skip
    """A reference bubble centered at (x, y) on paper: the view number over the sheet number,
    split by a line, with a filled arrow on its edge pointing ``look`` (a unit vector) when
    given. Linked to ``href`` when given (``"#T-301"``)."""
    out: list = []
    if look is not None:
        lx, ly = look
        px, py = -ly, lx
        tip = (x + lx * r * 1.7, y + ly * r * 1.7)
        k = r * 0.94
        out.append(Polygon(((x + px * k, y + py * k), tip, (x - px * k, y - py * k)),
                           fill=INK, stroke=INK, width=0.25, layer=LAYER))  # fmt: skip
    out += [Circle(x, y, r, fill=PAPER, stroke=INK, width=0.35, layer=LAYER),
            Line(x - r, y, x + r, y, stroke=INK, width=0.25, layer=LAYER),
            Text(x, y - 2.1, number or "?", 2.8, color=INK, layer=LAYER),
            Text(x, y + 2.1, sheet or "?", 1.9, color=INK, layer=LAYER)]  # fmt: skip
    if href or title:
        return [Group(tuple(out), title=title, meta=Meta(kind="reference", href=href))]
    return out


def draw_reference(ref: Reference, apply, k: float, number: str, sheet: str,
                   href: str = "") -> list:  # fmt: skip
    """The shapes of ``ref`` on paper. ``apply`` maps a point of the view's drawing to the
    sheet, ``k`` is paper mm per drawing unit; ``number`` and ``sheet`` are the target's."""
    title = ref.title or f"{ref.kind.title()} {number or '?'}/{sheet or '?'}"
    if ref.kind == "elevation":
        x, y = apply(*ref.at)
        return bubble(x, y, number, sheet, href, title, _dir(ref.look_deg))
    if ref.kind == "detail":
        cx, cy = apply(*ref.at)
        rr = ref.radius * k
        ux, uy = _dir(ref.bubble_deg)
        far = rr + BUBBLE_MM * 3
        bx, by = cx + ux * far, cy + uy * far
        return [Circle(cx, cy, rr, stroke=INK, width=0.35, dash=True, layer=LAYER),
                Line(cx + ux * rr, cy + uy * rr, bx - ux * BUBBLE_MM, by - uy * BUBBLE_MM,
                     stroke=INK, width=0.25, layer=LAYER),
                *bubble(bx, by, number, sheet, href, title)]  # fmt: skip
    # section: the cut line, a tail past each end, and a bubble there looking to one side
    assert ref.to is not None
    (x0, y0), (x1, y1) = apply(*ref.at), apply(*ref.to)
    length = math.dist((x0, y0), (x1, y1))
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    # the page's y runs down, so the right of a direction (ux, uy) is (-uy, ux)
    lx, ly = (-uy, ux) if ref.side == "right" else (uy, -ux)
    tail = BUBBLE_MM * 1.6
    ax, ay = x0 - ux * tail, y0 - uy * tail
    bx, by = x1 + ux * tail, y1 + uy * tail
    out: list = [Line(x0, y0, x1, y1, stroke=INK, width=CUT_MM, dash=True, layer=LAYER),
                 Line(ax + ux * BUBBLE_MM, ay + uy * BUBBLE_MM, x0, y0, stroke=INK,
                      width=CUT_MM, layer=LAYER),
                 Line(x1, y1, bx - ux * BUBBLE_MM, by - uy * BUBBLE_MM, stroke=INK,
                      width=CUT_MM, layer=LAYER)]  # fmt: skip
    out += bubble(ax, ay, number, sheet, href, title, (lx, ly))
    out += bubble(bx, by, number, sheet, href, title, (lx, ly))
    return out


def north_arrow(x: float, y: float, north_deg: float = 0.0, size: float = 12.0) -> list:
    """A north arrow centered at (x, y) on paper, ``size`` mm tall: a circle, a half-filled
    arrow pointing north and an N past its tip. ``north_deg`` turns it counterclockwise from
    straight up the page, as a plan drawn with north off the page's top needs."""
    r = size / 2
    ux, uy = _dir(90.0 + north_deg)
    px, py = -uy, ux
    tip = (x + ux * r * 0.95, y + uy * r * 0.95)
    tail = (x - ux * r * 0.7, y - uy * r * 0.7)
    left = (x + px * r * 0.42 - ux * r * 0.7, y + py * r * 0.42 - uy * r * 0.7)
    right = (x - px * r * 0.42 - ux * r * 0.7, y - py * r * 0.42 - uy * r * 0.7)
    n = (x + ux * (r + 3.2), y + uy * (r + 3.2) + 1.2)
    return [Group((Circle(x, y, r, stroke=INK, width=0.25, layer=LAYER),
                   Polygon((tip, left, tail), fill=INK, stroke=INK, width=0.25, layer=LAYER),
                   Polygon((tip, tail, right), fill=PAPER, stroke=INK, width=0.25,
                           layer=LAYER),
                   Text(*n, "N", 3.2, color=INK, layer=LAYER)),
                  title="North", meta=Meta(kind="north-arrow"))]  # fmt: skip
