"""Drawings of blown fiber: a tube cable cut across, and the paths of a network from end to end.

>>> from ictdesign.pathways.microducts import Product
>>> d = section(Product.make("fp", 7, microduct="8.5-6", jacket="plenum"))
>>> d.title
'Plenum tube cable, 7-way 8.5/6 mm'
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..cabling.cables import FillError
from ..draw import Circle, Drawing, Line, Polygon, Style, Text
from ..draw.text import text_width
from ..precision import fmt
from .blown_fiber import Network, Path, _in, paths
from .microducts import JACKETS, MICRODUCTS, Product
from .tube_shapes import outline, places, tube_look

__all__ = ["section", "sections", "diagram"]

CABLE_COLORS = ("#1f6f8b", "#c2417f", "#e67700", "#6741d9", "#2b8a3e", "#c92a2a")


def section(product: Product, *, cables: dict[int, float] | None = None) -> Drawing:
    """A tube cable cut across, to scale: its oversheath, tight round its microducts, and each of
    those with its number, in its color and at its place in the bundle (``tube_shapes``). A dashed
    circle is the outside diameter the maker gives, which a tray or a conduit has to take.

    Parameters
    ----------
    product
        The tube cable: a round or flat bundle, or a single microduct.
    cables
        The cables blown in: a microduct's number and the cable's outside diameter in mm.

    Returns
    -------
    Drawing
        The drawing.
    """
    return _sections([product], cables or {}, columns=1, title=product.label)


def sections(products: Sequence[Product], *, columns: int = 4) -> Drawing:
    """Several tube cables cut across, side by side at one scale.

    Parameters
    ----------
    products
        The tube cables: round or flat bundles, or single microducts.
    columns
        How many go in a row.

    Returns
    -------
    Drawing
        The drawing.
    """
    if not products or columns < 1:
        raise FillError("Give at least one tube cable, and at least one column.")
    return _sections(products, {}, columns=columns, title="Tube cables at one scale")


def _sections(
    products: Sequence[Product], cables: dict[int, float], *, columns: int, title: str
) -> Drawing:
    lines = [outline(p) for p in products]  # refuses a kind with no section
    most = max(p.size_mm[0] for p in products)
    d = Drawing(title=title)
    d.styles.update({
        "jacket": Style(stroke="#343a40", width=most * 0.004, layer="tube/jacket"),
        "inside": Style(stroke="#343a40", fill="#ffffff", width=most * 0.002,
                        layer="tube/jacket"),
        "across": Style(stroke="#868e96", width=most * 0.003, dash=True, layer="tube/jacket"),
        "tube": Style(stroke="#343a40", width=most * 0.004, layer="tube/microducts"),
        "stripe": Style(stroke="#343a40", width=most * 0.001, layer="tube/microducts"),
        "bore": Style(stroke="#343a40", fill="#ffffff", width=most * 0.004,
                      layer="tube/microducts"),
        "cable": Style(stroke="#1f6f8b", fill="#1f6f8b", width=most * 0.002, layer="tube/cables"),
        "note": Style(color="#343a40", layer="tube/labels"),
    })  # fmt: skip
    text = max(most * 0.05, 1.0)
    alone = len(products) == 1
    y = 0.0
    cuts: list[tuple[Product, float, float]] = []
    for start in range(0, len(products), columns):
        row = products[start : start + columns]
        tall = max(p.size_mm[0] for p in row)
        for i, product in enumerate(row):
            if product.kind != "md":
                x = i * most * 1.25
                sheath = tube_look(product)[0]
                inner = outline(product, inside=True)
                d.add(Polygon(_moved(lines[start + i], x, y), fill=sheath, style="jacket"))
                d.add(Polygon(_moved(inner, x, y), style="inside"))
                if product.kind == "fp":
                    d.add(Circle(x, y, product.size_mm[0] / 2, style="across"))
            cuts.append((product, i * most * 1.25, y))
            jacket = "" if alone or product.jacket == "hdpe" else JACKETS[product.jacket]
            ways = f"{product.ways}-way " if product.ways > 1 else ""
            tubes = ways + MICRODUCTS[product.microduct].label
            words = (product.label,) if alone else (tubes, jacket)
            across = f"{fmt(product.size_mm[0], 'mm')} across"
            for n, line in enumerate((*filter(None, words), across)):
                at_y = y + tall / 2 + text * (1.8 + 1.6 * n)
                d.add(Text(i * most * 1.25, at_y, line, text, style="note"))
        below = products[start + columns : start + 2 * columns]
        if below:
            y += tall / 2 + text * 8 + max(p.size_mm[0] for p in below) / 2
    for product, x, at in cuts:  # after every jacket, whose layer has to lie under theirs
        _cut(d, product, cables, x, at)
    d.fit(margin=most * 0.08)
    return d


def _moved(
    line: Sequence[tuple[float, float]], dx: float, dy: float
) -> tuple[tuple[float, float], ...]:
    return tuple((x + dx, y + dy) for x, y in line)


def _cut(d: Drawing, product: Product, cables: dict[int, float], cx: float, cy: float) -> None:
    size = MICRODUCTS[product.microduct]
    for n, (dx, dy) in places(product).items():
        x, y = cx + dx, cy + dy
        color, stripe = tube_look(product, n)
        d.add(Circle(x, y, size.od_mm / 2, fill=color, style="tube"))
        if stripe:
            fill = "#212529" if color.lower() == "#ffffff" else "#ffffff"
            d.add(*(Polygon(_moved(s, x, y), fill=fill, style="stripe")
                    for s in _stripes(size.od_mm / 2)))  # fmt: skip
        d.add(Circle(x, y, size.id_mm / 2, style="bore"))
        held = cables.get(n)
        if held:
            d.add(Circle(x, y + (size.id_mm - held) / 2, held / 2, style="cable"))
        else:
            d.add(Text(x, y, str(n), size.id_mm * 0.45, style="note"))


def _stripes(r: float) -> list[tuple[tuple[float, float], ...]]:
    """Three bars across a tube's wall, a third of a turn apart."""
    out = []
    for turn in (90, 210, 330):
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        out.append(tuple((c * u - s * v, s * u + c * v)
                         for u, v in ((0.0, -r / 9), (r * 0.99, -r / 9), (r * 0.99, r / 9),
                                      (0.0, r / 9))))  # fmt: skip
    return out


def diagram(network: Network, *, spare: bool = True) -> Drawing:
    """The paths of a network, a line for each from end to end: the places it passes, the microduct
    it takes between them with its length, and the cable blown through it. Not to scale.

    Parameters
    ----------
    network
        The network.
    spare
        Whether to draw the empty paths too, dashed.

    Returns
    -------
    Drawing
        The drawing.
    """
    d = Drawing(title="Blown fiber paths")
    d.styles.update({
        "place": Style(stroke="#343a40", fill="#ffffff", width=3.0, layer="blown/places"),
        "end": Style(stroke="#343a40", fill="#343a40", width=3.0, layer="blown/places"),
        "spare": Style(stroke="#868e96", width=3.0, dash=True, layer="blown/spares"),
        "note": Style(color="#343a40", layer="blown/labels"),
        "small": Style(color="#495057", layer="blown/labels"),
    })  # fmt: skip
    tubes = {t.name: t for t in network.tubes}
    shown = [p for p in paths(network) if spare or _in(network, p)]
    column = _columns(shown)
    names = [f"{n}:{w} · {fmt(tubes[n].length_m, 'm')}" for p in shown for n, w in p.ways]
    pitch = max([text_width(s, 24) for s in names] + [text_width(c, 28) for c in column]) + 90
    for place, i in column.items():
        d.add(Text(i * pitch, -70, place, 28, style="note"))
    used = 0
    for row, p in enumerate(shown):
        y = row * 90.0
        held = _in(network, p)
        style = "spare"
        if held:
            style = f"cable-{used}"
            color = CABLE_COLORS[used % len(CABLE_COLORS)]
            d.styles[style] = Style(stroke=color, width=8.0, layer="blown/cables")
            used += 1
        for (n, w), a, b in zip(p.ways, p.places, p.places[1:], strict=False):
            xa, xb = column[a] * pitch, column[b] * pitch
            d.add(Line(xa, y, xb, y, style=style, title=f"{n}:{w}"))
            d.add(Text((xa + xb) / 2, y - 26, f"{n}:{w} · {fmt(tubes[n].length_m, 'm')}", 24,
                       style="small"))  # fmt: skip
        for k, place in enumerate(p.places):
            last = k in (0, len(p.places) - 1)
            d.add(Circle(column[place] * pitch, y, 11 if last else 8,
                         style="end" if last else "place"))  # fmt: skip
        d.add(Text(len(column) * pitch - pitch + 50, y,
                   f"{', '.join(c.name for c in held) or 'Spare'}, {fmt(p.length_m, 'm')}", 26,
                   anchor="start", style="note"))  # fmt: skip
    d.fit(margin=60)
    return d


def _columns(shown: list[Path]) -> dict[str, int]:
    """Each place's column, in an order that keeps the places of every path in theirs."""
    order: list[str] = []
    for p in sorted(shown, key=lambda p: -len(p.places)):
        at = 0
        for place in p.places:
            if place in order:
                at = order.index(place) + 1
            elif at and place == p.places[-1]:  # a place of its own at the far end
                order.append(place)
            else:
                order.insert(at, place)
                at += 1
    return {place: i for i, place in enumerate(order)}
