"""Blocks to lay a sheet out with: tables, charts, paragraphs and whole drawings, each with its
measured size, placed in rows with a gap between them, so no two touch.

A sheet's body is a list of rows, each a list of blocks drawn left to right; ``compose`` stacks
the rows top to bottom, ``GAP_MM`` apart, and frames the drawing around them.

>>> from ictdesign.draw.sheets import Column, Table
>>> t = table(Table("T", [Column("A", 20)], [("1",)], size=3.6))
>>> p = paragraph("Two words.", 40)
>>> d = compose([[t, p]], "Demo")
>>> d.view[2] == t.width + GAP_MM + p.width
True
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..draw import Drawing, Group, Text, translate, wrap
from ..draw.drawing import INK, MUTED, Layer
from ..draw.transform import scale as scaled

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.chart import BarChart, LineChart
    from ..draw.sheets import Table


#: Declared first on every composed drawing: "data" isn't a standard layer, so undeclared it
#: would stack after "labels" and hide the labels on it in the SVG and PDF.
DATA_LAYERS: dict[str, Layer] = {"data": Layer(3, label="Data")}

GAP_MM = 8.0
FONT_MM = 3.6
LINE = 1.35  # line pitch, in text sizes


@dataclass
class Block:
    """Something with a measured width and height that draws itself at a top-left corner."""

    width: float
    height: float
    parts: Callable[[float, float], list]  # (x, y) -> the shapes
    layers: dict[str, Layer] = field(default_factory=dict)
    styles: dict = field(default_factory=dict)

    def draw(self, x: float, y: float) -> list:
        return list(self.parts(x, y))


def table(t: "Table") -> Block:
    """A ``draw.sheets.Table``."""
    return Block(t.width, t.height(), t.draw)


def chart(c: "BarChart | LineChart") -> Block:
    """A ``draw.chart`` chart."""
    return Block(c.width_mm, c.height_mm, lambda x, y: [c.group(x, y)], c.layers())


def drawing(d: Drawing, scale: float = 1.0) -> Block:
    """A whole drawing, placed by its view and drawn at ``scale``."""
    vx, vy, vw, vh = d.view

    def parts(x, y):
        t = translate(x - vx * scale, y - vy * scale)
        if scale != 1.0:
            t = t @ scaled(scale, scale)
        return [Group(tuple(d.items), t, title=d.title)]

    return Block(vw * scale, vh * scale, parts, dict(d.layers), dict(d.styles))


def paragraph(text: str, width: float, size: float = FONT_MM, *, heading: str = "",
              color: str = INK) -> Block:  # fmt: skip
    """Text wrapped to ``width``, under an optional bold heading."""
    lines = wrap(text, size, width) if text else []
    head = 1 if heading else 0
    height = (len(lines) + head) * size * LINE

    def parts(x, y):
        out: list = []
        row = 0
        if heading:
            out.append(Text(x, y, heading, size, color=INK, anchor="start", valign="top",
                            layer="notes"))  # fmt: skip
            row = 1
        for i, line in enumerate(lines):
            out.append(Text(x, y + (i + row) * size * LINE, line, size, color=color,
                            anchor="start", valign="top", layer="notes"))  # fmt: skip
        return out

    return Block(width, height, parts)


def caption(text: str, width: float, size: float = FONT_MM * 0.85) -> Block:
    """A muted caption."""
    return paragraph(text, width, size, color=MUTED)


def column(blocks: list[Block], gap: float = GAP_MM / 2) -> Block:
    """Blocks stacked top to bottom as one block."""
    width = max(b.width for b in blocks)
    height = sum(b.height for b in blocks) + gap * (len(blocks) - 1)
    layers: dict[str, Layer] = {}
    styles: dict = {}
    for b in blocks:
        layers |= b.layers
        styles |= b.styles

    def parts(x, y):
        out: list = []
        for b in blocks:
            out += b.draw(x, y)
            y += b.height + gap
        return out

    return Block(width, height, parts, layers, styles)


def compose(rows: list[list[Block]], title: str, *, gap: float = GAP_MM,
            font: float = FONT_MM) -> Drawing:  # fmt: skip
    """The rows of blocks on one drawing: each row left to right, the rows top to bottom,
    ``gap`` apart. Layer "data" stacks under the standard annotation layers."""
    width = max(sum(b.width for b in r) + gap * (len(r) - 1) for r in rows)
    height = sum(max(b.height for b in r) for r in rows) + gap * (len(rows) - 1)
    layers: dict[str, Layer] = dict(DATA_LAYERS)
    styles: dict = {}
    for r in rows:
        for b in r:
            layers |= b.layers
            styles |= b.styles
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=font, layers=layers,
                styles=styles, title=title)  # fmt: skip
    y = 0.0
    for r in rows:
        x = 0.0
        for b in r:
            d.add(*b.draw(x, y))
            x += b.width + gap
        y += max(b.height for b in r) + gap
    return d
