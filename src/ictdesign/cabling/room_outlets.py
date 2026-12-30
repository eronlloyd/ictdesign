"""Outlets, access points and cameras for each room of a floor, from what the room is for.

A building read from an architect's model says what its rooms are for (``spaces.uses``) long before
anyone draws a desk. ``propose`` gives each room a first set of outlets by a table of rules
(``data/room_outlets.toml``), for a person to accept, move or turn down, and ``check`` finds the
rooms with fewer than their rules ask for.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> office = Space("work-area", "201", rect(0, 0, 5000, 4000), use="office")
>>> shop = Space("work-area", "202", rect(5000, 0, 10000, 8000), use="retail")
>>> level = Layout(Floor("Level 2", rect(0, 0, 15000, 8000)), [office, shop])
>>> [(w.room, w.symbol, w.count) for w in wanted(level)]  # doctest: +NORMALIZE_WHITESPACE
[('201', 'outlet', 2), ('202', 'outlet', 2), ('202', 'access-point', 1), ('202', 'camera', 1)]
>>> level.outlets += propose(level)
>>> [(o.tag, o.use, o.mounting) for o in level.outlets]  # doctest: +NORMALIZE_WHITESPACE
[('201-1', 'data', 'wall'), ('201-2', 'data', 'wall'), ('202-1', 'data', 'wall'),
 ('202-2', 'data', 'wall'), ('202-AP1', 'wireless', 'ceiling'), ('202-C1', 'security', 'ceiling')]
>>> check(level)
[]

**The rules are starting values, to edit.** Most are ours and no standard gives them: how many
people a shop's back office holds is the owner's to say. They give a floor its first count of ports
and cable. They are not a coverage design for wireless (``network.wireless`` is) or a security
review. Change one with ``dataclasses.replace``, or keep a project's own file and read it with
``read_rules``:

>>> from dataclasses import replace
>>> mine = [replace(r, each_m2=5) if (r.use, r.symbol) == ("office", "outlet") else r
...         for r in rules()]
>>> [w.count for w in wanted(level, rules=mine) if w.room == "201"]
[4]

**Furniture says it better.** Where a model shows the desks and tables of a room, give their
``cabling.work_areas`` as ``areas``: the data outlets of that room are then theirs, and the rules
only add the rest.
"""

import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, fields
from math import ceil, dist
from pathlib import Path

from .._reading import toml
from ..data import rows
from ..errors import ICTDesignError
from ..geometry.plan import area_and_centroid, inside
from ..markups.design import SYMBOLS
from ..markups.outlets import CEILING, outlet_for, spread, use_for
from ..precision import EPS
from ..spaces.floor import Layout, Space
from ..spaces.uses import use, use_of
from .horizontal import Outlet, Problem
from .work_areas import PlacedWorkArea

__all__ = ["Rule", "RuleError", "Wanted", "check", "propose", "read_rules", "rules", "wanted"]

Point = tuple[float, float]
MOST = 5000  # of one thing in a room
_APART_MM = 1000  # between two things on a ceiling, so an access point and a camera don't meet
_NAMES = {"outlet": "outlet", "floor-box": "floor box", "access-point": "access point",
          "camera": "camera", "speaker": "speaker", "card-reader": "card reader",
          "display": "display outlet"}  # fmt: skip
# After the room's name in a tag: 201-1, 201-AP1.
_TAGS = {"outlet": "", "floor-box": "", "access-point": "AP", "camera": "C", "speaker": "S",
         "card-reader": "CR", "display": "D"}  # fmt: skip


class RuleError(ICTDesignError):
    """A rule for a room use or a symbol the library doesn't know, or with an area it can't use."""


@dataclass(frozen=True, slots=True)
class Rule:
    """What a room of a ``use`` (``spaces.uses``) starts with: a ``symbol``
    (``markups.design.SYMBOLS``) for each ``each_m2`` of its area, rounded up, unless it is smaller
    than ``from_m2``. ``source`` says where that comes from."""

    use: str
    symbol: str
    each_m2: float
    from_m2: float = 0.0
    source: str = ""

    def __post_init__(self):
        use(self.use)  # refuses one that isn't there
        if self.symbol not in SYMBOLS:
            raise RuleError(f"“{self.symbol}” is not a symbol: use {', '.join(SYMBOLS)}.")
        if not self.each_m2 > 0 or not self.from_m2 >= 0:
            raise RuleError(f"The rule for {self.symbol} in {self.use} needs an area above 0 for "
                            "each, and none below 0 to start from.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Wanted:
    """What a ``rule`` asks for in a ``space``: a place on the plan for each (``points``), and how
    many the room ``has`` now."""

    space: Space
    rule: Rule
    points: tuple[Point, ...]
    has: int

    @property
    def room(self) -> str:
        """The room's name."""
        return self.space.name

    @property
    def symbol(self) -> str:
        """What it asks for."""
        return self.rule.symbol

    @property
    def count(self) -> int:
        """How many it asks for."""
        return len(self.points)


def rules() -> tuple[Rule, ...]:
    """The library's starting rules.

    Returns
    -------
    tuple[Rule, ...]
        The rows of ``data/room_outlets.toml``.
    """
    return tuple(Rule(**r) for r in rows("room_outlets", "rule"))


def read_rules(path: str | Path) -> tuple[Rule, ...]:
    """A project's own rules, from a TOML file with the ``[[rule]]`` rows of
    ``data/room_outlets.toml``. They take the place of the library's.

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    tuple[Rule, ...]
        The rules, in the file's order.

    Raises
    ------
    RuleError
        The file isn't TOML or has no rules, or a rule has a field that isn't one, lacks one, or
        gives a value the library can't use.
    """
    try:
        found = toml(Path(path).read_text(encoding="utf-8")).get("rule")
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise RuleError(f"{Path(path).name} is not a TOML file: {e}") from None
    if not isinstance(found, list) or not found:
        raise RuleError(f"{Path(path).name} has no [[rule]] rows.")
    known = [f.name for f in fields(Rule)]
    out = []
    for n, r in enumerate(found, 1):
        if not isinstance(r, dict):
            raise RuleError(f"Rule {n} is not a table.")
        if wrong := [k for k in r if k not in known]:
            raise RuleError(f"Rule {n} has a field “{wrong[0]}”; one of {', '.join(known)}.")
        if missing := [k for k in ("use", "symbol", "each_m2") if k not in r]:
            raise RuleError(f"Rule {n} has no {missing[0]}.")
        if not all(type(r.get(k, 0)) in (int, float) for k in ("each_m2", "from_m2")):
            raise RuleError(f"Rule {n} needs its areas as numbers.")
        out.append(Rule(**r))
    return tuple(out)


def wanted(layout: Layout, areas: Sequence[PlacedWorkArea] = (), *,
           rules: Iterable[Rule] | None = None) -> list[Wanted]:  # fmt: skip
    """What the rules ask for in each room of a floor.

    Parameters
    ----------
    layout
        The floor, with what its rooms are for.
    areas
        The work areas its furniture makes. The rules place no data outlets in their rooms.
    rules
        The rules; the library's when none are given.

    Returns
    -------
    list[Wanted]
        One for each rule that a room falls under, in the order of the rooms and then the rules. A
        room whose use isn't known has none (``spaces.uses.unknown`` lists those), and neither has
        one that is divided into others.

    Raises
    ------
    RuleError
        A rule asks for more than ``MOST`` in one room, as one with a slip in its area does.
    """
    table = _library() if rules is None else tuple(rules)
    furnished = {a.room for a in areas}
    divided = {id(s.parent) for s in layout.spaces if s.parent is not None}
    out = []
    for s in layout.spaces:
        what = use_of(s)
        if what is None or id(s) in divided:
            continue
        for r in table:
            if r.use != what.slug or s.area_m2 < r.from_m2:
                continue
            if (n := ceil(s.area_m2 / r.each_m2 - EPS)) > MOST:
                raise RuleError(f"The rule for {r.symbol} in {r.use} asks for {n} in {s.name}: "
                                f"{MOST} is the most.")  # fmt: skip
            serves = use_for(r.symbol)
            if serves == "data" and s.name in furnished:
                continue
            has = len(_there(layout, s, r.symbol))
            out.append(Wanted(s, r, spread(layout, s, r.symbol, n), has))
    return out


_library = rules  # the function, where an argument has its name


def propose(layout: Layout, areas: Sequence[PlacedWorkArea] = (), *,
            rules: Iterable[Rule] | None = None, media: str = "cat6a") -> list[Outlet]:  # fmt: skip
    """The outlets each room still needs by the rules, for a person to accept or move.

    Parameters
    ----------
    layout
        The floor. It isn't changed: add what you accept to ``layout.outlets``.
    areas
        The work areas its furniture makes. ``work_areas.propose`` gives theirs.
    rules
        The rules; the library's when none are given.
    media
        The media of every jack.

    Returns
    -------
    list[Outlet]
        The outlets, each tagged with its room's name and a number: ``201-1`` for a data outlet,
        ``201-AP1`` for an access point. In a room that has some, the new ones are those farthest
        from them.
    """
    taken = {o.tag for o in layout.outlets} | {a.name for a in areas}
    out: list[Outlet] = []
    for w in wanted(layout, areas, rules=rules):
        need = w.count - w.has
        if need <= 0:
            continue
        there = [(o.x_mm, o.y_mm) for o in _there(layout, w.space, w.symbol)]
        far = sorted(w.points, key=lambda p: -min((dist(p, q) for q in there), default=0.0))
        keep = set(far[:need])
        n = 0
        for p in w.points:
            if p not in keep:
                continue
            n += 1
            while (tag := f"{w.room}-{_TAGS[w.symbol]}{n}") in taken:
                n += 1
            taken.add(tag)
            if w.symbol in CEILING:
                p = _beside(p, w.space, [*layout.outlets, *out])
            out.append(outlet_for(w.symbol, tag, p, w.space, media))
    return out


def _there(layout: Layout, space: Space, symbol: str) -> list[Outlet]:
    """The outlets of a room that do what a symbol's would: they serve the same thing and are on the
    ceiling, or not, as it is. An outlet that names no room is in the one it stands in. Where rooms
    share a name, those nearest to it."""
    serves, above = use_for(symbol), symbol in CEILING
    same = [s for s in layout.spaces if s.name == space.name]
    found = [o for o in layout.outlets if o.use == serves
             and (o.space == space.name if o.space else inside((o.x_mm, o.y_mm), space.outline))
             and (o.mounting == "ceiling") == above]  # fmt: skip
    if len(same) == 1:
        return found
    middle = area_and_centroid(space.outline)[1]
    others = [area_and_centroid(s.outline)[1] for s in same if s is not space]
    out = []
    for o in found:
        p = (o.x_mm, o.y_mm)
        if inside(p, space.outline) or all(dist(p, middle) < dist(p, q) for q in others):
            out.append(o)
    return out


def _beside(p: Point, space: Space, others: Iterable[Outlet]) -> Point:
    """A place on the ceiling clear of what is there: this one, or the first clear one beside it."""
    there = [(o.x_mm, o.y_mm) for o in others if o.mounting == "ceiling"]
    ways = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
    for x, y in ((p[0] + a * _APART_MM, p[1] + b * _APART_MM) for a, b in ways):
        if inside((x, y), space.outline) and all(dist((x, y), q) >= _APART_MM for q in there):
            return x, y
    return p


def check(layout: Layout, areas: Sequence[PlacedWorkArea] = (), *,
          rules: Iterable[Rule] | None = None) -> list[Problem]:  # fmt: skip
    """The rooms with fewer outlets, access points or cameras than the rules ask for.

    Parameters
    ----------
    layout
        The floor, its outlets in ``layout.outlets``.
    areas
        The work areas its furniture makes. ``work_areas.check`` checks theirs.
    rules
        The rules; the library's when none are given.

    Returns
    -------
    list[Problem]
        A ``room-outlets`` warning for each, as a rule is only a starting value.
    """
    out = []
    for w in wanted(layout, areas, rules=rules):
        if w.has < w.count:
            name = _NAMES[w.symbol]
            what = use(w.rule.use).name.lower()
            out.append(Problem("room-outlets", f"{w.room} ({what}) has {w.has} "
                               f"{name}{_s(w.has, name)}; its rule asks for {w.count}.",
                               (w.room,), "warning", source=w.rule.source))  # fmt: skip
    return out


def _s(n: int, name: str) -> str:
    return "" if n == 1 else "es" if name.endswith("x") else "s"
