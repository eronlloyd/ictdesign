"""A site: the campus or property around its buildings, where the outside plant runs (#670,
phase 0).

A floor ``Layout`` (``spaces.floor``) measures heights above its finished floor and holds the
pathways of one floor. Outside plant runs at another scale and from another datum: between
buildings, at finished grade and below it. A ``Site`` holds what is outside:

* its ``boundary`` (the property line, optional) on the **site grid**: mm, x east and y south,
  the plan convention every floor plan in the library uses, with heights above the site
  datum;
* its buildings (``SiteBuilding``): a footprint on the site grid, and the floor layouts inside
  it, placed by the point the floor plans' origin falls on (``origin_mm``) and how far they are
  turned (``rotation_deg``), so a point of a floor plan, such as the point of entrance of an
  entrance conduit (``spaces.entrance``), has a place on the site;
* its site spaces (``SiteSpace``): outdoor cabinets, huts and controlled environment vaults,
  the spaces outside a building that house equipment;
* its yards (``SiteYard``): the generator yards and tank farms beside its buildings, which
  ducts stay out of;
* its outside plant structures and poles (``pathways.structures``);
* its outside plant pathways, the duct routes between structures (``pathways.underground``)
  and the spans of strand between poles (``pathways.aerial``), grouped into named systems
  (``pathways.systems``) as a floor's are;
* its placed outside plant cables and splice closures (``cabling.osp``), and the other
  utilities buried on it (``pathways.locates``), which may run past its boundary.

``zero_vaults`` names the structures where fiber reaches the site from the right of way, and
``rings`` the pairs of cables that are the two ways round a backbone ring. Where a site has any of
these, ``check`` also holds it to the rules of ``spaces.campus``.

The site grid can be tied to a projected coordinate system for later GIS work: ``crs`` names
it (such as ``EPSG:2272``) and ``origin_m`` gives the easting and northing, in m, of the site
grid's (0, 0). Nothing is transformed yet: ``to_crs`` gives a site point's easting and
northing (northing grows as y falls, since y runs south).

>>> from ictdesign.pathways.structures import Pole, Structure
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> hq = Layout(Floor("Level 1", rect(0, 0, 20000, 10000)))
>>> hq.entrance.append(EntranceConduit("EC-1", ((0, 4000), (3000, 4000))))
>>> site = Site("Campus", boundary=rect(0, 0, 200000, 100000))
>>> site.buildings.append(SiteBuilding("HQ", rect(50000, 20000, 20000, 10000),
...                                    origin_mm=(50000, 20000), layouts=[hq]))
>>> site.spaces.append(SiteSpace("outdoor-cabinet", "FDH-1", rect(10000, 60000, 1200, 600)))
>>> site.structures.append(Structure("HH-1", 40000, 24000, "handhole-24x36x24-t15"))
>>> site.structures.append(Structure("HH-2", 60000, 25000, "handhole-24x36x24-t15"))
>>> site.buildings[0].entrances()
[('Level 1', 'EC-1', (50000.0, 24000.0))]
>>> [(p.kind, p.refs) for p in site.check()]
[('building', ('HH-2', 'HQ'))]
>>> site.to_crs((1000, 2000))
(1.0, -2.0)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ..errors import ICTDesignError
from ..geometry.plan import inside
from ..precision import COINCIDENT_MM
from ..problems import Problem as BaseProblem

if TYPE_CHECKING:
    from .floor import Layout  # pathways.systems reads a site as a layout: its pathways and systems

__all__ = ["SITE_SPACE_KINDS", "SiteError", "SiteSpace", "SiteBuilding", "SiteYard",
           "YARD_KINDS", "Site", "Problem"]  # fmt: skip

Point = tuple[float, float]

SITE_SPACE_KINDS = {
    "outdoor-cabinet": ("CAB", "Outdoor cabinet", "#e6e1f6"),
    "hut": ("HUT", "Equipment hut", "#dbe9f8"),
    "controlled-environment-vault": ("CEV", "Controlled environment vault", "#dcefe9"),
}  # spaces outside a building that house equipment

YARD_KINDS = {"generator-yard": "Generator yard", "tank-farm": "Tank farm"}


class SiteError(ICTDesignError):
    """A site item the library can't take."""


@dataclass
class SiteSpace:
    """A space on the site that houses equipment: ``kind`` one of ``SITE_SPACE_KINDS``, its
    ``name``, its ``outline`` on the site grid and the finished grade there (``grade_mm``,
    above the site datum). ``served_by`` names the space or building its cabling comes from."""

    kind: str
    name: str
    outline: tuple[Point, ...]
    grade_mm: float = 0.0
    served_by: str = ""

    def __post_init__(self):
        if self.kind not in SITE_SPACE_KINDS:
            raise SiteError(f"Unknown site space kind {self.kind!r}; one of "
                            f"{', '.join(SITE_SPACE_KINDS)}.")  # fmt: skip

    @property
    def abbreviation(self) -> str:
        """Its kind's abbreviation, such as ``CEV``."""
        return SITE_SPACE_KINDS[self.kind][0]


@dataclass
class SiteBuilding:
    """A building on the site: its ``name``, ``footprint`` on the site grid, and the floor
    ``layouts`` inside it (``spaces.floor.Layout``), whose plans are placed with their (0, 0)
    at ``origin_mm`` on the site grid, turned ``rotation_deg`` counter-clockwise as seen on
    the page. ``grade_mm`` is the finished grade outside it, above the site datum."""

    name: str
    footprint: tuple[Point, ...]
    origin_mm: Point = (0.0, 0.0)
    rotation_deg: float = 0.0
    layouts: list = field(default_factory=list)
    grade_mm: float = 0.0  # finished grade at the building, above the site datum

    def __post_init__(self):
        if len(self.footprint) < 3:
            raise SiteError(f"{self.name}: a footprint has three points or more.")

    def site_point(self, point: Point) -> Point:
        """Where a point of the building's floor plans falls on the site grid.

        Parameters
        ----------
        point
            A point on a floor plan, mm.

        Returns
        -------
        Point
            The point on the site grid, mm.
        """
        a = math.radians(self.rotation_deg)
        c, s = math.cos(a), math.sin(a)
        x, y = point
        # y runs south on both plans, so a turn counter-clockwise on the page is -a in y
        return (round(self.origin_mm[0] + x * c + y * s, 3),
                round(self.origin_mm[1] - x * s + y * c, 3))  # fmt: skip

    def entrances(self) -> list[tuple[str, str, Point]]:
        """The points of entrance of the building's entrance conduits (``spaces.entrance``),
        on the site grid: one ``(floor, conduit tag, point)`` for each, in layout order.

        Returns
        -------
        list[tuple[str, str, Point]]
            The points of entrance.
        """
        from .entrance import EntranceConduit

        return [(lay.floor.name, c.tag, self.site_point(c.points[0]))
                for lay in self.layouts for c in lay.entrance
                if isinstance(c, EntranceConduit)]  # fmt: skip


@dataclass(frozen=True)
class SiteYard:
    """Ground beside a building that its plant takes up: ``kind`` one of ``YARD_KINDS``, its
    ``name``, its ``outline`` on the site grid and the ``building`` it serves. The whole yard is
    kept clear of ducts, not each pad or tank on its own (``spaces.campus``)."""

    kind: str
    name: str
    outline: tuple[Point, ...]
    building: str = ""

    def __post_init__(self):
        if self.kind not in YARD_KINDS:
            raise SiteError(f"Unknown yard kind {self.kind!r}; one of {', '.join(YARD_KINDS)}.")
        if len(self.outline) < 3:
            raise SiteError(f"{self.name}: an outline has three points or more.")


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a site: its ``kind`` (``name``, ``boundary``, ``building``, then
    the kinds of ``pathways.structures.check``, ``pathways.underground.check``,
    ``pathways.aerial.check``, ``pathways.pole_loading.check``, ``cabling.osp.check``,
    ``pathways.systems.check`` and ``spaces.campus.check``), a ``message`` and the names it
    concerns."""


@dataclass
class Site:
    """The site around a set of buildings: its ``name``, optional ``boundary``, its
    ``buildings``, site ``spaces``, outside plant ``structures`` and ``poles``
    (``pathways.structures``), outside plant ``pathways`` (duct routes of
    ``pathways.underground``, spans of ``pathways.aerial``) grouped into named ``systems``
    (``pathways.systems``), the outside plant ``cables`` placed through them and their splice
    ``closures`` (``cabling.osp``), the ``streets`` and ``parcels`` around it
    (``spaces.streets``), its tie to a projected coordinate system (``crs`` and ``origin_m``, for
    later GIS work), the ``yards`` ducts stay out of, the tags of its ``zero_vaults`` and the
    ``rings`` of its backbone (the names of the two cables of each)."""

    name: str
    boundary: tuple[Point, ...] = ()
    buildings: list[SiteBuilding] = field(default_factory=list)
    spaces: list[SiteSpace] = field(default_factory=list)
    structures: list = field(default_factory=list)  # pathways.structures.Structure
    poles: list = field(default_factory=list)  # pathways.structures.Pole
    pathways: list = field(default_factory=list)  # underground.DuctRoute, aerial.Span
    systems: list = field(default_factory=list)  # pathways.systems.PathwaySystem
    cables: list = field(default_factory=list)  # cabling.osp.Placement
    closures: list = field(default_factory=list)  # cabling.osp.Closure
    utilities: list = field(default_factory=list)  # pathways.locates.Utility
    streets: list = field(default_factory=list)  # spaces.streets.Street
    parcels: list = field(default_factory=list)  # spaces.streets.Parcel
    crs: str = ""  # a projected coordinate system, such as EPSG:2272; empty: a local grid
    origin_m: Point = (0.0, 0.0)  # the easting and northing of the site grid's (0, 0)
    yards: list[SiteYard] = field(default_factory=list)
    zero_vaults: list[str] = field(default_factory=list)  # tags of structures in the street
    rings: list[tuple[str, str]] = field(default_factory=list)  # names of cables, in pairs

    def to_crs(self, point: Point) -> Point:
        """A site grid point's easting and northing in ``crs``, in m.

        Parameters
        ----------
        point
            A point on the site grid, mm.

        Returns
        -------
        Point
            Its easting and northing, m.
        """
        return (self.origin_m[0] + point[0] / 1000, self.origin_m[1] - point[1] / 1000)

    def rooms(self) -> dict[str, str]:
        """The spaces of every building's floor layouts, by name, each to its building's name:
        the rooms inside, where a passive optical LAN's OLT, splitters and ONTs stand
        (``network.pon.pol.to_site_pon``). A name a building already has keeps the building.

        Returns
        -------
        dict[str, str]
            Space name to its building's name, in building and layout order.
        """
        taken = {b.name for b in self.buildings}
        out: dict[str, str] = {}
        for b in self.buildings:
            for lay in b.layouts:
                for s in getattr(lay, "spaces", ()):
                    if s.name not in taken:
                        out.setdefault(s.name, b.name)
        return out

    def named(self) -> list[tuple[str, str]]:
        """Every named item of the site, as ``(what, name)``: buildings, site spaces,
        structures, poles, pathways, cables, closures, utilities and yards, in that order.

        Returns
        -------
        list[tuple[str, str]]
            The names.
        """
        return ([("building", b.name) for b in self.buildings]
                + [("space", s.name) for s in self.spaces]
                + [(s.kind, s.tag) for s in self.structures]
                + [("pole", p.tag) for p in self.poles]
                + [("pathway", w.name) for w in self.pathways]
                + [("cable", c.name) for c in self.cables]
                + [("closure", c.tag) for c in self.closures]
                + [("utility", u.name) for u in self.utilities]
                + [("yard", y.name) for y in self.yards])  # fmt: skip

    def links(self) -> dict[str, list[str]]:
        """Which of the site's pathways join which: those that end at the same structure (by
        name, or at the same point), each list in pathway order. ``pathways.systems`` reads it
        to find a system's connected pathways.

        Returns
        -------
        dict[str, list[str]]
            Pathway name to the names of those it joins.
        """
        ends: dict[object, list[str]] = {}
        for w in self.pathways:
            for tag, p in ((getattr(w, "a", ""), w.points[0]), (getattr(w, "b", ""), w.points[-1])):
                key = tag or (round(p[0]), round(p[1]))
                ends.setdefault(key, [])
                if w.name not in ends[key]:
                    ends[key].append(w.name)
        order = {w.name: k for k, w in enumerate(self.pathways)}
        out: dict[str, set[str]] = {}
        for names in ends.values():
            for n in names:
                out.setdefault(n, set()).update(m for m in names if m != n)
        return {k: sorted(v, key=order.__getitem__) for k, v in out.items() if v}

    def check(self) -> list[Problem]:
        """What is wrong with the site: two items with one name, an item outside the
        boundary, a structure, pole or site space inside a building's footprint, and what
        ``pathways.structures.check`` and the other checks of its plant find. A zero vault and
        the ducts that leave it may lie outside the boundary, in the street.

        Returns
        -------
        list[Problem]
            The problems found.
        """
        from ..cabling import osp
        from ..pathways import aerial, locates, pole_loading, structures, systems, underground
        from . import campus

        out: list[Problem] = []
        seen: dict[str, str] = {}
        for what, name in self.named():
            if name in seen:
                out.append(Problem("name", f"{name} names a {seen[name]} and a {what}; "
                                   "give each its own name.", (name,)))  # fmt: skip
            seen.setdefault(name, what)
        points = ([(s.tag, s.point) for s in self.structures]
                  + [(p.tag, p.point) for p in self.poles]
                  + [(s.name, p) for s in self.spaces for p in s.outline])  # fmt: skip
        routes = [(w.name, p) for w in self.pathways for p in w.points]
        if self.boundary:
            corners = [(b.name, p) for b in self.buildings for p in b.footprint]
            zero = set(self.zero_vaults)
            street = zero | {w.name for w in self.pathways
                             if {getattr(w, "a", ""), getattr(w, "b", "")} & zero}  # fmt: skip
            for name in dict.fromkeys(n for n, p in points + corners + routes
                                      if n not in street
                                      and not _on_or_in(p, self.boundary)):  # fmt: skip
                out.append(Problem("boundary", f"{name} is outside the site boundary.", (name,)))
        for b in self.buildings:
            for name in dict.fromkeys(n for n, p in points if inside(p, b.footprint)):
                out.append(Problem("building", f"{name} is inside building {b.name}; outside "
                                   "plant structures and site spaces stand outside "
                                   "buildings.", (name, b.name)))  # fmt: skip
        out += [Problem(p.kind, p.message, p.refs, p.severity, p.source)
                for p in (*structures.check(self), *underground.check(self), *aerial.check(self),
                          *pole_loading.check(self), *osp.check(self), *locates.check(self),
                          *systems.check(cast("Layout", self)),
                          *(campus.check(self) if self.yards or self.zero_vaults or self.rings
                            else ()))]  # fmt: skip
        return out


def _on_or_in(p: Point, polygon: tuple[Point, ...], tol: float = COINCIDENT_MM) -> bool:
    if inside(p, polygon):
        return True
    for a, b in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        cross = (p[0] - a[0]) * dy - (p[1] - a[1]) * dx
        if abs(cross) <= tol * max(1.0, math.hypot(dx, dy)) and (
            min(a[0], b[0]) - tol <= p[0] <= max(a[0], b[0]) + tol
            and min(a[1], b[1]) - tol <= p[1] <= max(a[1], b[1]) + tol
        ):
            return True
    return False
