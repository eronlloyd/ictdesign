"""Types made of parts, placed as occurrences, counted in one bill of materials.

Physical infrastructure is built from parts: a tray fitting is a bend plate and a splice kit on
each arm, a trapeze support is a strut, two rods and their nuts, a patch cord is two plugs and
a length of cable. This module is the shape they all share, named as IFC names it (#519):

* a ``PartType`` is one thing that is bought or counted: a catalog row with its kind, its
  ``level`` and the ``unit`` it is counted in (``each``, or ``m`` for cable and conduit);
* an ``AssemblyType`` is a type made of parts: its ``lines``, each a part (or another assembly
  type) with a quantity, a ``role`` and where each one sits in the assembly's own coordinates;
* an ``Occurrence`` is a type placed in a layout: a key, a ``Placement`` and the occurrence it
  is part of.

A part's ``level`` decides where it shows up: an ``element`` is placed, drawn in plan and
elevation and written to IFC (a fitting, a rack); an ``accessory`` is placed but drawn only in
detail views, and written to IFC as part of its parent (a splice plate, a hold-down clip); a
``hardware`` part is only counted (bolts, washers, cage nuts).

>>> bend = PartType("generic:basket-bend-90", "Wire basket 90° bend", "bend")
>>> splice = PartType("generic:basket-splice-kit", "Basket splice kit", "splice-kit",
...                   level="accessory")
>>> bolt = PartType("generic:bolt-m6x20", "M6 × 20 bolt, nut and washer", "bolt",
...                 level="hardware")
>>> turn = AssemblyType("generic:basket-turn-90", "Wire basket 90° turn", "bend", (
...     Line(bend),
...     Line(splice, 2, at=(Placement(-300, 0), Placement(0, 300, rotation_deg=90))),
...     Line(bolt, 4),
... ))

``explode`` gives an occurrence and every part under it, each keyed under its parent
(``part_key``) and placed in layout coordinates. Placed parts (elements and accessories counted
``each``) are one occurrence apiece; hardware and parts counted by length stay one occurrence
that carries the quantity:

>>> occ = Occurrence("fitting:Basket A:v1", turn, Placement(5000, 2000, 2400, 90))
>>> for o in explode(occ):
...     print(o.key, (o.at.x_mm, o.at.y_mm, o.at.rotation_deg), o.quantity)
fitting:Basket A:v1 (5000, 2000, 90) 1
fitting:Basket A:v1/bend:1 (5000, 2000, 90) 1
fitting:Basket A:v1/splice-kit:1 (5000, 2300, 90) 1
fitting:Basket A:v1/splice-kit:2 (5300, 2000, 180) 1
fitting:Basket A:v1/bolt:1 (5000, 2000, 90) 4

``bom`` counts the parts at the bottom of every occurrence, by slug, elements first, then
accessories, then hardware, each in the order first met:

>>> for row in bom([occ, Occurrence("fitting:Basket A:v2", turn)]):
...     print(row)
(2, 'each', 'generic:basket-bend-90', 'Wire basket 90° bend', 'element')
(4, 'each', 'generic:basket-splice-kit', 'Basket splice kit', 'accessory')
(8, 'each', 'generic:bolt-m6x20', 'M6 × 20 bolt, nut and washer', 'hardware')

``bom_table`` is the same list as a schedule for a sheet or a spreadsheet, and ``bom_drawing``
draws it.

Anything with a ``parts()`` method that returns ``Line``s explodes and counts the same way, so
a library type can be an assembly type without changing its own fields: a cable assembly
(``cabling.assemblies.Assembly.parts``) is its plugs, its cable by length and any power pairs.
Parameters (a bend for every width and radius) come with dynamic components (#493).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol, get_args, runtime_checkable

from ..errors import ICTDesignError
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..draw.sheets import Table

__all__ = ["LEVELS", "UNITS", "BOM_HEADER", "Level", "AssemblyError", "Placement", "PartType",
           "Line", "AssemblyType", "Composite", "Occurrence", "part_key", "parent_key",
           "explode", "bom", "bom_table", "bom_drawing"]  # fmt: skip

Level = Literal["element", "accessory", "hardware"]
LEVELS: tuple[Level, ...] = get_args(Level)
UNITS = ("each", "m")  # counted one by one, or by length in meters
BOM_HEADER = ("Quantity", "Unit", "Part", "Name", "Level")
_ROLE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_PART_KEY = re.compile(r"^(.+)/([a-z0-9]+(?:-[a-z0-9]+)*):(\d+)$")
_DIGITS = 6  # decimals kept in placements and quantities, so sums stay exact on reruns


class AssemblyError(ICTDesignError):
    """A part, assembly type or occurrence the library can't use."""


@dataclass(frozen=True, slots=True)
class Placement:
    """Where a part sits: a point in mm (in plan, x east and y south, with ``z_mm`` up) and a
    turn about the vertical, counterclockwise in plan from east. With ``mirror`` the part is
    first reflected across its own x axis (north and south swap), then turned: a mirrored copy
    of a module or a left-hand fitting."""

    x_mm: float = 0.0
    y_mm: float = 0.0
    z_mm: float = 0.0
    rotation_deg: float = 0.0
    mirror: bool = False

    def then(self, child: Placement) -> Placement:
        """``child``, given in this placement's own coordinates, in the coordinates this
        placement is given in.

        >>> Placement(1000, 0, 0, 90).then(Placement(100, 0))
        Placement(x_mm=1000, y_mm=-100, z_mm=0, rotation_deg=90, mirror=False)

        A mirror turns its children the other way, and two mirrors cancel:

        >>> Placement(0, 0, mirror=True).then(Placement(100, 200, rotation_deg=90))
        Placement(x_mm=100, y_mm=-200, z_mm=0, rotation_deg=270, mirror=True)
        """
        x, y = self.point(child.x_mm, child.y_mm)
        turn = -child.rotation_deg if self.mirror else child.rotation_deg
        turn = (self.rotation_deg + turn) % 360
        return Placement(x, y, _round(self.z_mm + child.z_mm), _round(turn),
                         self.mirror != child.mirror)  # fmt: skip

    def point(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        """A plan point given in this placement's own coordinates, in the coordinates this
        placement is given in.

        >>> Placement(1000, 0, rotation_deg=90).point(100, 0)
        (1000, -100)
        """
        dx, dy = self.direction((x_mm, y_mm))
        return _round(self.x_mm + dx), _round(self.y_mm + dy)

    def direction(self, vector: tuple[float, float]) -> tuple[float, float]:
        """A plan direction (or offset, ``(dx, dy)`` in any unit) turned, and mirrored, as
        this placement turns its children; no move."""
        dx, dy = vector
        if self.mirror:
            dy = -dy
        # Plan y runs south, so a counterclockwise turn takes east (+x) to north (-y).
        a = math.radians(self.rotation_deg)
        c, s = math.cos(a), math.sin(a)
        return _round(c * dx + s * dy), _round(-s * dx + c * dy)


def _round(v: float) -> float:
    r = round(v, _DIGITS) + 0.0  # + 0.0 turns -0.0 into 0.0
    return int(r) if r == int(r) else r


@dataclass(frozen=True, slots=True)
class PartType:
    """One part that is bought or counted. ``slug`` is ``catalog:name`` (``generic:…`` for
    the library's own sizes); ``kind`` says what it is (``bend``, ``splice-kit``) and is the
    default ``role`` of a line that uses it. ``ifc_class`` and ``ifc_predefined`` say what it
    becomes in IFC (``ifc.mapping``), where it is an element or an accessory."""

    slug: str
    name: str
    kind: str
    level: Level = "element"
    unit: str = "each"
    ifc_class: str = ""
    ifc_predefined: str = ""
    source: str = ""

    def __post_init__(self):
        _check_type(self)


def _check_type(t) -> None:
    if not t.slug or not t.name:
        raise AssemblyError("A part or assembly type needs a slug and a name.")
    if not _ROLE.match(t.kind):
        raise AssemblyError(f"{t.slug}: kind “{t.kind}” must be lowercase words joined by "
                            "hyphens, such as splice-kit.")  # fmt: skip
    if t.level not in LEVELS:
        raise AssemblyError(f"{t.slug}: level must be one of {', '.join(LEVELS)}.")
    if t.unit not in UNITS:
        raise AssemblyError(f"{t.slug}: unit must be one of {', '.join(UNITS)}.")


@dataclass(frozen=True, slots=True)
class Line:
    """A line of an assembly type: ``quantity`` of ``part`` (a ``PartType``, an
    ``AssemblyType`` or anything else with ``parts()``), under ``role`` (the part's kind when
    left out). ``at`` places each one in the assembly's own coordinates, one placement apiece
    for parts placed one by one; without it they sit at the assembly's origin."""

    part: PartType | AssemblyType
    quantity: float = 1
    role: str = ""
    at: tuple[Placement, ...] = ()

    def __post_init__(self):
        if self.quantity <= 0:
            raise AssemblyError(f"{_slug(self.part)}: a line's quantity must be more than 0.")
        if self.role and not _ROLE.match(self.role):
            raise AssemblyError(f"{_slug(self.part)}: role “{self.role}” must be lowercase "
                                "words joined by hyphens.")  # fmt: skip
        if self.at and (not _placed(self.part) or len(self.at) != self.quantity):
            raise AssemblyError(f"{_slug(self.part)}: give one placement for each of the "
                                f"{self.quantity:g} parts, or none.")  # fmt: skip

    @property
    def key_role(self) -> str:
        """The role a part's key uses: ``role``, else the part's kind."""
        return self.role or _kind(self.part)


@runtime_checkable
class Composite(Protocol):
    """Anything made of parts: an ``AssemblyType``, or a library type (a cable assembly) that
    lists its parts as ``Line``s."""

    def parts(self) -> Sequence[Line]: ...


@dataclass(frozen=True, slots=True)
class AssemblyType:
    """A type made of parts: its ``lines``, in the order they are listed, drawn and counted.
    ``level``, ``unit`` and the IFC fields mean what they mean on a ``PartType``: a fitting
    that is one product is an element; a kit is written to IFC as an assembly of its parts."""

    slug: str
    name: str
    kind: str
    lines: tuple[Line, ...]
    level: Level = "element"
    unit: str = "each"
    ifc_class: str = ""
    ifc_predefined: str = ""
    source: str = ""

    def __post_init__(self):
        _check_type(self)
        if not self.lines:
            raise AssemblyError(f"{self.slug}: an assembly type needs at least one line.")
        _no_cycle(self, ())

    def parts(self) -> tuple[Line, ...]:
        """Its lines."""
        return self.lines

    def to_dict(self) -> dict:
        """The type as plain data for JSON, under a ``format`` and ``schema`` header
        (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> AssemblyType:
        """The type from ``to_dict`` data. Raises ``SerializationError``, a ``ValueError``
        naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


def _no_cycle(t, path: tuple[str, ...]) -> None:
    if t.slug in path:
        raise AssemblyError(f"{t.slug} contains itself: {' → '.join((*path, t.slug))}.")
    for ln in t.parts() if isinstance(t, Composite) else ():
        _no_cycle(ln.part, (*path, t.slug))


def _slug(t) -> str:
    return getattr(t, "slug", "") or getattr(t, "part_number", "") or getattr(t, "name", "")


def _kind(t) -> str:
    return getattr(t, "kind", "") or "part"


def _level(t) -> str:
    return getattr(t, "level", "element")


def _unit(t) -> str:
    return getattr(t, "unit", "each")


def _placed(t) -> bool:
    """Parts placed one by one: elements and accessories counted each."""
    return _level(t) != "hardware" and _unit(t) == "each"


@dataclass(frozen=True, slots=True)
class Occurrence:
    """A type placed in a layout: its stable ``key`` (``spaces.keys``), what it is, where it
    is, how many or how much it stands for (a length in m for a part counted by length), and
    the key of the occurrence it is part of."""

    key: str
    type: PartType | AssemblyType
    at: Placement = Placement()
    quantity: float = 1
    parent: str = ""

    def __post_init__(self):
        if not self.key:
            raise AssemblyError("An occurrence needs a key.")
        if self.quantity <= 0:
            raise AssemblyError(f"{self.key}: quantity must be more than 0.")


def part_key(parent: str, role: str, n: int) -> str:
    """The key of the ``n``-th part (counted from 1) in ``role`` of the occurrence keyed
    ``parent``: ``fitting:Ladder A:v1/splice-kit:2``.

    >>> part_key("fitting:Ladder A:v1", "splice-kit", 2)
    'fitting:Ladder A:v1/splice-kit:2'
    """
    if not _ROLE.match(role) or n < 1:
        raise AssemblyError(f"A part key needs a role in lowercase words and a number from 1, "
                            f"not {role!r} and {n}.")  # fmt: skip
    return f"{parent}/{role}:{n}"


def parent_key(key: str) -> str:
    """The key of the occurrence a part's key is under, or ``""`` for a key that is not a
    part's. A name may hold a slash: only a last ``/role:n`` makes a part key.

    >>> parent_key("fitting:Ladder A:v1/splice-kit:2"), parent_key("pathway:A/B:1")
    ('fitting:Ladder A:v1', '')
    """
    m = _PART_KEY.match(key)
    return m.group(1) if m else ""


def explode(occ: Occurrence) -> list[Occurrence]:
    """``occ`` and every part under it, depth first in line order, each keyed under its parent
    and placed in the coordinates ``occ`` is placed in. Quantities multiply down: a part
    counted by length, or hardware, under an occurrence that stands for three carries three
    times its line's quantity."""
    out = [occ]
    if not isinstance(occ.type, Composite):
        return out
    counts: dict[str, int] = {}
    for ln in occ.type.parts():
        role = ln.key_role
        if _placed(ln.part) and occ.quantity == 1 and float(ln.quantity).is_integer():
            spots = ln.at or (Placement(),) * int(ln.quantity)
            for p in spots:
                counts[role] = counts.get(role, 0) + 1
                child = Occurrence(part_key(occ.key, role, counts[role]), ln.part,
                                   occ.at.then(p), 1, occ.key)  # fmt: skip
                out += explode(child)
        else:
            counts[role] = counts.get(role, 0) + 1
            at = occ.at.then(ln.at[0]) if ln.at else occ.at
            child = Occurrence(part_key(occ.key, role, counts[role]), ln.part, at,
                               _round(ln.quantity * occ.quantity), occ.key)  # fmt: skip
            out += explode(child)
    return out


def bom(occurrences: Iterable[Occurrence], levels: Sequence[str] = LEVELS) -> list[tuple]:
    """Bill of materials lines for the parts at the bottom of every occurrence, by slug: (
    quantity, unit, slug, name, level), as ``BOM_HEADER`` names them. Elements come first,
    then accessories, then hardware, each in the order first met; ``levels`` keeps only those.
    A part met at two levels or in two units under one slug is refused."""
    totals: dict[str, list] = {}
    for top in occurrences:
        for o in explode(top):
            if isinstance(o.type, Composite):
                continue
            slug = _slug(o.type)
            row = totals.setdefault(slug, [0, _unit(o.type), slug, getattr(o.type, "name", slug),
                                           _level(o.type)])  # fmt: skip
            if (row[1], row[4]) != (_unit(o.type), _level(o.type)):
                raise AssemblyError(f"{slug} is counted two ways: {row[4]} by {row[1]} and "
                                    f"{_level(o.type)} by {_unit(o.type)}.")  # fmt: skip
            row[0] += o.quantity
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    rows = sorted(totals.values(), key=lambda r: rank[r[4]])
    return [(_round(r[0]), *r[1:]) for r in rows if r[4] in levels]


_HEADINGS = {"element": "Main parts", "accessory": "Accessories", "hardware": "Hardware"}


def bom_table(occurrences: Iterable[Occurrence], *, title: str = "Bill of materials",
              size_mm: float = 2.0, notes: Sequence[str] = ()) -> Table:  # fmt: skip
    """The bill of materials of any occurrences as a schedule: the main parts, then the
    accessories, then the hardware, each under a heading.

    Parameters
    ----------
    occurrences
        What to count, from any package.
    title
        The schedule's title.
    size_mm
        The height of its text.
    notes
        Notes to set under it.

    Returns
    -------
    Table
        The schedule. ``Table.csv`` writes it for a spreadsheet.

    Examples
    --------
    >>> cord = AssemblyType("cord", "Cord", "cord", (
    ...     Line(PartType("generic:plug", "Plug", "plug", "accessory"), 2),
    ...     Line(PartType("generic:cable", "Cable", "cable", unit="m"), 3)))
    >>> print(bom_table([Occurrence("cord:1", cord)]).csv().splitlines()[1])
    Main parts,3,m,generic:cable,Cable
    """
    from ..draw.sheets import Column, Heading, Table

    rows: list[Any] = []
    level = ""
    for q, unit, slug, name, lv in bom(occurrences):
        if lv != level:
            level = lv
            rows.append(Heading(_HEADINGS[lv]))
        rows.append((f"{round(q, 2):g}", unit, slug, name))
    cols = [Column("Qty", 14, "end"), Column("Unit", 12), Column("Part", 62), Column("Name", 82)]
    return Table(title, cols, rows, size_mm, list(notes))


def bom_drawing(occurrences: Iterable[Occurrence], *, title: str = "Bill of materials",
                notes: Sequence[str] = ()) -> Drawing:  # fmt: skip
    """``bom_table`` drawn on its own.

    Parameters
    ----------
    occurrences
        What to count, from any package.
    title
        The schedule's title.
    notes
        Notes to set under it.

    Returns
    -------
    Drawing
        The drawing.
    """
    from ..draw import Drawing

    t = bom_table(occurrences, title=title, notes=notes)
    return Drawing(view=(0, 0, t.width, t.height()), units="mm", stroke=0.25, font=2.0,
                   title=title).add(*t.draw(0, 0))  # fmt: skip
