"""Labels by rule, as QGIS makes them: which parts of a drawing get one, what it says, how it
looks and where it goes.

A ``LabelRule`` has a condition and a text, both expressions (``draw.expressions``) over the
attributes of the part. ``label`` puts the labels of a list of rules on a drawing, each clear of
the others and of the lines under them (``draw.labels.place_labels``):

>>> from ictdesign.draw import Drawing, Meta, Rect
>>> d = Drawing(view=(0, 0, 200, 100), font=4)
>>> d = d.add(Rect(10, 40, 120, 8, meta=Meta.of("T-1", "tray", fill_pct=62)),
...           Rect(10, 70, 120, 8, meta=Meta.of("T-2", "tray", fill_pct=20)))
>>> rules = [LabelRule("full", "id || ': ' || fill_pct || ' %'", when="fill_pct > 40")]
>>> [t.text for t in label(d, rules).items if hasattr(t, "text")]
['T-1: 62 %']

**Attributes** come from the part itself (its ``Meta``), and from a table of your own, by the
part's id: ``data={"T-2": {"owner": "Network team"}}`` lets a rule say ``owner``. The attributes of
everything on a floor layout are ``spaces.attributes.attributes(layout)``. ``fields`` lists what the
parts of a drawing can be asked for.

**Rules** are taken in order. A part gets a label from every rule that holds for it; one with
``otherwise`` is for the parts no other rule holds for.

**One label for several parts**: with ``per="system"``, the parts with the same ``system`` share one
label, on the longest of them.

**A long run** has its label again and again with ``repeat``, one for each such length of it, as a
plan of a building needs: the reader sees only the part of the sheet they are at.

**Placement**: a long part, such as a tray, is labeled along its line, a compact one inside itself
where the label fits and round it where it doesn't. ``place`` says otherwise. A part drawn as a line
alone, such as a cable, is labeled beside its longest straight.

**A plan's own labels**: the built-in style ``plan-labels`` (``draw.styles.builtin_style``) writes
the labels of a floor plan as rules, each named for the style the plan writes that label in
(``rack-label``, ``space-label``, ``keepout-label``, ``pathway-label``), and ``fill-labels`` those
of a tray fill plan. ``StyleSheet.relabeled`` puts a rule of your own in the place of one, or turns
it off.

A style file (``draw.styles``) keeps rules as ``[[labels]]`` tables.
"""

from __future__ import annotations

import fnmatch
import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

from ..errors import ICTDesignError
from ..geometry.plan import line_length, point_along
from ..precision import EPS
from .expressions import UNDERLAY, Expression, ExpressionError, joined, parse
from .labels import Label, Placement, place_labels
from .shapes import Group, Meta, Style, Text, Use

if TYPE_CHECKING:
    from .drawing import Drawing

__all__ = ["PLACES", "LabelRule", "LabelRuleError", "Thing", "fields", "label", "labels", "things"]

Point = tuple[float, float]
Place = Literal["auto", "along", "inside", "around"]
PLACES: tuple[Place, ...] = ("auto", "along", "inside", "around")
LONG = 3.0  # a part this many times longer than it is wide is labeled along its line
CLEAR = 0.2  # how far a label keeps from its own part, in heights of its text


class LabelRuleError(ICTDesignError, ValueError):
    """A label rule that can't be used as it is written."""


@dataclass(frozen=True, slots=True)
class LabelRule:
    """One rule: which parts get a label, and the label.

    Attributes
    ----------
    name
        The rule's name.
    text
        What the label says, as an expression: ``name || ' ' || round(fill_pct) || ' %'``. A part
        for which it gives nothing gets no label. A new line in it starts one in the label.
    when
        A condition on the part's attributes; empty for every part with an id.
    otherwise
        Label only the parts no other rule holds for.
    style
        How it looks: a ``draw.Style`` (its color, halo, background and shadow), or the name of one
        of the drawing's.
    size
        The height of the text, in drawing units; the drawing's own when None. An expression makes
        it depend on the part.
    color
        An expression for the text's color, such as ``if(fill_pct > 40, '#c92a2a', '#1b1b1b')``.
    place
        ``along`` its line, ``inside`` it, ``around`` it, or ``auto``.
    per
        A field: parts with the same value of it share one label.
    priority
        Rules with a higher one are placed first, and so get the best places.
    callout
        Whether a label with no room beside its part may move off and point to it with a line.
    repeat
        How much of a long part has a label of its own, in drawing units: with 10000 on a plan in
        mm, a run of 35 m has three. With ``per``, every part as long as this has its own, and the
        longest has one in any case. None for one label.
    """

    name: str
    text: str
    when: str = ""
    otherwise: bool = False
    style: Style | str | None = None
    size: float | str | None = None
    color: str = ""
    place: Place = "auto"
    per: str = ""
    priority: int = 0
    callout: bool = True
    repeat: float | None = None

    def __post_init__(self) -> None:
        if self.repeat is not None and self.repeat <= 0:
            raise LabelRuleError(f"Label rule {self.name!r}: repeat is a length over 0, not "
                                 f"{self.repeat:g}.")  # fmt: skip
        if self.place not in PLACES:
            raise LabelRuleError(f"Label rule {self.name!r}: place is one of {', '.join(PLACES)}, "
                                 f"not {self.place!r}.")  # fmt: skip
        if self.otherwise and self.when:
            raise LabelRuleError(f"Label rule {self.name!r} has both a condition and otherwise.")
        for what, text in (("text", self.text), ("when", self.when), ("color", self.color),
                           ("size", self.size)):  # fmt: skip
            if isinstance(text, str) and (text or what == "text"):
                try:
                    parse(text)
                except ExpressionError as e:
                    raise LabelRuleError(f"Label rule {self.name!r}, {what}: {e}") from None


@dataclass(frozen=True, slots=True)
class Thing:
    """Something a label can be for: its attributes, and the outlines it is drawn with, in the
    drawing's coordinates. ``path`` is the line of a part drawn as one line and nothing else."""

    record: Mapping[str, object]
    outlines: tuple[tuple[Point, ...], ...]
    path: tuple[Point, ...] = ()


def things(drawing: Drawing, data: Mapping[str, Mapping[str, object]] | None = None) -> list[Thing]:
    """The parts of a drawing that have an id, each once, however many shapes it is drawn with.

    Parameters
    ----------
    drawing
        The drawing.
    data
        More attributes, by the part's id (``expressions.joined``).

    Returns
    -------
    list[Thing]
        The parts, in the order they are drawn.
    """
    from .symbols import shape_points
    from .transform import Transform

    records: dict[str, dict[str, object]] = {}
    drawn: dict[str, list[tuple[Point, ...]]] = {}
    closed: set[str] = set()

    def walk(items: Iterable[Any], t: Transform, own: Meta) -> None:
        for it in items:
            meta = getattr(it, "meta", None)
            mine = meta if isinstance(meta, Meta) and meta.id else own
            if isinstance(it, Group):
                walk(it.items, t @ it.transform, mine)
            elif isinstance(it, Use):
                walk(it.component.items, t @ it.transform, mine)
            elif mine.id and type(it).__name__ in _DRAWN and not _under(mine):
                records.setdefault(mine.id, {}).update(
                    {k: v for k, v in joined(mine, data).items() if v != ""})  # fmt: skip
                if type(it).__name__ in _CLOSED:
                    closed.add(mine.id)
                drawn.setdefault(mine.id, []).append(
                    tuple(t.apply(x, y) for x, y in shape_points(it)))  # fmt: skip

    walk(drawing.items, Transform(), Meta())
    return [Thing(record, tuple(drawn[key]),
                  drawn[key][0] if key not in closed and len(drawn[key]) == 1 else ())
            for key, record in records.items()]  # fmt: skip


def _under(meta: Meta) -> bool:
    return ("drawn", UNDERLAY) in meta.data


_CLOSED = frozenset({"Rect", "Circle", "Polygon"})
_DRAWN = _CLOSED | {"Polyline", "Curve", "Arc", "Line"}


def fields(parts: Drawing | Iterable[Thing] | Mapping[str, Mapping[str, object]]
           ) -> dict[str, tuple[object, ...]]:  # fmt: skip
    """What a rule can ask for: each field that some part has, with the values it takes, as the
    list beside QGIS's expression builder shows them.

    >>> fields({"A1": {"role": "server", "u": 42}, "A2": {"role": "network", "u": 42}})
    {'role': ('network', 'server'), 'u': (42,)}

    Parameters
    ----------
    parts
        A drawing, its ``things``, or a table of attributes.

    Returns
    -------
    dict[str, tuple[object, ...]]
        The values of each field, sorted.
    """
    from .drawing import Drawing

    if isinstance(parts, Mapping):
        records: Iterable[Mapping[str, object]] = parts.values()
    else:
        records = [t.record for t in (things(parts) if isinstance(parts, Drawing) else parts)]
    out: dict[str, set[object]] = {}
    for record in records:
        for k, v in record.items():
            if v is not None and v != "":
                out.setdefault(k, set()).add(v)
    return {k: tuple(sorted(v, key=lambda x: (isinstance(x, str), x)))
            for k, v in sorted(out.items())}  # fmt: skip


def labels(parts: Sequence[Thing], rules: Sequence[LabelRule], *, size: float,
           scale: float | None = None) -> list[Label]:  # fmt: skip
    """The labels a list of rules gives some parts, still to be placed.

    Parameters
    ----------
    parts
        The parts (``things``).
    rules
        The rules.
    size
        The height of a label's text where its rule gives none.
    scale
        The scale the drawing is for: 50 at 1:50. A condition can ask for it as ``$scale``.

    Returns
    -------
    list[Label]
        The labels, for ``draw.labels.place_labels``.
    """
    known: Mapping[str, object] = {} if scale is None else {"scale": scale}
    tests = [(r, parse(r.when) if r.when else None) for r in rules if not r.otherwise]
    held = [{r.name for r, test in tests if test is None or test.test(t.record, known)}
            for t in parts]  # fmt: skip
    out = []
    for r in rules:
        mine = [t for t, names in zip(parts, held, strict=True)
                if (not names if r.otherwise else r.name in names)]  # fmt: skip
        said = parse(r.text)
        for t in _shared(mine, r.per, r.repeat) if r.per else mine:
            text = _said(said, t.record, known)
            if text:
                out += _repeated(r, _label(r, t, text, size, known), t)
    return out


def _said(e: Expression, record: Mapping[str, object], known: Mapping[str, object]) -> str:
    from .expressions import _text

    value = e.evaluate(record, known)
    return "" if value is None else _text(value).strip()


def _repeated(r: LabelRule, one: Label, t: Thing) -> list[Label]:
    """A part's label, or one for each stretch of it when the rule repeats it. Only the middle one
    may move off on a line to the part: the others are there to spare the reader a look for it."""
    if r.repeat is None or one.area or not isinstance(one.target[0], tuple):
        return [one]
    line = t.path or one.target
    total = line_length(line)
    count = math.floor(total / r.repeat + EPS)
    if count < 2:
        return [one]
    step = total / count
    return [replace(one, target=_stretch(line, n * step, (n + 1) * step),
                    callout=one.callout and n == count // 2) for n in range(count)]  # fmt: skip


def _stretch(line: Sequence[Point], start: float, end: float) -> tuple[Point, ...]:
    """A line from one distance along it to another."""
    points, run = [point_along(line, start)[0]], 0.0
    for a, b in pairwise(line):
        run += math.dist(a, b)
        if start + EPS < run < end - EPS:
            points.append(b)
    return (*points, point_along(line, end)[0])


def _shared(parts: Sequence[Thing], per: str, repeat: float | None) -> Iterator[Thing]:
    """One part for each value of a field: the longest that has it, and with ``repeat`` every other
    as long as that."""
    groups: dict[object, list[Thing]] = {}
    for t in parts:
        value = t.record.get(per)
        if value is not None and value != "":
            groups.setdefault(value, []).append(t)
    for group in groups.values():
        size = {id(t): round(line_length(t.path or _shape(t)[0]), 1) for t in group}
        longest = max(group, key=lambda t: size[id(t)])
        yield from (t for t in group
                    if t is longest or (repeat is not None and size[id(t)] >= repeat))  # fmt: skip


def _label(r: LabelRule, t: Thing, text: str, size: float, known: Mapping[str, object]) -> Label:
    if isinstance(r.size, str):
        value = parse(r.size).evaluate(t.record, known)
        try:
            size = float(value if value is not None else size)
        except ValueError:
            raise LabelRuleError(f"Label rule {r.name!r}: a size of {value!r}.") from None
    elif r.size is not None:
        size = r.size
    color = _said(parse(r.color), t.record, known) if r.color else ""
    line, wide = _shape(t)
    place = r.place
    if place == "auto":
        place = "along" if math.dist(*line) > LONG * max(wide, EPS) else "inside"
    target: tuple[Any, ...] = line
    clearance = wide / 2
    if place == "inside" and t.path:
        target, place = _middle(line), "around"
    if place == "inside":
        target, clearance = max(t.outlines, key=_area), 0.0
        if len(target) < 3:
            target, place = _middle(line), "around"
    if place == "around":
        target = _middle(line)
        clearance = 0.0 if t.path else math.hypot(math.dist(*line), wide) / 2
    return Label(text, size, target, area=place == "inside", priority=r.priority,
                 clearance=clearance, callout=r.callout,
                 style=r.style if isinstance(r.style, str) else "",
                 color=color or None,
                 meta=Meta(kind="label", data=(("rule", r.name),)))  # fmt: skip


def wanted(rules: Sequence[LabelRule], record: Mapping[str, object]) -> bool:
    """Whether any rule could label a part with these attributes."""
    return any(r.otherwise or not r.when or parse(r.when).test(record) for r in rules)


def in_sight(t: Thing, seen: Sequence[Point]) -> Thing:
    """A long part cut down to the longest stretch of it that can be seen, so that its label and the
    line to it don't end on what is in front of it.

    Parameters
    ----------
    t
        The part.
    seen
        Points of it that nothing covers.

    Returns
    -------
    Thing
        The part, with the outline of that stretch. A part that is compact, seen whole or not at
        all is left as it is.
    """
    (a, b), wide = _shape(t)
    size = math.dist(a, b)
    if t.path or not seen or size <= LONG * max(wide, EPS):
        return t
    ux, uy = (b[0] - a[0]) / size, (b[1] - a[1]) / size
    step = max(wide, size / 40)
    bins = {int(((x - a[0]) * ux + (y - a[1]) * uy) / step) for x, y in seen}
    runs: list[list[int]] = []
    for n in sorted(bins):
        if runs and n - runs[-1][-1] <= 2:
            runs[-1].append(n)
        else:
            runs.append([n])
    best = max(runs, key=len)
    s0, s1 = max(0.0, best[0] * step), min(size, (best[-1] + 1) * step)
    if s1 - s0 > size * 0.9 or s1 <= s0:
        return t
    vx, vy = -uy * wide / 2, ux * wide / 2
    ends = [(a[0] + s * ux, a[1] + s * uy) for s in (s0, s1)]
    (x0, y0), (x1, y1) = ends
    band = ((x0 + vx, y0 + vy), (x1 + vx, y1 + vy), (x1 - vx, y1 - vy), (x0 - vx, y0 - vy))
    return Thing(t.record, (band,))


def _middle(line: tuple[Point, Point]) -> Point:
    (ax, ay), (bx, by) = line
    return (ax + bx) / 2, (ay + by) / 2


def _area(points: Sequence[Point]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise((*points, points[0])))) / 2


def _shape(t: Thing) -> tuple[tuple[Point, Point], float]:
    """The line down the middle of a part, and how wide the part is: those of the narrowest box
    round it, turned as it has to be. A line alone has its longest straight."""
    if len(t.path) > 1:
        return max(pairwise(t.path), key=lambda ends: round(math.dist(*ends), 1)), 0.0
    points = [p for outline in t.outlines for p in outline]
    best: tuple[float, tuple[Point, Point], float] | None = None
    seen = set[float]()
    for outline in t.outlines:
        for a, b in pairwise((*outline, outline[0])):
            if math.dist(a, b) <= EPS:
                continue
            angle = round(math.atan2(b[1] - a[1], b[0] - a[0]) % (math.pi / 2), 6)
            if angle in seen:
                continue
            seen.add(angle)
            ux, uy = math.cos(angle), math.sin(angle)
            along = [x * ux + y * uy for x, y in points]
            across = [y * ux - x * uy for x, y in points]
            s0, s1, t0, t1 = min(along), max(along), min(across), max(across)
            if best is not None and (s1 - s0) * (t1 - t0) >= best[0] - EPS:
                continue
            if s1 - s0 >= t1 - t0:
                m = (t0 + t1) / 2
                ends, wide = ((s0, m), (s1, m)), t1 - t0
            else:
                m = (s0 + s1) / 2
                ends, wide = ((m, t0), (m, t1)), s1 - s0
            (p, q), (v, w) = ends
            best = ((s1 - s0) * (t1 - t0),
                    ((p * ux - q * uy, p * uy + q * ux), (v * ux - w * uy, v * uy + w * ux)),
                    wide)  # fmt: skip
    if best is None:  # a point
        return (points[0], points[0]), 0.0
    return best[1], best[2]


def label(drawing: Drawing, rules: Sequence[LabelRule],
          data: Mapping[str, Mapping[str, object]] | None = None, *,
          scale: float | None = None, avoid: Sequence[str] = (),
          clear: Sequence[str] = ()) -> Drawing:  # fmt: skip
    """The drawing with the labels its rules ask for.

    Parameters
    ----------
    drawing
        The drawing. It is left unchanged.
    rules
        The rules, in order.
    data
        More attributes for the parts, by id.
    scale
        The scale it is for, 50 at 1:50, for conditions that use ``$scale``.
    avoid
        Kinds of part no label may cover, such as ``rack``.
    clear
        The labels the drawing came with that go, to make room: layers, such as
        ``pathways/labels``, or the styles they are written in, such as ``rack-label``.

    Returns
    -------
    Drawing
        The drawing, with the labels on the layer ``labels``.

    Raises
    ------
    LabelRuleError
        Two rules share a name, or one can't be used.
    """
    return place(drawing, rules, data, scale=scale, avoid=avoid, clear=clear)[0]


def place(drawing: Drawing, rules: Sequence[LabelRule],
          data: Mapping[str, Mapping[str, object]] | None = None, *,
          scale: float | None = None, avoid: Sequence[str] = (), clear: Sequence[str] = (),
          parts: Sequence[Thing] | None = None) -> tuple[Drawing, Placement]:  # fmt: skip
    """As ``label``, with what was placed and what had no room (``Placement.unplaced``).

    Parameters
    ----------
    drawing
        The drawing. It is left unchanged.
    rules
        The rules, in order.
    data
        More attributes for the parts, by id.
    scale
        The scale it is for.
    avoid
        Kinds of part no label may cover.
    clear
        As for ``label``; ``*/labels`` is every layer of labels.
    parts
        The parts to label, when they aren't the drawing's own (``things``).

    Returns
    -------
    tuple[Drawing, Placement]
        The drawing with its labels, and where they went.

    Raises
    ------
    LabelRuleError
        As for ``label``.
    """
    names = [r.name for r in rules]
    if twice := [n for n in dict.fromkeys(names) if names.count(n) > 1]:
        raise LabelRuleError(f"Two label rules are named {twice[0]!r}.")
    out = replace(drawing, items=list(drawing.items), styles=dict(drawing.styles))
    if clear:
        out.items = _without_text(out, out.items, tuple(clear), "0")
    named = []
    for r in rules:
        look = out.styles.get(r.style) if isinstance(r.style, str) else r.style
        if isinstance(r.style, str) and look is None:
            raise LabelRuleError(f"Label rule {r.name!r}: the drawing has no style {r.style!r}.")
        name = f"label/{r.name}"
        base = Style(color="#1b1b1b", halo="#ffffff", layer="labels")
        out.styles[name] = base if look is None else look.over(base)
        named.append(replace(r, style=name))
    found = labels(things(out, data) if parts is None else parts, named, size=out.font, scale=scale)
    least = min((lb.size for lb in found), default=0.0)
    out.styles["label/leader"] = Style(stroke="#6b6b6b", width=least / 12, layer="labels")
    placed = place_labels(out, found, avoid=avoid, margin=CLEAR * least,
                          leader_style="label/leader")  # fmt: skip
    return out.add(*placed.items), placed


@dataclass(frozen=True, slots=True)
class _Own:
    """How a plan draws one of its own labels: what is drawn just before its text, and the lines
    that may follow it. ``alone`` is whether the text is that label without what comes before."""

    before: str = ""
    after: str = ""
    alone: bool = True


# The labels of which the text is only a part: the style of the text names them.
_OWN = {
    "space-label": _Own(after="note"),
    "pathway-label": _Own(before="pathway-tag"),
    "fill-label": _Own(before="fill-*-tag", alone=False),  # its legend is written the same way
}


def _without_text(d: Drawing, items: Iterable[Any], names: tuple[str, ...], inherited: str
                  ) -> list[Any]:  # fmt: skip
    """The items without what is on some layers, and without the labels written in some styles."""
    out: list[Any] = []
    written = ""  # the label just left out, while its other lines follow
    for it in items:
        layer, style = d.layer_of(it, inherited), getattr(it, "style", "")
        text, style = isinstance(it, Text), style if isinstance(style, str) else ""
        if isinstance(it, Group):
            it = replace(it, items=tuple(_without_text(d, it.items, names, layer)))
        elif any(fnmatch.fnmatchcase(layer, name) for name in names) or (
            text and written and style and style == _OWN.get(written, _Own()).after
        ):
            continue
        elif text and style in names:
            own = _OWN.get(style, _Own())
            last = getattr(out[-1], "style", "") if out else ""
            tag = bool(own.before) and isinstance(last, str) and fnmatch.fnmatchcase(
                last, own.before)  # fmt: skip
            if tag:
                out.pop()
            if tag or own.alone:
                written = style
                continue
        written = ""
        out.append(it)
    return out
