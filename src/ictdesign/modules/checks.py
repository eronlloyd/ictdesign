"""Checks on a module, on its copies together, and how many copies a floor takes.

``check_module`` looks at a module type once: members outside its footprint and members on
top of each other. ``check`` looks at copies placed together: two copies with one name, copies
that overlap, a copy off the floor or on a keepout of the floor's own (a column, a door), a
rack whose front faces the back of a rack in front of it (hot air into a cold aisle, usually
where two copies meet the wrong way round), and each copy's supply against its demand and the
total against the building's basis (``modules.rollup``). ``fit`` stamps copies across a floor
and says how many fit and which check stops the next one.

>>> from ictdesign.modules import Module, Supply, array, row
>>> from ictdesign.spaces.capacity import Basis, RackProfile
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> ai = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, depth_mm=1070)
>>> pod = Module("pod", "Pod", (
...     *row([Rack(cab, name=f"A{i}") for i in range(1, 6)], (0, 600), facing="north",
...          group="A", profile=ai),
...     *row([Rack(cab, name=f"B{i}") for i in range(1, 6)], (0, 2870), facing="south",
...          group="B", profile=ai),
... ), size_mm=(3000, 4540), supplies=(
...     Supply("power_kw", 400, "A"), Supply("power_kw", 400, "B"),
...     Supply("liquid_cooling_kw", 300), Supply("air_cooling_kw", 100)))
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 9080)))
>>> f = fit(pod, hall, basis=Basis(utility_kw=2000, pue=1.25))
>>> f.count, f.limit
(4, 'power')
>>> f.stopped_by[0].message
'Facility load at PUE 1.25: 2,500 kW over the 2,000 kW provided.'

Four pods fit the utility; the fifth would not, though the floor has room for eight.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..geometry.plan import Box, area_and_centroid, boxes_overlap, clip_to_box
from ..parts.assembly import Occurrence
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..spaces.capacity import Basis
from .rollup import rollup
from .stamps import FACINGS, Module, ModuleError, ModuleRack, SubModule, footprint, grid, name_of

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.floor import Layout


__all__ = ["KINDS", "Problem", "ModuleFit", "check_module", "check", "fit"]

KINDS = ("footprint", "overlap", "name", "floor", "keepout", "airflow", "supply", "interface",
         "link", "mismatch", "overload", "unlinked", "width", "length", "height", "weight",
         "opening", "pick")  # fmt: skip
_TOL_MM = 1.0  # overlaps and overhangs up to this are rounding, not a problem
_TOL_MM2 = 100.0  # a shared area under 1 cm² is rounding


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a module or its copies: its ``kind`` (``KINDS``), with ``refs``
    naming the copies and members it concerns. The problems ``spaces.capacity.report`` finds
    in a roll-up come through as they are."""


@dataclass(frozen=True, slots=True)
class ModuleFit:
    """How many copies of a module ``fit``: the copies placed, the problems that stop one
    more (``stopped_by``), and what limits it (``limit``): ``floor`` when no place is left,
    else the kind of the first problem (``power``, ``cooling``, ``area``...)."""

    count: int
    copies: tuple[Occurrence, ...]
    limit: str
    stopped_by: tuple = field(default=())


def _box(points) -> Box:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _member_boxes(module: Module) -> list[tuple[str, Box]]:
    from .stamps import _member_box

    return [(m.name, _member_box(m)) for m in module.members if _solid(m)]


def _solid(m) -> bool:
    """Members that stand on the floor: racks, sub-modules and floor keepouts."""
    if isinstance(m, ModuleRack | SubModule):
        return True
    return hasattr(m, "on_floor") and m.on_floor


def check_module(module: Module) -> list[Problem]:
    """A module type's own problems: members that reach outside its footprint, and racks,
    floor keepouts and sub-modules that stand on each other; each sub-module's too.

    Parameters
    ----------
    module
        The module.

    Returns
    -------
    list of Problem
        What is wrong, with ``refs`` the module's slug and the members' names.
    """
    from .stamps import _member_box

    w, h = module.size_mm  # type: ignore[misc]
    out: list[Problem] = []
    for m in module.members:
        x0, y0, x1, y1 = _member_box(m)
        if x0 < -_TOL_MM or y0 < -_TOL_MM or x1 > w + _TOL_MM or y1 > h + _TOL_MM:
            out.append(Problem("footprint", f"{m.name} reaches outside the {w:g} × {h:g} mm "
                               f"footprint of {module.slug}.", (module.slug, m.name)))  # fmt: skip
    boxes = _member_boxes(module)
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1 :]:
            if boxes_overlap(ba, bb, tol=_TOL_MM):
                out.append(Problem("overlap", f"{a} and {b} stand on each other in "
                                   f"{module.slug}.", (module.slug, a, b)))  # fmt: skip
    from .interfaces import check_interfaces

    out += check_interfaces(module)
    for m in module.members:
        if isinstance(m, SubModule):
            out += check_module(m.module)
    return out


def _area(poly) -> float:
    return area_and_centroid(poly)[0] if len(poly) >= 3 else 0.0


def _shared(poly, box: Box) -> float:
    return _area(clip_to_box(list(poly), box))


def _placed_racks(copies: Sequence[Occurrence]):
    """Every rack of every copy as placed, with the copy's name, from a scratch layout."""
    from ..spaces.floor import Floor, Layout, rect
    from .stamps import flatten

    scratch = Layout(Floor("scratch", rect(0, 0, 1, 1), keepouts=[]))
    out = []
    for copy in copies:
        before = len(scratch.racks)
        flatten(scratch, [copy])
        out += [(name_of(copy), p) for p in scratch.racks[before:]]
    return out


def _gap(p, q) -> float:
    """How far ahead of ``p``'s front ``q`` stands."""
    fx, fy = FACINGS[p.facing]
    a, b = q.box_mm, p.box_mm
    return {(1, 0): a[0] - b[2], (-1, 0): b[0] - a[2], (0, 1): a[1] - b[3],
            (0, -1): b[1] - a[3]}[(round(fx), round(fy))]  # fmt: skip


def _airflow(copies: Sequence[Occurrence], reach_mm: float) -> list[Problem]:
    """A rack whose front faces the back of the nearest rack in front of it, within
    ``reach_mm``: that rack exhausts into its intake."""
    racks = _placed_racks(copies)
    out = []
    for name, p in racks:
        fx, fy = FACINGS[p.facing]
        x0, y0, x1, y1 = p.box_mm
        # The zone in front of the rack, as deep as reach_mm.
        if fx:
            zone = (x1, y0, x1 + reach_mm, y1) if fx > 0 else (x0 - reach_mm, y0, x0, y1)
        else:
            zone = (x0, y1, x1, y1 + reach_mm) if fy > 0 else (x0, y0 - reach_mm, x1, y0)
        ahead = [(_gap(p, q), n, q) for n, q in racks
                 if q is not p and boxes_overlap(zone, q.box_mm)]  # fmt: skip
        if not ahead:
            continue
        d, n, q = min(ahead, key=lambda t: t[0])
        if q.facing == p.facing:
            where = "where two copies meet" if n != name else f"inside {name}"
            out.append(Problem("airflow", f"{p.rack.name} faces the back of {q.rack.name} "
                               f"{d:g} mm ahead, {where}: its intake takes that rack's "
                               "exhaust. Mirror or turn a copy.",
                               (name, p.rack.name, n, q.rack.name)))  # fmt: skip
    return out


def check(copies: Iterable[Occurrence], *, layout: Layout | None = None, basis: Basis | None = None,
          airflow_reach_mm: float = 2400.0, links: Sequence | None = None,
          ) -> list[BaseProblem]:  # fmt: skip
    """Copies placed together: each module type's own problems (``check_module``), two copies
    with one name, copies that overlap, racks that take another's exhaust, and each copy's
    supply against its demand and the total against ``basis`` (``modules.rollup``); with a
    ``layout``, copies off its floor or on its floor's keepouts.

    Parameters
    ----------
    copies
        Copies from ``stamp``, ``array`` or ``grid``.
    layout
        The ``spaces.floor.Layout`` they go on, or None. Its keepouts named under a copy
        (``POD-1/CDU``, from ``flatten``) belong to that copy and are not counted against it.
    basis
        The building's design basis, for the totals.
    airflow_reach_mm
        How far in front of a rack to look for the back of another.
    links
        The ``modules.interfaces.Link``s between copies, checked with ``check_links``; None
        leaves interfaces unchecked.

    Returns
    -------
    list of Problem
        Everything found, module types first, then copies in order, then the roll-up.
    """
    copies = list(copies)
    out: list[BaseProblem] = []
    seen: set[int] = set()
    for c in copies:
        if not isinstance(c.type, Module):
            raise ModuleError(f"{c.key} is not a copy of a module.")
        if id(c.type) not in seen:
            seen.add(id(c.type))
            out += check_module(c.type)
    names = [name_of(c) for c in copies]
    for n in sorted({n for n in names if names.count(n) > 1}):
        out.append(Problem("name", f"Two copies are named {n}.", (n,)))
    boxes = [_box(footprint(c)) for c in copies]
    for i in range(len(copies)):
        for j in range(i + 1, len(copies)):
            if boxes_overlap(boxes[i], boxes[j], tol=_TOL_MM):
                out.append(Problem("overlap", f"{names[i]} and {names[j]} overlap.",
                                   (names[i], names[j])))  # fmt: skip
    if layout is not None:
        out += _on_floor(layout, names, boxes)
    out += _airflow(copies, airflow_reach_mm)
    r = rollup(copies, basis=basis)
    for cr in r.copies:
        for b in cr.balances:
            if not b.ok:
                path = f" on path {b.path}" if b.path else ""
                out.append(Problem("supply", f"{cr.name} needs {b.demand_value:,.6g} of {b.service}"
                                   f"{path} and supplies {b.supply_value:,.6g}.",
                                   (cr.name, b.service)))  # fmt: skip
    # A copy's own power and cooling shortfalls are the supply problems above.
    copy_names = [cr.name for cr in r.copies]
    for p in r.report.problems:
        if p.kind in ("power", "cooling") and any(p.message.startswith(f"{n} ")
                                                  for n in copy_names):  # fmt: skip
            continue
        out.append(p)
    if links is not None:
        from .interfaces import check_links

        out += check_links(copies, links)
    return out


def _on_floor(layout, names: list[str], boxes: list[Box]) -> list[Problem]:
    out = []
    floor = layout.floor
    for n, b in zip(names, boxes, strict=True):
        area = (b[2] - b[0]) * (b[3] - b[1])
        if _shared(floor.outline, b) < area - _TOL_MM2:
            out.append(Problem("floor", f"{n} is not all on the floor {floor.name}.", (n,)))
        for k in floor.keepouts:
            if not k.on_floor or any(k.name.startswith(f"{m}/") for m in names):
                continue
            if _shared(k.outline, b) > _TOL_MM2:
                out.append(Problem("keepout", f"{n} stands on {k.name}.", (n, k.name)))
    return out


def fit(module: Module, layout: Layout, *, start: tuple[float, float] | None = None,
        basis: Basis | None = None, names: str = "{slug}-{n}", mirror_rows: bool = True,
        rotation_deg: float = 0.0, max_copies: int = 1000) -> ModuleFit:  # fmt: skip
    """How many copies of ``module`` fit on ``layout``'s floor: places on a grid from
    ``start`` (the floor's north-west corner), row by row, skipping any off the floor, on a
    keepout or on a rack already there, and adding copies while ``check`` finds nothing new.
    The first copy that brings a problem stops it; that problem is the limit.

    Parameters
    ----------
    module
        The module.
    layout
        The ``spaces.floor.Layout`` (its floor, keepouts and racks are read, not changed).
    start
        The north-west corner of the first place; None for the floor's.
    basis
        The building's design basis: the utility, PUE and redundancy the copies share.
    names
        The copies' names, formatted with ``n`` (from 1, in the order they fit) and ``slug``.
    mirror_rows
        Mirror every second row, so pairs of rows share an aisle.
    rotation_deg
        Every copy's turn, in steps of 90°.
    max_copies
        Stop after this many places.

    Returns
    -------
    ModuleFit
        The copies that fit, and what stops one more.
    """
    fx0, fy0, fx1, fy1 = _box(layout.floor.outline)
    x0, y0 = start if start is not None else (fx0, fy0)
    size = module.size_mm
    assert size is not None  # set by Module itself
    w, h = size if not rotation_deg % 180 else (size[1], size[0])
    cols, rows = int((fx1 - x0) // w + EPS), int((fy1 - y0) // h + EPS)
    if cols < 1 or rows < 1:
        return ModuleFit(0, (), "floor")
    places = grid(module, rows, cols, start=(x0, y0), names=names, rotation_deg=rotation_deg,
                  mirror_rows=mirror_rows)[:max_copies]  # fmt: skip
    taken = [p.box_mm for p in layout.racks]
    placed: list[Occurrence] = []
    for c in places:
        b = _box(footprint(c))
        if _on_floor(layout, [name_of(c)], [b]) or any(boxes_overlap(b, t) for t in taken):
            continue
        trial = [*placed, _renamed(c, names, module, len(placed) + 1)]
        new = check(trial, basis=basis)
        if new:
            return ModuleFit(len(placed), tuple(placed), new[0].kind, tuple(new))
        placed = trial
    return ModuleFit(len(placed), tuple(placed), "floor")


def _renamed(c: Occurrence, names: str, module: Module, n: int) -> Occurrence:
    """``c`` named as the ``n``-th copy that fits, so names run without gaps."""
    from dataclasses import replace

    return replace(c, key=f"module:{names.format(n=n, row=0, col=0, slug=module.slug)}")
