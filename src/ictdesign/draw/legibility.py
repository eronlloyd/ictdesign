"""Whether a reader can tell what a drawing shows: text that overlaps other text, text cut off
at the edge of the drawing's view, and a legend laid over the labels it explains.

These are the rules a reviewer gave for sheets and figures (``ictdesign.conventions``:
``text-clear``, ``text-inside``, ``legend-clear``): leave clear space between elements, never
cut problem text off, and put the legend in an open corner. ``check`` reports each as a
``Problem`` warning, so a script or an agent finds out from the library instead of from a
reviewer.

>>> from ictdesign.draw import Drawing, Text
>>> from ictdesign.draw.legibility import check
>>> d = Drawing(view=(0, 0, 100, 40))
>>> _ = d.add(Text(20, 10, "Light L-1", 3)).add(Text(22, 10, "Sprinkler S-4", 3))
>>> _ = d.add(Text(95, 30, "A note that runs off the page", 3, anchor="start"))
>>> [p.kind for p in check(d)]
['text-overlap', 'text-clipped']

Provisional, with the conventions registry: the checks and their kinds may change before 1.0.
"""

from collections.abc import Iterator, Sequence
from functools import cache
from typing import Any

from .. import data
from ..errors import pick
from ..precision import COINCIDENT_MM, at_least, within
from ..problems import Problem
from .drawing import Drawing, shape_bounds, text_box
from .labels import _box, _overlap
from .shapes import Group, Rect, Text, Use
from .transform import IDENTITY, Transform

__all__ = ["LEGEND_LAYERS", "check", "clearance"]

LEGEND_LAYERS = ("legend",)  # a layer named so, or below one, holds a legend or key


@cache
def clearance(slug: str) -> float:
    """A legibility limit from ``data/legibility.toml``: a share of a text's box or a multiple of
    its size, so it holds on a sheet in mm and on a plan drawn at full size alike.

    Parameters
    ----------
    slug
        ``text-overlap`` (the share of the smaller text's box two texts may overlap by) or
        ``legend`` (round a legend, a multiple of the other text's size).

    Returns
    -------
    float
        The multiple.

    Examples
    --------
    >>> clearance("text-overlap"), clearance("legend")
    (0.1, 0.5)
    """
    row = pick(data.by_slug("legibility", "clearance"), slug, "clearance")
    return float(row["clearance_multiple"])


def _grown(box, by: float):
    x0, y0, x1, y1 = box
    return x0 - by, y0 - by, x1 + by, y1 + by


def _area(box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _hit(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(box, window) -> bool:
    return (
        at_least(box[0], window[0], COINCIDENT_MM)
        and at_least(box[1], window[1], COINCIDENT_MM)
        and within(box[2], window[2], COINCIDENT_MM)
        and within(box[3], window[3], COINCIDENT_MM)
    )


def _cut(a, b):
    """What two boxes share, or None when they only touch or lie apart."""
    box = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return box if box[0] < box[2] and box[1] < box[3] else None


def _shown(
    d: Drawing, items, t: Transform = IDENTITY, layer: str = "0", window=None
) -> Iterator[tuple[Any, Transform, str, Any]]:
    """Every shape with its transform, its layer and the window it shows through: the extent
    the ``clip`` of each group round it leaves, or None where nothing cuts it. A group whose
    clip leaves nothing is skipped."""
    for it in items:
        if not isinstance(it, (Group, Use)):
            yield it, t, d.layer_of(it, layer), window
            continue
        here, seen = t @ it.transform, window
        if isinstance(it, Group) and it.clip:
            seen = shape_bounds(Rect(*it.clip), here, d.font)
            if window is not None and seen is not None:
                seen = _cut(seen, window)
            if seen is None:
                continue
        inner = it.items if isinstance(it, Group) else it.component.items
        yield from _shown(d, inner, here, d.layer_of(it, layer), seen)


def _is_legend(layer: str, legend_layers: Sequence[str]) -> bool:
    parts = layer.split("/")
    return any(name in parts for name in legend_layers)


def check(drawing: Drawing, *, legend_layers: Sequence[str] = LEGEND_LAYERS,
          text_overlap: float | None = None,
          legend_clearance: float | None = None) -> list[Problem]:  # fmt: skip
    """What keeps a reader from telling what the drawing shows, as ``Problem`` warnings.

    Three kinds:

    * ``text-overlap``: two texts whose boxes (turned with the text) overlap by more than
      ``text_overlap`` of the smaller one's area (a run of text set in pieces, such as an
      equation or a colored part of a word, only touches);
    * ``text-clipped``: a text that runs past the drawing's view, or past the edge of a cropped
      view on a sheet (a ``Group`` with a ``clip``), so it is cut off;
    * ``legend-over-content``: a text outside the legend that lies within
      ``legend_clearance`` times its size of the legend's extent (shapes on
      ``legend_layers``).

    A text that lies wholly outside the crop is hidden, so it counts for nothing.

    Parameters
    ----------
    drawing
        The drawing, in its own units (mm for a sheet).
    legend_layers
        Layer names that hold a legend or key, matched at any depth (``legend``,
        ``site/legend``).
    text_overlap
        The share of the smaller text's box two texts may overlap by; ``data/legibility.toml``'s
        by default.
    legend_clearance
        The clear space round a legend, as a multiple of the other text's size;
        ``data/legibility.toml``'s by default.

    Returns
    -------
    list[Problem]
        The problems, texts named by their words in ``refs``.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Text
    >>> d = Drawing(view=(0, 0, 60, 30))
    >>> _ = d.add(Text(10, 10, "Row A", 3)).add(Text(10, 20, "Row B", 3))
    >>> check(d)
    []
    """
    tc = clearance("text-overlap") if text_overlap is None else text_overlap
    lc = clearance("legend") if legend_clearance is None else legend_clearance
    texts, legend, cropped = [], [], []
    for it, t, layer, window in _shown(drawing, drawing.items):
        on_legend = _is_legend(layer, legend_layers)
        if isinstance(it, Text) and it.text.strip():
            poly = [t.apply(x, y) for x, y in text_box(it)]
            poly = [poly[0], poly[2], poly[3], poly[1]]
            box = _box(poly)
            if window is not None:
                seen = _cut(box, window)
                if seen is None:
                    continue  # outside the crop: no reader sees it
                if not _inside(box, window):
                    cropped.append(it.text)
                box = seen
            texts.append((it.text, poly, box, on_legend, it.size * t.scale_factor))
        if on_legend and (b := shape_bounds(it, t, drawing.font)) is not None:
            b = b if window is None else _cut(b, window)
            if b is not None:
                legend.append(b)
    out: list[Problem] = []
    order = sorted(range(len(texts)), key=lambda i: texts[i][2][0])
    for n, i in enumerate(order):  # sweep along x: only texts whose spans meet are compared
        wa, pa, ba, _, _ = texts[i]
        for j in order[n + 1 :]:
            wb, pb, bb, _, _ = texts[j]
            if bb[0] >= ba[2]:
                break
            if not _hit(ba, bb) or not _overlap(pa, pb):
                continue
            shared = (min(ba[2], bb[2]) - max(ba[0], bb[0])) * (
                min(ba[3], bb[3]) - max(ba[1], bb[1])
            )
            smaller = min((ba[2] - ba[0]) * (ba[3] - ba[1]), (bb[2] - bb[0]) * (bb[3] - bb[1]))
            if smaller > 0 and shared / smaller > tc:
                out.append(Problem("text-overlap", f"“{wa}” and “{wb}” overlap: move one, or "
                                   "place labels with draw.labels.place_labels.", (wa, wb),
                                   "warning"))  # fmt: skip
    vx, vy, vw, vh = drawing.view
    for words, _, box, _, _ in texts:
        if not _inside(box, (vx, vy, vx + vw, vy + vh)):
            out.append(Problem("text-clipped", f"“{words}” runs past the drawing's edge and is "
                               "cut off: wrap it (draw.text.wrap) or move it in.", (words,),
                               "warning"))  # fmt: skip
    for words in cropped:
        out.append(Problem("text-clipped", f"“{words}” is cut through by the edge of a cropped "
                           "view: move the crop or the text.", (words,), "warning"))  # fmt: skip
    if legend:
        box = (min(b[0] for b in legend), min(b[1] for b in legend),
               max(b[2] for b in legend), max(b[3] for b in legend))  # fmt: skip
        for words, _, b, on_legend, size in texts:
            if not on_legend and _hit(_grown(box, lc * size), b):
                out.append(Problem("legend-over-content", f"The legend lies over “{words}”: "
                                   "put it in an open corner (draw.layout.open_corner).",
                                   (words,), "warning"))  # fmt: skip
    return out
