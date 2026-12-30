"""What an architect changed on a floor between one issue of the building and the next.

A design is drawn over somebody else's building, and the building keeps changing. ``compare``
takes a floor of the last issue and the same floor of the new one, and lists what is added, removed,
moved, resized, renamed or rated differently: rooms, walls, doors, columns, shafts, expansion
joints and furniture. ``overlay`` draws the list on the new floor, as it was in blue and as it is
in red.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> def issue(wide, *more):
...     office = Space("work-area", "201", rect(0, 0, wide, 4000), source_id="ifc:office")
...     return Layout(Floor("Level 2", rect(0, 0, 9000, 6000), [*more]), [office])
>>> column = Keepout("C1", rect(5000, 5000, 400, 400), "column")
>>> for change in compare(issue(5000), issue(6000, column)):
...     print(change.number, change.message)
1 Room 201 is resized, from 20 to 24 m².
2 Column C1 is added.

**How the two are matched.** By the ids of the model the floors were read from (``source_id``),
which an architect's program keeps from one issue to the next. What has no counterpart by its id is
matched by its kind and name, where one stands in the same place or is the only one of its name, so
an issue exported with new ids can still be compared.

**A model that was moved.** When most of the floor went the same way by the same distance, the
architect moved the model's origin and not the building. ``compare`` says so once, first, and
compares the rest as if it had not.

Everything here is about the building. ``layout_changes`` compares two layouts of your own
design, racks and trays included, ``versions.diff`` two versions of it, and ``draw.diff`` any two
drawings.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from math import hypot
from typing import TYPE_CHECKING, Literal

from ..draw import Circle, Drawing, Group, Line, Meta, Polygon, Style, Text
from ..draw.diff import NEW, OLD
from ..errors import ICTDesignError
from ..geometry.plan import Point, area_and_centroid, bounding_box, polygon_area
from .uses import use_of

if TYPE_CHECKING:  # typed here only: cabling is over spaces
    from ..cabling.work_areas import Furniture
    from .floor import Layout

__all__ = ["FloorChange", "ReissueError", "compare", "overlay"]

SAME_MM = 5.0  # less than this is how a program rounds, not a change
_ORDER = ("floor", "room", "wall", "door", "column", "shaft")  # the rest come after, furniture last


class ReissueError(ICTDesignError):
    """Two floors that can't be compared."""


@dataclass(frozen=True, slots=True)
class FloorChange:
    """One difference between two issues of a floor, by its ``number`` in the list.

    ``kind`` is what happened to the part: it is ``added`` or ``removed``, ``moved`` as it was,
    ``resized`` when its outline is another one, or ``changed`` in what the model says of it, such
    as a room's name or a wall's fire rating. ``part`` is what it is (``room``, ``wall``, ``door``,
    ``column``, ``furniture`` and so on, or ``floor`` for all of it at once), ``name`` its name now
    and ``source_id`` its id in the model. ``message`` says it in words. ``before`` and ``after``
    are its outlines in the layout's coordinates; one that isn't there is empty."""

    number: int
    kind: Literal["added", "removed", "moved", "resized", "changed"]
    part: str
    name: str
    message: str
    before: tuple[Point, ...] = ()
    after: tuple[Point, ...] = ()
    source_id: str = ""


@dataclass(frozen=True, slots=True)
class _Part:
    """A part of a floor to match: what is told of it is in ``says``, by the words to say it."""

    kind: str
    name: str
    outline: tuple[Point, ...]
    source_id: str
    says: tuple[tuple[str, str], ...] = ()

    @property
    def middle(self) -> Point:
        return area_and_centroid(self.outline)[1]

    @property
    def called(self) -> str:
        name = self.name or "with no name"
        kind = "" if self.kind == "furniture" else self.kind.replace("-", " ")
        named = name if kind and name.casefold().startswith(kind) else f"{kind} {name}".strip()
        return named[:1].upper() + named[1:]


def _parts(floor: Layout, furniture: Iterable[Furniture]) -> list[_Part]:
    out = []
    for s in floor.spaces:
        use = u.name if (u := use_of(s)) else ""
        height = f"{s.ceiling_mm:,.0f} mm" if s.ceiling_mm else ""
        says = (("use", use), ("tenant", s.tenant), ("ceiling", height))
        out.append(_Part("room", s.name, s.outline, s.source_id, says))
    hours = {b.name: b.rating_h for b in floor.barriers}
    for k in floor.floor.keepouts:
        rated = f"{hours[k.name]:g} h" if hours.get(k.name) else ""
        out.append(_Part(k.kind, k.name, k.outline, k.source_id, (("fire rating", rated),)))
    for j in floor.floor.joints:
        if j.source_id:  # one the hall's file gives is not the building's to change
            likely = j.name.startswith("Likely joint")
            strips = replace(j, width_mm=None).strips()  # its width may be the file's
            x0, y0, x1, y1 = bounding_box([p for b in strips for p in (b[:2], b[2:])])
            out.append(_Part("likely joint" if likely else "expansion joint", j.name,
                             ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), j.source_id))  # fmt: skip
    out += [_Part("furniture", f.name or f.kind, f.outline, f.source_id) for f in furniture]
    return [p for p in out if len(p.outline) > 2]


def _by_name(gone: list[_Part], come: list[_Part], shift: Point) -> list[tuple[_Part, _Part]]:
    """Pairs of the parts left over, which it takes out of both lists: those of one name in the same
    place, then the only one of a name, then one of the same kind in the same place."""
    pairs = []
    for by_name, by_place in ((True, True), (True, False), (False, True)):
        news = _grouped(come, by_name)
        for key, olds in _grouped(gone, by_name).items():
            left = news.get(key, [])
            only = len(olds) == len(left) == 1
            for old in olds:
                was = _moved(old.outline, shift)
                fits = (p for p in left if (_alike(was, p.outline) if by_place else only))
                if new := next(fits, None):
                    pairs.append((old, new))
                    left.remove(new)
        # By which they are and not by what they say: two chairs may say the same.
        taken = {id(p) for pair in pairs for p in pair}
        for ps in (gone, come):
            ps[:] = [p for p in ps if id(p) not in taken]
    return pairs


def _grouped(parts: list[_Part], by_name: bool) -> dict[tuple[str, str], list[_Part]]:
    out: dict[tuple[str, str], list[_Part]] = {}
    for p in parts:
        out.setdefault((p.kind, p.name if by_name else ""), []).append(p)
    return out


def _match(olds: list[_Part], news: list[_Part], shift: Point = (0.0, 0.0)):
    """Each old part with its new one, and what is left of either."""
    by_id = {p.source_id: p for p in news if p.source_id}
    pairs = [(p, by_id[p.source_id]) for p in olds if p.source_id in by_id]
    used = {id(p) for pair in pairs for p in pair}
    gone, come = ([p for p in ps if id(p) not in used] for ps in (olds, news))
    pairs += _by_name(gone, come, shift)
    return pairs, gone, come


def _moved(outline: tuple[Point, ...], by: Point) -> tuple[Point, ...]:
    return tuple((x + by[0], y + by[1]) for x, y in outline)


def _to_side(p: Point, a: Point, b: Point) -> float:
    """How far a point is from a side of an outline."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1.0)
    along = min(max(along, 0.0), 1.0)
    return hypot(p[0] - a[0] - along * dx, p[1] - a[1] - along * dy)


def _alike(a: tuple[Point, ...], b: tuple[Point, ...]) -> bool:
    """Whether two outlines are the same but for rounding, wherever each starts and whatever extra
    corners it has along a side."""
    for one, other in ((a, b), (b, a)):
        sides = list(zip(other, (*other[1:], other[0]), strict=True))
        if any(min(_to_side(p, *s) for s in sides) > SAME_MM for p in one):
            return False
    return True


def _offset(old: _Part, new: _Part) -> Point:
    (x0, y0), (x1, y1) = old.middle, new.middle
    return x1 - x0, y1 - y0


def _common(pairs: list[tuple[_Part, _Part]]) -> Point:
    """How far most of the floor went, or nowhere."""
    if len(pairs) < 3:
        return 0.0, 0.0
    steps = [_offset(a, b) for a, b in pairs]
    step = max(Counter((round(x / SAME_MM), round(y / SAME_MM)) for x, y in steps).items(),
               key=lambda n: n[1])[0]  # fmt: skip
    with_it = [s for s in steps if hypot(s[0] - step[0] * SAME_MM, s[1] - step[1] * SAME_MM)
               <= 2 * SAME_MM]  # fmt: skip
    if step == (0, 0) or 2 * len(with_it) <= len(pairs):
        return 0.0, 0.0
    x, y = (sorted(v)[len(v) // 2] for v in zip(*with_it, strict=True))
    return x, y


def _far(mm: float) -> str:
    if mm < 995:
        return f"{mm:.0f} mm"
    return f"{mm / 1000:.2f}".rstrip("0").rstrip(".") + " m"


def _way(by: Point) -> str:
    """``1.2 m east and 300 mm north``, with north up the page."""
    said = [f"{_far(abs(v))} {ways[v < 0]}"
            for v, ways in zip(by, (("east", "west"), ("south", "north")), strict=True)
            if abs(v) > SAME_MM]  # fmt: skip
    return " and ".join(said)


def _areas(old: _Part, new: _Part) -> str:
    a, b = (polygon_area(p.outline) / 1e6 for p in (old, new))
    if old.kind != "room":
        return ""
    if f"{a:.1f}" == f"{b:.1f}":
        return f", with the same {b:.3g} m²" if b >= 0.1 else ""
    return ", from {} to {} m²".format(*(f"{v:.1f}".removesuffix(".0") for v in (a, b)))


def _different(old: _Part, new: _Part, shift: Point) -> list[tuple[str, str]]:
    """What happened to a part that is in both: the kind of each change, and its words."""
    out, name = [], new.called
    was = _moved(old.outline, shift)
    if not _alike(was, new.outline):
        dx, dy = _offset(replace(old, outline=was), new)
        if _alike(_moved(was, (dx, dy)), new.outline):
            out.append(("moved", f"{name} is moved {_way((dx, dy))}."))
        else:
            out.append(("resized", f"{name} is resized{_areas(old, new)}."))
    if old.name != new.name:
        out.append(("changed", f"{old.called} is now named {new.name or 'nothing'}."))
    told = dict(old.says)
    for what, now in new.says:
        if (before := told.get(what, "")) != now:
            said = f"“{before}” to “{now}”" if before and now else ""
            words = f"changes from {said}" if said else f"is now “{now}”" if now else "is taken out"
            out.append(("changed", f"The {what} of {name[:1].lower() + name[1:]} {words}."))
    return out


def compare(before: Layout, after: Layout, *, furniture_before: Iterable[Furniture] = (),
            furniture_after: Iterable[Furniture] = ()) -> list[FloorChange]:  # fmt: skip
    """What changed on a floor from one issue of the building to the next.

    Parameters
    ----------
    before
        The floor in the last issue, as ``ifc.site.building_from_ifc`` reads it.
    after
        The same floor in the new issue.
    furniture_before
        The furniture that was on it (``ifc.furniture``).
    furniture_after
        The furniture that is on it now.

    Returns
    -------
    list[FloorChange]
        The changes, numbered from 1: rooms first, then walls, doors, columns and the rest, and the
        furniture last. Shifts of up to 5 mm are left out.

    Examples
    --------
    >>> from ictdesign.cabling.work_areas import Furniture
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> level = Layout(Floor("Level 2", rect(0, 0, 9000, 6000)))
    >>> was = Furniture("desk", rect(0, 0, 1500, 750), "Desk", "ifc:1")
    >>> now = Furniture("desk", rect(1200, 0, 1500, 750), "Desk", "ifc:1")
    >>> compare(level, level, furniture_before=[was], furniture_after=[now])[0].message
    'Desk is moved 1.2 m east.'
    """
    olds, news = _parts(before, furniture_before), _parts(after, furniture_after)
    shift = _common(_match(olds, news)[0])
    pairs, gone, come = _match(olds, news, shift)
    found: list[FloorChange] = []

    def say(kind, p: _Part, message: str, was=(), now=()) -> None:
        found.append(FloorChange(0, kind, p.kind, p.name, message, was, now, p.source_id))

    for old, new in pairs:
        for kind, message in _different(old, new, shift):
            say(kind, new, message, _moved(old.outline, shift), new.outline)
    for p in gone:
        say("removed", p, f"{p.called} is removed.", was=_moved(p.outline, shift))
    for p in come:
        say("added", p, f"{p.called} is added.", now=p.outline)

    def order(c: FloorChange) -> tuple:
        rank = _ORDER.index(c.part) if c.part in _ORDER else len(_ORDER) + (c.part == "furniture")
        x, y, *_ = bounding_box(c.after or c.before)
        return rank, round(y), round(x)

    found.sort(key=order)
    if any(shift):
        name = after.floor.name
        words = f"All of {name} is drawn {_way(shift)} of where it was. That is left out below."
        found.insert(0, FloorChange(0, "moved", "floor", name, words))
    return [replace(c, number=n) for n, c in enumerate(found, 1)]


def overlay(drawing: Drawing, changes: Iterable[FloorChange]) -> Drawing:
    """The changes over a drawing of the new floor: each part as it was in blue and dashed, and as
    it is in red, with its number in the list.

    Parameters
    ----------
    drawing
        The new floor, from ``floor_plan`` or ``cabling.work_areas.plan``. It isn't changed.
    changes
        What ``compare`` found.

    Returns
    -------
    Drawing
        The floor with the changes on layers of their own, ``changes/was``, ``changes/now`` and
        ``changes/numbers``.

    Raises
    ------
    ReissueError
        If the drawing is not in millimeters, as a floor plan is.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect
    >>> column = Keepout("C1", rect(5000, 5000, 400, 400), "column")
    >>> old, new = (Layout(Floor("Level 2", rect(0, 0, 9000, 6000), k)) for k in ([], [column]))
    >>> d = overlay(floor_plan(new), compare(old, new))
    >>> [layer.name for layer in d.layer_tree() if layer.name == "changes"]
    ['changes']
    """
    if drawing.units != "mm":
        raise ReissueError(f"Give the floor plan in millimeters, not in {drawing.units}.")
    u = drawing.view[2] / 1000
    items: list = []
    taken: list[Point] = []
    for c in changes:
        if not (c.before or c.after):
            continue
        marks: list = []
        same = c.kind == "changed"  # its outline is the same
        if c.before and not same:
            was = "change-was-room" if c.part == "room" else "change-was"  # with much in it
            marks.append(Polygon(c.before, style=was))
        if c.after:
            marks.append(Polygon(c.after, style="change-now"))
        (x0, y0), (x1, y1) = (area_and_centroid(o)[1] for o in (c.before or c.after,
                                                                 c.after or c.before))  # fmt: skip
        if c.kind == "moved" and hypot(x1 - x0, y1 - y0) > 12 * u:
            marks.append(Line(x0, y0, x1, y1, arrow="end", style="change-way"))
        now = c.after or c.before
        at = area_and_centroid(now)[1] if c.part == "room" else bounding_box(now)[:2]
        while any(hypot(at[0] - x, at[1] - y) < 20 * u for x, y in taken):  # beside the last one
            at = at[0] + 21 * u, at[1]
        taken.append(at)
        number = "change-number-was" if c.kind == "removed" else "change-number"
        marks += [Circle(*at, 9 * u, style=number),
                  Text(*at, str(c.number), 11 * u, style="change-number-text")]  # fmt: skip
        meta = Meta(id=f"change-{c.number}", kind="change", data=(("name", c.message),))
        items.append(Group(tuple(marks), meta=meta))
    styles = {
        "change-was": Style(layer="changes/was", fill=OLD, stroke=OLD, width=2 * u, opacity=0.25,
                            dash=True),
        "change-was-room": Style(layer="changes/was", stroke=OLD, width=2 * u, dash=True),
        "change-now": Style(layer="changes/now", stroke=NEW, width=2.4 * u),
        "change-way": Style(layer="changes/now", stroke=NEW, width=1.4 * u),
        "change-number": Style(layer="changes/numbers", fill=NEW, stroke="#ffffff", width=1.5 * u),
        "change-number-was": Style(layer="changes/numbers", fill=OLD, stroke="#ffffff",
                                   width=1.5 * u),
        "change-number-text": Style(layer="changes/numbers", color="#ffffff"),
    }  # fmt: skip
    return replace(drawing, items=[*drawing.items, *items], styles={**drawing.styles, **styles})
