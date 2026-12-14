"""Labels set along lines (#540 step 4), as QGIS curved labels are.

``text_along(points, text, size)`` sets a label letter by letter along a line, each letter
turned to the line's direction where it stands, so a label follows a cable route round its
bends. It gives a ``Group`` of plain ``Text`` shapes, so every output (DXF too) draws it, and
a style gives it a color and halo as it gives any label.

>>> from ictdesign.draw import Drawing
>>> g = text_along([(0, 0), (40, 0), (40, 30)], "FIBER", 4)
>>> [t.text for t in g.items]
['F', 'I', 'B', 'E', 'R']
>>> [round(t.rotate) for t in g.items]  # the R, across the corner, starts to turn down
[0, 0, 0, 0, 339]
"""

import math
from collections.abc import Sequence
from dataclasses import replace

from ..errors import ICTDesignError
from ..geometry.plan import line_length, offset_curve, point_along
from .shapes import Group, Meta, Style, Text
from .text import text_width

__all__ = ["ALIGNS", "LabelError", "scale_label", "text_along"]

ALIGNS = ("start", "middle", "end")


class LabelError(ICTDesignError):
    """A label that can't be set as asked: on a line too short for it, or with a bad value."""


def text_along(points: Sequence[tuple[float, float]], text: str, size: float, *,
               align: str = "middle", start: float = 0.0, distance: float | None = None,
               upright: bool = True, color: str | None = None, style: str = "",
               layer: str = "0", meta: Meta | None = None) -> Group:  # fmt: skip
    """A label set along a line, a letter at a time, each turned to the line where it stands.

    Parameters
    ----------
    points
        The line's points, in order, two or more.
    text
        The label, one line of it.
    size
        The text size, in drawing units.
    align
        Where along the line: from ``start`` (``"start"``), centered on the line's middle
        moved ``start`` along (``"middle"``), or ending ``start`` before its end (``"end"``).
    start
        How far along, as ``align`` says.
    distance
        How far the letters' baseline sits off the line, to the left of its direction as the
        text reads (above a line drawn left to right); None for a fifth of ``size``, so the
        letters sit just clear of it. A negative value sets them below.
    upright
        Turn a line that runs right to left (or straight down the page) round first, so the
        label never reads upside down and reads up a vertical line, as drawings do.
    color, style, layer
        The letters' color, style and layer, as a ``Text``'s.
    meta
        The group's meta.

    Returns
    -------
    Group
        The letters, one ``Text`` each (spaces take their room but draw nothing).

    Raises
    ------
    LabelError
        If the line is shorter than the label, or ``align`` isn't one of ``ALIGNS``.

    Examples
    --------
    >>> g = text_along([(0, 0), (0, 50)], "UP", 5)  # a line down the page reads up it
    >>> [round(t.rotate) for t in g.items]
    [90, 90]
    """
    if align not in ALIGNS:
        raise LabelError(f"align is one of {', '.join(ALIGNS)}, not {align!r}.")
    if "\n" in text:
        raise LabelError("A label along a line is one line of text.")
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        raise LabelError("A label along a line needs a line of two or more points.")
    if upright:
        (_, a), (_, b) = point_along(pts, 0.0), point_along(pts, line_length(pts))
        across = math.cos(math.radians(a)) + math.cos(math.radians(b))
        down = math.sin(math.radians(a)) + math.sin(math.radians(b))
        if across < -1e-9 or (abs(across) <= 1e-9 and down > 0):
            pts = pts[::-1]  # right to left, or straight down: read it the other way, upward
    lift = size * 0.2 if distance is None else distance
    path = offset_curve(pts, lift) if lift else pts  # left of the direction: up the page
    total, need = line_length(path), text_width(text, size)
    if need > total + 1e-9:
        raise LabelError(f"The label {text!r} is {need:.4g} long; the line is only "
                         f"{total:.4g}.")  # fmt: skip
    first = {"start": start, "middle": (total - need) / 2 + start,
             "end": total - need - start}[align]  # fmt: skip
    if first < -1e-9 or first + need > total + 1e-9:
        raise LabelError(f"The label {text!r} runs off the line at start {start!r}.")
    letters = []
    run = first
    for ch in text:
        w = text_width(ch, size)
        if not ch.isspace():
            # Each letter sits on the chord across its own width, so it turns smoothly
            # round a bend.
            (x0, y0), d0 = point_along(path, run)
            (x1, y1), _ = point_along(path, run + w)
            dx, dy = x1 - x0, y1 - y0
            if math.hypot(dx, dy) < 1e-12:
                t = math.radians(d0)
                dx, dy = math.cos(t), math.sin(t)
            angle = math.degrees(math.atan2(dy, dx))
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            letters.append(Text(round(x, 9) + 0.0, round(y, 9) + 0.0, ch, size, color=color,
                                rotate=round(-angle, 9) % 360 + 0.0, layer=layer,
                                style=style, valign="baseline"))  # fmt: skip
        run += w
    return Group(tuple(letters), meta=meta or Meta())


def scale_label(style: Style, k: float) -> Style:
    """A style's label lengths ``k`` times: its halo's width, its background's padding and
    stroke width and its shadow's offsets, as a view at a scale draws them (lengths left to
    the text's size scale with it already).

    Parameters
    ----------
    style
        The style.
    k
        The scale factor.

    Returns
    -------
    Style
        The style, scaled.

    Examples
    --------
    >>> from ictdesign.draw import TextShadow
    >>> scale_label(Style(halo_width=0.4, shadow=TextShadow(dx=1.0)), 0.5).shadow.dx
    0.5
    """

    def times(v):
        return None if v is None else v * k

    out = style
    if style.halo_width is not None:
        out = replace(out, halo_width=style.halo_width * k)
    if style.background is not None:
        bg = style.background
        out = replace(out, background=replace(bg, padding=times(bg.padding), width=times(bg.width)))
    if style.shadow is not None:
        sh = style.shadow
        out = replace(out, shadow=replace(sh, dx=times(sh.dx), dy=times(sh.dy)))
    return out
