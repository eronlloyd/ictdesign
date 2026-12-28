"""Drawings of blown fiber: a tube cable cut across, and the paths of a network from end to end.

>>> from ictdesign.pathways.microducts import Product
>>> d = section(Product.make("fp", 7, microduct="8.5-6", jacket="plenum"))
>>> d.title
'Plenum tube cable, 7-way 8.5/6 mm'
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from functools import cache

from ..cabling.cables import FillError
from ..draw import Circle, Drawing, Line, Style, Text
from ..draw.text import text_width
from ..precision import EPS, fmt
from .blown_fiber import Network, Path, _in, paths
from .microducts import JACKETS, MICRODUCTS, Product

__all__ = ["section", "sections", "diagram"]

CABLE_COLORS = ("#1f6f8b", "#c2417f", "#e67700", "#6741d9", "#2b8a3e", "#c92a2a")


@cache
def _rings(n: int, most: int = 99) -> tuple[int, ...]:
    """How ``n`` round tubes sit in rings about a center, the rings from the inside out, so that the
    whole is as small as it can be."""
    best: tuple[float, tuple[int, ...]] | None = None
    for outer in range(min(n, most), 0, -1):
        inner = _rings(n - outer, outer) if n > outer else ()
        if (n > outer and not inner) or (outer == 1 and n > 1):
            continue
        rings = (*inner, outer)
        size = _radii(rings)[-1]
        if best is None or size < best[0] - EPS:
            best = (size, rings)
    return best[1] if best else ()


def _radii(rings: tuple[int, ...]) -> list[float]:
    """Each ring's radius, in tube diameters: its own tubes touch, and so do two rings."""
    out: list[float] = []
    for k in rings:
        own = 0.5 / math.sin(math.pi / k) if k > 1 else 0.0
        out.append(max(own, out[-1] + 1) if out else own)
    return out


def section(product: Product, *, cables: dict[int, float] | None = None) -> Drawing:
    """A round tube cable cut across, to scale: its jacket and its microducts, each numbered.

    Parameters
    ----------
    product
        The tube cable: a round bundle or a single microduct.
    cables
        The cables blown in: a microduct's number and the cable's outside diameter in mm.

    Returns
    -------
    Drawing
        The drawing.
    """
    return _sections([product], cables or {}, columns=1, title=product.label)


def sections(products: Sequence[Product], *, columns: int = 4) -> Drawing:
    """Several round tube cables cut across, side by side at one scale.

    Parameters
    ----------
    products
        The tube cables: round bundles or single microducts.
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
    if any(p.kind not in ("fp", "md") for p in products):
        raise FillError("A section is drawn of a round tube cable or a single microduct.")
    most = max(p.size_mm[0] for p in products)
    d = Drawing(title=title)
    d.styles.update({
        "jacket": Style(stroke="#343a40", fill="#dee2e6", width=most * 0.008, layer="tube/jacket"),
        "tube": Style(stroke="#343a40", fill="#adb5bd", width=most * 0.004,
                      layer="tube/microducts"),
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
            if product.kind == "fp":
                d.add(Circle(i * most * 1.25, y, product.size_mm[0] / 2, style="jacket"))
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


def _cut(d: Drawing, product: Product, cables: dict[int, float], cx: float, cy: float) -> None:
    size = MICRODUCTS[product.microduct]
    rings = _rings(product.ways)
    n = 0
    for count, radius in zip(rings, _radii(rings), strict=True):
        for i in range(count):
            n += 1
            a = 2 * math.pi * i / count - math.pi / 2
            x, y = cx + radius * size.od_mm * math.cos(a), cy + radius * size.od_mm * math.sin(a)
            d.add(Circle(x, y, size.od_mm / 2, style="tube"))
            d.add(Circle(x, y, size.id_mm / 2, style="bore"))
            held = cables.get(n)
            if held:
                d.add(Circle(x, y + (size.id_mm - held) / 2, held / 2, style="cable"))
            else:
                d.add(Text(x, y, str(n), size.id_mm * 0.45, style="note"))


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
