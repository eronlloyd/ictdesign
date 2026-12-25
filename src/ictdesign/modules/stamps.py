"""Modules defined once and stamped many times: rows, pods and prefabricated hall blocks.

A ``Module`` is a type: a named collection of members in its own plan coordinates (x east, y
south, from its north-west corner), with a footprint. Its members are racks
(``ModuleRack``, placed as ``spaces.floor.Layout.row`` places them), keepouts for the equipment
that comes with it (CDUs, PDUs, in-row coolers), pathways, spaces and other modules
(``SubModule``), so a hall block can be four pods and a power skid.

A placed copy is a ``parts.assembly.Occurrence`` of the module, as #519 places any type, keyed
``module:<name>``. ``stamp`` places one copy by the north-west corner of its footprint on the
floor, turned in 90° steps and mirrored; ``array`` and ``grid`` place many. ``flatten`` then
puts every copy's members into a ``spaces.floor.Layout``, each named under its copy
(``POD-3/A01``), so the layout's checks, drawings, NetBox export and IFC model work on them
unchanged:

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> pod = Module("pod-4", "Pod of four", members=(
...     *row([Rack(cab, name=f"A{i}") for i in (1, 2)], (0, 0), facing="north", group="A"),
...     *row([Rack(cab, name=f"B{i}") for i in (1, 2)], (0, 2270), facing="south", group="B"),
...     Keepout("CDU", rect(1200, 2270, 600, 1070), "equipment"),
... ))
>>> pod.size_mm
(1800, 3340)
>>> copies = array(pod, 2, start=(1000, 1000), names="POD-{n}", mirror_every=2)
>>> [(c.key, c.at.x_mm, c.at.y_mm, c.at.mirror) for c in copies]
[('module:POD-1', 1000, 1000, False), ('module:POD-2', 2800, 4340, True)]
>>> layout = Layout(Floor("Hall", rect(0, 0, 6000, 6000)))
>>> placed = flatten(layout, copies)
>>> [(p.rack.name, p.x_mm, p.y_mm, p.facing) for p in layout.racks][4:6]
[('POD-2/A1', 2800, 3270, 'south'), ('POD-2/A2', 3400, 3270, 'south')]
>>> [k.name for k in layout.floor.keepouts]
['POD-1/CDU', 'POD-2/CDU']

The mirrored copy has its row A at the south, facing south. Every copy of a module is the same
type, so its bill of materials comes from ``parts.assembly.bom`` as for any assembly:

>>> from ictdesign.parts.assembly import bom
>>> bom(copies)[0][:3]
(8, 'each', 'generic-cabinet-42u-600x1070')
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..geometry.plan import Point
from ..parts.assembly import Line, Occurrence, PartType, Placement

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.capacity import RackProfile
    from ..spaces.clearances import Clearance
    from ..spaces.floor import Layout, RackRole, Space
    from ..spaces.racks import Rack
    from .interfaces import Interface
    from .rollup import Supply

__all__ = ["ModuleError", "ModuleRack", "SubModule", "Override", "Module", "row", "stamp",
           "array", "grid", "flatten", "footprint", "name_of"]  # fmt: skip

FACINGS = {"north": (0.0, -1.0), "south": (0.0, 1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}
_SLUG = re.compile(r"[^a-z0-9]+")


class ModuleError(ICTDesignError):
    """A module, member or stamp the library can't use."""


@dataclass(frozen=True, slots=True)
class ModuleRack:
    """A rack in a module: the north-west corner of its footprint at (``x_mm``, ``y_mm``) in
    the module's own coordinates, its front to ``facing``, as ``spaces.floor.PlacedRack``.
    ``group`` names the lineup it stands in (a row): each copy gets its own rack group for it,
    so aisles are found between rows. The rack's own name is its name in the module, and must
    be unique there. ``profile`` (a ``spaces.capacity.RackProfile``) gives its load for
    ``modules.rollup``."""

    rack: Rack
    x_mm: float
    y_mm: float
    facing: str = "south"
    group: str = ""
    role: RackRole | None = None
    clearance: Clearance | None = None
    tags: tuple[str, ...] = ()
    profile: RackProfile | None = None  # its IT load, heat, weight and fibers, for roll-ups

    def __post_init__(self):
        if self.facing not in FACINGS:
            raise ModuleError(f"Facing must be one of {', '.join(FACINGS)}, not “{self.facing}”.")
        if not self.rack.name:
            raise ModuleError("A rack in a module needs a name, unique in the module (A01).")

    @property
    def name(self) -> str:
        return self.rack.name

    @property
    def size_mm(self) -> tuple[float, float]:
        """The footprint's extent along the module's x and y."""
        from ..spaces.rack_views import frame

        f = frame(self.rack.rack_type)
        if self.facing in ("north", "south"):
            return f.width_mm, f.depth_mm
        return f.depth_mm, f.width_mm


@dataclass(frozen=True, slots=True)
class SubModule:
    """A module inside another, by ``name``, with the north-west corner of its footprint at
    (``x_mm``, ``y_mm``) in the outer module's coordinates, turned and mirrored as ``stamp``
    places a copy."""

    module: Module
    name: str
    x_mm: float = 0.0
    y_mm: float = 0.0
    rotation_deg: float = 0.0
    mirror: bool = False

    def __post_init__(self):
        _check_turn(self.rotation_deg, self.name)
        _check_name(self.name)

    @property
    def placement(self) -> Placement:
        return _corner_placement(self.module, (self.x_mm, self.y_mm), self.rotation_deg,
                                 self.mirror)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Override:
    """A change to one copy of a module, by the member's name in the module (``A10``, or
    ``POD-2/A10`` for a member of a sub-module): with no ``rack`` the member is left out of
    the copy; with one, the member's rack is swapped for it, in the same place."""

    member: str
    rack: Rack | None = None


@dataclass(frozen=True, slots=True)
class Module:
    """A type of repeatable infrastructure: ``members`` in its own coordinates (``ModuleRack``,
    ``spaces.floor.Keepout``, ``Pathway`` and ``Space``, and ``SubModule``), and its footprint,
    ``size_mm`` along x and y from its origin (``None``: the extent of its members). ``kind``
    says what it is (``row``, ``pod``, ``block``, ``hall``); ``source`` where it comes from.
    ``supplies`` (``modules.rollup.Supply``) declare what it provides its members: power on
    each path, cooling, uplinks, the floor rating it needs. ``overrides`` are the changes a
    variant (``variant``) made to the type it came from; copies stamped with overrides keep
    the type's slug, so they stay copies of one module. ``interfaces``
    (``modules.interfaces.Interface``) are where services cross its boundary, with ratings.
    ``prefab`` marks a module built and shipped as one piece (a skid, a container, a prefab
    hall block): IFC writes its copies as element assemblies, and a logical module's as groups.

    It lists its parts as ``parts.assembly.Line``s (each rack's type, its devices, and each
    sub-module), so ``parts.assembly.explode`` and ``bom`` work on its copies."""

    slug: str
    name: str
    members: tuple = ()
    kind: str = "module"
    size_mm: tuple[float, float] | None = None
    source: str = ""
    supplies: tuple[Supply, ...] = ()
    overrides: tuple[Override, ...] = ()
    interfaces: tuple[Interface, ...] = ()
    prefab: bool = False  # built as one piece (a skid, a container): an assembly in IFC
    level: str = field(default="element", init=False, repr=False)
    unit: str = field(default="each", init=False, repr=False)

    def __post_init__(self):
        if not self.slug or not self.name:
            raise ModuleError("A module needs a slug and a name.")
        names = [_member_name(m) for m in self.members]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise ModuleError(f"{self.slug}: member names must be unique: {', '.join(dup)}.")
        _no_cycle(self, ())
        if self.size_mm is None:
            object.__setattr__(self, "size_mm", _extent(self.members))
        elif min(self.size_mm) <= 0:
            raise ModuleError(f"{self.slug}: size_mm is two lengths more than 0.")

    # A module's record (``ictdesign.module``) names its types and sub-modules by slug:
    # ``spaces.layout_record`` writes and reads it, for ``ictdesign.serialize``.
    def _to_data(self) -> dict:
        from ..spaces.layout_record import to_data

        return to_data(self)

    @classmethod
    def _from_data(cls, data: dict, path: str) -> Module:
        from ..spaces.layout_record import from_data

        return from_data(data, path, cls)

    @classmethod
    def _json_schema(cls) -> dict:
        from ..spaces.layout_record import json_schema

        return json_schema(cls)

    @property
    def width_mm(self) -> float:
        return self.size_mm[0]  # type: ignore[index]

    @property
    def depth_mm(self) -> float:
        return self.size_mm[1]  # type: ignore[index]

    def variant(self, *overrides: Override) -> Module:
        """This module with ``overrides`` applied: members left out or racks swapped, by
        name, a ``SubModule``'s members by ``<sub>/<member>``. The variant keeps the slug and
        lists its overrides, and its footprint stays the type's.

        >>> from ictdesign.spaces.racks import Rack, rack_type
        >>> cab = rack_type("generic-cabinet-42u-600x1070")
        >>> r = Module("row", "Row", row([Rack(cab, name=f"A{i}") for i in (1, 2, 3)], (0, 0)))
        >>> v = r.variant(Override("A3"))
        >>> [m.name for m in v.members], v.size_mm, v.slug
        (['A1', 'A2'], (1800, 1070), 'row')
        """
        members = list(self.members)
        for o in overrides:
            head, _, rest = o.member.partition("/")
            i = next((i for i, m in enumerate(members) if _member_name(m) == head), None)
            if i is None:
                raise ModuleError(f"{self.slug} has no member “{head}” to override.")
            m = members[i]
            if rest:
                if not isinstance(m, SubModule):
                    raise ModuleError(f"“{head}” in {self.slug} is not a sub-module.")
                sub = m.module.variant(Override(rest, o.rack))
                members[i] = replace(m, module=sub)
            elif o.rack is None:
                members[i] = None
            elif isinstance(m, ModuleRack):
                members[i] = replace(m, rack=replace(o.rack, name=m.name))
            else:
                raise ModuleError(f"“{head}” in {self.slug} is not a rack to swap.")
        kept = tuple(m for m in members if m is not None)
        return replace(self, members=kept, size_mm=self.size_mm,
                       overrides=(*self.overrides, *overrides))  # fmt: skip

    def parts(self) -> tuple[Line, ...]:
        """Each rack's type and devices, and each sub-module, as ``Line``s in member order."""
        out: list[Line] = []
        for m in self.members:
            if isinstance(m, ModuleRack):
                rt = m.rack.rack_type
                rack = PartType(rt.slug or _slug(rt.model), rt.model, "rack", source=rt.source)
                cx, cy = m.x_mm + m.size_mm[0] / 2, m.y_mm + m.size_mm[1] / 2
                out.append(Line(rack, 1, "rack", (Placement(cx, cy, 0, _turn(m.facing)),)))
                for d in m.rack.devices:
                    dt = d.device_type
                    part = PartType(dt.slug or _slug(dt.model), dt.model, "device")
                    out.append(Line(part, 1, "device"))
            elif isinstance(m, SubModule):
                # A Module is a Composite; Line's hint stays narrow for its JSON schema.
                sub = Line(m.module, 1, "module", (m.placement,))  # type: ignore[arg-type]
                out.append(sub)
        return tuple(out)


def _member_name(m) -> str:
    return m.name


def _check_name(name: str) -> None:
    if not name or "/" in name:
        raise ModuleError(f"“{name}”: a module copy needs a name without a slash.")


def _check_turn(rotation_deg: float, what: str) -> None:
    if rotation_deg % 90:
        raise ModuleError(f"{what}: a module turns in steps of 90°, not {rotation_deg:g}°.")


def _no_cycle(m: Module, path: tuple[str, ...]) -> None:
    if m.slug in path:
        raise ModuleError(f"{m.slug} contains itself: {' → '.join((*path, m.slug))}.")
    for s in m.members:
        if isinstance(s, SubModule):
            _no_cycle(s.module, (*path, m.slug))


def _num(v: float) -> float:
    r = round(v, 6) + 0.0
    return int(r) if r == int(r) else r


def _slug(text: str) -> str:
    return _SLUG.sub("-", text.lower()).strip("-")


def _turn(facing: str) -> float:
    """A rack's turn from facing south, counterclockwise in plan."""
    return {"south": 0.0, "east": 90.0, "north": 180.0, "west": 270.0}[facing]


def _member_box(m) -> tuple[float, float, float, float]:
    """A member's extent in its module's coordinates."""
    if isinstance(m, ModuleRack):
        w, h = m.size_mm
        return m.x_mm, m.y_mm, m.x_mm + w, m.y_mm + h
    if isinstance(m, SubModule):
        pts = _corners(m.placement, m.module.size_mm)  # type: ignore[arg-type]
    elif hasattr(m, "outline"):
        pts = list(m.outline)
    else:  # a pathway: its centerline grown by half its width
        h = m.width_mm / 2
        xs = [p[0] for p in m.points]
        ys = [p[1] for p in m.points]
        return min(xs) - h, min(ys) - h, max(xs) + h, max(ys) + h
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _extent(members) -> tuple[float, float]:
    if not members:
        raise ModuleError("A module with no members needs its size_mm.")
    boxes = [_member_box(m) for m in members]
    return _num(max(b[2] for b in boxes)), _num(max(b[3] for b in boxes))


def _corners(at: Placement, size: tuple[float, float]) -> list[Point]:
    w, h = size
    return [at.point(x, y) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]


def _corner_placement(module: Module, corner: Point, rotation_deg: float,
                      mirror: bool) -> Placement:  # fmt: skip
    """The placement that puts the north-west corner of ``module``'s turned and mirrored
    footprint at ``corner``."""
    turned = Placement(0, 0, 0, rotation_deg % 360, mirror)
    pts = _corners(turned, module.size_mm)  # type: ignore[arg-type]
    x0 = min(p[0] for p in pts)
    y0 = min(p[1] for p in pts)
    return Placement(corner[0] - x0, corner[1] - y0, 0, rotation_deg % 360, mirror)


def row(racks: Sequence[Rack], start: Point, *, facing: str = "south", group: str = "",
        gap_mm: float = 0.0, role: RackRole | None = None, clearance: Clearance | None = None,
        tags: tuple[str, ...] = (), profile: RackProfile | None = None,
        ) -> tuple[ModuleRack, ...]:  # fmt: skip
    """Racks side by side in a module from ``start`` (the north-west corner of the row's
    footprint), eastward for a row facing north or south and southward for one facing east or
    west, ``gap_mm`` apart, as ``spaces.floor.Layout.row`` places them on a floor.

    Parameters
    ----------
    racks
        The racks, each with a name unique in the module.
    start
        The north-west corner of the row, in the module's coordinates.
    facing
        Where their fronts face.
    group
        The lineup they stand in, such as ``A``.
    gap_mm
        The gap between neighbors.
    role, clearance, tags
        As ``spaces.floor.PlacedRack`` takes them.
    profile
        Their ``spaces.capacity.RackProfile``, for ``modules.rollup``.

    Returns
    -------
    tuple of ModuleRack
        The racks, in order.
    """
    x, y = start
    out = []
    for rack in racks:
        m = ModuleRack(rack, x, y, facing, group, role, clearance, tags, profile)
        w, h = m.size_mm
        if facing in ("north", "south"):
            x += w + gap_mm
        else:
            y += h + gap_mm
        out.append(m)
    return tuple(out)


def stamp(module: Module, name: str, at: Point = (0.0, 0.0), *, rotation_deg: float = 0.0,
          mirror: bool = False, overrides: Sequence[Override] = ()) -> Occurrence:  # fmt: skip
    """One copy of ``module``, named ``name`` and keyed ``module:<name>``, with the north-west
    corner of its footprint at ``at`` on the floor, mirrored north to south first if
    ``mirror``, then turned ``rotation_deg`` (a multiple of 90) counterclockwise in plan.

    >>> from ictdesign.spaces.floor import Keepout, rect
    >>> block = Module("block", "Block", (Keepout("UPS", rect(0, 0, 2000, 1000)),))
    >>> copy = stamp(block, "B-1", (5000, 0), rotation_deg=90)
    >>> copy.key, footprint(copy)
    ('module:B-1', ((5000, 0), (6000, 0), (6000, 2000), (5000, 2000)))

    Parameters
    ----------
    module
        The module.
    name
        The copy's name, without a slash.
    at
        Where the north-west corner of its footprint goes, in mm.
    rotation_deg
        Its turn, in steps of 90°.
    mirror
        Mirror it north to south (rows swap ends of the module) before turning it.
    overrides
        Changes to this copy alone (``Override``): a rack left out or swapped.

    Returns
    -------
    Occurrence
        The copy.
    """
    _check_name(name)
    _check_turn(rotation_deg, name)
    if overrides:
        module = module.variant(*overrides)
    at_ = _corner_placement(module, at, rotation_deg, mirror)
    # A Module is a Composite; Occurrence's hint stays narrow for its JSON schema.
    return Occurrence(f"module:{name}", module, at_)  # type: ignore[arg-type]


def array(module: Module, n: int, *, start: Point = (0.0, 0.0), axis: str = "x",
          pitch_mm: float | None = None, names: str = "{slug}-{n}", rotation_deg: float = 0.0,
          mirror_every: int = 0) -> list[Occurrence]:  # fmt: skip
    """``n`` copies of ``module`` in a line from ``start`` along ``axis`` (``x`` eastward or
    ``y`` southward), ``pitch_mm`` apart (the turned footprint's length: copies touching).
    ``names`` is formatted with ``n`` (from 1) and the module's ``slug``. With
    ``mirror_every`` = 2, every second copy is mirrored north to south, so that two pods
    stacked along y share the aisle where they meet.

    Parameters
    ----------
    module
        The module.
    n
        How many copies.
    start
        The north-west corner of the first copy.
    axis
        ``x`` or ``y``.
    pitch_mm
        The distance from one copy's corner to the next; None for the footprint's length.
    names
        The names, such as ``POD-{n}``.
    rotation_deg
        Every copy's turn, in steps of 90°.
    mirror_every
        Mirror every this-many-th copy; 0 for none.

    Returns
    -------
    list of Occurrence
        The copies, in order.
    """
    if n < 1:
        raise ModuleError("An array has at least one copy.")
    if axis not in ("x", "y"):
        raise ModuleError("axis is x or y.")
    size = _turned_size(module, rotation_deg)
    step = pitch_mm if pitch_mm is not None else size[0 if axis == "x" else 1]
    out = []
    for i in range(n):
        x = start[0] + (step * i if axis == "x" else 0)
        y = start[1] + (step * i if axis == "y" else 0)
        mirror = bool(mirror_every) and (i + 1) % mirror_every == 0
        out.append(stamp(module, names.format(n=i + 1, slug=module.slug), (x, y),
                         rotation_deg=rotation_deg, mirror=mirror))  # fmt: skip
    return out


def grid(module: Module, rows: int, cols: int, *, start: Point = (0.0, 0.0),
         pitch_mm: tuple[float, float] | None = None, names: str = "{slug}-{n}",
         rotation_deg: float = 0.0, mirror_rows: bool = False) -> list[Occurrence]:  # fmt: skip
    """``rows`` × ``cols`` copies of ``module`` from ``start``, numbered across each row
    (west to east) and then down (north to south), ``pitch_mm`` (x, y) apart (the turned
    footprint: copies touching). With ``mirror_rows`` every second row is mirrored north to
    south, so each pair of rows shares the aisle where they meet.

    Parameters
    ----------
    module
        The module.
    rows, cols
        Copies down and across.
    start
        The north-west corner of the first copy.
    pitch_mm
        From one copy's corner to the next across and down; None for the footprint.
    names
        The names, formatted with ``n`` (from 1), ``row``, ``col`` (from 1) and ``slug``.
    rotation_deg
        Every copy's turn, in steps of 90°.
    mirror_rows
        Mirror every second row.

    Returns
    -------
    list of Occurrence
        The copies, row by row.
    """
    if rows < 1 or cols < 1:
        raise ModuleError("A grid has at least one row and one column.")
    px, py = pitch_mm if pitch_mm is not None else _turned_size(module, rotation_deg)
    out = []
    for r in range(rows):
        for c in range(cols):
            name = names.format(n=r * cols + c + 1, row=r + 1, col=c + 1, slug=module.slug)
            at = (start[0] + px * c, start[1] + py * r)
            mirror = mirror_rows and r % 2 == 1
            out.append(stamp(module, name, at, rotation_deg=rotation_deg, mirror=mirror))
    return out


def _turned_size(module: Module, rotation_deg: float) -> tuple[float, float]:
    w, h = module.size_mm  # type: ignore[misc]
    return (h, w) if rotation_deg % 180 else (w, h)


def name_of(occ: Occurrence) -> str:
    """A copy's name, from its key: ``module:POD-3`` gives ``POD-3``."""
    return occ.key.removeprefix("module:")


def footprint(occ: Occurrence) -> tuple[Point, ...]:
    """The outline of a copy's footprint on the floor, clockwise on the page from its
    north-west corner, as ``spaces.floor.rect`` gives one."""
    pts = _corners(occ.at, occ.type.size_mm)  # type: ignore[union-attr]
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
    return (x0, y0), (x1, y0), (x1, y1), (x0, y1)


def _facing(at: Placement, facing: str) -> str:
    dx, dy = at.direction(FACINGS[facing])
    turned = (round(dx), round(dy))
    return next(f for f, v in FACINGS.items() if (round(v[0]), round(v[1])) == turned)


def _outline(at: Placement, points) -> tuple[Point, ...]:
    pts = tuple(at.point(x, y) for x, y in points)
    return tuple(reversed(pts)) if at.mirror else pts  # keep the winding on the page


def flatten(layout: Layout, copies: Iterable[Occurrence], *, space: Space | None = None,
            sep: str = "/") -> dict[str, object]:  # fmt: skip
    """Put every member of every copy into ``layout``: racks into ``layout.racks``, keepouts
    into its floor's keepouts, pathways and spaces into its lists, sub-modules' members too.
    Each is named under its copy, ``<copy><sep><member>`` (``POD-3/A01``; a sub-module's members
    ``HALL-A/POD-1/A01``), and each copy's rack lineups become rack groups of their own
    (``POD-3 A``). Racks are copied, so copies never share devices.

    Parameters
    ----------
    layout
        The layout to add to. Its floor's ``keepouts`` list is added to in place.
    copies
        Copies from ``stamp``, ``array`` or ``grid``.
    space
        A space of the layout that every placed rack is in, or None.
    sep
        What joins a copy's name and a member's.

    Returns
    -------
    dict
        Each placed element (a ``PlacedRack``, ``Keepout``, ``Pathway`` or ``Space``) by its
        full name.
    """
    out: dict[str, object] = {}
    for occ in copies:
        if not isinstance(occ.type, Module):
            raise ModuleError(f"{occ.key} is not a copy of a module.")
        _flatten(layout, occ.type, occ.at, name_of(occ), space, sep, out)
    return out


def _flatten(layout: Layout, module: Module, at: Placement, prefix: str, space, sep: str,
             out: dict) -> None:  # fmt: skip
    from ..spaces.floor import Keepout, PlacedRack, RackGroup
    from ..spaces.floor import Space as FloorSpace

    groups: dict[str, RackGroup] = {}
    for m in module.members:
        name = f"{prefix}{sep}{_member_name(m)}"
        if name in out:
            raise ModuleError(f"Two members would both be named “{name}”.")
        if isinstance(m, ModuleRack):
            w, h = m.size_mm
            corners = ((m.x_mm, m.y_mm), (m.x_mm + w, m.y_mm), (m.x_mm + w, m.y_mm + h),
                       (m.x_mm, m.y_mm + h))  # fmt: skip
            x0, y0, *_ = _box(_outline(at, corners))
            group = None
            if m.group:
                g = f"{prefix} {m.group}"
                group = groups.setdefault(g, RackGroup(_slug(g), g))
            rack = replace(m.rack, name=name, devices=list(m.rack.devices))
            facing = _facing(at, m.facing)
            p = PlacedRack(rack, _num(x0), _num(y0), facing=facing, group=group, role=m.role,
                           tags=m.tags, space=space, clearance=m.clearance)  # fmt: skip
            layout.racks.append(p)
            out[name] = p
        elif isinstance(m, SubModule):
            _flatten(layout, m.module, at.then(m.placement), name, space, sep, out)
        elif isinstance(m, Keepout):
            k = replace(m, name=name, outline=_outline(at, m.outline))
            layout.floor.keepouts.append(k)
            out[name] = k
        elif isinstance(m, FloorSpace):
            s = replace(m, name=name, outline=_outline(at, m.outline))
            layout.spaces.append(s)
            out[name] = s
        else:  # a pathway
            w = replace(m, name=name, points=tuple(at.point(x, y) for x, y in m.points))
            layout.pathways.append(w)
            out[name] = w


def _box(points) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)
