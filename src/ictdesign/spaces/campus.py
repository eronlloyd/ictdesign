"""The rules of a campus's outside plant: how fiber reaches it, how each building is fed and what
its ducts keep clear of (#763).

These are rules a designer gave while a data center campus was drawn and redrawn. ``check`` holds
a ``spaces.site.Site`` to them, and each is registered in ``ictdesign.conventions``:

* **Zero vaults.** Fiber starts at three or more vaults at the edge of the campus, in the right of
  way of a street, where the access providers' plant ends (``Site.zero_vaults``).
* **Laterals.** A building has two laterals or more. Each comes from its own vault to its own
  entrance, and they stay 20 m apart over their whole length.
* **Entrances.** A building's entrances are on at most two of its sides, never the side its
  generator yard or its tanks are on (``Site.yards``).
* **Yards.** No duct comes within 1.5 m of a generator yard or a tank farm. The whole yard is kept
  clear, so a lateral never threads between two pads.
* **Rings.** The two ways round a backbone ring share no duct route (``Site.rings``).

The numbers are rows of ``data/campus.toml`` that a project can change (``rule``). They are design
conventions, so every problem is a warning.

A ``Campus`` is the same site as plain records, which a script or an agent writes as JSON
(``ictdesign.serialize``, format ``ictdesign.campus``, schema 1). ``example`` is a small one, all
made up, that passes:

>>> c = example()
>>> [b.name for b in c.buildings], list(c.zero_vaults)
(['DC-1', 'DC-2'], ['ZV-1', 'ZV-2', 'ZV-3'])
>>> site = c.site()
>>> [(lat.route, lat.vault) for lat in laterals(site, "DC-1")]
[(('L-1',), 'MH-17'), (('L-2',), 'MH-16'), (('L-3',), 'MH-13'), (('L-4',), 'MH-12')]
>>> check(site)
[]

Take away a zero vault, and the check says so:

>>> site.zero_vaults.remove("ZV-3")
>>> [(p.kind, p.severity) for p in check(site)]
[('zero-vaults', 'warning')]

Provisional: the records and the kinds of problem may change before 1.0.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any, Literal

from .. import data
from ..errors import ICTDesignError, pick
from ..geometry.plan import inside, line_gap
from ..precision import COINCIDENT_MM, at_least, fmt, within
from ..problems import Problem
from .site import Site, SiteBuilding, SiteYard
from .streets import Street

if TYPE_CHECKING:
    from ..pathways.underground import DuctRoute

__all__ = ["Campus", "CampusBuilding", "CampusCable", "CampusDuct", "CampusError", "CampusStreet",
           "CampusVault", "CampusYard", "Lateral", "check", "example", "example_text", "laterals",
           "rule"]  # fmt: skip

Point = tuple[float, float]

_SWEEP_MM = 1219.2  # 48 in, which 103 mm (4 in) duct needs (pathways.underground.check)


class CampusError(ICTDesignError):
    """A campus record that doesn't make a site, or a building it doesn't have."""


@dataclass(frozen=True)
class CampusBuilding:
    """A building: its ``name`` and ``outline`` on the site grid (mm, x east, y south)."""

    name: str
    outline: tuple[Point, ...]


@dataclass(frozen=True)
class CampusYard:
    """Ground beside a building that ducts stay out of (``spaces.site.SiteYard``)."""

    kind: Literal["generator-yard", "tank-farm"]
    name: str
    outline: tuple[Point, ...]
    building: str = ""


@dataclass(frozen=True)
class CampusStreet:
    """A street: its ``name``, its centerline (``points``) and its ``kind``, which sets how wide
    its right of way is (``data/towns.toml``)."""

    name: str
    points: tuple[Point, ...]
    kind: Literal["local", "collector", "arterial"] = "arterial"


@dataclass(frozen=True)
class CampusVault:
    """A maintenance hole or hand hole: its ``name``, its center, its ``type`` (a structure type's
    slug, ``data/osp_structures.toml``) and the ``setting`` it sits in."""

    name: str
    x_mm: float
    y_mm: float
    type: str = "mh-6x12x7-h20"
    setting: str = "landscape"


@dataclass(frozen=True)
class CampusDuct:
    """A duct route: its ``name``, what it runs between (``a`` and ``b``, each a vault or a
    building), its ``points`` from ``a`` to ``b`` and its ducts, ``rows`` of them
    encased in concrete."""

    name: str
    a: str
    b: str
    points: tuple[Point, ...]
    ducts: int = 4
    rows: int = 2


@dataclass(frozen=True)
class CampusCable:
    """A cable placed on the site: its ``name``, its ``cable`` type (``data/osp_cables.toml``) and
    the duct routes it goes through in order (``path``)."""

    name: str
    cable: str
    path: tuple[str, ...]


@dataclass(frozen=True)
class Campus:
    """A campus as records: its ``name``, its ``boundary``, and what is on it. ``zero_vaults``
    names the vaults where fiber reaches it from the street, and each of ``rings`` the two cables
    that go the two ways round a ring."""

    name: str
    boundary: tuple[Point, ...]
    buildings: tuple[CampusBuilding, ...]
    yards: tuple[CampusYard, ...] = ()
    streets: tuple[CampusStreet, ...] = ()
    vaults: tuple[CampusVault, ...] = ()
    zero_vaults: tuple[str, ...] = ()
    ducts: tuple[CampusDuct, ...] = ()
    cables: tuple[CampusCable, ...] = ()
    rings: tuple[tuple[str, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """The campus as plain data for JSON, under a ``format`` and ``schema`` header.

        Returns
        -------
        dict
            The record, which ``from_dict`` reads back.
        """
        from ..serialize import to_dict

        found: dict[str, Any] = to_dict(self)
        return found

    @classmethod
    def from_dict(cls, record: Mapping[str, Any]) -> Campus:
        """A campus from plain data, each field checked as it is read.

        Parameters
        ----------
        record
            The record, as ``json.loads`` gives it.

        Returns
        -------
        Campus
            The campus.

        Raises
        ------
        ICTDesignError
            A field is missing, unknown or of the wrong type; the message starts with its path.
        """
        from ..serialize import from_dict

        found: Campus = from_dict({"format": "ictdesign.campus", "schema": 1, **record}, cls)
        return found

    def site(self) -> Site:
        """The campus as a ``Site``, to check, draw, route and count.

        Returns
        -------
        Site
            The site.

        Raises
        ------
        ICTDesignError
            A type of vault or cable the library doesn't have, or a name in ``zero_vaults`` or
            ``rings`` that isn't on the campus.
        """
        from ..cabling.osp import Placement
        from ..pathways.structures import Structure
        from ..pathways.underground import DuctRoute

        vaults, cables = {v.name for v in self.vaults}, {c.name for c in self.cables}
        for what, names, known in (("zero vault", self.zero_vaults, vaults),
                                   ("ring cable", itertools.chain(*self.rings), cables)
                                   ):  # fmt: skip
            for n in names:
                if n not in known:
                    raise CampusError(f"{self.name} has no {what} {n!r}; it has "
                                      f"{', '.join(sorted(known)) or 'none'}.")  # fmt: skip
        return Site(
            self.name, self.boundary,
            [SiteBuilding(b.name, b.outline) for b in self.buildings],
            structures=[Structure(v.name, v.x_mm, v.y_mm, v.type, v.setting)
                        for v in self.vaults],
            pathways=[DuctRoute(d.name, d.points, d.a, d.b, "duct-bank", d.ducts, d.rows,
                                sweep_radius_mm=_SWEEP_MM) for d in self.ducts],
            cables=[Placement(c.name, c.cable, c.path) for c in self.cables],
            streets=[Street(s.name, s.points, s.kind) for s in self.streets],
            yards=[SiteYard(y.kind, y.name, y.outline, y.building) for y in self.yards],
            zero_vaults=list(self.zero_vaults), rings=list(self.rings),
        )  # fmt: skip


def example_text() -> str:
    """The example campus as the JSON text it is kept in.

    Returns
    -------
    str
        The text.
    """
    from importlib import resources

    file = resources.files("ictdesign.data").joinpath("campus-example.json")
    return file.read_text(encoding="utf-8")


def example() -> Campus:
    """A small made-up campus that passes ``check``: two data halls, a duct bank round them and
    a zero vault in each of three streets.

    Returns
    -------
    Campus
        The campus.
    """
    from ..serialize import loads

    found: Campus = loads(example_text(), Campus)
    return found


@cache
def rule(slug: str) -> float:
    """A limit from ``data/campus.toml``: a count, or a distance in m.

    Parameters
    ----------
    slug
        ``zero-vaults``, ``laterals``, ``lateral-spacing``, ``entrance-sides`` or
        ``yard-clearance``.

    Returns
    -------
    float
        The limit.

    Examples
    --------
    >>> rule("zero-vaults"), rule("lateral-spacing")
    (3.0, 20.0)
    """
    return float(pick(data.by_slug("campus", "rule"), slug, "campus rule")["value"])


@dataclass(frozen=True, slots=True)
class Lateral:
    """A way into a building: the ``building``, the ``vault`` its ducts come from, the ``route``
    (its duct routes' names from the building out) and its ``points``, which start at its
    entrance."""

    building: str
    vault: str
    route: tuple[str, ...]
    points: tuple[Point, ...]

    @property
    def entrance(self) -> Point:
        """Where it meets the building."""
        return self.points[0]


def laterals(site: Site, building: str) -> tuple[Lateral, ...]:
    """A building's laterals: each duct route that ends at it, followed out through the vaults
    that only pass it on, to the vault where it meets other routes.

    Parameters
    ----------
    site
        The site.
    building
        The building's name.

    Returns
    -------
    tuple[Lateral, ...]
        The laterals, in the order of the site's pathways.

    Raises
    ------
    CampusError
        The site has no such building.
    """
    if building not in {b.name for b in site.buildings}:
        raise CampusError(f"{site.name} has no building {building!r}.")
    ducts = _ducts(site)
    at: dict[str, list[DuctRoute]] = {}
    for w in ducts:
        for tag in {w.a, w.b}:
            at.setdefault(tag, []).append(w)
    vaults = {s.tag for s in site.structures} - set(site.zero_vaults)
    out = []
    for w in ducts:
        if building not in (w.a, w.b) or w.a == w.b:
            continue
        here, route = building, [w]
        points: list[Point] = []
        while True:
            w = route[-1]
            there = w.b if w.a == here else w.a
            points += w.points if w.a == here else w.points[::-1]
            on = [x for x in at.get(there, ()) if x not in route]
            if there not in vaults or len(at[there]) != 2 or len(on) != 1:
                break
            here = there
            route.append(on[0])
        out.append(Lateral(building, there, tuple(x.name for x in route),
                           tuple(dict.fromkeys(points))))  # fmt: skip
    return tuple(out)


def _ducts(site: Site) -> list[DuctRoute]:
    from ..pathways.underground import DuctRoute

    return [w for w in site.pathways if isinstance(w, DuctRoute)]


def _warn(kind: str, message: str, refs: tuple[str, ...], slug: str) -> Problem:
    return Problem(kind, message, refs, "warning", data.by_slug("campus", "rule")[slug]["source"])


def _m(mm: float) -> str:
    return fmt(mm / 1000, "length_m", places=1)


def check(site: Site, *, zero_vaults: int | None = None, laterals_each: int | None = None,
          lateral_spacing_m: float | None = None,
          yard_clearance_m: float | None = None) -> list[Problem]:  # fmt: skip
    """What a campus's outside plant lacks of the rules above, as warnings.

    Parameters
    ----------
    site
        The campus.
    zero_vaults
        The fewest zero vaults; ``data/campus.toml``'s by default, as are the rest.
    laterals_each
        The fewest laterals into each building.
    lateral_spacing_m
        The least distance between two laterals of a building, in m.
    yard_clearance_m
        The least distance from a duct to a yard, in m.

    Returns
    -------
    list[Problem]
        The problems: ``zero-vaults`` (too few) and ``zero-vault-place`` (not in a right of way);
        ``lateral-count``, ``lateral-shared`` (one vault or entrance for two) and
        ``lateral-spacing``; ``entrance-sides`` and ``entrance-yard``; ``yard-clearance``; and
        ``ring-shared``.
    """
    least = int(rule("zero-vaults")) if zero_vaults is None else zero_vaults
    each = int(rule("laterals")) if laterals_each is None else laterals_each
    apart = (rule("lateral-spacing") if lateral_spacing_m is None else lateral_spacing_m) * 1000
    clear = (rule("yard-clearance") if yard_clearance_m is None else yard_clearance_m) * 1000
    out = _zero_vaults(site, least)
    for b in site.buildings:
        found = laterals(site, b.name)
        out += _apart(b, found, each, apart) + _sides(site, b, found)
    return out + _yards(site, clear) + _rings(site)


def _zero_vaults(site: Site, least: int) -> list[Problem]:
    out = []
    n = len(site.zero_vaults)
    if n < least:
        out.append(_warn("zero-vaults", f"{site.name} has {n or 'no'} zero vault"
                         f"{'' if n == 1 else 's'}: fiber reaches a campus at {least} or more, on "
                         "different streets where it can.", tuple(site.zero_vaults),
                         "zero-vaults"))  # fmt: skip
    half = {r["slug"]: float(r["half_m"]) * 1000 for r in data.rows("towns", "right_of_way")}
    at = {s.tag: s.point for s in site.structures}
    for tag in site.zero_vaults:
        if tag not in at:
            out.append(_warn("zero-vault-place", f"Zero vault {tag} is not on the site.", (tag,),
                             "zero-vaults"))  # fmt: skip
            continue
        p = at[tag]
        in_street = any(within(line_gap((p, p), s.points), half[s.kind], COINCIDENT_MM)
                        for s in site.streets if s.kind in half and s.kind not in _NOT_STREETS
                        )  # fmt: skip
        if not in_street or (site.boundary and inside(p, site.boundary)):
            out.append(_warn("zero-vault-place", f"Zero vault {tag} is not in the right of way of "
                             "a street outside the boundary, where the access providers can reach "
                             "it.", (tag,), "zero-vaults"))  # fmt: skip
    return out


_NOT_STREETS = ("rail", "creek", "alley")


def _apart(b: SiteBuilding, found: tuple[Lateral, ...], each: int, apart: float) -> list[Problem]:
    out = []
    if len(found) < each:
        out.append(_warn("lateral-count", f"{b.name} has {len(found) or 'no'} lateral"
                         f"{'' if len(found) == 1 else 's'}; give it {each} or more, so that one "
                         "cut doesn't take it off the network.", (b.name,),
                         "laterals"))  # fmt: skip
    for p, q in itertools.combinations(found, 2):
        refs = (p.route[0], q.route[0])
        same = [what for what, yes in (
            (f"vault {p.vault}", p.vault == q.vault),
            ("entrance", math.dist(p.entrance, q.entrance) <= COINCIDENT_MM),
            (f"duct route {_common(p, q)}", bool(_common(p, q)))) if yes]  # fmt: skip
        gap = line_gap(p.points, q.points)
        if same:
            out.append(_warn("lateral-shared", f"{refs[0]} and {refs[1]} into {b.name} share "
                             f"{' and '.join(same)}: each lateral has its own.", refs,
                             "laterals"))  # fmt: skip
        elif not at_least(gap, apart, COINCIDENT_MM):
            out.append(_warn("lateral-spacing", f"{refs[0]} and {refs[1]} into {b.name} come "
                             f"within {_m(gap)} of each other; keep them {_m(apart)} apart over "
                             "their whole length.", refs, "lateral-spacing"))  # fmt: skip
    return out


def _common(p: Lateral, q: Lateral) -> str:
    return ", ".join(n for n in p.route if n in q.route)


def _side(outline: tuple[Point, ...], p: Point) -> int:
    """Which side of a building a point is on, 0 to 3: the way the nearest wall faces, turned
    with the building's longest wall, so the walls of a jog are on the side they face."""
    walls = [(a, b) for a, b in zip(outline, outline[1:] + outline[:1], strict=True) if a != b]
    a, b = max(walls, key=lambda w: math.dist(*w))
    along = math.atan2(b[1] - a[1], b[0] - a[0])
    c, d = min(walls, key=lambda w: line_gap((p, p), w))
    turn = math.atan2(d[1] - c[1], d[0] - c[0]) - along
    return round(turn / (math.pi / 2)) % 4


def _sides(site: Site, b: SiteBuilding, found: tuple[Lateral, ...]) -> list[Problem]:
    out = []
    on = {lat: _side(b.footprint, lat.entrance) for lat in found}
    most = int(rule("entrance-sides"))
    if len(set(on.values())) > most:
        out.append(_warn("entrance-sides", f"{b.name}'s entrances are on {len(set(on.values()))} "
                         f"sides; keep them on {most}.", (b.name,), "entrance-sides"))  # fmt: skip
    for y in site.yards:
        if y.building != b.name:
            continue
        n = len(y.outline)
        center = sum(p[0] for p in y.outline) / n, sum(p[1] for p in y.outline) / n
        side = _side(b.footprint, center)
        for lat in (lat for lat, s in on.items() if s == side):
            out.append(_warn("entrance-yard", f"{lat.route[0]} comes into {b.name} on the side of "
                             f"{y.name}; bring it in on a side with no yard or tanks.",
                             (lat.route[0], y.name), "entrance-sides"))  # fmt: skip
    return out


def _yards(site: Site, clear: float) -> list[Problem]:
    out = []
    for y in site.yards:
        edge = (*y.outline, y.outline[0])
        for w in _ducts(site):
            gap = 0.0 if inside(w.points[0], y.outline) else line_gap(w.points, edge)
            if not at_least(gap, clear, COINCIDENT_MM):
                how = f"comes within {_m(gap)} of" if gap > COINCIDENT_MM else "runs under"
                out.append(_warn("yard-clearance", f"{w.name} {how} {y.name}; keep ducts "
                                 f"{_m(clear)} clear of the whole yard.", (w.name, y.name),
                                 "yard-clearance"))  # fmt: skip
    return out


def _rings(site: Site) -> list[Problem]:
    paths = {c.name: c.path for c in site.cables}
    out = []
    for a, b in site.rings:
        both = [n for n in paths.get(a, ()) if n in paths.get(b, ())]
        if both:
            out.append(Problem("ring-shared", f"{a} and {b} are the two ways round a ring and both "
                               f"run in {', '.join(both)}: one cut there breaks both.", (a, b),
                               "warning", "ictdesign design convention (designer review, "
                               "2026-12-18)"))  # fmt: skip
    return out
