"""A microtrench cut across, from ``microtrench.calculate``: the pavement and the soil beside it,
the cap, fill and bedding in it, and the microducts at the bottom at their true size; then each
product again beside the trench, enlarged, with its microducts numbered and the cables in them.

>>> from ictdesign.pathways import microtrench as mt
>>> from ictdesign.pathways.microducts import MicroCable, Product
>>> product = Product.make("fp", 7, microduct="8.5-6")
>>> trench = mt.calculate(mt.TrenchInput(38, 305, (product,),
...                                      cables=(MicroCable(1, 1, 4.0, "Feeder"),)))
>>> trench_section(trench).title
'Cross-section of the microtrench, with each product enlarged'
>>> [(k.letter, k.line.cable.name) for k in trench_key(trench)]
[('A', 'Feeder')]
"""

from __future__ import annotations

import math
import string
from collections.abc import Iterator

from ..draw import (
    Circle,
    Dim,
    Drawing,
    Earth,
    Hatch,
    Layer,
    Line,
    Polygon,
    Rect,
    Ring,
    Style,
    Text,
    circle_hull,
)
from ..draw.graph import PALETTE
from ..geometry.packing import CircleContainer, pack
from ..precision import EPS
from ..units import mm_to_in
from .ductbank_views import _buried_layers, _length, _unit
from .fill_views import KeyEntry
from .microducts import HYBRID_CONDUIT_MM, MICRODUCTS, MicroCable, Product
from .microtrench import Placed, TrenchResult
from .tube_shapes import places

__all__ = ["trench_key", "trench_section"]

_PAVEMENT, _CAP, _FILL, _BED = "#4a4a48", "#1f1f1e", "#b9b7ad", "#e6d6a8"
_SHEATH, _TUBE = "#eb6834", "#2a78d6"
_CABLE_COLORS = (2, 3, 4, 6, 5, 7)  # in the palette: its first two are the tubes and the sheath
_SHEATH_MM = 1.27  # the oversheath drawn when a product's own thickness isn't on file
_DETAIL = 0.55  # the widest product's size in the detail, as a share of the trench's depth
_NAME_LENGTH = 34  # a longer product's name is cut short over its detail

Tube = tuple[int, float, float, float, float]  # its number (0: a conduit), center, radii, in mm


def _kind(cable: MicroCable) -> tuple[object, ...]:
    return cable.cable_type, cable.od_mm, cable.fibers, cable.label


def trench_key(result: TrenchResult) -> tuple[KeyEntry, ...]:
    """The kinds of cable in the trench with the letter, style and color the section gives each.

    Parameters
    ----------
    result
        The trench, from ``microtrench.calculate``.

    Returns
    -------
    tuple[KeyEntry, ...]
        One for each kind, in input order.
    """
    out = []
    for i, line in enumerate(result.cable_lines):
        slot = _CABLE_COLORS[i % len(_CABLE_COLORS)]
        out.append(KeyEntry(string.ascii_uppercase[i % 26], f"c{slot}", PALETTE[slot], line))
    return tuple(out)


def _per_copy(product: Product) -> int:
    """The microducts in one of a product's stacked copies."""
    return product.microducts // product.count


def _tubes(product: Product) -> list[Tube]:
    """Each of a product's tubes about its middle, by number."""
    md = MICRODUCTS[product.microduct]
    outer, inner = md.od_mm / 2, md.id_mm / 2
    if product.kind in ("md", "fp"):
        return [(n, x, y, outer, inner) for n, (x, y) in places(product).items()]
    if product.kind == "hybrid" and product.spec:
        conduit, bore = (v / 2 for v in HYBRID_CONDUIT_MM)
        circles = ((conduit, 0), (conduit, 0), *((outer, 1),) * _per_copy(product))
        placed, _ = pack(CircleContainer(product.spec.od_mm / 2 - _SHEATH_MM), circles)
        ways = iter(range(1, _per_copy(product) + 1))
        return [(next(ways), x, y, r, inner) if tube else (0, x, y, r, bore)
                for x, y, r, tube in placed]  # fmt: skip
    row = [(n, (n - (product.ways + 1) / 2) * md.od_mm) for n in range(1, product.ways + 1)]
    return [(n, 0.0, at, outer, inner) if product.on_edge else (n, at, 0.0, outer, inner)
            for n, at in row]  # fmt: skip


def _product(product: Product, x: float, y: float, k: float) -> Iterator[Polygon | Ring]:
    """A product about (x, y), ``k`` drawing units to a millimeter: its oversheath drawn tight
    round its tubes, and the tubes."""
    tubes = _tubes(product)
    if product.kind != "md":
        spec = product.spec
        sheath = (spec.sheath_mm if spec else None) or _SHEATH_MM
        outside = circle_hull((tx, ty, r + sheath) for _, tx, ty, r, _ in tubes)
        inside = circle_hull((tx, ty, r) for _, tx, ty, r, _ in tubes)
        yield Polygon(tuple((x + a * k, y + b * k) for a, b in outside), fill=_SHEATH,
                      layer="pathways", style="sheath",
                      title=f"{product.label}: oversheath")  # fmt: skip
        yield Polygon(tuple((x + a * k, y + b * k) for a, b in inside), fill="#fcfcfb",
                      layer="pathways")  # fmt: skip
    for _, tx, ty, outer, inner in tubes:
        yield Ring(x + tx * k, y + ty * k, outer * k, inner * k, _TUBE, title=product.label,
                   layer="pathways")  # fmt: skip


def trench_section(result: TrenchResult, *, units: str = "mm") -> Drawing:
    """The trench cut across, to scale, and to its right each product enlarged.

    Parameters
    ----------
    result
        The trench, from ``microtrench.calculate``.
    units
        What the drawing and its labels are in: ``mm`` or ``in``.

    Returns
    -------
    Drawing
        The section, with x = 0 at the trench's left wall and y = 0 at the road's surface.

    Raises
    ------
    ICTDesignError
        For other units.
    """
    k = _unit(units)
    inp = result.inp
    w, d = inp.width_mm * k, inp.depth_mm * k
    side, below = max(100 * k, d * 0.4), max(50 * k, d * 0.2)
    font, stroke = max(d / 24, 10 * k), d / 300
    pad = font * 4
    grain = mm_to_in(font / k)  # the hatches' size, which doesn't follow the drawing's units

    # Each product enlarged on its own to about the same size, so a small bundle is as legible as
    # a large one; in two columns past two products.
    placed = result.placed
    columns = 1 if len(placed) <= 2 else 2
    target, gap = d * _DETAIL * (1.0 if columns == 1 else 0.7), font * 3.2
    zooms = [max(1.0, target / (max(p.width_mm, p.height_mm) * k)) for p in placed]
    cell = max(font * 13, *(p.width_mm * k * z for p, z in zip(placed, zooms, strict=True)))
    left = w + side + pad * 1.5
    corners, y, tall = [], 0.0, 0.0
    for i, (p, z) in enumerate(zip(placed, zooms, strict=True)):
        if i and i % columns == 0:
            y, tall = y + tall + gap * 1.25, 0.0
        corners.append((left + (i % columns) * (cell + pad), y))
        tall = max(tall, p.height_mm * k * z + gap * 0.75)
    wide = left + columns * cell + (columns - 1) * pad + pad + side + pad

    cover = _length(result.top_of_ducts_mm, units)
    n = len(inp.cables)
    drawing = Drawing(
        view=(-side - pad, -pad, wide, max(d + below, y + tall) + 2 * pad),
        title="Cross-section of the microtrench, with each product enlarged",
        desc=(f"A trench {_length(inp.width_mm, units)} wide and {_length(inp.depth_mm, units)} "
              f"deep with {result.pathways} pathways, the top one {cover} below the surface. To "
              "the right, each product enlarged, with its microducts numbered"
              + (f" and {n} cable{'' if n == 1 else 's'} drawn in them." if n else ".")),
        units=units, stroke=stroke, font=font,
        layers=_buried_layers(cap=Layer(250, label="Pavement and cap"),
                              fill=Layer(9, label="Backfill"), bedding=Layer(2, label="Bedding")),
        styles={"cap": Style(hatch=Hatch(color=250)),
                "fill": Style(hatch=Hatch("ANSI31", grain * 2)),
                "bedding": Style(hatch=Hatch("AR-SAND", grain * 0.4)),
                "sheath": Style(hatch=Hatch(color=30)),
                **{entry.style: Style(fill=entry.color) for entry in trench_key(result)}},
    )  # fmt: skip
    cap, bed = inp.cap_mm * k, inp.bed_mm * k
    pavement = min(max(cap, 50 * k), d)
    drawing.add(
        Earth(-side, pavement, w + 2 * side, d + below - pavement, holes=((0, 0, w, d),),
              tile=max(d / 10, 20 * k)),
        Rect(-side, 0, side, pavement, fill=_PAVEMENT, layer="cap", style="cap"),
        Rect(w, 0, side, pavement, fill=_PAVEMENT, layer="cap", style="cap"),
    )  # fmt: skip
    if cap:
        drawing.add(Rect(0, 0, w, cap, fill=_CAP, layer="cap", style="cap"))
    drawing.add(Rect(0, cap, w, d - bed - cap, fill=_FILL, layer="fill", style="fill"))
    if bed:
        drawing.add(Rect(0, d - bed, w, bed, fill=_BED, layer="bedding", style="bedding"))
    drawing.add(Line(-side, 0, w + side, 0, width=stroke * 2.5, layer="spaces"),
                Rect(0, 0, w, d, stroke="#0b0b0b", layer="spaces"),
                Text(-side, -font * 0.8, "FINISHED GRADE", font * 0.8, anchor="start",
                     layer="labels"),
                Text(left, -font * 0.8, "DETAIL, ENLARGED", font * 0.8, anchor="start",
                     layer="labels"))  # fmt: skip

    kinds = zip(result.cable_lines, trench_key(result), strict=True)
    cables = {_kind(line.cable): entry.style for line, entry in kinds}
    fills = {(f.product, f.way): f for f in result.microduct_fills}

    def contents(number: int, copy: int, p: Placed, x: float, y: float, scale: float,
                 numbered: bool) -> Iterator[Circle | Text]:  # fmt: skip
        """The cables in a product drawn about (x, y), and its microducts' numbers."""
        for n, tx, ty, _, inner in _tubes(p.product):
            if not n:
                continue  # a hybrid's conduits aren't microducts
            way = copy * _per_copy(p.product) + n
            fill = fills[number, way]
            if fill.cable:
                yield Circle(x + tx * scale, y + ty * scale, fill.cable.od_mm / 2 * scale,
                             layer="cabling", style=cables[_kind(fill.cable)],
                             title=f"Microduct {way}: {fill.cable.name} "
                             f"({fill.status})")  # fmt: skip
            if numbered:
                yield Text(x + tx * scale, y + ty * scale, str(way), inner * scale * 0.9,
                           color="#0b0b0b", layer="labels")  # fmt: skip

    copies = [(i, copy) for i, p in enumerate(inp.products, 1) for copy in range(p.count)]
    for (number, copy), p, z, (x, y) in zip(copies, placed, zooms, corners, strict=True):
        px, py = p.x_mm * k, p.y_mm * k
        drawing.add(*_product(p.product, px, py, k))
        drawing.add(*contents(number, copy, p, px, py, k, numbered=False))
        label = p.product.label
        name = label if len(label) <= _NAME_LENGTH else label[: _NAME_LENGTH - 1] + "…"
        again = f" ({copy + 1})" if p.product.count > 1 else ""
        drawing.add(Text(x, y + font * 0.9, f"{number} · {name}{again} · {z:.0f}×", font * 0.7,
                         color="#5f5e5a", anchor="start", layer="labels"))  # fmt: skip
        wide, tall = p.width_mm * k * z / 2, p.height_mm * k * z / 2
        mx, my = x + wide, y + gap * 0.75 + tall
        drawing.add(*_product(p.product, mx, my, k * z))
        if p.product.kind != "md":  # the published size, which the trench has to take
            drawing.add(Polygon(_nominal(mx, my, wide, tall), stroke=_SHEATH, width=stroke,
                                dash=True, layer="pathways",
                                title="Published outside size"))  # fmt: skip
        drawing.add(*contents(number, copy, p, mx, my, k * z, numbered=True))
    out = font * 2.2
    drawing.add(Dim(0, 0, w, 0, _length(inp.width_mm, units), offset=out),
                Dim(w, 0, w, d, _length(inp.depth_mm, units), offset=out + side, vertical=True),
                Dim(0, 0, 0, result.top_of_ducts_mm * k, f"{cover} cover", offset=-out - side,
                    vertical=True))  # fmt: skip
    return drawing


def _nominal(x: float, y: float, wide: float, tall: float) -> tuple[tuple[float, float], ...]:
    """The outline of a product's published size: a circle, or a slot round at both ends."""
    r, apart = min(wide, tall), abs(wide - tall)
    if math.isclose(wide, tall, abs_tol=EPS):
        return circle_hull([(x, y, r)])
    ends = [(x - apart, y, r), (x + apart, y, r)] if wide > tall else \
        [(x, y - apart, r), (x, y + apart, r)]  # fmt: skip
    return circle_hull(ends)
