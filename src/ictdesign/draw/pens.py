"""Pen tables: the line widths a drawing set prints in, and the pen each layer's lines take.

A ``PenTable`` lists pens by name with their widths on paper, and the pen for each layer. A
``draw.sheets.SheetSet`` given one (``SheetSet.pens``) prints the lines of its views in the
pen of their layer, a layer's sublayers taking its pen and any ``labels``, ``dimensions`` or
``notes`` sublayer the pen of that kind of annotation; lines on no layer of the table, and the
sheet's own frame, title block and notes, keep their width moved to the nearest pen at or
above it. ``SheetSet.check`` reports a line whose print width is on no pen.

``PenTable.standard()`` is the table in ``data/pens.toml``: the ISO 128-2 width series, with
this library's layer pens (fine annotation, heavier for what is built), provisional until
checked against the US National CAD Standard's plotting guidelines.

>>> pens = PenTable.standard()
>>> pens.width("medium"), pens.snap(0.3), pens.for_layer("cabling/labels")
(0.35, 0.35, 0.18)
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM
from .drawing import ANNOTATIONS, SEP

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from . import Drawing
    from .transform import Transform


class PenError(ICTDesignError, ValueError):
    """A pen table that names a pen it doesn't have, or has none."""


@dataclass(frozen=True, slots=True)
class PenTable:
    """Pens by name with their widths on paper in mm, and the pen each layer takes."""

    pens: dict[str, float]
    layers: dict[str, str] = field(default_factory=dict)
    name: str = ""

    def __post_init__(self):
        if not self.pens:
            raise PenError("A pen table needs at least one pen.")
        bad = [w for w in self.pens.values() if w <= 0]
        if bad:
            raise PenError(f"A pen is {bad[0]:g} mm wide: every pen needs a width above zero.")
        for layer, pen in self.layers.items():
            if pen not in self.pens:
                raise PenError(f"Layer {layer!r} takes pen {pen!r}, which the table doesn't "
                               f"have; use one of {', '.join(self.pens)}.")  # fmt: skip

    @classmethod
    def standard(cls) -> PenTable:
        """The pens and layer pens of ``data/pens.toml``."""
        from ..data import by_slug, rows

        pens = by_slug("pens", "pen")
        names = {slug: r["name"] for slug, r in pens.items()}
        return cls({r["name"]: float(r["width_mm"]) for r in pens.values()},
                   {r["layer"]: names[r["pen"]] for r in rows("pens", "layer")},
                   "ISO 128-2 widths")  # fmt: skip

    @property
    def widths(self) -> tuple[float, ...]:
        """Every pen's width, thinnest first, once each."""
        return tuple(sorted(set(self.pens.values())))

    def width(self, pen: str) -> float:
        """The width of ``pen`` in mm."""
        try:
            return self.pens[pen]
        except KeyError:
            raise PenError(f"No pen {pen!r}; use one of {', '.join(self.pens)}.") from None

    def snap(self, width_mm: float) -> float:
        """The pen width for a line ``width_mm`` wide: the nearest pen at or above it, else
        the widest pen."""
        for w in self.widths:
            if w >= width_mm - COINCIDENT_MM:
                return w
        return self.widths[-1]

    def on_table(self, width_mm: float) -> bool:
        """Whether a print width is one of the pens'."""
        return any(abs(w - width_mm) <= COINCIDENT_MM for w in self.widths)

    def for_layer(self, layer: str) -> float | None:
        """The pen width for lines on ``layer``: its own pen, else, for an annotation sublayer
        (``cabling/labels``), that annotation's, else its parent layer's; None when the table
        has no pen for it or any layer above it."""
        parts = layer.split(SEP)
        while parts:
            name = SEP.join(parts)
            if name in self.layers:
                return self.pens[self.layers[name]]
            if parts[-1] in ANNOTATIONS and parts[-1] in self.layers:
                return self.pens[self.layers[parts[-1]]]
            parts.pop()
        return None


def repen(
    items: Iterable[Any],
    drawing: Drawing,
    table: PenTable,
    by_layer: bool = True,
    t: Transform | None = None,
    layer: str = "0",
) -> list:
    """``items`` (of ``drawing``, which resolves their styles and layers) with every stroked
    line's width set to a pen of ``table``: its layer's pen with ``by_layer``, else, or where the
    table has no pen for its layer, the nearest pen at or above its width. Widths are print
    widths: a shape in a scaled group gets the width that prints at the pen's."""
    from dataclasses import replace

    from .shapes import Arc, Circle, Curve, Group, Line, Polygon, Polyline, Rect
    from .transform import IDENTITY

    t = IDENTITY if t is None else t
    out: list = []
    for it in items:
        if drawing.layer_of(it, layer).split("/")[0] == "static":  # artwork: drawn as it came
            out.append(it)
            continue
        if isinstance(it, Group):
            inner = repen(it.items, drawing, table, by_layer, t @ it.transform,
                          drawing.layer_of(it, layer))  # fmt: skip
            out.append(replace(it, items=tuple(inner)))
            continue
        if not isinstance(it, (Line, Polyline, Rect, Polygon, Circle, Arc, Curve)):
            out.append(it)
            continue
        s = drawing.style(it)
        k = t.scale_factor
        if s.stroke is None or k <= 0:
            out.append(it)
            continue
        w = (s.width if s.width is not None else drawing.stroke) * k
        pen = table.for_layer(drawing.layer_of(it, layer)) if by_layer else None
        target = pen if pen is not None else table.snap(w)
        out.append(it if abs(target - w) <= COINCIDENT_MM else replace(it, width=target / k))
    return out
