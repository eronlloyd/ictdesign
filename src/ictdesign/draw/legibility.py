"""Whether a reader can tell what a drawing shows: text that overlaps other text, text cut off
at the edge of the drawing's view, a legend laid over the labels it explains, colors and symbols
that nothing names, and parts drawn on another discipline's layer.

These are the rules a reviewer gave for sheets and figures (``ictdesign.conventions``:
``text-clear``, ``text-inside``, ``legend-clear``): leave clear space between elements, never
cut problem text off, and put the legend in an open corner. ``check`` reports each as a
``Problem`` warning, so a script or an agent finds out from the library instead of from a
reviewer. Two more rules have a check of their own, for a finished drawing: ``check_marks``
(``marks-named``: every color and symbol has a legend entry or a label) and ``check_layers``
(``layers-by-discipline``: a duct bank and the cable in it are never on one layer).

>>> from ictdesign.draw import Drawing, Text
>>> from ictdesign.draw.legibility import check
>>> d = Drawing(view=(0, 0, 100, 40))
>>> _ = d.add(Text(20, 10, "Light L-1", 3)).add(Text(22, 10, "Sprinkler S-4", 3))
>>> _ = d.add(Text(95, 30, "A note that runs off the page", 3, anchor="start"))
>>> [p.kind for p in check(d)]
['text-overlap', 'text-clipped']

Provisional, with the conventions registry: the checks and their kinds may change before 1.0.
"""

import colorsys
from collections.abc import Iterator, Mapping, Sequence
from functools import cache
from typing import Any

from .. import data
from ..errors import pick
from ..precision import COINCIDENT_MM, at_least, within
from ..problems import Problem
from .drawing import Drawing, hex6, shape_bounds, text_box
from .labels import _box, _overlap
from .shapes import Group, Rect, Text, Use
from .transform import IDENTITY, Transform

__all__ = ["LEGEND_LAYERS", "check", "check_layers", "check_marks", "clearance", "part_layers"]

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


def _hue(color: str | None) -> str:
    """A color as ``#rrggbb`` when a reader would call it a color, or empty for black, white, a
    gray or a tint of one, which carry no meaning of their own."""
    if not color or color == "none":
        return ""
    try:
        c = hex6(color)
        r, g, b = (int(c[i : i + 2], 16) / 255 for i in (1, 3, 5))
    except (ValueError, IndexError):  # a pattern or a CSS word
        return ""
    _, light, sat = colorsys.rgb_to_hls(r, g, b)
    chroma = sat * (1 - abs(2 * light - 1))
    return c if chroma >= _least_chroma() else ""


@cache
def _least_chroma() -> float:
    return float(data.by_slug("legibility", "color")["meaning"]["min_chroma_ratio"])


def check_marks(drawing: Drawing, *, legend_layers: Sequence[str] = LEGEND_LAYERS,
                reach: float | None = None) -> list[Problem]:  # fmt: skip
    """The colors and symbols a reader can't look up, as ``Problem`` warnings of kind
    ``mark-unnamed``, one for each.

    A color (a fill or a line that isn't black, white or gray) or a symbol (a placed
    ``Component``) is named when the legend shows it, or when a label stands on or beside at
    least one mark that has it. A filled mark is known by its fill and not by its outline. The
    check is for a plan or a diagram, not for a picture of a part, whose colors are the part's
    own. Shapes on the ``frame`` layer are the sheet's own and are left out.

    Parameters
    ----------
    drawing
        The drawing, finished: with its legend, if it has one.
    legend_layers
        Layer names that hold a legend or key, matched at any depth.
    reach
        How far from a mark its label may stand, as a multiple of the label's size;
        ``data/legibility.toml``'s by default.

    Returns
    -------
    list[Problem]
        The problems, each naming the color or the symbol in ``refs``.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Rect, Text
    >>> d = Drawing(view=(0, 0, 100, 60))
    >>> _ = d.add(Rect(10, 10, 20, 10, fill="#1f6fb2"), Rect(60, 40, 20, 10, fill="#d9480f"))
    >>> _ = d.add(Text(20, 16, "Fiber panel", 3))
    >>> [p.refs for p in check_marks(d)]
    [('#d9480f',)]
    >>> _ = d.add(Rect(2, 52, 4, 4, fill="#d9480f", layer="legend"))
    >>> _ = d.add(Text(8, 55, "Copper panel", 3, anchor="start", layer="legend"))
    >>> check_marks(d)
    []
    """
    near = clearance("label") if reach is None else reach
    marks: dict[str, list[Any]] = {}  # a color or symbol, and the boxes it is drawn in
    words: list[Any] = []
    keyed: set[str] = set()
    example: dict[str, str] = {}

    def seen(what: str, name: str, box: Any, on_legend: bool) -> None:
        if on_legend:
            keyed.add(what)
        else:
            marks.setdefault(what, []).append(box)
            if name:
                example.setdefault(what, name)

    for it, t, layer, window in _marked(drawing, drawing.items):
        if layer.split("/")[0] == "frame":
            continue
        box = _extent(drawing, it, t)
        if box is None or (window is not None and (box := _cut(box, window)) is None):
            continue
        on_legend = _is_legend(layer, legend_layers)
        if isinstance(it, Text):
            if it.text.strip() and not on_legend:
                words.append(_grown(box, near * it.size * t.scale_factor))
            continue
        if isinstance(it, Use):
            seen(f"symbol {it.component.name}", it.title or it.component.title, box, on_legend)
            continue
        look = drawing.style(it)
        own = _hue(look.fill), _hue(look.stroke)
        # A filled mark is known by its fill: its outline is a shade of it.
        for c in dict.fromkeys(own if on_legend else own[:1] if own[0] else own[1:]):
            if c:
                seen(c, getattr(it, "title", ""), box, on_legend)
    out = []
    for what, boxes in marks.items():
        if what in keyed or any(_hit(w, b) for b in boxes for w in words):
            continue
        such = f", such as “{example[what]}”," if what in example else ""
        out.append(Problem("mark-unnamed", f"Nothing says what {what} means: it is on "
                           f"{len(boxes)} mark{'' if len(boxes) == 1 else 's'}{such} with no "
                           "label and no legend entry.", (what,), "warning"))  # fmt: skip
    return out


def _extent(d: Drawing, it: Any, t: Transform):
    """The box round a shape, or round all the shapes of a placed component."""
    if not isinstance(it, Use):
        return shape_bounds(it, t, d.font)
    parts = [shape_bounds(x, at, d.font) for x, at, _, _ in _shown(d, (it,), t)]
    boxes = [b for b in parts if b is not None]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def _marked(d: Drawing, items, t: Transform = IDENTITY, layer: str = "0", window=None
            ) -> Iterator[tuple[Any, Transform, str, Any]]:  # fmt: skip
    """What ``_shown`` gives, with each placed component before the shapes in it."""
    for it in items:
        if isinstance(it, Use):
            yield it, t, d.layer_of(it, layer), window
        elif isinstance(it, Group) and not it.clip:
            yield from _marked(d, it.items, t @ it.transform, d.layer_of(it, layer), window)
            continue
        yield from _shown(d, (it,), t, layer, window)


@cache
def _part_layers() -> tuple[tuple[str, str], ...]:
    return tuple((r["slug"], r["layer"]) for r in data.rows("legibility", "part_layer"))


def part_layers() -> dict[str, str]:
    """The layer each kind of part belongs on, from ``data/legibility.toml``: a part's
    ``Meta.kind`` to a standard layer (``draw.STANDARD_LAYERS``).

    Returns
    -------
    dict[str, str]
        The layers by kind of part.

    Examples
    --------
    >>> part_layers()["pathway"], part_layers()["closure"]
    ('pathways', 'cabling')
    """
    return dict(_part_layers())


def check_layers(drawing: Drawing, *, layers: Mapping[str, str] | None = None) -> list[Problem]:
    """The parts that a reader can't show or hide with their own kind, as ``Problem`` warnings
    of kind ``part-layer``, one for each kind of part and layer.

    Structure and the cable in it go on different layers, so either can be turned off: a duct
    bank, tray or vault on ``pathways``, a cable or splice closure on ``cabling``. A part is
    known by its ``Meta.kind``, and may be on its layer or any sublayer of it. A kind that isn't
    listed isn't checked.

    Parameters
    ----------
    drawing
        The drawing.
    layers
        The layer of each kind of part, for a project with its own; ``part_layers()`` by default.

    Returns
    -------
    list[Problem]
        The problems, with the ids of the parts in ``refs``.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Line, Meta
    >>> d = Drawing(view=(0, 0, 100, 60))
    >>> _ = d.add(Line(0, 10, 90, 10, layer="pathways", meta=Meta("D-1", "pathway")))
    >>> _ = d.add(Line(0, 10, 90, 10, layer="pathways", meta=Meta("F-1", "cable")))
    >>> [(p.kind, p.refs) for p in check_layers(d)]
    [('part-layer', ('F-1',))]
    """
    want = part_layers() if layers is None else layers
    found: dict[tuple[str, str], list[str]] = {}

    def walk(items, layer: str) -> None:
        for it in items:
            here = drawing.layer_of(it, layer)
            meta = getattr(it, "meta", None)
            kind = meta.kind if meta is not None else ""
            part = (meta.id if meta is not None else "") or kind
            inner = it.items if isinstance(it, Group) else ()
            if kind in want:
                on = {drawing.layer_of(x, here) for x in _leaves(inner)} if inner else {here}
                own = want[kind]
                if not any(name == own or name.startswith(own + "/") for name in on):
                    found.setdefault((kind, min(on, default=here)), []).append(part)
            walk(inner, here)

    walk(drawing.items, "0")
    return [
        Problem("part-layer", f"{_some(ids)} {'is a' if len(ids) == 1 else 'are of kind'} "
                f"{kind} on layer {on}: put it on {want[kind]} or a sublayer of it, so it shows "
                "and hides with its own kind.", tuple(ids), "warning")
        for (kind, on), ids in found.items()
    ]  # fmt: skip


def _leaves(items) -> Iterator[Any]:
    for it in items:
        if isinstance(it, Group):
            yield from _leaves(it.items)
        else:
            yield it


def _some(ids: Sequence[str]) -> str:
    """The first three ids, and how many more there are."""
    more = f" and {len(ids) - 3} more" if len(ids) > 3 else ""
    return ", ".join(ids[:3]) + more
