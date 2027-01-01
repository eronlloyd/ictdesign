"""Pathway systems: named groups of a layout's pathways, designed, selected, styled and moved
as one, down to any section of them.

Revit groups cable tray and conduit only as *runs* found from what happens to be connected,
with no system of their own to name, style or edit. Here a ``PathwaySystem`` is a design
object the layout keeps (``layout.systems``): a name, its member pathways in order, the
service it carries and a description, created, renamed, extended and deleted like any other
part of the design.

``systems(layout)`` gives the layout's systems as ``System`` handles. A handle reads its
pathways' current geometry each time, so it never goes stale:

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR-2", rect(0, 0, 12000, 8000), ceiling_mm=3600))
>>> lay.pathways += [
...     Pathway("Main", ((1000, 1000), (9000, 1000), (9000, 6000)), elevation_mm=2700),
...     Pathway("Row A", ((4000, 1000), (4000, 5000)), elevation_mm=2700),
...     Pathway("Power", ((1000, 7000), (11000, 7000)), elevation_mm=2700, service="power")]
>>> t1 = create(lay, "T-1", connected_to="Main")
>>> t1.pathway_names, len(t1), round(t1.length_mm)
(('Main', 'Row A'), 3, 17000)

A system's **sections** are its pathways' straight runs, vertex to vertex, in order: member
by member, each from its first point. Pick them as a Python list is picked, by index, slice,
key or condition; a pick is a ``Selection``, and selections combine as sets:

>>> [s.key for s in t1.sections]
['pathway:Main:1', 'pathway:Main:2', 'pathway:Row A:1']
>>> t1[0].key, t1[-1].key, [s.key for s in t1[1:]]
('pathway:Main:1', 'pathway:Row A:1', ['pathway:Main:2', 'pathway:Row A:1'])
>>> long = t1.where("length_mm > 6000")
>>> [s.key for s in long], [s.key for s in t1[0] | t1[2]]
(['pathway:Main:1'], ['pathway:Main:1', 'pathway:Row A:1'])

A selection, or the whole system, can be **moved**, **raised**, **rotated**, **mirrored**,
**offset**, **resized**, **copied** or **deleted**. A section moves with its two end points,
so its neighbors stretch to stay joined, and any pathway that met a moved point follows it,
as connected tray follows in Revit. An edit that applies to a pathway as a whole (its height,
size or product) first splits off the sections picked (``isolate``), so it changes only
them: the split pieces are new pathways named ``Main~2``, ``Main~3``, members of the same
system, and the change of level between them becomes the vertical fittings
``pathways.components`` already places.

>>> _ = t1[2].move(dx_mm=500)
>>> lay.pathways[1].points
((4500, 1000), (4500, 5000))
>>> _ = t1[1].elevate(z_mm=2400)
>>> [(w.name, w.elevation_mm) for w in lay.pathways[:3]]
[('Main', 2700), ('Main~2', 2400), ('Row A', 2700)]
>>> t1.pathway_names
('Main', 'Main~2', 'Row A')

**A stretch between two places**: ``System.between`` picks any part of a pathway, not only from
corner to corner, to edit on its own.

**Names**: ``rename_pathways`` renames pathways everywhere the layout names them, and
``System.branch_names`` suggests a name for each branch after the pathway it leaves
(``Main-B1``).

**Bends**: ``System.total_bend_deg`` adds up every bend from one end of a system to the other, on
the plan and up or down, and ``System.bends`` lists them, for a system with no branches.

**Styling**: ``style_sheet`` gives a style file (``draw.styles``) that draws each system in
its own style and any selections highlighted, for ``draw.styles.apply_style`` over a floor
plan; drawn pathways carry ``system`` and ``service`` in their data, so any style file can
pick a system by name (``system = 'T-1'``). ``check`` finds members that are missing, shared
by two systems, of another service, or not connected to the rest.

**Outside plant**: a ``spaces.site.Site`` keeps pathways and systems as a layout does, so the
same functions group its duct routes (``pathways.underground``) into duct systems; routes that
end at the same structure are joined (``Site.links``).

**IFC and routing**: ``ifc.to_ifc`` writes each system as an ``IfcDistributionSystem`` that
groups its segments and fittings (``PredefinedType`` from its service), and
``routing.build(layout, system=...)`` keeps every route inside one system. The how-to *Work
with a pathway system* walks through all of it.
"""

from __future__ import annotations

import contextlib
import math
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import FrozenInstanceError, dataclass, field, fields, is_dataclass, replace
from itertools import pairwise
from string import Formatter
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, EPS
from ..problems import Problem as BaseProblem

if TYPE_CHECKING:
    from ..cabling.cables import CableLine
    from ..draw import Drawing, Style
    from ..draw.label_rules import LabelRule
    from ..draw.styles import StyleSheet
    from ..spaces.floor import Layout, Pathway
    from .bends import Bend, Point3
    from .pull_status import Pull, PullTension

__all__ = ["PathwaySystem", "Problem", "Section", "Selection", "System", "SystemError",
           "check", "connected", "create", "delete", "discover", "get", "rename",
           "rename_pathways", "style_sheet", "systems"]  # fmt: skip

NEAR_MM = 300.0  # how far beside a pathway a place given for it may be
SPLIT = "~"  # between a pathway's name and the number of a piece split off it
PLAN_LAYER = (
    "pathways"  # the floor plan's layer for pathways; a system style without one goes on it
)


class SystemError(ICTDesignError):
    """A pathway system, or a selection of one, the library can't use."""


@dataclass
class PathwaySystem:
    """A named group of a layout's pathways: its ``name``, its member ``pathways`` (names, in
    order), the ``service`` it carries (``telecom``, ``power``...; empty takes its members'),
    a ``description``, and the ``style`` it is drawn in (a ``draw.Style``, or None for the
    drawing's own). Kept in ``layout.systems``; ``systems`` and ``get`` give handles to work
    with it."""

    name: str
    pathways: list[str] = field(default_factory=list)
    service: str = ""
    description: str = ""
    style: Style | None = None

    def to_dict(self) -> dict:
        """The system as plain data (its style as the ``Style`` fields that are set)."""
        out: dict = {"name": self.name, "pathways": list(self.pathways)}
        if self.service:
            out["service"] = self.service
        if self.description:
            out["description"] = self.description
        if self.style is not None:
            from dataclasses import fields

            out["style"] = {f.name: getattr(self.style, f.name) for f in fields(self.style)
                            if getattr(self.style, f.name) != f.default}  # fmt: skip
        return out

    @classmethod
    def from_dict(cls, d: dict) -> PathwaySystem:
        """A system from ``to_dict``'s data."""
        from ..draw import Style

        style = d.get("style")
        return cls(d["name"], list(d.get("pathways", ())), d.get("service", ""),
                   d.get("description", ""), Style(**style) if style else None)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Section:
    """One straight run of a member pathway, vertex to vertex: its ``key`` (``spaces.keys``
    run key, as drawings and IFC name it), its ``pathway`` and ``run`` (counted from 1), its
    ``index`` in the system, its ends in plan (``start``, ``end``) at ``elevation_mm``, and
    the pathway's size, carrier, product and service."""

    key: str
    system: str
    pathway: str
    run: int
    index: int
    start: tuple[float, float]
    end: tuple[float, float]
    elevation_mm: float
    width_mm: float
    depth_mm: float
    carrier: str
    product: str
    service: str

    @property
    def length_mm(self) -> float:
        return math.dist(self.start, self.end)

    def record(self) -> dict:
        """The section's fields as an expression reads them (``where``)."""
        return {"key": self.key, "id": self.key, "system": self.system,
                "pathway": self.pathway, "run": self.run, "index": self.index,
                "length_mm": round(self.length_mm, 3), "elevation_mm": self.elevation_mm,
                "width_mm": self.width_mm, "depth_mm": self.depth_mm,
                "carrier": self.carrier, "product": self.product,
                "service": self.service}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a layout's systems: its ``kind`` (``member``, ``shared``,
    ``service``, ``connected``, ``duplicate``), a ``message`` and what it concerns."""


# --- reading the layout ------------------------------------------------------------------------


def _by_name(layout: Layout) -> dict[str, Pathway]:
    return {w.name: w for w in layout.pathways}


def _record(layout: Layout, name: str) -> PathwaySystem:
    for s in layout.systems:
        if s.name == name:
            return s
    known = ", ".join(s.name for s in layout.systems) or "none"
    raise SystemError(f"No pathway system named “{name}” (known: {known}).")


def _sections(layout: Layout, rec: PathwaySystem) -> list[Section]:
    from ..spaces.keys import run_key
    from .components import carrier_of

    ways = _by_name(layout)
    out: list[Section] = []
    for name in rec.pathways:
        w = ways.get(name)
        if w is None:
            continue
        # a site's ducts and spans name their own carrier; a floor's come from its products
        carrier = carrier_of(w)[0] if hasattr(layout, "floor") else w.carrier
        for n, (a, b) in enumerate(zip(w.points, w.points[1:], strict=False), 1):
            out.append(Section(run_key(w, n), rec.name, w.name, n, len(out), (a[0], a[1]),
                               (b[0], b[1]), w.elevation_mm, w.width_mm, w.depth_mm, carrier,
                               w.product, w.service))  # fmt: skip
    return out


def connected(layout: Layout, pathway: str) -> tuple[str, ...]:
    """The pathways joined to ``pathway`` through the fittings ``pathways.components`` places
    (bends, tees, crosses, connectors, changes of level), ``pathway`` first, then the rest in
    the order they are reached, nearest first; each pathway's neighbors are taken in layout
    order.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 9000, 6000)))
    >>> lay.pathways += [Pathway("A", ((0, 1000), (8000, 1000)), elevation_mm=2700),
    ...                  Pathway("B", ((4000, 1000), (4000, 5000)), elevation_mm=2700),
    ...                  Pathway("C", ((0, 5500), (8000, 5500)), elevation_mm=2700)]
    >>> connected(lay, "B")
    ('B', 'A')
    """
    if pathway not in _by_name(layout):
        raise SystemError(f"No pathway named “{pathway}”.")
    links = _links(layout)
    seen = [pathway]
    for name in seen:
        for other in links.get(name, ()):
            if other not in seen:
                seen.append(other)
    return tuple(seen)


def _links(layout: Layout) -> dict[str, list[str]]:
    from .components import components

    own = getattr(layout, "links", None)
    if own is not None:  # a spaces.site.Site joins its routes at their structures
        return own()
    order = {w.name: k for k, w in enumerate(layout.pathways)}
    links: dict[str, set[str]] = {}
    for c in components(layout):
        if len(c.pathways) > 1:
            for a in c.pathways:
                links.setdefault(a, set()).update(p for p in c.pathways if p != a)
    return {k: sorted(v, key=lambda n: order.get(n, len(order))) for k, v in links.items()}


# --- selections --------------------------------------------------------------------------------


class Selection(Sequence[Section]):
    """Some sections of one system, in system order: what an index, slice, key or condition
    picks. Selections combine as sets (``|``, ``&``, ``-``), a selection of one section
    reads as that section (``sel.key``, ``sel.length_mm``), and every edit returns the
    selection as it stands after it (keys change where a pathway was split)."""

    __slots__ = ("_items", "_system")

    def __init__(self, system: System, sections: Iterable[Section]):
        self._system = system
        uniq = {s.key: s for s in sections}
        self._items = tuple(sorted(uniq.values(), key=lambda s: s.index))

    # -- picking --

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Section]:
        return iter(self._items)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return Selection(self._system, self._items[i])
        if isinstance(i, str):
            for s in self._items:
                if s.key == i:
                    return Selection(self._system, (s,))
            raise SystemError(f"No section “{i}” in this selection.")
        return Selection(self._system, (self._items[i],))

    def __getattr__(self, name: str):
        """A one-section selection reads as its section (``sel.length_mm``, ``sel.key``)."""
        if name.startswith("_"):
            raise AttributeError(name)
        if len(self._items) == 1 and hasattr(self._items[0], name):
            return getattr(self._items[0], name)
        raise AttributeError(f"A selection of {len(self._items)} sections has no {name!r}; "
                             "pick one section to read its fields.")  # fmt: skip

    def __repr__(self) -> str:
        return f"Selection({self._system.name!r}, {[s.key for s in self._items]!r})"

    def __eq__(self, other) -> bool:
        return isinstance(other, Selection) and self.keys == other.keys

    def __hash__(self) -> int:
        return hash(self.keys)

    def _check(self, other: Selection) -> None:
        if other._system.name != self._system.name:
            raise SystemError("Selections of two systems can't be combined.")

    def __or__(self, other: Selection) -> Selection:
        self._check(other)
        return Selection(self._system, (*self._items, *other._items))

    def __and__(self, other: Selection) -> Selection:
        self._check(other)
        return Selection(self._system, (s for s in self._items if s.key in other.keys))

    def __sub__(self, other: Selection) -> Selection:
        self._check(other)
        return Selection(self._system, (s for s in self._items if s.key not in other.keys))

    @property
    def system(self) -> System:
        return self._system

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(s.key for s in self._items)

    @property
    def length_mm(self) -> float:
        return sum(s.length_mm for s in self._items)

    def where(self, condition: str) -> Selection:
        """The sections for which ``condition`` (a ``draw.expressions`` expression over
        ``Section.record``: ``"length_mm > 3000 and pathway = 'Main'"``) holds."""
        from ..draw.expressions import parse

        test = parse(condition)
        return Selection(self._system, (s for s in self._items if test.test(s.record())))

    def on(self, *pathways: str) -> Selection:
        """The sections of the pathways named."""
        return Selection(self._system, (s for s in self._items if s.pathway in pathways))

    def pathways(self) -> tuple[str, ...]:
        """The pathways the sections are on, in order."""
        return tuple(dict.fromkeys(s.pathway for s in self._items))

    def bounds(self) -> tuple[float, float, float, float]:
        """(x0, y0, x1, y1) of the sections' centerlines."""
        if not self._items:
            raise SystemError("An empty selection has no bounds.")
        xs = [p[0] for s in self._items for p in (s.start, s.end)]
        ys = [p[1] for s in self._items for p in (s.start, s.end)]
        return min(xs), min(ys), max(xs), max(ys)

    # -- editing --

    def _layout(self) -> Layout:
        return self._system.layout

    def _vertex_edit(self, f) -> Selection:
        """Move every end point of the picked sections by ``f(x, y) -> (x, y)``; points of
        any pathway that met a moved point follow it."""
        lay = self._layout()
        picked: dict[str, set[int]] = {}
        for s in self._items:
            picked.setdefault(s.pathway, set()).update((s.run - 1, s.run))
        moved: dict[tuple[float, float, float], tuple[float, float]] = {}
        spans: list[tuple] = []  # picked sections before and after: a tee on one follows it
        runs = {(s.pathway, s.run) for s in self._items}
        out = []
        for w in lay.pathways:
            idx = picked.get(w.name)
            if not idx:
                out.append(w)
                continue
            pts = list(w.points)
            for i in sorted(idx):
                new = f(*pts[i])
                moved[(*_pt(pts[i]), w.elevation_mm)] = new
                pts[i] = new
            for n in range(1, len(pts)):
                if (w.name, n) in runs:
                    spans.append((_pt(w.points[n - 1]), _pt(w.points[n]), pts[n - 1], pts[n],
                                  w.elevation_mm))  # fmt: skip
            out.append(replace(w, points=tuple(pts)))
        lay.pathways[:] = [_follow(w, moved, spans) if w.name not in picked else w
                           for w in out]  # fmt: skip
        _boxes_follow(lay, set(picked), spans)
        return self._system._reselect(self.keys)

    def move(self, dx_mm: float = 0.0, dy_mm: float = 0.0, dz_mm: float = 0.0) -> Selection:
        """Move the sections by (``dx_mm``, ``dy_mm``) in plan and ``dz_mm`` up; their
        neighbors stretch to stay joined. A move up or down splits the sections off first
        (``isolate``), since a pathway has one height."""
        sel = self
        if dz_mm:
            sel = self.isolate()
            sel = sel._whole(lambda w: replace(w, elevation_mm=w.elevation_mm + dz_mm))
        if dx_mm or dy_mm:
            sel = sel._vertex_edit(lambda x, y: (_r(x + dx_mm), _r(y + dy_mm)))
        return sel

    def rotate(self, angle_deg: float, about: tuple[float, float] | None = None) -> Selection:
        """Turn the sections ``angle_deg`` about a plan point (their bounds' center when
        None), clockwise on the page (y points south)."""
        cx, cy = about if about is not None else _center(self.bounds())
        c, s = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
        return self._vertex_edit(lambda x, y: (_r(cx + (x - cx) * c - (y - cy) * s),
                                               _r(cy + (x - cx) * s + (y - cy) * c)))  # fmt: skip

    def mirror(self, axis: str = "x", at_mm: float | None = None) -> Selection:
        """Mirror the sections across a line: ``axis`` ``x`` flips east-west about the vertical
        line x = ``at_mm``, ``y`` flips north-south about y = ``at_mm`` (their bounds' center
        when None)."""
        x0, y0, x1, y1 = self.bounds()
        if axis == "x":
            m = (x0 + x1) / 2 if at_mm is None else at_mm
            return self._vertex_edit(lambda x, y: (_r(2 * m - x), y))
        if axis == "y":
            m = (y0 + y1) / 2 if at_mm is None else at_mm
            return self._vertex_edit(lambda x, y: (x, _r(2 * m - y)))
        raise SystemError(f"Mirror axis must be x or y, not “{axis}”.")

    def offset(self, distance_mm: float) -> Selection:
        """Move the sections sideways by ``distance_mm``, to the left of each pathway's
        direction as drawn (``geometry.plan.offset_curve``), corners mitered; the pathways'
        other sections stretch to meet them."""
        from ..geometry.plan import offset_curve

        lay = self._layout()
        sel = self.isolate()
        names = set(sel.pathways())
        moved: dict[tuple[float, float, float], tuple[float, float]] = {}
        out = []
        for w in lay.pathways:
            if w.name not in names:
                out.append(w)
                continue
            new = [(_r(x), _r(y)) for x, y in offset_curve(w.points, distance_mm)]
            for p, q in zip(w.points, new, strict=True):
                moved[(*_pt(p), w.elevation_mm)] = q
            out.append(replace(w, points=tuple(new)))
        lay.pathways[:] = [_follow(w, moved) if w.name not in names else w for w in out]
        return self._system._reselect(sel.keys)

    def elevate(self, z_mm: float) -> Selection:
        """Set the sections' height (underside above the finished floor) to ``z_mm``."""
        return self.isolate()._whole(lambda w: replace(w, elevation_mm=z_mm))

    def resize(self, *, width_mm: float | None = None, depth_mm: float | None = None,
               product: str | None = None, carrier: str | None = None) -> Selection:  # fmt: skip
        """Give the sections another size, product or carrier."""
        kw: dict = {k: v for k, v in (("width_mm", width_mm), ("depth_mm", depth_mm),
                                      ("product", product), ("carrier", carrier))
                    if v is not None}  # fmt: skip
        return self.isolate()._whole(lambda w: replace(w, **kw))

    def set(self, **fields: Any) -> Selection:
        """Set any of the pathways' own fields on the sections (``service``, ``divider``,
        ``bend_radius_mm``, ``section_mm``...)."""
        return self.isolate()._whole(lambda w: replace(w, **fields))

    def _whole(self, f) -> Selection:
        """Apply ``f`` to each pathway the (isolated) sections are on."""
        lay = self._layout()
        names = set(self.pathways())
        lay.pathways[:] = [f(w) if w.name in names else w for w in lay.pathways]
        return self._system._reselect(self.keys)

    def isolate(self) -> Selection:
        """Split every pathway the sections are partly on, so the sections picked are whole
        pathways of their own; the pieces join the system in place of the pathway. Returns
        the same sections under their new keys."""
        lay = self._layout()
        runs: dict[str, set[int]] = {}
        for s in self._items:
            runs.setdefault(s.pathway, set()).add(s.run)
        renamed: dict[str, list[str]] = {}
        picked: list[tuple[str, int]] = []
        out = []
        taken = {w.name for w in lay.pathways}
        for w in lay.pathways:
            mine = runs.get(w.name)
            n_runs = len(w.points) - 1
            if not mine:
                out.append(w)
                continue
            if len(mine) == n_runs:
                out.append(w)
                picked += [(w.name, n) for n in sorted(mine)]
                continue
            pieces = _chunks(n_runs, mine)
            names = []
            for k, (first, last, chosen) in enumerate(pieces):
                name = w.name if k == 0 else _fresh(w.name, taken)
                taken.add(name)
                names.append(name)
                piece = _piece(w, name, first, last)
                out.append(piece)
                if chosen:
                    picked += [(name, n) for n in range(1, last - first + 2)]
            renamed[w.name] = names
        lay.pathways[:] = out
        for system in lay.systems:
            system.pathways[:] = [n for m in system.pathways for n in renamed.get(m, [m])]
        _to_pieces(lay, renamed)
        return self._system._pick(picked)

    def copy(self, dx_mm: float = 0.0, dy_mm: float = 0.0, dz_mm: float = 0.0, *,
             name: str | None = None) -> System:  # fmt: skip
        """A copy of the sections, moved by (``dx_mm``, ``dy_mm``, ``dz_mm``), as a new system
        (``name``, else the system's name with `` copy``) of new pathways."""
        lay = self._layout()
        sel = self.isolate()
        taken = {w.name for w in lay.pathways}
        new_names = []
        ways = _by_name(lay)
        for p in sel.pathways():
            w = ways[p]
            n = _fresh(f"{w.name} copy", taken, first=True)
            taken.add(n)
            new_names.append(n)
            lay.pathways.append(
                replace(
                    w,
                    name=n,
                    source_id="",
                    elevation_mm=w.elevation_mm + dz_mm,
                    points=tuple((_r(x + dx_mm), _r(y + dy_mm)) for x, y in w.points),
                )
            )
        rec = self._system.record
        sys_name = name or _fresh(f"{rec.name} copy", {s.name for s in lay.systems}, first=True)
        return create(lay, sys_name, new_names, service=rec.service,
                      description=rec.description, style=rec.style)  # fmt: skip

    def delete(self) -> None:
        """Take the sections out of the layout (and their system); what is left of a pathway
        stays as pieces."""
        lay = self._layout()
        sel = self.isolate()
        gone = set(sel.pathways())
        lay.pathways[:] = [w for w in lay.pathways if w.name not in gone]
        for s in lay.systems:
            s.pathways[:] = [m for m in s.pathways if m not in gone]

    def style(self, style: Style | str) -> StyleSheet:
        """A style file that draws these sections in ``style`` (a ``draw.Style`` or a style
        name), over any drawing whose pathway runs carry their keys (``floor_plan`` does)."""
        return style_sheet(self._layout(), highlight={"selection": (self, style)})


def _piece(w: Pathway, name: str, first: int, last: int) -> Pathway:
    """The sections of a pathway from one to another, as a pathway of their own."""
    more: dict[str, Any] = {} if first == 1 else {"source_id": ""}
    if first > 1 and getattr(w, "foot_mm", None) is not None:  # only the first piece climbs
        more["foot_mm"] = None
    if radii := getattr(w, "corner_radii_mm", ()):  # a site's duct has none
        more["corner_radii_mm"] = radii[first - 1:last - 1]  # fmt: skip
    if slack := getattr(w, "slack_at", ()):  # each on the piece it is on
        kept = list(pairwise(w.points[first - 1:last + 1]))  # fmt: skip
        more["slack_at"] = tuple(
            p for p in slack if min(_to_line(p, a, b)[0] for a, b in kept) <= COINCIDENT_MM
        )
    return replace(w, name=name, points=w.points[first - 1:last + 1], **more)  # fmt: skip


def _off_mm(w: Pathway, at: tuple[float, float]) -> float:
    """How far a point on the plan is from a pathway's line."""
    return min(_to_line(at, a, b)[0] for a, b in pairwise(w.points))


def _to_line(at: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
             ) -> tuple[float, float]:  # fmt: skip
    """How far a point is from a line, and how far along it, from 0 to 1, the nearest place is."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = dx * dx + dy * dy
    t = 0.0 if size <= EPS else ((at[0] - a[0]) * dx + (at[1] - a[1]) * dy) / size
    t = min(max(t, 0.0), 1.0)
    return math.dist(at, (a[0] + dx * t, a[1] + dy * t)), t


def _cut(w: Pathway, places_mm: Iterable[float]) -> Pathway:
    """A pathway with a point at each place, so far along it, where it has none."""
    points, radii = [w.points[0]], []
    along = 0.0
    places = sorted(places_mm)
    turns = getattr(w, "corner_radii_mm", ())  # a site's duct has none
    for n, (p, q) in enumerate(pairwise(w.points)):
        size = math.dist(p, q)
        for at_mm in places:
            if along + COINCIDENT_MM < at_mm < along + size - COINCIDENT_MM:
                t = (at_mm - along) / size
                points.append((_r(p[0] + (q[0] - p[0]) * t), _r(p[1] + (q[1] - p[1]) * t)))
                radii.append(max(turns, default=0.0))  # it goes straight on here
        points.append(q)
        if n < len(turns):
            radii.append(turns[n])
        along += size
    more: dict[str, Any] = {"corner_radii_mm": tuple(radii)} if turns else {}
    return replace(w, points=tuple(points), **more)


def _to_pieces(layout: Layout, renamed: Mapping[str, Sequence[str]]) -> None:
    """Pull boxes and drops on a pathway that was split are on the piece nearest them."""
    ways = _by_name(layout)
    items = getattr(layout, "pathway_items", [])
    for i, item in enumerate(items):
        pieces = renamed.get(getattr(item, "pathway", ""))
        if pieces:
            at = (item.x_mm, item.y_mm)
            items[i] = replace(item, pathway=min(pieces, key=lambda n: _off_mm(ways[n], at)))


def _boxes_follow(layout: Layout, moved: set[str], spans: Sequence[tuple]) -> None:
    """Pull boxes on a section that moved go with it."""
    from .drops import PullBox

    items = getattr(layout, "pathway_items", [])
    for i, box in enumerate(items):
        if not isinstance(box, PullBox) or box.pathway not in moved:
            continue
        for a, b, new_a, new_b, _ in spans:
            off_mm, t = _to_line((box.x_mm, box.y_mm), a, b)
            if off_mm <= COINCIDENT_MM:
                x, y = (_r(p + (q - p) * t) for p, q in zip(new_a, new_b, strict=True))
                items[i] = replace(box, x_mm=x, y_mm=y)
                break


def _chunks(n_runs: int, mine: set[int]) -> list[tuple[int, int, bool]]:
    """Runs 1..n_runs cut where being picked changes: (first run, last run, picked)."""
    out: list[tuple[int, int, bool]] = []
    for n in range(1, n_runs + 1):
        chosen = n in mine
        if out and out[-1][2] == chosen:
            out[-1] = (out[-1][0], n, chosen)
        else:
            out.append((n, n, chosen))
    return out


def _fresh(base: str, taken: set[str], first: bool = False) -> str:
    if first and base not in taken:
        return base
    root = base.split(SPLIT)[0] if not first else base
    k = 2
    while f"{root}{SPLIT}{k}" in taken:
        k += 1
    return f"{root}{SPLIT}{k}"


def _r(v: float) -> float:
    """Coordinates kept to a micrometer, so repeated edits don't gather float noise, and
    whole numbers stay whole."""
    v = round(v, 3)
    return int(v) if v == int(v) else v


def _pt(p) -> tuple[float, float]:
    return float(p[0]), float(p[1])


def _center(b) -> tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _follow(w: Pathway, moved: dict, spans: Sequence[tuple] = ()) -> Pathway:
    """``w`` with each end point that met a moved point (same plan point and height) moved
    with it, and each that met a moved section part way along (a tee) kept at the same place
    along it."""
    from .components import SNAP_MM, along

    pts = list(w.points)
    changed = False
    for i in (0, len(pts) - 1):
        p = _pt(pts[i])
        new = next((q for (x, y, z), q in moved.items()
                    if abs(z - w.elevation_mm) <= SNAP_MM
                    and math.dist((x, y), p) <= SNAP_MM), None)  # fmt: skip
        if new is None:
            for a, b, a2, b2, z in spans:
                t = along(a, b, p)
                if abs(z - w.elevation_mm) > SNAP_MM or t is None:
                    continue
                length = math.dist(a, b)
                foot = (a[0] + (b[0] - a[0]) * t / length, a[1] + (b[1] - a[1]) * t / length)
                if math.dist(foot, p) <= SNAP_MM:
                    k = t / length
                    new = (_r(a2[0] + (b2[0] - a2[0]) * k), _r(a2[1] + (b2[1] - a2[1]) * k))
                    break
        if new is not None and new != pts[i]:
            pts[i] = new
            changed = True
    return replace(w, points=tuple(pts)) if changed else w


# --- the handle --------------------------------------------------------------------------------


class System(Sequence[Section]):
    """A handle on one of a layout's systems: index, slice or key it for sections (each pick a
    ``Selection``), edit it as a whole through ``all()``, add and remove members, and read
    its length, bounds and components."""

    __slots__ = ("_name", "layout")

    def __init__(self, layout: Layout, name: str):
        self.layout = layout
        self._name = name
        _record(layout, name)

    def __repr__(self) -> str:
        return f"System({self._name!r}, {list(self.pathway_names)!r})"

    @property
    def name(self) -> str:
        return self._name

    @property
    def record(self) -> PathwaySystem:
        """The ``PathwaySystem`` the layout keeps."""
        return _record(self.layout, self._name)

    @property
    def pathway_names(self) -> tuple[str, ...]:
        return tuple(self.record.pathways)

    @property
    def pathways(self) -> tuple[Pathway, ...]:
        ways = _by_name(self.layout)
        return tuple(ways[n] for n in self.record.pathways if n in ways)

    @property
    def service(self) -> str:
        rec = self.record
        if rec.service:
            return rec.service
        found = sorted({w.service for w in self.pathways})
        return found[0] if len(found) == 1 else ""

    @property
    def sections(self) -> Selection:
        """Every section, in order."""
        return Selection(self, _sections(self.layout, self.record))

    def all(self) -> Selection:
        """Every section, to edit the system as a whole."""
        return self.sections

    def __len__(self) -> int:
        return len(self.sections)

    def __iter__(self) -> Iterator[Section]:
        return iter(self.sections)

    def __getitem__(self, i):
        return self.sections[i]

    def where(self, condition: str) -> Selection:
        """The sections for which ``condition`` holds (``Selection.where``)."""
        return self.sections.where(condition)

    def on(self, *pathways: str) -> Selection:
        """The sections of the pathways named."""
        return self.sections.on(*pathways)

    @property
    def length_mm(self) -> float:
        return self.sections.length_mm

    def bounds(self) -> tuple[float, float, float, float]:
        return self.sections.bounds()

    def components(self) -> list:
        """The installed pieces (``pathways.components``) of the system's pathways, a fitting
        counted when it joins one of them; none on a ``spaces.site.Site``, whose ducts have no
        such pieces yet."""
        from .components import components

        if not hasattr(self.layout, "floor"):
            return []
        names = set(self.record.pathways)
        return [c for c in components(self.layout)
                if c.pathway in names or names & set(c.pathways)]  # fmt: skip

    def bends(self, start: str | tuple[float, float] | None = None,
              end: str | tuple[float, float] | None = None) -> tuple[Bend, ...]:  # fmt: skip
        """Every bend from one end of the system to the other, on the plan and up or down, in the
        order a cable meets them (``pathways.bends``), or those between two points of it.

        >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
        >>> lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
        >>> lay.pathways.append(Pathway("C-1", ((500, 500), (6000, 500), (6000, 3000),
        ...                                     (8000, 5000)), 55.8, product="conduit:emt-53"))
        >>> run = create(lay, "Backbone", ["C-1"])
        >>> [(b.way, b.turn_deg) for b in run.bends()], run.total_bend_deg()
        ([('right', 90.0), ('left', 45.0)], 135.0)

        Parameters
        ----------
        start
            A pull box's tag or a plan point (x, y) to start from; its first end when None.
        end
            Where to stop, given the same way; its other end when None.

        Returns
        -------
        tuple[Bend, ...]
            The bends.

        Raises
        ------
        BendError
            The system branches, or its pathways don't run on into one another.
        """
        from .bends import bends

        return bends(self.layout, self.name, start=start, end=end)

    def pulls(self) -> tuple[Pull, ...]:
        """The sections of the system's conduit between pull points, each with its length, what its
        bends add up to and its ``status`` (``pathways.pull_status``). A system may branch here.

        Returns
        -------
        tuple[Pull, ...]
            The sections.
        """
        from .pull_status import pulls

        names = set(self.pathway_names)
        return tuple(p for p in pulls(self.layout) if names & {n for n, _ in p.pieces})

    def pull_tensions(self, lines: Sequence[CableLine], *,
                      friction: float | None = None) -> tuple[PullTension, ...]:  # fmt: skip
        """The tension of pulling cables through each section of the system's conduit, from each
        end (``pathways.pull_status``).

        Parameters
        ----------
        lines
            The cables pulled together.
        friction
            The coefficient of friction; the usual one, with lubricant, when None.

        Returns
        -------
        tuple[PullTension, ...]
            The pulls, each with its lower tension and the end to feed from.
        """
        from .pull_status import pull_tensions

        return pull_tensions(self.layout, lines, sections=self.pulls(), friction=friction)

    def total_bend_deg(self, start: str | tuple[float, float] | None = None,
                       end: str | tuple[float, float] | None = None) -> float:  # fmt: skip
        """What the system's bends add up to from end to end, or between two points of it, in
        degrees.

        Parameters
        ----------
        start
            As for ``bends``.
        end
            As for ``bends``.

        Returns
        -------
        float
            The total.

        Raises
        ------
        BendError
            The system branches, or its pathways don't run on into one another.
        """
        from .bends import total_bend_deg

        return total_bend_deg(self.layout, self.name, start=start, end=end)

    def label(self, drawing: Drawing, text: str | LabelRule = "{name}: {total_bend_deg:g}°", *,
              project: Callable[[Point3], tuple[float, float, float]] | None = None,
              text_mm: float = 130.0) -> Drawing:  # fmt: skip
        """Put one label on the whole system, beside the middle of its longest straight, on a plan
        or a 3D view. It is red when a section of its conduit is over a limit (``pulls``).

        Parameters
        ----------
        drawing
            A view of the layout, as for ``bends.mark``. The label is added to it.
        text
            What it says, as a format string. ``{name}``, ``{service}``, ``{length_m}``,
            ``{total_bend_deg}`` and ``{bends}``, how many there are, are filled in. Or a label rule
            (``draw.label_rules``), which says how the label looks, where it goes and whether it is
            repeated; it can ask for ``name``, ``service``, ``length_m``, ``bends``,
            ``total_bend_deg`` (not of a system that branches) and ``pull_status``, the worst of
            its sections. The same rule on every system of a plan is ``per="system"`` in a style
            file, with the fields ``system_bend_deg`` and so on of ``spaces.attributes``.
        project
            A 3D view's ``ifc.view.projection`` with ``plan=True``; straight down by default.
        text_mm
            The height of the text, on the floor.

        Returns
        -------
        Drawing
            The drawing.

        Raises
        ------
        SystemError
            ``text`` asks for something else.
        BendError
            ``text`` asks for the bends of a system that branches.
        """
        from .bends import BendError, _label, _label_by

        if not isinstance(text, str):
            status = {p.status for p in self.pulls()}
            row: dict[str, object] = {
                "id": f"system:{self.name}", "kind": "system", "part": "system",
                "name": self.name, "service": self.service,
                "length_m": round(self.length_mm / 1000, 3),
                "pull_status": next((s for s in ("too-many-bends", "too-long", "ok")
                                     if s in status), None)}  # fmt: skip
            with contextlib.suppress(BendError):
                row |= {"bends": len(self.bends()), "total_bend_deg": self.total_bend_deg()}
            runs = [((*s.start, s.elevation_mm), (*s.end, s.elevation_mm)) for s in self.sections]
            return _label_by(drawing, text, row, runs, project, text_mm)
        said = _filled(text, {
            "name": lambda: self.name, "service": lambda: self.service,
            "length_m": lambda: self.length_mm / 1000,
            "total_bend_deg": self.total_bend_deg, "bends": lambda: len(self.bends())})  # fmt: skip
        line = [((*s.start, s.elevation_mm), (*s.end, s.elevation_mm)) for s in self.sections]
        return _label(drawing, said, line, tight=any(p.status != "ok" for p in self.pulls()),
                      project=project, text_mm=text_mm)  # fmt: skip

    def between(self, start: tuple[float, float], end: tuple[float, float]) -> Selection:
        """The stretch of one of the system's pathways between two places on the plan, to edit on
        its own: the pathway gets a point at each place, so the stretch is sections of its own. The
        pathway stays where it is, and stays whole until an edit splits it.

        >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
        >>> lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
        >>> lay.pathways.append(Pathway("Main", ((0, 1000), (9000, 1000)), elevation_mm=2700))
        >>> t = create(lay, "T-1", ["Main"])
        >>> t.between((3000, 1000), (5000, 1000)).elevate(2400).pathways()
        ('Main~2',)
        >>> [(w.points, w.elevation_mm) for w in t.pathways]
        [(((0, 1000), (3000, 1000)), 2700), (((3000, 1000), (5000, 1000)), 2400), \
(((5000, 1000), (9000, 1000)), 2700)]

        Parameters
        ----------
        start
            A place on the pathway, or beside it: the nearest place on it is taken.
        end
            Another on the same pathway, before or after the first.

        Returns
        -------
        Selection
            The sections between them.

        Raises
        ------
        SystemError
            No one pathway of the system passes both, or the two are one place.
        """
        from .pull_status import _nearest_mm

        def off(w: Pathway) -> float:
            return max(_off_mm(w, start), _off_mm(w, end))

        way = min(self.pathways, key=off)
        if off(way) > NEAR_MM:
            raise SystemError(f"No one pathway of {self.name} passes both places: pick a stretch "
                              "of one at a time.")  # fmt: skip
        a, b = sorted((_nearest_mm(way, start), _nearest_mm(way, end)))
        if b - a <= COINCIDENT_MM:
            raise SystemError(f"Those are one place on {way.name}.")
        cut = _cut(way, (a, b))
        self.layout.pathways[:] = [cut if w.name == way.name else w for w in self.layout.pathways]
        along, picked = 0.0, []
        for n, (p, q) in enumerate(pairwise(cut.points), 1):
            size = math.dist(p, q)
            if a - COINCIDENT_MM < along + size / 2 < b + COINCIDENT_MM:
                picked.append((way.name, n))
            along += size
        return self._pick(picked)

    def rename_pathways(self, names: Mapping[str, str]) -> System:
        """Rename some of the system's pathways, everywhere the layout names them
        (``rename_pathways``).

        Parameters
        ----------
        names
            Each pathway's name, and its new one.

        Returns
        -------
        System
            The system.

        Raises
        ------
        SystemError
            One isn't in the system, or a new name is empty or taken.
        """
        if strange := [n for n in names if n not in self.pathway_names]:
            raise SystemError(f"{strange[0]} is not in {self.name}.")
        rename_pathways(self.layout, names)
        return self

    def branch_names(self, main: str | None = None) -> dict[str, str]:
        """A name for each branch, after the pathway it leaves: ``Main-B1``, ``Main-B2`` in the
        order they leave it, and ``Main-B1-B1`` for the first branch of the first. Nothing is
        renamed: give the names, or those you like, to ``rename_pathways``.

        Pathways joined end to end with no third one there are one line, not a branch. Those that
        carry the main on keep their names, and those that carry a branch on are named after its
        first piece (``Main-B1~2``).

        >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
        >>> lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
        >>> lay.pathways += [Pathway("Main", ((0, 1000), (8000, 1000))),
        ...                  Pathway("Tray 12", ((6000, 1000), (6000, 5000))),
        ...                  Pathway("Tray 9", ((2000, 1000), (2000, 5000)))]
        >>> t = create(lay, "T-1", connected_to="Main")
        >>> t.branch_names()
        {'Tray 9': 'Main-B1', 'Tray 12': 'Main-B2'}
        >>> t.rename_pathways(t.branch_names()).pathway_names
        ('Main', 'Main-B2', 'Main-B1')

        Parameters
        ----------
        main
            The pathway to start from; the system's first when None. Branches are counted from its
            first point.

        Returns
        -------
        dict[str, str]
            Each branch's name now, and the one suggested. Pathways not joined to the main aren't
            in it.

        Raises
        ------
        SystemError
            ``main`` isn't in the system.
        """
        from .bends import _joints
        from .components import components
        from .pull_status import _nearest_mm

        members = self.pathway_names
        main = members[0] if main is None and members else main
        if main not in members:
            raise SystemError(f"{main} is not in {self.name}.")
        ways = {w.name: w for w in self.pathways}
        on = {}
        for j in _joints(self.layout, members):
            on[j.one], on[j.two] = j.two, j.one
        meets: dict[str, list[tuple[str, tuple[float, float]]]] = {}
        for c in components(self.layout):
            if len(c.pathways) > 1:
                for a in c.pathways:
                    others = [b for b in c.pathways if b != a and b in ways]
                    meets.setdefault(a, []).extend((b, c.points[0][:2]) for b in others)
        out: dict[str, str] = {}
        seen: set[str] = set()

        def follow(first: str, called: str) -> list[str]:
            line = [(first, False)]  # each piece, and whether it is drawn against the way
            for side in (1, 0):
                end = (first, side)
                while (to := on.get(end)) is not None and to[0] not in {n for n, _ in line}:
                    line.insert(len(line) if side else 0, (to[0], (to[1] == 1) == bool(side)))
                    end = (to[0], 1 - to[1])
            seen.update(n for n, _ in line)
            leaving: dict[str, float] = {}
            walked = 0.0
            for name, back in line:
                w = ways[name]
                size = sum(math.dist(p, q) for p, q in pairwise(w.points))
                for other, at in meets.get(name, ()):
                    along_mm = _nearest_mm(w, at)
                    if other not in seen:
                        leaving.setdefault(other, walked + (size - along_mm if back else along_mm))
                walked += size
            n = 0
            for other in sorted(leaving, key=lambda k: (leaving[k], members.index(k))):
                if other in seen:  # it was reached as part of another branch's line
                    continue
                n += 1
                name = f"{called}-B{n}"
                pieces = [m for m in follow(other, name) if m != other]
                out[other] = name
                out.update({p: f"{name}{SPLIT}{k}" for k, p in enumerate(pieces, 2)})
            return [name for name, _ in line]

        follow(main, main)
        return {n: out[n] for n in sorted(out, key=lambda k: _by_number(out[k]))}

    def reverse(self, *pathways: str) -> System:
        """Turn the system round, so it starts where it ended: each of its pathways is drawn the
        other way, and they are listed from the last to the first. Nothing moves in the room, but
        sections are numbered from the other end, so a key such as ``pathway:Main:1`` may name
        another section than before. Name some of its pathways to turn only those, such as one
        branch, and keep the order of them all.

        >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
        >>> lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
        >>> lay.pathways.append(Pathway("C-1", ((500, 500), (6000, 500), (6000, 3000))))
        >>> run = create(lay, "Backbone", ["C-1"])
        >>> run.bends()[0].way, run.reverse().bends()[0].way, run.pathways[0].points[0]
        ('right', 'left', (6000, 3000))

        Parameters
        ----------
        pathways
            The members to turn; every one when none is named.

        Returns
        -------
        System
            The system.

        Raises
        ------
        SystemError
            One named isn't in the system.
        """
        names = set(pathways or self.pathway_names)
        if strange := sorted(names - set(self.pathway_names)):
            raise SystemError(f"{', '.join(strange)} {'is' if len(strange) == 1 else 'are'} not in "
                              f"{self.name}.")  # fmt: skip
        self.layout.pathways[:] = [w.reversed() if w.name in names else w
                                   for w in self.layout.pathways]  # fmt: skip
        if not pathways:
            self.record.pathways.reverse()
        return self

    def add(self, *pathways: str) -> System:
        """Add pathways to the system, at its end."""
        ways = _by_name(self.layout)
        rec = self.record
        for p in pathways:
            if p not in ways:
                raise SystemError(f"No pathway named “{p}”.")
            if p not in rec.pathways:
                rec.pathways.append(p)
        return self

    def remove(self, *pathways: str) -> System:
        """Take pathways out of the system (they stay in the layout)."""
        rec = self.record
        rec.pathways[:] = [p for p in rec.pathways if p not in pathways]
        return self

    def update(self, **fields: Any) -> System:
        """Set the system's ``service``, ``description`` or ``style``."""
        rec = self.record
        for k, v in fields.items():
            if k not in ("service", "description", "style"):
                raise SystemError(f"A system has no field “{k}” to set here.")
            setattr(rec, k, v)
        return self

    def _reselect(self, keys: Sequence[str]) -> Selection:
        now = {s.key: s for s in _sections(self.layout, self.record)}
        return Selection(self, (now[k] for k in keys if k in now))

    def _pick(self, picked: Sequence[tuple[str, int]]) -> Selection:
        want = set(picked)
        return Selection(self, (s for s in _sections(self.layout, self.record)
                                if (s.pathway, s.run) in want))  # fmt: skip


# --- module functions --------------------------------------------------------------------------


def systems(layout: Layout) -> tuple[System, ...]:
    """Handles on every system of the layout, in its order."""
    return tuple(System(layout, s.name) for s in layout.systems)


def get(layout: Layout, name: str) -> System:
    """The system named ``name``."""
    return System(layout, name)


def create(layout: Layout, name: str, pathways: Sequence[str] = (), *,
           connected_to: str | None = None, service: str = "", description: str = "",
           style: Style | None = None) -> System:  # fmt: skip
    """Add a system to the layout: of the ``pathways`` named, or of every pathway joined to
    ``connected_to`` (``connected``), or both.

    Raises
    ------
    SystemError
        If the name is taken or a pathway doesn't exist.
    """
    if not name:
        raise SystemError("A system needs a name.")
    if any(s.name == name for s in layout.systems):
        raise SystemError(f"There is already a system named “{name}”.")
    names = list(dict.fromkeys(pathways))
    if connected_to is not None:
        names += [p for p in connected(layout, connected_to) if p not in names]
    ways = _by_name(layout)
    for p in names:
        if p not in ways:
            raise SystemError(f"No pathway named “{p}”.")
    layout.systems.append(PathwaySystem(name, names, service, description, style))
    return System(layout, name)


def rename(layout: Layout, name: str, new: str) -> System:
    """Rename a system."""
    if any(s.name == new for s in layout.systems):
        raise SystemError(f"There is already a system named “{new}”.")
    _record(layout, name).name = new
    return System(layout, new)


def rename_pathways(layout: Layout, names: Mapping[str, str]) -> None:
    """Rename pathways, in the layout and in everything on it that names them: systems, pull
    boxes, conduit drops and the rest. All of them change at once, so two can swap names.

    A layout is all that changes. A style file or a list of keys (``pathway:Main:1``) of your own
    still has the old names.

    Parameters
    ----------
    layout
        The layout.
    names
        Each pathway's name, and its new one.

    Raises
    ------
    SystemError
        A pathway isn't in the layout, a new name is empty, or two pathways would share one.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 9000, 6000)))
    >>> lay.pathways.append(Pathway("Tray 7", ((0, 1000), (8000, 1000))))
    >>> t = create(lay, "T-1", ["Tray 7"])
    >>> rename_pathways(lay, {"Tray 7": "Main"})
    >>> t.pathway_names
    ('Main',)
    """
    have = [w.name for w in layout.pathways]
    if strange := [n for n in names if n not in have]:
        raise SystemError(f"No pathway named “{strange[0]}”.")
    if not all(names.values()):
        raise SystemError("A pathway needs a name.")
    after = [names.get(n, n) for n in have]
    if twice := sorted({n for n in after if after.count(n) > 1} & set(names.values())):
        raise SystemError(f"Two pathways would be named “{twice[0]}”.")
    layout.pathways[:] = [replace(w, name=names.get(w.name, w.name)) for w in layout.pathways]
    services = {r.name for r in getattr(layout, "service_runs", ())}
    for f in fields(layout):
        kept = getattr(layout, f.name)
        if f.name in (
            "connections",
            "tap_boxes",
            "service_fittings",
        ):  # these leave a tray or a service run
            kept[:] = [replace(c, run=names.get(c.run, c.run)) if c.run not in services else c
                       for c in kept]  # fmt: skip
        elif f.name not in ("pathways", "risers") and isinstance(kept, list):
            # a riser names a building's riser pathway, not one on this floor
            for i, item in enumerate(kept):
                new = _renamed(item, names)
                if new is not item:
                    kept[i] = new


def _filled(text: str, values: Mapping[str, Callable[[], object]]) -> str:
    """A label's text with its fields filled in; only those it asks for are worked out."""
    asked = {f for _, f, _, _ in Formatter().parse(text) if f is not None}
    if strange := sorted(asked - set(values)):
        raise SystemError(f"A label can't say {strange[0]!r}: it takes {', '.join(values)}.")
    return text.format(**{f: values[f]() for f in asked})


def _by_number(name: str) -> list[tuple[str, int]]:
    """A branch's name as a sort key that puts ``B10`` after ``B9``."""
    return [(a, int(n or 0)) for a, n in re.findall(r"(\D*)(\d*)", name)]


def _renamed(item: Any, names: Mapping[str, str]) -> Any:
    """Something on a layout with the pathways it names renamed: itself when it names none.
    A record that can be changed is changed in place."""
    if not is_dataclass(item) or isinstance(item, type):
        return item
    change: dict[str, Any] = {}
    for f in fields(item):
        value = getattr(item, f.name)
        if f.name == "pathway" and isinstance(value, str):
            new: Any = names.get(value, value)
        elif f.name == "pathways" and isinstance(value, list | tuple) and all(
                isinstance(v, str) for v in value):  # fmt: skip
            new = type(value)(names.get(v, v) for v in value)
        else:
            continue
        if new != value:
            change[f.name] = new
    if not change:
        return item
    try:
        for name, new in change.items():
            setattr(item, name, new)
    except FrozenInstanceError:
        return replace(item, **change)
    return item


def delete(layout: Layout, name: str, *, pathways: bool = False) -> None:
    """Take a system out of the layout; with ``pathways``, its pathways too."""
    rec = _record(layout, name)
    layout.systems.remove(rec)
    if pathways:
        gone = set(rec.pathways)
        layout.pathways[:] = [w for w in layout.pathways if w.name not in gone]
        for s in layout.systems:
            s.pathways[:] = [m for m in s.pathways if m not in gone]


def discover(layout: Layout, *, prefix: str = "S", service: str | None = None) -> list[System]:
    """A system for each connected group of pathways not yet in any system (of ``service``
    only, when given), named ``prefix`` and a number (``S1``, ``S2``...) in layout order, and
    added to the layout."""
    held = {p for s in layout.systems for p in s.pathways}
    out = []
    k = 1
    for w in layout.pathways:
        if w.name in held or (service is not None and w.service != service):
            continue
        group = [p for p in connected(layout, w.name) if p not in held]
        held.update(group)
        while any(s.name == f"{prefix}{k}" for s in layout.systems):
            k += 1
        out.append(create(layout, f"{prefix}{k}", group))
    return out


def check(layout: Layout) -> list[Problem]:
    """The layout's systems' problems: a member that is no pathway, a pathway in two systems,
    members of another service than the system's, members not joined to the rest, and two
    systems of one name."""
    out: list[Problem] = []
    ways = _by_name(layout)
    owner: dict[str, str] = {}
    names = [s.name for s in layout.systems]
    for n in sorted({n for n in names if names.count(n) > 1}):
        out.append(Problem("duplicate", f"Two systems are named {n}.", (n,)))
    for s in layout.systems:
        for m in s.pathways:
            if m not in ways:
                out.append(Problem("member", f"System {s.name} lists {m}, which is no pathway.",
                                   (s.name, m)))  # fmt: skip
            elif m in owner and owner[m] != s.name:
                out.append(Problem("shared", f"Pathway {m} is in systems {owner[m]} and "
                                   f"{s.name}.", (m, owner[m], s.name)))  # fmt: skip
            else:
                owner[m] = s.name
        live = [m for m in s.pathways if m in ways]
        if s.service:
            for m in live:
                if ways[m].service != s.service:
                    out.append(Problem("service", f"Pathway {m} carries {ways[m].service}, "
                                       f"not system {s.name}'s {s.service}.",
                                       (s.name, m), severity="warning"))  # fmt: skip
        if len(live) > 1:
            reach = set(connected(layout, live[0]))
            for m in live[1:]:
                if m not in reach:
                    out.append(Problem("connected", f"Pathway {m} of system {s.name} is not "
                                       f"joined to {live[0]}.", (s.name, m),
                                       severity="warning"))  # fmt: skip
    return out


def style_sheet(layout: Layout, *, highlight: dict | None = None) -> StyleSheet:
    """A style file (``draw.styles``) for a floor plan of the layout: each system that has a
    ``style`` drawn in it (a rule on its pathways' run keys), then each highlighted
    selection over it (``highlight``: name -> (selection, style)), for
    ``draw.styles.apply_style``.

    >>> from ictdesign.draw import Style
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 9000, 6000)))
    >>> lay.pathways.append(Pathway("A", ((0, 1000), (8000, 1000), (8000, 5000))))
    >>> t = create(lay, "T-1", ["A"], style=Style(stroke="#1971c2"))
    >>> sheet = style_sheet(lay, highlight={"check": (t[1:], Style(stroke="#e03131"))})
    >>> [r.name for r in sheet.renderers]
    ['systems']
    >>> [(x.name, x.when) for x in sheet.renderers[0].rules]
    [('T-1', "id in ('pathway:A:1', 'pathway:A:2')"), ('check', "id in ('pathway:A:2')")]
    """
    from ..draw.styles import Rule, RuleBased, StyleSheet

    def ids(keys) -> str:
        return "id in (" + ", ".join("'" + k.replace("'", "''") + "'" for k in keys) + ")"

    def on_layer(style: Style) -> Style:  # a style with no layer stays on the pathways' own
        return style if style.layer else replace(style, layer=PLAN_LAYER)

    # One renderer, so every rule that holds is drawn: a highlight is laid over its system.
    rules = [Rule(s.name, on_layer(s.style), ids(x.key for x in _sections(layout, s)))
             for s in layout.systems if s.style is not None and s.pathways]  # fmt: skip
    rules += [Rule(name, on_layer(style), ids(sel.keys))
              for name, (sel, style) in (highlight or {}).items() if len(sel)]  # fmt: skip
    renderers = (RuleBased("systems", tuple(rules), applies="kind = 'pathway'"),) if rules else ()
    return StyleSheet(name="Pathway systems", renderers=tuple(renderers))
