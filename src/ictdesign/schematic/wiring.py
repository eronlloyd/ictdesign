"""Terminal strips and point-to-point wiring, for the wiring diagrams of security, A/V and
control panels: where each conductor lands, by terminal number, in its color and gauge.

* ``TerminalStrip``: a column of numbered terminals under the strip's name, each with what it
  is for (``+12V``, ``LOCK-``, ``Z1``), and anchors at each landing: ``t1``, ``t2`` … on the
  strip's ``side``, and ``t1w`` / ``t1e`` on its west and east edges.
* ``Conductor``: one conductor from a landing to another, across, up or down and across again,
  drawn in its insulation color round a dark core so a white conductor still shows, and
  labeled at both ends with its color code and gauge (``RD 18``), as point-to-point diagrams
  label each end.
* ``board``: the outline of a panel or power supply board (a ``Board``) round its strips,
  named in its top left corner, under them.

Colors are IEC 60757 letter codes, in ``data/conductor_colors.toml``
(``conductor_colors()``); gauges are AWG.

>>> from ictdesign.schematic import Schematic
>>> from ictdesign.schematic.wiring import Conductor, TerminalStrip
>>> with Schematic(title="Lock power") as d:
...     psu = d.add(TerminalStrip("PS-1", ("+12V", "-12V")).anchor("nw").at((0, 0)))
...     lock = TerminalStrip("DR-101", ("LOCK+", "LOCK-"), side="west")
...     door = d.add(lock.anchor("nw").at((60, 0)))
...     _ = d.add(Conductor(psu.t1, door.t1, "RD", 18))
...     _ = d.add(Conductor(psu.t2, door.t2, "BK", 18))
>>> psu.t1, door.t1
((14.0, 6.75), (60.0, 6.75))
"""

from __future__ import annotations

import functools
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..draw.shapes import Polyline, Rect, Text
from ..draw.text import text_width
from ..precision import COINCIDENT_MM
from .elements import Box, Context, Element, Point, SchematicError, _half_up, _r

if TYPE_CHECKING:
    from .schematic import Schematic

SIDES = ("east", "west")


@functools.cache
def _colors() -> dict[str, tuple[str, str]]:
    from ..data import rows

    return {r["code"]: (r["name"], r["display"]) for r in rows("conductor_colors", "color")}


def conductor_colors() -> dict[str, str]:
    """The conductor color codes a ``Conductor`` takes, IEC 60757 letter codes, and the color
    each names.

    Returns
    -------
    dict[str, str]
        Each code and its color's name.

    Examples
    --------
    >>> conductor_colors()["RD"], conductor_colors()["GY"]
    ('red', 'gray')
    """
    return {code: name for code, (name, _) in _colors().items()}


def _display(code: str) -> tuple[str, str | None]:
    """A color code's display color and, for a striped conductor (``WH/BU``), its stripe's."""
    parts = code.upper().split("/")
    if len(parts) > 2 or any(p not in _colors() for p in parts):
        raise SchematicError(f"A conductor's color is an IEC 60757 code ({', '.join(_colors())})"
                             f" or two of them for a stripe (WH/BU), not {code!r}.")  # fmt: skip
    base = _colors()[parts[0]][1]
    return base, (_colors()[parts[1]][1] if len(parts) == 2 else None)


class TerminalStrip(Element):
    """A terminal strip: ``terminals`` numbered from ``first`` under the strip's ``name``.

    ``terminals`` is a count, or what each terminal is for (``("+12V", "GND", "LOCK+")``),
    written beside its number. Conductors land on ``side``, ``"east"`` or ``"west"``: anchors
    ``t1``, ``t2`` … (by terminal number) are there, and ``t1e`` and ``t1w`` on each edge.
    ``pitch_mm`` is the distance between terminals (default 1.8 times the text size).

    Anchors also: ``center``, ``north``, ``south``, ``east``, ``west`` and the corners.
    """

    kind = "terminal-strip"
    default_layer = "equipment"
    rotates = False
    obstacle = True
    legend_text = "Terminal strip"

    def __init__(
        self,
        name: str = "TB-1",
        terminals: int | Sequence[str] = 4,
        *,
        first: int = 1,
        side: str = "east",
        pitch_mm: float | None = None,
        label: str = "",
        **kw: Any,
    ):
        if isinstance(terminals, int):
            if terminals < 1:
                raise SchematicError("A terminal strip has one terminal or more.")
            uses: tuple[str, ...] = ("",) * terminals
        else:
            uses = tuple(str(t) for t in terminals)
            if not uses:
                raise SchematicError("A terminal strip has one terminal or more.")
        if side not in SIDES:
            raise SchematicError(f"A strip's side is east or west, not {side!r}.")
        if first < 0:
            raise SchematicError(f"Terminals are numbered from 0 or more, not {first!r}.")
        super().__init__(label, **kw)
        self.name, self.uses, self.first, self.side = name, uses, first, side
        self.pitch_mm = pitch_mm
        self.data.setdefault("terminals", len(uses))

    def legend(self) -> tuple[str, Element] | None:
        return self.legend_text, TerminalStrip("TB", 2)

    @property
    def numbers(self) -> range:
        """The strip's terminal numbers."""
        return range(self.first, self.first + len(self.uses))

    def terminal(self, number: int, side: str | None = None) -> Point:
        """Where a conductor lands on terminal ``number``: on the strip's side, or on
        ``side``. The strip must be placed first."""
        if number not in self.numbers:
            raise SchematicError(f"{self.name} has terminals {self.first} to "
                                 f"{self.numbers[-1]}, not {number}.")  # fmt: skip
        edge = side or self.side
        if edge not in SIDES:
            raise SchematicError(f"A landing is on the east or west side, not {edge!r}.")
        return self.anchors[f"t{number}{edge[0]}"]

    def _geometry(self, ctx: Context) -> tuple[float, float, float, float]:
        """The number column's width, the strip's width, the header's height and the pitch."""
        size = ctx.font_mm
        pitch = self.pitch_mm or _half_up(size * 1.8)
        num_w = _half_up(max(text_width(str(n), size) for n in self.numbers) + 2.0)
        use_w = max((text_width(u, size) for u in self.uses), default=0.0)
        name_w = text_width(self.name, size)
        w = max(_half_up(num_w + use_w + 3.0 if use_w else num_w), _half_up(name_w + 3.0))
        return num_w, w, pitch, pitch

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        num_w, w, head, pitch = self._geometry(ctx)
        h = head + pitch * len(self.uses)
        shapes: list = [Rect(0, 0, w, h, style="box"), Rect(0, 0, w, head, style="box")]
        anchors: dict[str, Point] = {
            "center": (w / 2, h / 2), "north": (w / 2, 0.0), "south": (w / 2, h),
            "east": (w, h / 2), "west": (0.0, h / 2), "nw": (0.0, 0.0), "ne": (w, 0.0),
            "sw": (0.0, h), "se": (w, h),
        }  # fmt: skip
        for i, n in enumerate(self.numbers):
            top = head + i * pitch
            shapes.append(Rect(0, top, num_w, pitch, style="port"))
            if i:
                shapes.append(Polyline(((num_w, top), (w, top)), style="rail"))
            y = top + pitch / 2
            anchors[f"t{n}w"], anchors[f"t{n}e"] = (0.0, y), (w, y)
            anchors[f"t{n}"] = anchors[f"t{n}{self.side[0]}"]
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        num_w, w, head, pitch = self._geometry(ctx)
        x0, y0 = anchors["nw"]
        size, layer = ctx.font_mm, self._label_layer()
        out = [Text(_r(x0 + w / 2), _r(y0 + head / 2), self.name, size, layer=layer,
                    style="text")]  # fmt: skip
        for i, (n, use) in enumerate(zip(self.numbers, self.uses, strict=True)):
            y = _r(y0 + head + (i + 0.5) * pitch)
            out.append(Text(_r(x0 + num_w / 2), y, str(n), size, layer=layer, style="text"))
            if use:
                out.append(Text(_r(x0 + num_w + 1.5), y, use, size, anchor="start", layer=layer,
                                style="text"))  # fmt: skip
        return out


class Conductor(Element):
    """One conductor from landing ``a`` to landing ``b`` (points, such as a strip's ``t1``):
    across from ``a``, up or down at ``via_x`` (half way by default), and across to ``b``.

    ``color`` is an IEC 60757 code, or two for a striped conductor (``"WH/BU"``, white with a
    blue stripe); ``gauge_awg`` its size. Both are written at each end (``RD 18``) and go into
    the conductor's ``Meta``. Anchors: ``start``, ``end`` and ``center``.
    """

    kind = "conductor"
    default_layer = "cabling"
    rotates = False
    ends = ("start", "end")

    def __init__(
        self,
        a: Point,
        b: Point,
        color: str = "BK",
        gauge_awg: int = 18,
        *,
        via_x: float | None = None,
        label: str = "",
        **kw: Any,
    ):
        self.base, self.stripe = _display(color)
        if gauge_awg <= 0:
            raise SchematicError(f"A conductor's gauge is a positive AWG size, not {gauge_awg!r}.")
        super().__init__(label, color=color.upper(), gauge_awg=gauge_awg, **kw)
        (ax, ay), (bx, by) = a, b
        x = (ax + bx) / 2 if via_x is None else float(via_x)
        pts = [(float(ax), float(ay)), (x, float(ay)), (x, float(by)), (float(bx), float(by))]
        level = abs(ay - by) < COINCIDENT_MM  # level landings: one straight run
        self.points = [pts[0], pts[-1]] if level else pts
        self.color, self.gauge_awg = color.upper(), gauge_awg
        self.at(self.points[0])

    def legend(self) -> tuple[str, Element] | None:
        return None  # each conductor is labeled at its ends

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        x0, y0 = self.points[0]
        rel = tuple((_r(x - x0), _r(y - y0)) for x, y in self.points)
        shapes: list = [Polyline(rel, stroke="#1a1a1a", width=0.7, style="wire"),
                        Polyline(rel, stroke=self.base, width=0.45, style="wire")]  # fmt: skip
        if self.stripe:
            shapes.append(Polyline(rel, stroke=self.stripe, width=0.45, dash=True, style="wire"))
        mid = len(rel) // 2
        (ax, ay), (bx, by) = rel[mid - 1], rel[mid]
        return shapes, {"start": rel[0], "end": rel[-1], "center": ((ax + bx) / 2, (ay + by) / 2)}

    def _bounds(self, group, texts, ctx: Context, anchors: dict[str, Point]):
        xs, ys = [p[0] for p in self.points], [p[1] for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        size, layer = ctx.font_mm * 0.8, self._label_layer()
        tag = f"{self.color} {self.gauge_awg}"
        out = []
        for end, nxt in ((self.points[0], self.points[1]), (self.points[-1], self.points[-2])):
            (x, y), (nx, _) = end, nxt
            away = 1.0 if nx >= x else -1.0  # on the run by its landing, clear of a board's edge
            out.append(Text(_r(x + away * 5.0), _r(y - size * 0.7), tag, size,
                            anchor="start" if away > 0 else "end", layer=layer,
                            style="label"))  # fmt: skip
        return out


class Board(Box):
    """The outline of a panel or power supply board, ``name`` in its top left corner: a
    rounded, dashed frame that routes may cross. ``board`` draws one round strips already
    placed."""

    kind = "board"
    default_layer = "equipment"
    obstacle = False
    moves = False

    def __init__(self, name: str = "", w_mm: float = 40.0, h_mm: float = 30.0, **kw: Any):
        super().__init__("", w_mm, h_mm, **kw)
        self.name = name

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        _, anchors = super().local(ctx, length_mm)
        w, h = self.size(ctx)
        return [Rect(0, 0, w, h, rx=1.0, style="room")], anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        x, y = anchors["nw"]
        return [Text(_r(x + 1.5), _r(y + ctx.font_mm), self.name, ctx.font_mm, anchor="start",
                     layer=self._label_layer(), style="caption")]  # fmt: skip


def board(d: Schematic, name: str, elements: Sequence[Element], *, pad_mm: float = 4.0) -> Board:
    """Draw a board named ``name`` round ``elements`` already placed in ``d`` (its terminal
    strips), ``pad_mm`` clear of them with room above for the name, under them in drawing
    order. The chain carries on from where it was.

    Parameters
    ----------
    d
        The schematic.
    name
        The board's name, such as ``ACP-1`` or ``PS-1``.
    elements
        What it holds, placed.
    pad_mm
        The clearance round them.

    Returns
    -------
    Board
        The board, placed.
    """
    if not elements or any(e.placed is None for e in elements):
        raise SchematicError("A board goes round one placed element or more; add them first.")
    points = [p for e in elements for p in e.anchors.values()]
    x0 = min(p[0] for p in points) - pad_mm
    y0 = min(p[1] for p in points) - pad_mm - d.ctx.font_mm * 1.6  # room for the name
    x1 = max(p[0] for p in points) + pad_mm
    y1 = max(p[1] for p in points) + pad_mm
    here, theta = d.here, d.theta
    first = min(d.elements.index(e) for e in elements)
    frame = Board(name, _r(x1 - x0), _r(y1 - y0))
    d.add(frame.right().anchor("nw").at((x0, y0)))
    d.elements.insert(first, d.elements.pop())
    d.here, d.theta = here, theta
    return frame
