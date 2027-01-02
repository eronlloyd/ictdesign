"""Chassis built from bays, and the standard modules that go in them (#1041).

What fills a server's front is mostly standard: drives, cards and power supplies have a size that
a document gives, and so do the bays of a modular chassis. ``data/module_bays.toml`` holds both.
``fit`` says how many of a module go in an opening, and ``Chassis`` puts bays in a chassis, empty
or filled, and checks them:

>>> fit(module_standard("e1s-9-5mm"), 129.5, 40.4, 132.8).count
11
>>> server = Chassis("Server, 1 RU", (
...     Bay("mgx-b", 1, module="pcie-full-height-full-length"),
...     Bay("mgx-c", 2, module="crps-185-73"),
...     Bay("mgx-b", 4, module="e1s-15mm", deep="short"),
... ))
>>> server.check()
[]
>>> server.modules()
{'pcie-full-height-full-length': 1, 'crps-185-73': 2, 'e1s-15mm': 7}

``Chassis.equipment`` gives a ``rack_equipment.Equipment``, so one record of each bay, with its
name, place, size and depth, is what the front and plan views, the rack elevation, the 3D model
(``ifc.racks``) and NetBox's module bays (``fitted_racks.fitted_to_netbox``) are all made from.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, Literal

from ..data import rows
from ..precision import EPS
from ..problems import Problem
from .device_faces import FacePlace, Slot, face_layout
from .rack_equipment import Connection, Equipment, PowerSpec
from .racks import RACK_UNIT_MM, RackError

__all__ = ["Bay", "BayType", "Chassis", "Fit", "ModuleStandard", "bay_type", "bay_types",
           "chassis_type", "chassis_types", "fit", "module_standard", "module_standards",
           "seated_modules"]  # fmt: skip

_LOCATIONS = 4  # across an MGX chassis (section 7.4.1)
_DIVIDER_MM = 4.2  # what a type D bay adds to two of type B
_ROW_MM = 40.4  # the height of a bay of one rack unit (figures 61 and 63)
_BETWEEN_MM = 2.0  # room between modules for their guides, assumed


@dataclass(frozen=True, slots=True)
class ModuleStandard:
    """A module by its standard: ``width_mm`` by ``height_mm`` is its cross section lying flat,
    and ``depth_mm`` how far it goes in. ``height_mm`` is None where the standard gives it in a
    drawing only. ``inlet_v`` is the AC voltage of one with its own power inlet, and ``pitch_mm``
    the least from the center of one to the next across their width, where a standard gives it."""

    slug: str
    name: str
    label: str
    kind: str
    width_mm: float
    depth_mm: float
    height_mm: float | None = None
    inlet_v: float | None = None
    source: str = ""
    pitch_mm: float | None = None

    def part(self, *, upright: bool = False) -> Equipment:
        """The module as a part, lying flat or standing ``upright``.

        >>> module_standard("e3s").part(upright=True).size_mm()
        (7.5, 76, 112.75)
        """
        power = () if self.inlet_v is None else (
            PowerSpec("in", "ac", self.inlet_v, self.inlet_v, "single-phase"),)  # fmt: skip
        w, h = (self.height_mm, self.width_mm) if upright else (self.width_mm, self.height_mm)
        return Equipment(f"{self.slug}{'-upright' if upright else ''}", self.name, self.label,
                         self.kind, w, h, self.depth_mm, power=power,
                         source=self.source)  # fmt: skip


@dataclass(frozen=True, slots=True)
class BayType:
    """A type of bay: its width, how many of a chassis's four ``locations`` it takes, how deep a
    short and a long one may be, and the kinds of module it was sized for (``takes``)."""

    slug: str
    name: str
    letter: str
    width_mm: float
    locations: int
    short_mm: float
    long_mm: float
    takes: tuple[str, ...]
    purpose: str = ""
    source: str = ""


@cache
def _modules() -> dict[str, ModuleStandard]:
    return {r["slug"]: ModuleStandard(**r) for r in rows("module_bays", "module")}


@cache
def _bays() -> dict[str, BayType]:
    return {r["slug"]: BayType(**(r | {"takes": tuple(r["takes"])}))
            for r in rows("module_bays", "bay")}  # fmt: skip


def module_standards(kind: str = "") -> dict[str, ModuleStandard]:
    """The modules in ``data/module_bays.toml``, by slug, or those of one ``kind``.

    >>> sorted({m.kind for m in module_standards().values()})
    ['card', 'drive', 'psu']
    """
    out = {s: m for s, m in _modules().items() if kind in ("", m.kind)}
    if not out:
        raise RackError(f"No module standard of kind “{kind}”: use card, drive or psu.")
    return out


def module_standard(slug: str) -> ModuleStandard:
    """One module standard, by slug."""
    try:
        return _modules()[slug]
    except KeyError:
        raise RackError(f"No module standard “{slug}”: use {', '.join(_modules())}.") from None


def bay_types() -> dict[str, BayType]:
    """The bay types in ``data/module_bays.toml``, by slug.

    >>> [(b.letter, b.width_mm) for b in bay_types().values()]
    [('A', 29.8), ('B', 129.5), ('C', 163.5), ('D', 263.2), ('E', 297.2)]
    """
    return dict(_bays())


def bay_type(slug: str) -> BayType:
    """One bay type, by slug."""
    try:
        return _bays()[slug]
    except KeyError:
        raise RackError(f"No bay type “{slug}”: use {', '.join(_bays())}.") from None


@dataclass(frozen=True, slots=True)
class Fit:
    """How modules go in an opening: how many, in how many columns (``across``) and rows
    (``down``), and standing ``upright`` or flat. ``why`` says why none does."""

    across: int = 0
    down: int = 0
    upright: bool = False
    why: str = ""

    @property
    def count(self) -> int:
        """How many go in."""
        return self.across * self.down


def fit(module: ModuleStandard, width_mm: float, height_mm: float, depth_mm: float, *,
        between_mm: float = _BETWEEN_MM) -> Fit:  # fmt: skip
    """The most of a module that go in an opening by size alone, flat or upright, whichever
    takes more, and no closer than its standard's ``pitch_mm``. Connectors, a carrier and the
    air they need are not counted, so a real chassis may take fewer.

    Parameters
    ----------
    module
        The module.
    width_mm
        The opening's width.
    height_mm
        The opening's height.
    depth_mm
        How deep it goes.
    between_mm
        The room between two modules, 2 mm if not given, which is an assumption.

    Returns
    -------
    Fit
        How they go in.

    Examples
    --------
    >>> fit(module_standard("e3s"), 129.5, 40.4, 132.8)
    Fit(across=1, down=4, upright=False, why='')
    >>> fit(module_standard("e1l-18mm"), 129.5, 40.4, 318).why
    'E1.L drive, 18 mm is 318.75 mm deep: the bay is 318 mm'
    """
    if module.height_mm is None:
        return Fit(why=f"No thickness is published for {module.name}")
    if module.depth_mm > depth_mm + EPS:
        return Fit(why=f"{module.name} is {module.depth_mm:g} mm deep: the bay is {depth_mm:g} mm")

    def most(room: float, size: float, pitch: float = 0) -> int:
        return max(math.floor((room - size) / max(size + between_mm, pitch) + EPS) + 1, 0)

    wide, high, pitch = module.width_mm, module.height_mm, module.pitch_mm or 0
    flat = Fit(most(width_mm, wide, pitch), most(height_mm, high))
    tall = Fit(most(width_mm, high), most(height_mm, wide, pitch), True)
    best = tall if tall.count > flat.count else flat
    if not best.count:
        return Fit(why=f"{module.name} is {module.width_mm:g} by {module.height_mm:g} mm: the "
                       f"bay is {width_mm:g} by {height_mm:g} mm")  # fmt: skip
    return best


@dataclass(frozen=True, slots=True)
class Bay:
    """A bay in a chassis: its ``type``, the first of the four ``location``s from the left, its
    ``row`` (a rack unit, from the bottom), how many ``units`` high and ``short`` or ``long``.
    ``module`` is the standard in it, and ``count`` how many, by default as many as go in."""

    type: str
    location: int = 1
    row: int = 1
    units: int = 1
    deep: Literal["short", "long"] = "long"
    module: str = ""
    count: int = 0

    def __post_init__(self):
        if self.deep not in ("short", "long"):
            raise RackError(f"A bay is short or long, not “{self.deep}”.")
        if self.row < 1 or self.units < 1 or self.count < 0:
            raise RackError("A bay's row and units start at 1, and its count is not negative.")
        if self.location < 1 or self.location + self.kind.locations - 1 > _LOCATIONS:
            raise RackError(f"{self.kind.name} takes {self.kind.locations} of the "
                            f"{_LOCATIONS} locations: it can't start at "
                            f"{self.location}.")  # fmt: skip

    @property
    def kind(self) -> BayType:
        """Its type."""
        return bay_type(self.type)

    @property
    def height_mm(self) -> float:
        """Its height: 40.4 mm for one unit, and 44.45 mm more for each other one."""
        return _ROW_MM + (self.units - 1) * RACK_UNIT_MM

    @property
    def depth_mm(self) -> float:
        """The deepest a module in it may be."""
        return self.kind.long_mm if self.deep == "long" else self.kind.short_mm

    @property
    def locations(self) -> range:
        """The locations it takes."""
        return range(self.location, self.location + self.kind.locations)

    @property
    def rows(self) -> range:
        """The rows it takes."""
        return range(self.row, self.row + self.units)

    @property
    def name(self) -> str:
        """Its name, as MGX names bays (section 7.4.1): row, depth, locations and type.

        >>> Bay("mgx-d", 1).name, Bay("mgx-b", 4, units=2, deep="short").name
        ('Row 1 - Long 1.2.D', 'Row 1.2 - Short 4.B')
        """
        return (f"Row {'.'.join(map(str, self.rows))} - {self.deep.capitalize()} "
                f"{'.'.join(map(str, self.locations))}.{self.kind.letter}")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Chassis:
    """A chassis and its ``bays``. The bays of a row stand side by side from the left, a divider
    between them, and a location with no bay keeps the room of a type B one. An Open Rack chassis
    is wider than the four locations, so it has room to spare at the right."""

    name: str
    bays: tuple[Bay, ...]
    width_mm: float = 438.0
    height_mm: float = 44.45
    depth_mm: float = 808.0
    slug: str = "bay-chassis"
    source: str = ""

    @property
    def rows(self) -> int:
        """How many rack units of bays it has room for."""
        return max(math.floor(self.height_mm / RACK_UNIT_MM + EPS), 1)

    def _left_mm(self, bay: Bay, row: int) -> float:
        """Where the bay's left edge falls, by the bays before it in one of its rows."""
        full = 3 * bay_type("mgx-b").width_mm + bay_type("mgx-a").width_mm + 3 * _DIVIDER_MM
        at = max((min(self.width_mm, 438.0) - full) / 2, 0.0)
        spot = 1
        for b in sorted((b for b in self.bays if row in b.rows), key=lambda b: b.location):
            if b.location >= bay.location:
                break
            at += max(b.location - spot, 0) * (bay_type("mgx-b").width_mm + _DIVIDER_MM)
            at += b.kind.width_mm + _DIVIDER_MM
            spot = b.location + b.kind.locations
        return at + max(bay.location - spot, 0) * (bay_type("mgx-b").width_mm + _DIVIDER_MM)

    def places(self) -> dict[str, FacePlace]:
        """Where each bay is on the front, by name."""
        low = (self.height_mm - self.rows * RACK_UNIT_MM) / 2
        return {b.name: FacePlace(
            b.name, "bay", round(self._left_mm(b, b.row) + b.kind.width_mm / 2, 3),
            round(low + (b.row - 1) * RACK_UNIT_MM + b.units * RACK_UNIT_MM / 2, 3),
            b.kind.width_mm, b.height_mm, depth_mm=b.depth_mm) for b in self.bays}  # fmt: skip

    def check(self) -> list[Problem]:
        """What is wrong: two bays in one place (``overlap``), a bay over the chassis's edge or
        deeper than it (``outside``), a tall bay whose rows don't line up (``overlap``), and a
        module that does not fit, or too many of it (``module``)."""
        out: list[Problem] = []
        places = self.places()
        for i, b in enumerate(self.bays):
            left, low, right, top = places[b.name].box_mm
            if right > self.width_mm + EPS or top > self.height_mm + EPS or low < -EPS:
                out.append(Problem("outside", f"{b.name} goes over the edge of the chassis.",
                                   (b.name,), source=b.kind.source))  # fmt: skip
            if b.depth_mm > self.depth_mm:
                out.append(Problem("outside", f"{b.name} is {b.depth_mm:g} mm deep: the chassis "
                                   f"is {self.depth_mm:g} mm.", (b.name,)))  # fmt: skip
            clash = [c.name for c in self.bays[i + 1:]
                     if set(b.rows) & set(c.rows)
                     and set(b.locations) & set(c.locations)]  # fmt: skip
            out += [Problem("overlap", f"{b.name} and {c} take the same place.", (b.name, c))
                    for c in clash]  # fmt: skip
            if not clash and any(abs(self._left_mm(b, r) - left) > EPS for r in b.rows):
                out.append(Problem("overlap", f"{b.name} does not line up: the bays before it are "
                                   "not as wide in each of its rows.", (b.name,)))  # fmt: skip
            if b.module:
                most = _fit(b)
                name = module_standard(b.module).name
                if not most.count:
                    out.append(Problem("module", f"{b.name}: {most.why}.", (b.name, b.module)))
                elif b.count > most.count:
                    out.append(Problem("module", f"{b.name} takes {most.count} of {name} at "
                                       f"most, not {b.count}.", (b.name, b.module)))  # fmt: skip
        return out

    def slots(self) -> tuple[Slot, ...]:
        """Its bays and the modules in them, as slots of a ``device_faces`` layout."""
        out: list[Slot] = []
        places = self.places()
        for b in self.bays:
            p = places[b.name]
            out.append(Slot("bay", p.x_mm, p.z_mm, b.name, width_mm=p.width_mm,
                            height_mm=p.height_mm, depth_mm=b.depth_mm,
                            takes=b.kind.takes))  # fmt: skip
            how = _fit(b) if b.module else Fit()
            n = min(b.count or how.count, how.count)
            if not n:
                continue
            module = module_standard(b.module)
            part = module.part(upright=how.upright)
            w, h, d = part.size_mm()
            columns = min(math.ceil(n / how.down), how.across)
            least = module.pitch_mm or 0
            pitch_x = _spread(p.width_mm, w, columns, 0 if how.upright else least)
            pitch_y = _spread(p.height_mm, h, how.down, least if how.upright else 0)
            first_x = p.x_mm - (columns - 1) * pitch_x / 2
            first_y = p.z_mm + (how.down - 1) * pitch_y / 2
            out.append(Slot(
                "bay", round(first_x, 3), round(first_y, 3),
                f"{b.name.replace('Row ', 'R').replace(' - Long ', ' ').replace(' - Short ', ' ')}"
                "-{n}", n, width_mm=w, height_mm=h, rows=how.down, pitch_x_mm=round(pitch_x, 3),
                pitch_y_mm=round(pitch_y, 3), assumed=True, depth_mm=d,
                module=part.slug))  # fmt: skip
        return tuple(out)

    def modules(self) -> dict[str, int]:
        """How many of each module standard are in it."""
        found: Counter[str] = Counter()
        for s in self.slots():
            if s.module:
                found[s.module.removesuffix("-upright")] += s.count
        return dict(found)

    def equipment(self, **values: Any) -> Equipment:
        """The chassis as a part for a rack, a sheet, a 3D model or NetBox. ``values`` are more
        of ``Equipment``'s fields: its ``ports``, ``weight_kg`` or ``load_w``.

        Raises
        ------
        RackError
            The chassis does not pass ``check``.
        """
        if bad := self.check():
            raise RackError(f"{self.name}: {bad[0].message}")
        inlets = [(m, n) for s, n in self.modules().items() if (m := module_standard(s)).inlet_v]
        power = tuple(replace(m.part().power[0], quantity=n) for m, n in inlets)
        joins = (Connection("ac-power", sum(n for _, n in inlets), "front"),) if inlets else ()
        base = {"purpose": "A chassis of standard bays, for the modules they take",
                "power": power, "connections": joins, "slots": self.slots(),
                "source": self.source or "; ".join(
                    dict.fromkeys(b.kind.source for b in self.bays))}  # fmt: skip
        return Equipment(self.slug, self.name, self.name.upper(), "compute", self.width_mm,
                         self.height_mm, self.depth_mm, **(base | values))  # fmt: skip


@cache
def _chassis() -> dict[str, Chassis]:
    inside: dict[str, list[Bay]] = {}
    for r in rows("module_bays", "chassis_bay"):
        fields = {k: v for k, v in r.items() if k not in ("slug", "chassis", "source")}
        inside.setdefault(r["chassis"], []).append(Bay(**fields))
    return {r["slug"]: Chassis(**r, bays=tuple(inside[r["slug"]]))
            for r in rows("module_bays", "chassis")}  # fmt: skip


def chassis_types() -> dict[str, Chassis]:
    """The generic chassis in ``data/module_bays.toml``, by slug.

    >>> list(chassis_types())
    ['bay-chassis-1ru', 'bay-server-1ru', 'bay-server-2ru']
    """
    return dict(_chassis())


def chassis_type(slug: str) -> Chassis:
    """One generic chassis, by slug."""
    try:
        return _chassis()[slug]
    except KeyError:
        raise RackError(f"No chassis “{slug}”: use {', '.join(_chassis())}.") from None


def _fit(bay: Bay) -> Fit:
    return fit(module_standard(bay.module), bay.kind.width_mm, bay.height_mm, bay.depth_mm)


def _spread(room_mm: float, size_mm: float, n: int, least_mm: float) -> float:
    """From one module's center to the next, ``n`` of them spread evenly over a room, or closer
    to its middle where that would put them nearer than ``least_mm``."""
    return max(size_mm + (room_mm - n * size_mm) / (n + 1), least_mm)


def seated_modules(e: Equipment) -> list[tuple[FacePlace, Equipment]]:
    """The modules in a part's bays, each with its place on the front, as the bays' own record
    has them.

    >>> tray = Chassis("Drive tray", (Bay("mgx-a", 1, module="e1s-9-5mm"),)).equipment()
    >>> [(p.name, m.name) for p, m in seated_modules(tray)]
    [('R1 1.A-1', 'E1.S drive, 9.5 mm'), ('R1 1.A-2', 'E1.S drive, 9.5 mm')]
    """
    if not e.slots:
        return []
    return [(p, module_standard(p.module.removesuffix("-upright")).part(
                upright=p.module.endswith("-upright")))
            for p in face_layout(e).places("bay").values() if p.module]  # fmt: skip
