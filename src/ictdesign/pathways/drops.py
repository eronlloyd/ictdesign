"""The horizontal pathway between the ceiling and the outlets (#571, step 6): drops, sleeves,
slots, cores and poke-throughs, surface raceway and pull boxes on conduit runs.

The ceiling pathways themselves, tray, basket and J-hooks, are ``spaces.floor.Pathway``\\s
(``pathways.components`` breaks a J-hook run into its hooks). This module places the pieces that
carry the horizontal cables the rest of the way, in ``layout.pathway_items``:

* a ``Drop``: the vertical run from the ceiling to one or more outlets, in a wall, a conduit, a
  surface raceway, a pole or from the ceiling itself;
* a ``Sleeve``: an opening through a wall or a floor (``kind`` sleeve, slot, core or
  poke-through), the place firestop goes;
* a ``SurfaceRaceway``: raceway along a wall to outlets that have no wall cavity;
* a ``PullBox``: a pull point on a conduit pathway.

Each names the outlets whose cables it carries, so its fill follows the model: every cabled
jack of those outlets is one cable (``data/drops.toml`` says which cable each jack's media
stands for). ``check`` holds them to the ANSI/TIA-569 limits as specifications reproduce them
(needs validation): sleeve and raceway fill, J-hook spacing, and conduit length and bends
between pull points.

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> lay = Layout(Floor("Level 2", rect(0, 0, 10000, 6000)))
>>> lay.outlets.append(Outlet("2-001", 2000, 100, jacks=(Jack(link="2TR.A01-35:01"),
...                                                      Jack(link="2TR.A01-35:02"))))
>>> lay.pathway_items += [Drop("D-1", 2000, 100, outlets=("2-001",)),
...                       Sleeve("S-1", 6000, 3000, diameter_mm=53, outlets=("2-001",))]
>>> d = lay.pathway_items[0]
>>> d.kind, d.length_m(lay)
('in-wall', 2.543)
>>> s = lay.pathway_items[1]
>>> s.cables(lay)[0].count, s.fill_pct(lay)
(2, 4.1)
>>> check(lay)
[]
"""

import csv
import io
import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

from ..cabling.cables import CableLine
from ..data import by_slug, rows
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..precision import fmt
from ..problems import Problem as BaseProblem
from ..spaces.floor import Layout
from ..units import in_to_mm
from .conduit_parts import BOX_RULE, box_length_mm, box_rules, box_size_mm, conduit_bodies
from .pull import NEC_MAX_BENDS_DEG
from .sizes import TRADE_SIZES

__all__ = ["CONDUIT_BODIES", "DROP_KINDS", "SLEEVE_KINDS", "BARRIERS", "DropError",
           "PathwayRules", "rules",
           "Drop", "Sleeve", "SurfaceRaceway", "PullBox", "box_side_mm", "cables_of",
           "pull_runs", "pull_sections", "Problem", "check",
           "SCHEDULE_HEADER", "schedule", "schedule_csv",
           "schedule_table"]  # fmt: skip

DROP_KINDS = ("in-wall", "conduit", "surface", "pole", "ceiling")
SLEEVE_KINDS = ("sleeve", "slot", "core", "poke-through", "device")
BARRIERS = ("wall", "floor")


class DropError(ICTDesignError):
    """A pathway element the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class PathwayRules:
    """The limits ``check`` holds the horizontal pathway to: the most distance between supports
    of an open cable pathway, the most fill of a sleeve (slot, core) and of surface raceway, and
    the most length and bends of conduit between pull points."""

    slug: str
    max_support_m: float
    sleeve_fill_pct: float
    raceway_fill_pct: float
    max_pull_m: float
    max_bends_deg: float
    source: str


@cache
def _rules() -> dict[str, PathwayRules]:
    return {
        r["slug"]: PathwayRules(r["slug"], float(r["max_support_m"]), float(r["sleeve_fill_pct"]),
                                float(r["raceway_fill_pct"]), float(r["max_pull_m"]),
                                float(r["max_bends_deg"]), r["source"])
        for r in rows("drops", "rule")
    }  # fmt: skip


def rules(slug: str = "tia-569") -> PathwayRules:
    """A row of rules from ``data/drops.toml``.

    Parameters
    ----------
    slug
        The row's slug.

    Returns
    -------
    PathwayRules
        The rules.

    Raises
    ------
    DropError
        There is no such row.

    >>> r = rules()
    >>> r.max_support_m, r.sleeve_fill_pct, r.max_pull_m, r.max_bends_deg
    (1.5, 40.0, 30.0, 180.0)
    """
    try:
        return _rules()[slug]
    except KeyError:
        raise DropError(f"No pathway rules {slug!r}; one of {', '.join(_rules())}.") from None


@cache
def _media_cables() -> dict[str, dict]:
    return by_slug("drops", "media_cable")


def _cable_key(media: str) -> str:
    if media in ("om3", "om4", "om5", "os2"):
        return "fiber"
    return media


def cables_of(layout: Layout, outlets: Iterable[str]) -> list[CableLine]:
    """The horizontal cables of ``outlets`` (tags): one for each cabled jack, grouped by the
    cable its media stands for (``data/drops.toml``). A jack whose media has no row counts as
    a Category 6A cable.

    Parameters
    ----------
    layout
        The floor layout.
    outlets
        The outlets' tags.

    Returns
    -------
    list[CableLine]
        The cables, a line for each kind.
    """
    by_tag = {o.tag: o for o in layout.outlets}
    counts: dict[str, int] = {}
    for tag in outlets:
        o = by_tag.get(tag)
        if o is None:
            continue
        for j in o.jacks:
            if j.link:
                k = _cable_key(j.media)
                k = k if k in _media_cables() else "cat6a"
                counts[k] = counts.get(k, 0) + 1
    out = []
    for k, n in counts.items():
        row = _media_cables()[k]
        if "cable_type" in row:
            out.append(CableLine.of(row["cable_type"], n))
        else:
            out.append(CableLine.custom(float(row["od_mm"]), n, label=f"{k} cable"))
    return out


def _area_mm2(lines: list[CableLine]) -> float:
    return sum(ln.area_total_mm2 for ln in lines)


def _inside_mm(product: str) -> float:
    """The inside diameter of a sleeve's product, or a round hole as large as a square one."""
    if product.startswith("conduit:"):
        from .components import product as conduit

        return conduit(product).width_mm
    from .sleeves import device

    d = device(product)
    return d.inner_mm[0] if d.round else round(math.sqrt(4 * d.area_mm2 / math.pi), 1)


def _check_outlets(tag: str, outlets) -> tuple[str, ...]:
    if isinstance(outlets, str):
        raise DropError(f"{tag}: give outlets as a tuple of tags, not one string.")
    return tuple(outlets)


@dataclass
class Drop:
    """A vertical run from the ceiling space down to the outlets it serves, at (``x_mm``,
    ``y_mm``): in a wall cavity (``in-wall``), a ``conduit`` stub of ``size`` (a metric
    designator, such as 21), ``surface`` raceway, a ``pole`` or from the ``ceiling`` itself.
    ``top_mm`` is where it leaves the ceiling pathway (None: the ceiling's height);
    ``pathway`` names the ``Pathway`` it drops from, where known."""

    tag: str
    x_mm: float
    y_mm: float
    outlets: tuple[str, ...] = ()
    kind: str = "in-wall"
    top_mm: float | None = None
    size: int | None = None
    pathway: str = ""

    def __post_init__(self):
        if not self.tag:
            raise DropError("A drop needs a tag.")
        if self.kind not in DROP_KINDS:
            raise DropError(f"{self.tag}: unknown drop {self.kind!r}; one of "
                            f"{', '.join(DROP_KINDS)}.")  # fmt: skip
        self.outlets = _check_outlets(self.tag, self.outlets)
        if self.kind == "conduit" and self.size is None:
            raise DropError(f"{self.tag}: a conduit drop gives its size (metric designator).")

    def _ceiling_mm(self, layout: Layout) -> float:
        if self.top_mm is not None:
            return float(self.top_mm)
        for s in layout.spaces:
            if s.ceiling_mm and s.holds((self.x_mm, self.y_mm, self.x_mm, self.y_mm)):
                return float(s.ceiling_mm)
        return float(layout.floor.ceiling_mm)

    def length_m(self, layout: Layout) -> float:
        """Its length: from its top down to its lowest outlet (to the floor without one).

        Parameters
        ----------
        layout
            The floor layout.

        Returns
        -------
        float
            The length, in meters.
        """
        by_tag = {o.tag: o for o in layout.outlets}
        heights = [by_tag[t].center_height_mm for t in self.outlets if t in by_tag]
        low = min((h for h in heights if h is not None), default=0.0)
        return round(max(0.0, self._ceiling_mm(layout) - low) / 1000, 3)


@dataclass
class Sleeve:
    """An opening through a ``barrier`` (a wall or the floor) at (``x_mm``, ``y_mm``): a
    ``sleeve`` or a ``core`` of ``diameter_mm`` inside, a ``slot`` of ``width_mm`` by
    ``depth_mm``, a ``poke-through`` (a fire-rated floor fitting of ``diameter_mm``) or a
    firestop ``device`` that is opened to add a cable.
    ``rated`` marks a fire-rated barrier, where it takes firestop. ``extra`` counts cables
    through it beyond those of its ``outlets`` (backbone, other systems).

    A ``product`` makes it a part (``pathways.sleeves``): a conduit such as ``conduit:emt-103``,
    which sets ``diameter_mm``, or a device's slug, with ``ways`` of them side by side. It is then
    in the bill of materials and in 3D, ``barrier_mm`` being how thick the wall or floor is,
    ``facing_deg`` the way through a wall on the plan (0 east, 90 north) and ``elevation_mm`` the
    height of its middle, or of the floor's top."""

    tag: str
    x_mm: float
    y_mm: float
    kind: str = "sleeve"
    barrier: str = "wall"
    diameter_mm: float = 103.0
    width_mm: float = 0.0
    depth_mm: float = 0.0
    outlets: tuple[str, ...] = ()
    rated: bool = False
    extra: tuple[CableLine, ...] = ()
    product: str = ""
    ways: int = 1
    barrier_mm: float = 0.0
    facing_deg: float = 0.0
    elevation_mm: float | None = None

    def __post_init__(self):
        if not self.tag:
            raise DropError("A sleeve needs a tag.")
        if (self.kind == "device") != bool(self.product and ":" not in self.product):
            raise DropError(
                f"{self.tag}: a firestop device is of kind device and names its product."
            )
        if self.ways < 1 or self.barrier_mm < 0:
            raise DropError(f"{self.tag}: it has one way or more, and a barrier's thickness is "
                            "0 or more.")  # fmt: skip
        if self.product:
            self.diameter_mm = _inside_mm(self.product)
        if self.kind not in SLEEVE_KINDS:
            raise DropError(f"{self.tag}: unknown kind {self.kind!r}; one of "
                            f"{', '.join(SLEEVE_KINDS)}.")  # fmt: skip
        if self.barrier not in BARRIERS:
            raise DropError(f"{self.tag}: a barrier is a wall or the floor.")
        if self.kind == "poke-through" and self.barrier != "floor":
            raise DropError(f"{self.tag}: a poke-through goes through the floor.")
        if self.kind == "slot" and (self.width_mm <= 0 or self.depth_mm <= 0):
            raise DropError(f"{self.tag}: a slot gives its width_mm and depth_mm.")
        if self.kind != "slot" and self.diameter_mm <= 0:
            raise DropError(f"{self.tag}: give its diameter_mm.")
        self.outlets = _check_outlets(self.tag, self.outlets)

    @property
    def area_mm2(self) -> float:
        """Its inside area."""
        if self.kind == "slot":
            return self.width_mm * self.depth_mm
        if self.kind == "device":
            from .sleeves import device

            return self.ways * device(self.product).area_mm2
        return self.ways * math.pi / 4 * self.diameter_mm**2

    def cables(self, layout: Layout) -> list[CableLine]:
        """The cables through it: its outlets' and its ``extra``.

        Parameters
        ----------
        layout
            The floor layout.

        Returns
        -------
        list[CableLine]
            The cables.
        """
        return [*cables_of(layout, self.outlets), *self.extra]

    def fill_pct(self, layout: Layout) -> float:
        """The share of its inside area its cables take, in percent.

        Parameters
        ----------
        layout
            The floor layout.

        Returns
        -------
        float
            The fill.
        """
        return round(100 * _area_mm2(self.cables(layout)) / self.area_mm2, 1)


@dataclass
class SurfaceRaceway:
    """Surface raceway along ``points`` on the plan, ``elevation_mm`` above the floor, of inside
    ``width_mm`` by ``depth_mm``, carrying the cables of its ``outlets``."""

    tag: str
    points: tuple[tuple[float, float], ...]
    width_mm: float = 32.0
    depth_mm: float = 19.0
    elevation_mm: float = 457.0
    outlets: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.tag:
            raise DropError("A raceway needs a tag.")
        if len(self.points) < 2:
            raise DropError(f"{self.tag}: a raceway runs between at least two points.")
        if self.width_mm <= 0 or self.depth_mm <= 0:
            raise DropError(f"{self.tag}: give its inside width and depth.")
        self.outlets = _check_outlets(self.tag, self.outlets)

    @property
    def length_m(self) -> float:
        """Its length along the plan."""
        return round(sum(math.dist(a, b) for a, b in itertools.pairwise(self.points)) / 1000, 3)

    def fill_pct(self, layout: Layout) -> float:
        """The share of its inside area its outlets' cables take, in percent.

        Parameters
        ----------
        layout
            The floor layout.

        Returns
        -------
        float
            The fill.
        """
        area = _area_mm2(cables_of(layout, self.outlets))
        return round(100 * area / (self.width_mm * self.depth_mm), 1)


CONDUIT_BODIES = ("C", "LB", "LL", "LR", "T")  # by the way they turn and where they open


@dataclass
class PullBox:
    """A pull box at (``x_mm``, ``y_mm``) on the conduit ``Pathway`` named ``pathway``,
    ``size_mm`` on a side; None (the default) sizes it from the conduit (``box_side_mm``).
    With a ``body``, one of ``CONDUIT_BODIES``, it is a conduit body such as an LB, not a box."""

    tag: str
    x_mm: float
    y_mm: float
    pathway: str
    size_mm: float | None = None
    body: str = ""

    def __post_init__(self):
        if not self.tag or not self.pathway:
            raise DropError("A pull box needs a tag and the pathway it is on.")
        if self.body and self.body not in CONDUIT_BODIES:
            raise DropError(f"{self.body!r} isn't a conduit body: use one of "
                            f"{', '.join(CONDUIT_BODIES)}.")  # fmt: skip
        if self.size_mm is not None and self.size_mm <= 0:
            raise DropError("A pull box's size must be more than 0.")


PRODUCTLESS_BOX_MM = 300.0  # a box on a conduit with no trade size to size it from


def box_side_mm(layout: Layout, box: PullBox, rule: str = BOX_RULE) -> float:
    """How big a pull box is on a side: its own ``size_mm``, else the stock box that
    ``conduit_parts.box_size_mm`` gives for its conduit.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("Level 2", rect(0, 0, 40000, 9000)))
    >>> lay.pathways.append(Pathway("C-1", ((0, 0), (35000, 0)), product="conduit:emt-103"))
    >>> box = PullBox("PB-1", 20000, 0, "C-1")
    >>> round(box_side_mm(lay, box) / 25.4), round(box_side_mm(lay, box, "campus-telecom") / 25.4)
    (36, 60)

    Parameters
    ----------
    layout
        The floor layout.
    box
        The pull box.
    rule
        The rule to size it by, a slug of ``conduit_parts.box_rules``.

    Returns
    -------
    float
        The side in mm.
    """
    if box.size_mm is not None:
        return box.size_mm
    size = _conduit_size(layout, box)
    if box.body:  # drawn twice as wide as its conduit: makers' sizes differ
        return in_to_mm(2 * TRADE_SIZES[size].trade_in) if size else PRODUCTLESS_BOX_MM / 3
    return box_size_mm(size, rule) if size else PRODUCTLESS_BOX_MM


def _conduit_size(layout: Layout, box: PullBox) -> int:
    """The metric designator of the conduit a box is on; 0 when it has none."""
    from .components import carrier_of

    w = next((w for w in layout.pathways if w.name == box.pathway), None)
    return carrier_of(w)[1].size if w is not None else 0


def _on(a, b, p, tol: float = 1.0) -> float | None:
    """How far along a-b the point p is, or None when it is off the segment."""
    ax, ay = a
    bx, by = b
    length = math.dist(a, b)
    if length == 0:
        return None
    t = ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / length
    if not -tol <= t <= length + tol:
        return None
    qx, qy = ax + (bx - ax) * t / length, ay + (by - ay) * t / length
    return t if math.hypot(p[0] - qx, p[1] - qy) <= tol else None


def _turn_deg(a, b, c) -> float:
    u = (b[0] - a[0], b[1] - a[1])
    v = (c[0] - b[0], c[1] - b[1])
    nu, nv = math.hypot(*u), math.hypot(*v)
    if nu == 0 or nv == 0:
        return 0.0
    cos = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (nu * nv)))
    return math.degrees(math.acos(cos))


def pull_sections(layout: Layout, pathway: str) -> list[tuple[str, str, float, float]]:
    """A conduit pathway cut at its pull boxes: each section between pull points (its ends and
    the pull boxes on it), as (from, to, length in meters, bends in degrees).

    Parameters
    ----------
    layout
        The floor layout.
    pathway
        The conduit ``Pathway``'s name.

    Returns
    -------
    list[tuple[str, str, float, float]]
        The sections, from its first point.

    Raises
    ------
    DropError
        There is no such pathway.
    """
    w = next((p for p in layout.pathways if p.name == pathway), None)
    if w is None:
        raise DropError(f"There is no pathway {pathway!r}.")
    boxes = [b for b in layout.pathway_items if isinstance(b, PullBox) and b.pathway == pathway]
    # walk the polyline as distance marks: each vertex's turn and each box's position
    marks: list[tuple[float, str, float]] = []  # position, box tag or "", turn there
    pos = 0.0
    pts = w.points
    for i, (a, b) in enumerate(itertools.pairwise(pts)):
        for box in boxes:
            t = _on(a, b, (box.x_mm, box.y_mm))
            if t is not None and not any(m[1] == box.tag for m in marks):
                marks.append((pos + t, box.tag, 0.0))
        pos += math.dist(a, b)
        if i + 2 < len(pts):
            marks.append((pos, "", _turn_deg(a, b, pts[i + 2])))
    marks.sort()
    out = []
    start, start_pos, bends = f"{pathway} start", 0.0, 0.0
    for p, tag, turn in marks:
        if tag:
            out.append((start, tag, round((p - start_pos) / 1000, 3), round(bends, 1)))
            start, start_pos, bends = tag, p, 0.0
        else:
            bends += turn
    out.append((start, f"{pathway} end", round((pos - start_pos) / 1000, 3), round(bends, 1)))
    return out


def _conduit_ends(layout: Layout) -> list[tuple[tuple[str, int], tuple[str, int], float, float]]:
    """Every place where two conduits, and no more, run on into one another: the end of each (its
    name, and 0 for its start or 1 for its end), the climb between them in mm and its bends in
    degrees."""
    from .components import SNAP_MM, _links, carrier_of, components

    carriers = {w.name: carrier_of(w) for w in layout.pathways}
    pipes = [w for w in layout.pathways if carriers[w.name][0] == "conduit"]
    out = []
    ends = [(w, i, w.points[-i]) for w in pipes for i in (0, 1)]
    for a, b in itertools.combinations(ends, 2):
        if a[0] is b[0] or math.dist(a[2], b[2]) > SNAP_MM or a[0].service != b[0].service:
            continue
        if abs(a[0].elevation_mm - b[0].elevation_mm) > SNAP_MM:
            continue
        met = [e for e in ends if math.dist(e[2], a[2]) <= SNAP_MM
               and abs(e[0].elevation_mm - a[0].elevation_mm) <= SNAP_MM]  # fmt: skip
        if len(met) == 2:
            before = {0: a[0].points[1], 1: a[0].points[-2]}[a[1]]
            after = {0: b[0].points[1], 1: b[0].points[-2]}[b[1]]
            out.append(((a[0].name, a[1]), (b[0].name, b[1]), 0.0, _turn_deg(before, a[2], after)))
    climbs = {lk.base: lk for lk in _links(layout, carriers)
              if carriers[lk.ends.name][0] == "conduit"}  # fmt: skip
    if climbs:
        turn = {c.key: c.angle_deg or 90.0 for c in components(layout) if c.vertical}
        for base, lk in climbs.items():
            one, two = ((w.name, int(math.dist(w.points[0], lk.point) > SNAP_MM))
                        for w in (lk.ends, lk.other))  # fmt: skip
            deg = turn.get(f"fitting:{base}:top", 90.0)
            rise = abs(lk.ends.elevation_mm - lk.other.elevation_mm)
            out.append((one, two, rise / math.sin(math.radians(deg)) - (
                0.0 if deg == 90 else rise / math.tan(math.radians(deg))), 2 * deg))  # fmt: skip
    return out


def pull_runs(layout: Layout) -> list[tuple[tuple[str, ...], list[tuple[str, str, float, float]]]]:
    """Every conduit run of a layout, end to end: the pathways it is made of, and its sections
    between pull points, as ``pull_sections`` gives them. Where one conduit runs on into another,
    on its own level or up or down to another one, a cable is pulled through both, so their
    lengths and bends add up, with those of the climb."""
    from .components import carrier_of

    joined = {}
    for a, b, length, turn in _conduit_ends(layout):
        joined[a], joined[b] = (b, length, turn), (a, length, turn)
    names = [w.name for w in layout.pathways if carrier_of(w)[0] == "conduit"]
    out, done = [], set()
    for name in names:
        if name in done:
            continue
        end, seen = (name, 0), {name}  # back to where the run starts
        while end in joined and joined[end][0][0] not in seen:
            other, side = joined[end][0]
            seen.add(other)
            end = (other, 1 - side)
        extra = bends = 0.0
        run: list[str] = []
        sections: list[tuple[str, str, float, float]] = []
        while True:
            one = pull_sections(layout, end[0])
            if end[1]:  # drawn the other way
                one = [(b, a, length, turn) for a, b, length, turn in reversed(one)]
            if sections:
                (a0, _, len0, turn0), (_, b1, len1, turn1) = sections.pop(), one.pop(0)
                one.insert(0, (a0, b1, round(len0 + extra / 1000 + len1, 3),
                               round(turn0 + bends + turn1, 1)))  # fmt: skip
            sections += one
            run.append(end[0])
            done.add(end[0])
            to = joined.get((end[0], 1 - end[1]))
            if to is None or to[0][0] in done:
                break
            end, extra, bends = to
        out.append((tuple(run), sections))
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the horizontal pathway: its ``kind`` (``duplicate``, ``outlet``,
    ``fill``, ``support``, ``pull``, ``pull-box``), a ``message`` and what it concerns (``refs``:
    tags and pathway names)."""


def _fill_problem(tag: str, what: str, fill: float, limit: float, source: str) -> Problem:
    return Problem("fill", f"{what} {tag} is {fill:g} % full; the most is {limit:g} %.", (tag,),
                   source=source)  # fmt: skip


def check(layout: Layout, *, rules_slug: str = "tia-569",
          box_rule: str = BOX_RULE) -> list[Problem]:  # fmt: skip
    """What is wrong with the layout's horizontal pathway: tags used twice, elements naming an
    outlet that isn't there, sleeves (slots, cores, poke-throughs) and surface raceway filled
    past the limit, J-hook pathways whose hooks are further apart than an open pathway's
    supports may be, conduit pathways longer or with more bends than allowed between pull points,
    and pull boxes that aren't on their pathway. A pull box shorter than its conduit needs, and
    one that takes the place of a bend, are warnings, and so is a conduit body on a telecom
    conduit. Power conduit is held only to the NEC's
    360° of bends between pull points.

    Parameters
    ----------
    layout
        The floor layout.
    rules_slug
        The ``rules`` row to hold it to.
    box_rule
        The rule pull boxes are sized by, a slug of ``conduit_parts.box_rules``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from .components import carrier_of

    r = rules(rules_slug)
    out: list[Problem] = []
    items = layout.pathway_items
    tags = [i.tag for i in items]
    for t in sorted({t for t in tags if tags.count(t) > 1}):
        out.append(Problem("duplicate", f"Tag {t} is used more than once.", (t,)))
    known = {o.tag for o in layout.outlets}
    for i in items:
        for t in getattr(i, "outlets", ()):
            if t not in known:
                out.append(Problem("outlet", f"{i.tag}: there is no outlet {t}.", (i.tag,)))
        if isinstance(i, Sleeve) and i.product:
            from .sleeves import problems

            out += [Problem("fill" if "cables and has" in why else "sleeve", why, (i.tag,))
                    for why in problems(i, i.cables(layout))]  # fmt: skip
        elif isinstance(i, Sleeve) and i.fill_pct(layout) > r.sleeve_fill_pct:
            out.append(_fill_problem(i.tag, i.kind.capitalize(), i.fill_pct(layout),
                                     r.sleeve_fill_pct, r.source))  # fmt: skip
        if isinstance(i, SurfaceRaceway) and i.fill_pct(layout) > r.raceway_fill_pct:
            out.append(_fill_problem(i.tag, "Raceway", i.fill_pct(layout), r.raceway_fill_pct,
                                     r.source))  # fmt: skip
        if isinstance(i, Drop) and i.kind == "conduit" and i.outlets and i.size is not None:
            from .conduit import calculate

            lines = cables_of(layout, i.outlets)
            if lines:
                res = calculate("emt", i.size, lines)
                if not res.passes:
                    msg = (f"Conduit drop {i.tag} (EMT {i.size}) is {res.fill_pct:g} % full; "
                           f"the most is {res.limit_pct:g} %.")  # fmt: skip
                    out.append(Problem("fill", msg, (i.tag,), source=res.reference))
    for w in layout.pathways:
        carrier, prod = carrier_of(w)
        if carrier == "jhook":
            spacing = prod.spacing_m or prod.span_m
            if spacing > r.max_support_m:
                out.append(Problem(
                    "support", f"J-hooks on {w.name} are {spacing:g} m apart; an open cable "
                    f"pathway is supported at least every {r.max_support_m:g} m.", (w.name,),
                    source=r.source))  # fmt: skip
    ways = {w.name: w for w in layout.pathways}
    for run, sections in pull_runs(layout):
        name = run[0]
        for a, b, length, bends in sections:
            if ways[name].service == "power":
                if bends > NEC_MAX_BENDS_DEG:
                    out.append(Problem(
                        "pull", f"Conduit {name} has {bends:g}° of bends from {a} to {b}; "
                        f"put a pull box in so each section has at most "
                        f"{NEC_MAX_BENDS_DEG:g}°.", run,
                        source="NEC 344.26, 352.26 and 358.26: bends between pull points "
                               "(needs validation, pending)"))  # fmt: skip
                continue
            if length > r.max_pull_m or bends > r.max_bends_deg:
                out.append(Problem(
                    "pull", f"Conduit {name} runs {length:g} m with {bends:g}° of bends "
                    f"from {a} to {b}; put a pull box in so each section is at most "
                    f"{r.max_pull_m:g} m and {r.max_bends_deg:g}°.", run,
                    source=r.source))  # fmt: skip
    names = {w.name: w for w in layout.pathways}
    for box in items:
        if not isinstance(box, PullBox):
            continue
        found = names.get(box.pathway)
        on = found is not None and any(_on(p, q, (box.x_mm, box.y_mm)) is not None
                                   for p, q in itertools.pairwise(found.points))  # fmt: skip
        if found is None or not on:
            out.append(Problem("pull-box", f"Pull box {box.tag} isn't on pathway {box.pathway}.",
                               (box.tag,)))  # fmt: skip
            continue
        out += _box_problems(layout, box, found.points, box_rule)
    return out


def _box_problems(layout: Layout, box: PullBox, points, rule: str) -> list[Problem]:
    """What to look at on a pull box that is on its pathway: its size, and a bend at it."""
    out: list[Problem] = []
    if box.body:
        rule_row = conduit_bodies()
        w = next(w for w in layout.pathways if w.name == box.pathway)
        if w.service in rule_row["services"]:
            out.append(Problem("conduit-body", f"{box.tag} on {box.pathway} is a conduit body "
                               f"({box.body}): cables turn too tightly in it, so use a sweep and "
                               "a pull box.", (box.tag,), "warning",
                               rule_row["source"]))  # fmt: skip
        return out
    size = _conduit_size(layout, box)
    if size and box.size_mm is not None and box.size_mm < (need := box_length_mm(size, rule)) - 1:
        out.append(Problem("pull-box", f"Pull box {box.tag} is {box.size_mm:g} mm long; a "
                           f"straight pull through conduit {size} needs at least "
                           f"{fmt(need, 'mm', places=0)}.",
                           (box.tag,), "warning", box_rules()[rule]["source"]))  # fmt: skip
    for a, b, c in zip(points, points[1:], points[2:], strict=False):
        if math.dist(b, (box.x_mm, box.y_mm)) <= 1.0 and _turn_deg(a, b, c) > 1.0:
            out.append(Problem("pull-box", f"Pull box {box.tag} stands where {box.pathway} turns: "
                               "keep the elbow and move the box onto a straight run.", (box.tag,),
                               "warning", _CORNER_SOURCE))  # fmt: skip
    return out


_CORNER_SOURCE = ("George Mason University, Design Information Manual, pp. 203-204: a pull box "
                  "does not take the place of a 90 degree bend; an "
                  "owner's rule taken as good practice (needs validation, pending)")  # fmt: skip


SCHEDULE_HEADER = ("Tag", "Element", "Barrier", "Size", "Outlets", "Cables", "Length (m)",
                   "Fill (%)", "Rated")  # fmt: skip


def schedule(layout: Layout) -> list[tuple]:
    """The horizontal pathway schedule: a row for each drop, sleeve, raceway and pull box, in
    tag order, with the columns of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out: list[tuple] = []
    for i in sorted(layout.pathway_items, key=lambda i: i.tag):
        outlets = ", ".join(getattr(i, "outlets", ()))
        n = sum(ln.count for ln in cables_of(layout, getattr(i, "outlets", ())))
        if isinstance(i, Drop):
            size = f"EMT {i.size}" if i.kind == "conduit" else ""
            out.append((i.tag, f"{i.kind} drop", "", size, outlets, n, i.length_m(layout), "",
                        ""))  # fmt: skip
        elif isinstance(i, Sleeve):
            size = (f"{i.width_mm:g} x {i.depth_mm:g} mm" if i.kind == "slot"
                    else f"{i.ways} x {i.product}" if i.product
                    else f"{i.diameter_mm:g} mm")  # fmt: skip
            n += sum(ln.count for ln in i.extra)
            out.append((i.tag, i.kind, i.barrier, size, outlets, n, "", i.fill_pct(layout),
                        "yes" if i.rated else "no"))  # fmt: skip
        elif isinstance(i, SurfaceRaceway):
            out.append((i.tag, "surface raceway", "", f"{i.width_mm:g} x {i.depth_mm:g} mm",
                        outlets, n, i.length_m, i.fill_pct(layout), ""))  # fmt: skip
        elif isinstance(i, PullBox):
            what = f"{i.body} conduit body" if i.body else "pull box"
            out.append((i.tag, f"{what} on {i.pathway}", "",
                        fmt(box_side_mm(layout, i), "mm", places=0),
                        "", "", "", "", ""))  # fmt: skip
    return out


def schedule_csv(layout: Layout) -> str:
    """The horizontal pathway schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(layout))
    return buffer.getvalue()


def schedule_table(
    layout: Layout, *, text_mm: float = 2.0, title: str = "Horizontal pathway schedule"
) -> Table:
    """The horizontal pathway schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        The floor layout.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Tag", 16), Column("Element", 40), Column("Barrier", 16), Column("Size", 26),
            Column("Outlets", 44), Column("Cables", 14, "end"), Column("Length", 16, "end"),
            Column("Fill", 14, "end"), Column("Rated", 12)]  # fmt: skip
    rows_: list[tuple[str, ...]] = [
        tuple(str(c) for c in (*r[:6], f"{r[6]} m" if r[6] != "" else "",
                               f"{r[7]} %" if r[7] != "" else "", r[8]))
        for r in schedule(layout)
    ]  # fmt: skip
    r = rules()
    note = (f"Fill limits: sleeves, slots and cores {r.sleeve_fill_pct:g} %, surface raceway "
            f"{r.raceway_fill_pct:g} %, as ANSI/TIA-569 is reproduced (needs validation). Drop "
            "lengths run from the ceiling to the lowest outlet.")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[note])
