"""Rule files: what a layout must meet and what makes one better, kept apart from the code that
finds it (#980).

A rule file is TOML with three kinds of rule:

* ``[[setting]]``: a size a search works within, such as the narrowest aisle, with the other
  values it may ``try``;
* ``[[limit]]``: a ``measure`` every layout must keep ``at_most`` or ``at_least`` a value, with
  the values it may ``try`` too;
* ``[[goal]]``: a ``measure`` to have the ``most`` or the ``least`` of. The first goal decides;
  the next one only breaks a tie.

Every setting and limit says where it comes from (``basis``, one of ``BASES``), ``why`` it is
there, and who has to agree before it changes (``ask``). A code or a standard has a ``source``,
the document and clause. Any other rule is ours, and is never left standing alone: ``tied_to``
names the standard or code value it goes by, and how (the same, stricter, a multiple of it).
``ask = "nobody"`` fixes it: ``RuleSet.changed`` refuses to touch it, whoever asks. A project's
file ``extends`` another and holds only what differs.

A setting or a limit may also have a ``recommended`` value, on the better side of what it allows. A
layout between the two passes, and ``Judgment.advice`` says how far it is from the recommended one.
In place of a number, a value may follow another: ``{rule = "aisle-min", plus = 600}``, or a
dimension of the hall's deepest, widest or tallest cabinet, ``{cabinet = "depth_mm", times = 1.5}``
(``Follows``). It changes when that one does.

A limit or a goal names a **measure**: a function of what is judged, with its arguments in the
file, so most new rules need no code. ``measures()`` lists them, and ``@measure(unit)`` adds one.
What is judged is a laid-out floor (``spaces.floor.Layout``), or a cable tray study of one
(``routing.tray_study.TrayStudy``), which can be measured for its cables too. ``RuleSet.judge``
measures one, and ``rank`` puts several in order, the same order each time.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing.catalog import hall
>>> from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_study
>>> rules = loads('''
... format = "ictdesign.layout-rules"
... schema = 1
... name = "Two rows"
...
... [[limit]]
... id = "fill"
... name = "Fullest tray"
... measure = "tray_fill_pct"
... at_most = 50
... basis = "owner"
... tied_to = "ANSI/TIA-569, 50 % maximum fill: the same"
... why = "Room to add cables later"
... ask = "owner"
...
... [[goal]]
... id = "cord"
... name = "Average cable length"
... measure = "cable_length_m"
... args = {stat = "mean"}
... want = "least"
... ''')
>>> one = tray_study(hall(2, 3), [TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))],
...                  [TrayRoute("Row 1", "R000", "R102")], [Load("Cat 6A", "Row 1", 400)])
>>> print(rules.judge(one).problems[0])
error (fill): Fullest tray is 60.8 %; the limit is at most 50 %. To change it, ask: owner.
>>> two = one.add_tier("Row 1").move("Cat 6A", 200, route="Row 1", to_tier=2)
>>> rules.judge(two).ok, [j.subject is two for j in rank(rules, [one, two])]
(True, [True, False])
"""

from __future__ import annotations

import hashlib
import inspect
import json
import math
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..._reading import toml
from ...geometry.plan import bounding_box
from ...precision import at_least, within
from ...problems import Problem
from ...spaces.keys import rack_name
from ..reference import PlanningError

if TYPE_CHECKING:
    from ...routing.tray_study import TrayStudy
    from ...spaces.floor import Layout

__all__ = ["BASES", "FIXED", "FORMAT", "SCHEMA", "Follows", "Goal", "Judgment", "Limit", "Measure",
           "RuleError", "RuleSet", "Setting", "load", "loads", "measure", "measures",
           "rank"]  # fmt: skip

FORMAT = "ictdesign.layout-rules"
SCHEMA = 1
BASES = ("code", "standard", "owner", "engineering", "assumed")
FIXED = "nobody"  # the ``ask`` of a rule that can't be changed

Value = int | float | tuple[int | float, ...]


class RuleError(PlanningError, ValueError):
    """A rule file that can't be used, a change its rules don't allow, or a measure that can't
    be taken. The message lists everything wrong, a line each."""


# --- measures ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Measure:
    """Something a rule can measure: its ``name``, the ``unit`` it gives, the ``args`` a rule may
    set and those it must (``required``), and the ``function`` of what is judged."""

    name: str
    unit: str
    function: Callable[..., float]
    args: tuple[str, ...]
    required: tuple[str, ...]


# which rules come first: in every result and every set of sheets
CODE_WINS = ("these limits are design choices. Where the adopted code or the authority having "
             "jurisdiction asks for more, that wins.")  # fmt: skip
_CABINET = ("width_mm", "depth_mm", "height_mm")
_MEASURES: dict[str, Measure] = {}
_OF_CABLES = ("tray_fill_pct", "limit_used_pct", "cable_length_m", "shared_tray_m")


def measure(unit: str) -> Callable[[Callable[..., float]], Callable[..., float]]:
    """Register a function as a measure, named after it. It takes what is judged, then the
    arguments a rule may set. Defining the same function again replaces it.

    Parameters
    ----------
    unit
        The unit it gives, as a rule's message shows it (``"m"``, ``"%"``).

    Returns
    -------
    Callable
        The decorator, which gives the function back unchanged.

    Raises
    ------
    RuleError
        Another function is already a measure of that name.
    """

    def add(f: Callable[..., float]) -> Callable[..., float]:
        name = f.__name__
        old = _MEASURES.get(name)
        if old and (old.function.__module__, old.function.__qualname__) != (
            f.__module__, f.__qualname__):  # fmt: skip
            raise RuleError(f"There is already a measure called {name}.")
        given = list(inspect.signature(f).parameters.values())[1:]
        _MEASURES[name] = Measure(
            name, unit, f, tuple(p.name for p in given),
            tuple(p.name for p in given if p.default is p.empty))  # fmt: skip
        return f

    return add


def measures() -> dict[str, Measure]:
    """Every measure a rule can name, by name."""
    return dict(sorted(_MEASURES.items()))


@measure("%")
def tray_fill_pct(study: TrayStudy, pathway: str = "*", tray_tier: int | None = None) -> float:
    """The fill of the fullest stretch of tray, to 0.01 %, with everything in.

    Parameters
    ----------
    study
        The tray study.
    pathway
        Only the pathways so named; ``*`` stands for any letters (``"Row *"``).
    tray_tier
        Only this tray tier.

    Returns
    -------
    float
        The fill in percent; 0 when no such tray carries a cable.
    """
    return max((f.fill_pct for f in study.fills()
                if fnmatchcase(f.pathway, pathway) and tray_tier in (None, f.tier)),
               default=0.0)  # fmt: skip


@measure("%")
def limit_used_pct(study: TrayStudy, pathway: str = "*", tray_tier: int | None = None) -> float:
    """The most any stretch of tray uses of its own limit, with everything in: 100 % is full.
    A tray's own limit is lower than the standard's where a pulling grip must pass.

    Parameters
    ----------
    study
        The tray study.
    pathway
        Only the pathways so named; ``*`` stands for any letters (``"Row *"``).
    tray_tier
        Only this tray tier.

    Returns
    -------
    float
        The share in percent; 0 when no such tray carries a cable.
    """
    return max((100 * s.fill.fill_pct / s.fill.limit_pct for s in study.stretches()
                if s.fill.limit_pct and fnmatchcase(s.fill.pathway, pathway)
                and tray_tier in (None, s.fill.tier)), default=0.0)  # fmt: skip


@measure("m")
def cable_length_m(study: TrayStudy, assembly: str = "*", stat: str = "max") -> float:
    """How far the cables run along their routes, slack included.

    Parameters
    ----------
    study
        The tray study.
    assembly
        Only the assemblies so named; ``*`` stands for any letters.
    stat
        ``"max"``, ``"mean"`` (each cable counted once) or ``"total"``.

    Returns
    -------
    float
        The length in meters; 0 when there is no such cable.
    """
    runs = [(study.routes[x.route].length_mm / 1000, x.quantity)
            for x in study.loads if fnmatchcase(x.assembly, assembly) and x.quantity]  # fmt: skip
    total = sum(m * n for m, n in runs)
    if stat == "max":
        return max((m for m, _ in runs), default=0.0)
    if stat == "total":
        return total
    if stat == "mean":
        return total / sum(n for _, n in runs) if runs else 0.0
    raise RuleError(f"cable_length_m: stat is max, mean or total, not {stat!r}.")


@measure("m")
def shared_tray_m(study: TrayStudy, a: str, b: str) -> float:
    """The length of tray that carries cables of two groups of racks, such as the trunks of two
    MDAs, in any tray tier (``planning.floor.diverse_paths``).

    Parameters
    ----------
    study
        The tray study.
    a, b
        The names of the racks in each group; ``*`` stands for any letters (``"MDA-A*"``).

    Returns
    -------
    float
        The length in meters; 0 when they share none.
    """
    from .diverse_paths import shared_m

    return shared_m(study, a, b)


@measure("racks")
def racks(design: TrayStudy | Layout, name: str = "*") -> float:
    """How many racks stand on the floor.

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    name
        Only the racks so named; ``*`` stands for any letters.

    Returns
    -------
    float
        The number of racks.
    """
    return len(_boxes(design, name))


@measure("areas")
def areas(design: TrayStudy | Layout, name: str = "*", block: str = "*") -> float:
    """How many areas a layout has, such as pods (``"Pod *"``) or MDAs (``"MDA *"``), as
    ``planning.floor.pods`` names them.

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    name
        Only the areas so named; ``*`` stands for any letters.
    block
        Only the pods of these kinds of block, in a hall that mixes several
        (``planning.floor.mixed``).

    Returns
    -------
    float
        The number of areas.
    """
    return sum(fnmatchcase(s.name, name) and fnmatchcase(s.block, block)
               for s in _layout(design).spaces)  # fmt: skip


@measure("m")
def gap_m(design: TrayStudy | Layout, a: str, b: str) -> float:
    """The clear floor between the nearest racks of two groups, such as two MDAs.

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    a, b
        The names of the racks in each group; ``*`` stands for any letters (``"MDA-A*"``).

    Returns
    -------
    float
        The gap in meters, corner to corner where they are not in line; 0 where they touch.

    Raises
    ------
    RuleError
        A group has no rack.
    """
    groups = [_boxes(design, n) for n in (a, b)]
    for name, found in zip((a, b), groups, strict=True):
        if not found:
            raise RuleError(f"gap_m: no rack is called {name!r}.")
    return min(((max(q[0] - p[2], p[0] - q[2], 0.0) ** 2
                 + max(q[1] - p[3], p[1] - q[3], 0.0) ** 2) ** 0.5)
               for p in groups[0] for q in groups[1]) / 1000  # fmt: skip


@measure("m")
def walk_m(design: TrayStudy | Layout, doors: str = "*", way_mm: float = 915,
           one_blocked: bool = False) -> float:  # fmt: skip
    """The longest walk from anywhere on the floor to the nearest door (``planning.floor.walks``).

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    doors
        Only the doors so named; ``*`` stands for any letters.
    way_mm
        The narrowest way people walk through.
    one_blocked
        Block each door in turn, and give the longest walk of all.

    Returns
    -------
    float
        The walk in meters.

    Raises
    ------
    RuleError
        There is no way out, or a rack has a front no walk reaches.
    """
    from .walks import walks

    found = walks(_layout(design), doors, way_mm=way_mm)
    every = [found.without(d) for d in found.doors] if one_blocked else [found]
    for w in every:
        if w.cut_off:
            more = f" and {len(w.cut_off) - 1} more" if len(w.cut_off) > 1 else ""
            raise RuleError(f"walk_m: no walk reaches the front of {w.cut_off[0]}{more}.")
    return max(w.longest.length_m for w in every)


@measure("m")
def check_in_walk_m(design: TrayStudy | Layout, stat: str = "max", name: str = "Pod *",
                    way_mm: float = 915) -> float:  # fmt: skip
    """The walk between the check-in door and a pod (``planning.floor.doors``): to the front of its
    nearest cabinet.

    Parameters
    ----------
    design
        The layout, or a tray study of one, with its doors' uses.
    stat
        ``"max"`` for the farthest pod or ``"mean"`` for the average.
    name
        The areas to walk to; ``*`` stands for any letters.
    way_mm
        The narrowest way people walk through.

    Returns
    -------
    float
        The walk in meters.

    Raises
    ------
    RuleError
        No door is for check-in, no walk reaches an area, or ``stat`` is unknown.
    """
    from .doors import pod_walks

    if stat not in ("max", "mean"):
        raise RuleError(f"check_in_walk_m: stat is max or mean, not {stat!r}.")
    try:
        found = pod_walks(_layout(design), name=name, way_mm=way_mm)
    except RuleError as e:
        raise RuleError(f"check_in_walk_m: {e}") from None
    return found.longest[1].length_m if stat == "max" else found.mean_m


@measure("m²")
def open_floor_m2(design: TrayStudy | Layout, shortest_side_mm: float = 0, work_mm: float = 1200,
                  door_mm: float = 3000, corridor_mm: float = 3050) -> float:  # fmt: skip
    """The largest rectangle of floor nothing needs (``planning.floor.open_floor``).

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    shortest_side_mm
        The least either side may be.
    work_mm
        The floor kept clear on every side of a rack.
    door_mm
        How far the way in at a door reaches into the room.
    corridor_mm
        The widest gap between racks, all the way across the floor, that counts as a corridor.

    Returns
    -------
    float
        Its area in square meters; 0 when there is none.
    """
    from .open_floor import open_floor

    box = open_floor(_layout(design), shortest_side_mm=shortest_side_mm, work_mm=work_mm,
                     door_mm=door_mm, corridor_mm=corridor_mm)  # fmt: skip
    return (box[2] - box[0]) * (box[3] - box[1]) / 1e6 if box else 0.0


def _of(name: str, values: Iterable[float], stat: str, none: str) -> float:
    """The least, the most or the average of what was measured."""
    got = [float(v) for v in values]
    if stat not in ("min", "max", "mean"):
        raise RuleError(f"{name}: stat is min, max or mean, not {stat!r}.")
    if not got:
        raise RuleError(f"{name}: {none}.")
    return sum(got) / len(got) if stat == "mean" else min(got) if stat == "min" else max(got)


@measure("mm")
def aisle_mm(design: TrayStudy | Layout, kind: str = "*", stat: str = "min") -> float:
    """How wide the aisles between the rows are.

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    kind
        ``"hot"`` or ``"cold"`` for those alone; ``*`` stands for any letters.
    stat
        ``"min"``, ``"max"`` or ``"mean"``.

    Returns
    -------
    float
        The width in millimeters.

    Raises
    ------
    RuleError
        There is no such aisle, or ``stat`` is unknown.
    """
    there = [w for _, _, k, w, _ in _layout(design).aisles() if fnmatchcase(k, kind)]
    which = "" if kind == "*" else f"{kind} "
    return _of("aisle_mm", there, stat, f"there is no {which}aisle")


@measure("mm")
def corridor_mm(design: TrayStudy | Layout, kind: str = "*", stat: str = "min") -> float:
    """How wide the corridors are (``planning.floor.corridors``).

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    kind
        ``"main"``, ``"side"``, ``"middle"`` or ``"perimeter"`` for those alone; ``*`` stands for
        any letters.
    stat
        ``"min"``, ``"max"`` or ``"mean"``.

    Returns
    -------
    float
        The width in millimeters.

    Raises
    ------
    RuleError
        There is no such corridor, or ``stat`` is unknown.
    """
    from .corridors import corridors

    there = [c.width_mm for c in corridors(_layout(design)) if fnmatchcase(c.kind, kind)]
    which = "" if kind == "*" else f"{kind} "
    return _of("corridor_mm", there, stat, f"there is no {which}corridor")


@measure("m")
def row_m(design: TrayStudy | Layout, name: str = "*", stat: str = "max") -> float:
    """How long the rows are, from the first cabinet to the last.

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    name
        Only the rows so named; ``*`` stands for any letters (``"Row *"``).
    stat
        ``"min"``, ``"max"`` or ``"mean"``.

    Returns
    -------
    float
        The length in meters.

    Raises
    ------
    RuleError
        There is no such row, or ``stat`` is unknown.
    """
    rows: dict[str, list[tuple[float, float, float, float]]] = {}
    turned = {}
    for p in _layout(design).racks:
        if p.group and fnmatchcase(p.group.name, name):
            rows.setdefault(p.group.name, []).append(p.box_mm)
            turned[p.group.name] = p.facing in ("east", "west")
    long = [max(b[2 + turned[n]] for b in there) - min(b[turned[n]] for b in there)
            for n, there in rows.items()]  # fmt: skip
    return _of("row_m", long, stat, f"no row is called {name!r}") / 1000


@measure("mm")
def door_mm(design: TrayStudy | Layout, use: str = "*", stat: str = "min") -> float:
    """How wide the doors' openings are.

    Parameters
    ----------
    design
        The layout, or a tray study of one.
    use
        Only the doors for this (``"check-in"``, ``"emergency"`` or ``"equipment"``,
        ``planning.floor.doors``); ``"*"`` takes every door, with its use given or not.
    stat
        ``"min"``, ``"max"`` or ``"mean"``.

    Returns
    -------
    float
        The width in millimeters.

    Raises
    ------
    RuleError
        There is no such door, or ``stat`` is unknown.
    """
    there = []
    for k in _layout(design).floor.keepouts:
        if k.kind == "door" and (use == "*" or any(fnmatchcase(u, use) for u in k.uses)):
            x0, y0, x1, y1 = bounding_box(k.outline)
            there.append(max(x1 - x0, y1 - y0))
    which = "" if use == "*" else f" for {use}"
    return _of("door_mm", there, stat, f"there is no door{which}")


@measure("mm")
def ceiling_mm(design: TrayStudy | Layout) -> float:
    """The height of the ceiling, or of the structure where there is none, over the floor the
    cabinets stand on.

    Parameters
    ----------
    design
        The layout, or a tray study of one.

    Returns
    -------
    float
        The height in millimeters.
    """
    return float(_layout(design).floor.ceiling_mm)


def _layout(design: Any) -> Layout:
    """The layout judged, on its own or in a tray study."""
    return getattr(design, "layout", design)


def _boxes(design: TrayStudy | Layout, name: str) -> list[tuple[float, float, float, float]]:
    at = _layout(design)
    return [r.box_mm for r in at.racks if fnmatchcase(rack_name(at, r), name)]


# --- rules ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Follows:
    """Where a value comes from when it isn't a number of its own: another ``rule``, by its id, or
    a dimension of the hall's largest ``cabinet`` (``width_mm``, ``depth_mm`` or ``height_mm``),
    times a ``factor``, and plus another value (``plus_value``)."""

    rule: str = ""
    cabinet: str = ""
    factor: float = 1.0
    plus_value: float = 0.0

    def of(self, value: float) -> float:
        """The value that follows from ``value``, whole where it can be."""
        got = round(value * self.factor + self.plus_value, 6)
        return int(got) if got == int(got) else got


@dataclass(frozen=True, slots=True)
class Setting:
    """A size a search works within: its ``value`` in ``unit``, the value that is ``recommended``,
    if any, and the other values it may ``try``. See the module for ``basis``, ``source``,
    ``tied_to``, ``why`` and ``ask``."""

    id: str
    name: str
    value: Value
    unit: str
    basis: str
    why: str
    ask: str
    source: str = ""
    tied_to: str = ""
    tries: tuple[Value, ...] = ()
    recommended_value: float | None = None


@dataclass(frozen=True, slots=True)
class Limit:
    """What every layout must meet: a ``measure``, with its ``args``, ``at_most`` or
    ``at_least`` a value, the value that is ``recommended``, if any, and the other values it may
    ``try``."""

    id: str
    name: str
    measure: str
    basis: str
    why: str
    ask: str
    at_most: float | None = None
    at_least: float | None = None
    args: Mapping[str, Any] = field(default_factory=dict)
    source: str = ""
    tied_to: str = ""
    tries: tuple[float, ...] = ()
    recommended_value: float | None = None

    def met(self, value: float) -> bool:
        """True where ``value`` is within the limit, or at it."""
        if self.at_most is not None:
            return within(value, self.at_most)
        assert self.at_least is not None
        return at_least(value, self.at_least)

    def advised(self, value: float) -> bool:
        """True where ``value`` is as good as the recommended value, or none is given."""
        if self.recommended_value is None:
            return True
        if self.at_most is not None:
            return within(value, self.recommended_value)
        return at_least(value, self.recommended_value)

    def short(self, value: float) -> str:
        """How far a value that meets the limit is from the recommended one; nothing where it is as
        good."""
        if self.recommended_value is None or self.advised(value):
            return ""
        unit = _MEASURES[self.measure].unit
        off = f"{abs(value - self.recommended_value):.5g} {unit}"
        return (f"{self.name} is {value:.5g} {unit}: within the limit, and {off} "
                f"{'over' if self.at_most is not None else 'short of'} the "
                f"{self.recommended_value:g} {unit} recommended.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Goal:
    """What makes one layout better than another: the ``"most"`` or the ``"least"`` (``want``)
    of a ``measure``, with its ``args``."""

    id: str
    name: str
    measure: str
    want: str
    args: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Judgment:
    """What the rules make of one ``subject``: the value each limit and each goal measured
    (``limits`` and ``goals``, by the rule's id), a problem for each limit it breaks, and a warning
    for each that it meets but short of its recommended value (``advice``)."""

    subject: Any
    limits: Mapping[str, float]
    goals: Mapping[str, float]
    problems: tuple[Problem, ...]
    advice: tuple[Problem, ...] = ()

    @property
    def ok(self) -> bool:
        """True where every limit is met."""
        return not self.problems


@dataclass(frozen=True, slots=True)
class RuleSet:
    """The rules of one file. Read one with ``load`` or ``loads``; it never changes. ``follows`` has
    the rules whose value comes from another, by id, and ``cabinet_mm`` the width, depth and height
    they go by (``for_cabinet``)."""

    name: str
    settings: tuple[Setting, ...] = ()
    limits: tuple[Limit, ...] = ()
    goals: tuple[Goal, ...] = ()
    follows: tuple[tuple[str, Follows], ...] = ()
    cabinet_mm: tuple[float, float, float] | None = None

    def for_cabinet(self, width_mm: float, depth_mm: float, height_mm: float) -> RuleSet:
        """These rules for a hall whose largest cabinet has this size.

        Parameters
        ----------
        width_mm, depth_mm, height_mm
            The size.

        Returns
        -------
        RuleSet
            The same rules when none follows the cabinet's size.
        """
        if not any(f.cabinet for _, f in self.follows):
            return self
        out = replace(self, cabinet_mm=(width_mm, depth_mm, height_mm))._followed()
        if bad := _wrong_side(out):
            raise RuleError("\n".join(bad))
        return out

    def _followed(self) -> RuleSet:
        """The rules with every value that follows another worked out from it."""
        out, size = self, dict(zip(_CABINET, self.cabinet_mm or (), strict=False))
        for i, f in self.follows:  # each after the one it follows
            if f.cabinet:
                if f.cabinet not in size:
                    continue
                got = f.of(size[f.cabinet])
            elif isinstance(from_ := out.value(f.rule), tuple) or from_ != from_:
                continue
            else:
                got = f.of(from_)
            out = out._set(i, got)
        return out

    def _set(self, rule: str, value: Value) -> RuleSet:
        r = self._find(rule)
        if isinstance(r, Setting):
            size = replace(r, value=value)
            return replace(self, settings=tuple(size if x is r else x for x in self.settings))
        assert not isinstance(value, tuple)
        new = replace(r, at_most=value) if r.at_least is None else replace(r, at_least=value)
        return replace(self, limits=tuple(new if x is r else x for x in self.limits))

    def _known(self) -> None:
        """Say which value isn't known yet, when one isn't."""
        for i, f in self.follows:
            if (v := self.value(i)) != v:
                raise RuleError(f"{i} follows the cabinet's {f.cabinet or 'size'}: use these "
                                "rules with a hall, or give it with for_cabinet.")  # fmt: skip

    def _find(self, rule: str) -> Setting | Limit:
        every: list[Setting | Limit] = [*self.settings, *self.limits]
        for r in every:
            if r.id == rule:
                return r
        there = ", ".join(r.id for r in every)
        raise RuleError(f"There is no setting or limit called {rule}; there are: {there}.")

    def value(self, rule: str) -> Value:
        """The value of a setting or a limit.

        Parameters
        ----------
        rule
            Its id.

        Returns
        -------
        int, float or tuple
            The setting's value, or what the limit is at most or at least.
        """
        r = self._find(rule)
        if isinstance(r, Setting):
            return r.value
        kept = r.at_least if r.at_most is None else r.at_most
        assert kept is not None
        return kept

    def unit(self, rule: str) -> str:
        """The unit of a setting's, a limit's or a goal's value.

        Parameters
        ----------
        rule
            Its id.

        Returns
        -------
        str
            The setting's own, or that of what the limit or the goal measures.
        """
        goal = next((g for g in self.goals if g.id == rule), None)
        r = goal or self._find(rule)
        return r.unit if isinstance(r, Setting) else _MEASURES[r.measure].unit

    def changed(self, rule: str, value: Value) -> RuleSet:
        """These rules with one setting or limit changed.

        Parameters
        ----------
        rule
            Its id.
        value
            The new value, in the rule's own unit.

        Returns
        -------
        RuleSet
            The new rules. These stay as they are.

        Raises
        ------
        RuleError
            There is no such rule, its ``ask`` is ``"nobody"``, or the value is not a number.
        """
        r = self._find(rule)
        if r.ask == FIXED:
            raise RuleError(f"{r.id} is fixed: {r.why}.")
        if isinstance(r, Setting) and not _is_value(value):
            raise RuleError(f"{r.id}: {value!r} is not a number, or a list of them.")
        if isinstance(r, Limit) and (isinstance(value, tuple) or not _is_number(value)):
            raise RuleError(f"{r.id}: {value!r} is not a number.")
        alone = tuple((i, f) for i, f in self.follows if i != rule)
        return replace(self, follows=alone)._set(rule, value)._followed()

    @property
    def digest(self) -> str:
        """A short fingerprint of the rules, to write beside a result: two rule sets with the
        same one ask for the same thing."""
        said = asdict(self)
        for k in ("follows", "cabinet_mm"):  # rules that use none of this keep the print they had
            if not said[k]:
                del said[k]
        for r in (*said["settings"], *said["limits"]):
            if r["recommended_value"] is None:
                del r["recommended_value"]
        text = json.dumps(said, sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def judge(self, subject: Any) -> Judgment:
        """Measure one layout against every limit and goal.

        Parameters
        ----------
        subject
            What the measures read: a ``Layout``, or a ``TrayStudy`` when a rule measures cables.

        Returns
        -------
        Judgment
            What each rule measured, a problem for each limit broken, and a warning for each that
            is met short of its recommended value.
        """
        self._known()
        limits, problems, advice = {}, [], []
        for x in self.limits:
            got = limits[x.id] = _take(x, subject)
            if not x.met(got):
                problems.append(_broken(x, got))
            elif short := x.short(got):
                advice.append(Problem(x.id, short, (x.id,), "warning",
                                      x.source or f"{x.basis}, tied to {x.tied_to}"))  # fmt: skip
        return Judgment(subject, limits, {g.id: _take(g, subject) for g in self.goals},
                        tuple(problems), tuple(advice))  # fmt: skip


def _broken(x: Limit, got: float) -> Problem:
    """The problem of a limit that isn't met."""
    unit = _MEASURES[x.measure].unit
    side, kept = ("at least", x.at_least) if x.at_most is None else ("at most", x.at_most)
    who = "It is fixed." if x.ask == FIXED else f"To change it, ask: {x.ask}."
    return Problem(
        x.id, f"{x.name} is {got:.5g} {unit}; the limit is {side} {kept:g} {unit}. {who}",
        (x.id,), "error", x.source or f"{x.basis}, tied to {x.tied_to}")  # fmt: skip


def _take(rule: Limit | Goal, subject: Any) -> float:
    try:
        if rule.measure in _OF_CABLES and not hasattr(subject, "stretches"):
            raise RuleError(f"{rule.measure} measures the cables in a tray study; there are none "
                            f"in a {type(subject).__name__}.")  # fmt: skip
        return _MEASURES[rule.measure].function(subject, **rule.args)
    except RuleError as e:
        raise RuleError(f"{rule.id}: {e}") from None


def rank(rules: RuleSet, subjects: Iterable[Any]) -> list[Judgment]:
    """Judge several layouts, best first: those that meet every limit, then by each goal in
    turn. Equal ones keep the order they came in, so the same list always ranks the same.

    Parameters
    ----------
    rules
        The rules.
    subjects
        The layouts, as ``RuleSet.judge`` takes them.

    Returns
    -------
    list[Judgment]
        A judgment for each, with its ``subject``.
    """

    def order(j: Judgment) -> tuple:
        got = [-j.goals[g.id] if g.want == "most" else j.goals[g.id] for g in rules.goals]
        return (not j.ok, *got)

    return sorted((rules.judge(s) for s in subjects), key=order)


# --- files ---------------------------------------------------------------------------------


def load(path: str | Path) -> RuleSet:
    """The rules in a TOML file, with those of the file it ``extends``.

    Parameters
    ----------
    path
        The file. The one it extends is found from its folder.

    Returns
    -------
    RuleSet
        The rules.

    Raises
    ------
    RuleError
        A file can't be read, or its rules can't be used.
    """
    return _rules(_record(Path(path), ()))


def loads(text: str) -> RuleSet:
    """The rules in TOML text. It can't ``extend`` a file: use ``load`` for that.

    Parameters
    ----------
    text
        The TOML.

    Returns
    -------
    RuleSet
        The rules.

    Raises
    ------
    RuleError
        The text isn't TOML, or its rules can't be used.
    """
    d = _parse(text, "The rules")
    if "extends" in d:
        raise RuleError("These rules extend a file: read them with load, from their own file.")
    return _rules(_placed(d, text))


def _placed(d: dict, text: str, file: str = "") -> dict:
    """The data with the place of each value that follows another, to name in an error."""
    from .hall_source import lines_of

    at: dict[str, int] | None = None
    for kind in _VALUES:
        for n, r in enumerate(_tables(d, kind)):
            for k in _VALUES[kind]:
                if isinstance(r.get(k), dict):
                    at = lines_of(text) if at is None else at
                    r[_AT] = f"{file}{', ' if file else ''}line {at[f'{kind}[{n}].{k}']}"
    return d


def _parse(text: str, what: str) -> dict:
    try:
        return toml(text)
    except tomllib.TOMLDecodeError as e:
        raise RuleError(f"{what} can't be read as TOML: {e}") from None


def _record(path: Path, seen: tuple[Path, ...]) -> dict:
    """The file's data laid over that of the file it extends: a rule with the same id changes
    only the fields it gives, and a file's goals replace all the earlier ones."""
    here = path.resolve()
    if here in seen:
        raise RuleError(f"{path} extends itself, by way of {seen[-1].name}.")
    try:
        text = path.read_text(encoding="utf-8")
        d = _placed(_parse(text, str(path)), text, path.name)
    except (OSError, UnicodeDecodeError) as e:
        raise RuleError(f"{path} can't be read: {e}") from None
    base = d.pop("extends", None)
    if base is None:
        return d
    if not isinstance(base, str):
        raise RuleError(f"{path}: extends is the name of one file.")
    under = _record(path.parent / base, (*seen, here))
    for k in ("setting", "limit"):
        kept = {r.get("id"): r for r in _tables(under, k)}
        for r in _tables(d, k):
            old = kept.get(r.get("id"), {})
            if old.get("ask") == FIXED and any(old.get(f) != v for f, v in r.items()):
                raise RuleError(f"{path}: {r['id']} is fixed in {base}: {old.get('why')}.")
            if {"at_most", "at_least"} & r.keys():
                old = {f: v for f, v in old.items() if f not in ("at_most", "at_least")}
            kept[r.get("id")] = {**old, **r}
        d[k] = list(kept.values())
    return {**under, **d}


def _tables(d: dict, kind: str) -> list[dict]:
    rows = d.get(kind, [])
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise RuleError(f"Write each {kind} under its own [[{kind}]].")
    return rows


def _is_text(v: object) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _is_number(v: object) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and v == v


def _is_value(v: object) -> bool:
    return _is_number(v) or (isinstance(v, list | tuple) and bool(v) and all(map(_is_number, v)))


def _fixed(v: Any) -> Any:
    return tuple(v) if isinstance(v, list) else v


_TEXT = {"setting": ("name", "unit", "basis", "why", "ask"),
         "limit": ("name", "measure", "basis", "why", "ask"),
         "goal": ("name", "measure", "want")}  # fmt: skip
_MORE = {"setting": ("value", "try", "source", "tied_to", "recommended"),
         "limit": ("at_most", "at_least", "args", "try", "source", "tied_to", "recommended"),
         "goal": ("args",)}  # fmt: skip
_VALUES = {"setting": ("value",), "limit": ("at_most", "at_least")}
_FOLLOWS = {"rule", "cabinet", "times", "plus"}
_AT = " at"  # where a value that follows another stands; no field has a space in its name


def _following(d: dict, bad: list[str]) -> list[tuple[str, Follows]]:
    """The values that follow another, each after the one it follows, with a 0 in their place.
    What is wrong with them is added to ``bad``."""
    said: dict[str, tuple[Follows, str]] = {}
    lists = {r.get("id") for r in _tables(d, "setting") if isinstance(r.get("value"), list)}
    ids = {r.get("id") for kind in _VALUES for r in _tables(d, kind)}
    for kind, r in [(k, r) for k in _VALUES for r in _tables(d, k)]:
        at, i = r.pop(_AT, ""), r.get("id")
        for k in _VALUES[kind]:
            f = r.get(k)
            if not isinstance(f, dict):
                continue
            r[k] = 0
            by = [f[x] for x in ("rule", "cabinet") if x in f]
            if (len(by) != 1 or not _is_text(by[0]) or f.keys() - _FOLLOWS
                    or not all(_is_number(f.get(x, 0)) for x in ("times", "plus"))):  # fmt: skip
                bad.append(f'{at}: {i}: {k} is a number, or follows one rule or the cabinet, such '
                           'as {rule = "aisle-min", times = 2, plus = 100}')  # fmt: skip
            elif "cabinet" in f and f["cabinet"] not in _CABINET:
                bad.append(f"{at}: {i} follows the cabinet's {f['cabinet']}; it has "
                           f"{', '.join(_CABINET)}")  # fmt: skip
            elif "rule" in f and f["rule"] not in ids:
                bad.append(f"{at}: {i} follows {f['rule']}, and there is no such rule")
            elif f.get("rule") in lists:
                bad.append(f"{at}: {i} follows {f['rule']}, which is a list")
            else:
                said[str(i)] = (
                    Follows(
                        f.get("rule", ""),
                        f.get("cabinet", ""),
                        f.get("times", 1.0),
                        f.get("plus", 0.0),
                    ),
                    at,
                )
    out: dict[str, Follows] = {}
    while left := [i for i in said if i not in out]:
        ready = [i for i in left if said[i][0].rule not in left]
        if not ready:
            first = left[0]
            while said[first][0].rule in left and first in left:  # on to one in the circle
                left.remove(first)
                first = said[first][0].rule
            bad.append(f"{said[first][1]}: {first} follows itself"
                       + ("" if said[first][0].rule == first
                          else f", by way of {said[first][0].rule}"))  # fmt: skip
            break
        out.update((i, said[i][0]) for i in ready)
    return list(out.items())


def _wrong_side(rules: RuleSet) -> list[str]:
    """Each recommended value on the wrong side of its limit."""
    out = []
    for x in rules.limits:
        kept, r = rules.value(x.id), x.recommended_value
        if r is not None and kept == kept and not x.met(r):
            out.append(f"{x.id}: recommended is {r:g}, outside the limit itself, {kept:g}")
    return out


def _rules(d: dict) -> RuleSet:
    """The rules in a file's data, or one error that lists all that is wrong with it."""
    bad = []
    if d.get("format") != FORMAT:
        bad.append(f'format must be "{FORMAT}"')
    if d.get("schema") != SCHEMA:
        bad.append(f"schema must be {SCHEMA}")
    if not isinstance(d.get("name"), str):
        bad.append("give the rules a name")
    bad += [f"{k}: not something a rule file holds"
            for k in sorted(d.keys() - {"format", "schema", "name", *_TEXT})]  # fmt: skip
    seen = set()
    follows = _following(d, bad)
    for kind in _TEXT:
        for n, r in enumerate(_tables(d, kind), 1):
            i = r.get("id")
            if not isinstance(i, str) or not i:
                bad.append(f"{kind} {n}: has no id")
                continue
            if i in seen:
                bad.append(f"{i}: used twice")
            seen.add(i)
            bad += [f"{i}: {x}" for x in _wrong(kind, r)]
    if bad:
        raise RuleError("\n".join(bad))

    def given(r: dict) -> dict:
        names = {"recommended": "recommended_value"}
        return {names.get(k, k): _fixed(v) for k, v in r.items() if k != "try"} | {
            "tries": tuple(map(_fixed, r.get("try", ())))}  # fmt: skip

    made = RuleSet(d["name"], tuple(Setting(**given(r)) for r in _tables(d, "setting")),
                   tuple(Limit(**given(r)) for r in _tables(d, "limit")),
                   tuple(Goal(**r) for r in _tables(d, "goal")), tuple(follows))  # fmt: skip
    for i, _ in follows:  # not known until what they follow is
        made = made._set(i, math.nan)
    made = made._followed()
    if bad := _wrong_side(made):
        raise RuleError("\n".join(bad))
    return made


def _wrong(kind: str, r: dict) -> list[str]:
    """What is wrong with one rule."""
    bad = [f"has no {k}" for k in _TEXT[kind] if not _is_text(r.get(k))]
    bad += [f"{k} is not a field of a {kind}"
            for k in sorted(r.keys() - {"id", *_TEXT[kind], *_MORE[kind]})]  # fmt: skip
    if kind != "goal" and r.get("basis"):
        if r["basis"] not in BASES:
            bad.append(f"basis is one of {', '.join(BASES)}")
        elif r["basis"] in ("code", "standard"):
            if not _is_text(r.get("source")):
                bad.append(f"a {r['basis']} needs a source: the document and clause")
        elif not _is_text(r.get("tied_to")):
            bad.append("say what it is tied_to: the standard or code value it goes by, and how")
    if kind != "goal":
        tries, fits = r.get("try", []), _is_value if kind == "setting" else _is_number
        if not isinstance(tries, list) or not all(map(fits, tries)):
            bad.append("try is a list of values")
        elif tries and r.get("ask") == FIXED:
            bad.append("nobody can change it, so it has nothing to try")
    if "recommended" in r and not _is_number(r["recommended"]):
        bad.append("recommended is a number")
    if kind == "setting":
        if not _is_value(r.get("value")):
            bad.append("value is a number, or a list of them")
        return bad
    if kind == "limit":
        kept = [r[k] for k in ("at_most", "at_least") if k in r]
        if len(kept) != 1 or not _is_number(kept[0]):
            bad.append("give one number, at_most or at_least")
    elif r.get("want") not in ("most", "least"):
        bad.append("want is most or least")
    m, args = _MEASURES.get(str(r.get("measure"))), r.get("args", {})
    if m is None:
        bad.append(f"no measure is called {r.get('measure')}; there are {', '.join(measures())}")
    elif not isinstance(args, dict):
        bad.append('args is a table, such as {stat = "mean"}')
    else:
        bad += [f"{m.name} takes no {a}" for a in sorted(args.keys() - set(m.args))]
        bad += [f"{m.name} needs {a}" for a in m.required if a not in args]
    return bad
