"""Outside plant structures (#670, phase 0): the hand holes, maintenance holes, pull boxes and
pedestals that outside plant ducts and cables pass through, and the poles that carry aerial
plant.

A structure is a point of the outside plant pathway, not a space: ducts run between hand holes
and maintenance holes, and strand between poles, as a conduit runs between pull boxes inside a
building. A vault that houses equipment (a controlled environment vault, a hut or an outdoor
cabinet) is a space of the site instead (``spaces.site.SiteSpace``).

* A ``Structure`` is a placed hand hole, maintenance hole (the TIA term; ``manhole`` is taken
  as another name for it), pull box or pedestal, of a type from ``data/osp_structures.toml``,
  in the ``setting`` it sits in (``landscape``, ``sidewalk``, ``driveway``, ``off-roadway`` or
  ``roadway``). Its cover's load rating must be at least the one its setting asks for (ANSI/SCTE
  77 tiers, AASHTO H-20 in a roadway; needs validation).
* A ``Pole`` is a placed utility pole: its length, class and material, and how deep it is set
  (10 % of its length plus 2 ft unless given; needs validation).

Both are kept in a ``spaces.site.Site``, whose plan coordinates they use (mm, x east, y south,
as a floor plan), with ``grade_mm``, the finished grade there above the site datum.

>>> from ictdesign.spaces.site import Site
>>> from ictdesign.units import ft_to_m
>>> site = Site("Campus")
>>> site.structures += [
...     Structure("HH-1", 10000, 5000, "handhole-17x30x24-t15", setting="driveway"),
...     Structure("MH-1", 60000, 5000, "mh-4x6x7-h20", setting="sidewalk"),
...     Structure("HH-2", 90000, 5000, "handhole-13x24x18-t8", setting="roadway"),
... ]
>>> site.poles.append(Pole("P-1", 120000, 5000, length_m=ft_to_m(40), pole_class="4"))
>>> [s.kind for s in site.structures], round(site.poles[0].height_m, 2)
(['handhole', 'maintenance-hole', 'handhole'], 10.36)
>>> [(p.kind, p.refs) for p in check(site)]
[('rating', ('HH-2',))]
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..units import m_to_ft

if TYPE_CHECKING:
    from ..spaces.site import Site
    from .underground import DuctRoute

__all__ = ["KINDS", "ALIASES", "StructureError", "StructureType", "structure_types",
           "structure_type", "Rating", "ratings", "rating", "Setting", "settings", "setting",
           "PoleMaterial", "pole_material", "SettingDepth", "setting_depth",
           "WALLS", "WINDOW_KINDS", "Window", "DuctSeal", "Structure", "ATTACHMENT_KINDS",
           "Attachment", "Guy", "Pole", "Problem", "check",
           "SCHEDULE_HEADER", "schedule", "schedule_csv"]  # fmt: skip

KINDS = {
    "handhole": ("HH", "Hand hole"),
    "maintenance-hole": ("MH", "Maintenance hole"),
    "pull-box": ("PB", "Pull box"),
    "pedestal": ("PED", "Pedestal"),
}  # below grade, then above
ALIASES = {"manhole": "maintenance-hole", "hand-hole": "handhole"}
BELOW_GRADE = ("handhole", "maintenance-hole", "pull-box")


class StructureError(ICTDesignError):
    """A structure, pole or rating the library doesn't have, or one placed wrongly."""


def _kind(kind: str) -> str:
    k = ALIASES.get(kind, kind)
    if k not in KINDS:
        raise StructureError(f"Unknown structure kind {kind!r}; one of {', '.join(KINDS)} "
                             f"(or {', '.join(ALIASES)}).")  # fmt: skip
    return k


@dataclass(frozen=True, slots=True)
class StructureType:
    """A structure type of ``data/osp_structures.toml``: its ``kind``, inside dimensions in mm
    and the load ``rating`` of its cover (empty for a pedestal, which stands above grade).

    A below-grade type also gives its cover, either a rectangle (``cover_length_mm`` by
    ``cover_width_mm``, in ``cover_pieces``) or a round frame and cover of
    ``cover_diameter_mm`` on a neck of grade rings ``neck_mm`` high; its ``wall_mm``
    (taken for its roof and floor too) and what it's typically used for (``use``). A field a
    row leaves out is 0 or empty."""

    slug: str
    kind: str
    label: str
    inside_length_mm: float
    inside_width_mm: float
    inside_depth_mm: float
    rating: str
    source: str
    cover_length_mm: float = 0.0
    cover_width_mm: float = 0.0
    cover_pieces: int = 0
    cover_diameter_mm: float = 0.0
    neck_mm: float = 0.0
    wall_mm: float = 0.0
    use: str = ""

    @property
    def round_cover(self) -> bool:
        """Whether the type is entered through a round frame and cover."""
        return self.cover_diameter_mm > 0

    @property
    def ceiling_mm(self) -> float:
        """How far below the cover's grade the inside's top is: under a maintenance hole's
        neck and roof (``neck_mm`` and ``wall_mm``); 0 under a hand hole's or pull box's cover,
        which is its roof."""
        return self.neck_mm + self.wall_mm if self.has_floor else 0.0

    @property
    def has_floor(self) -> bool:
        """Whether the type has a cast floor: a maintenance hole does; a hand hole or pull box
        stands open-bottomed on a gravel base."""
        return self.kind == "maintenance-hole"


@cache
def _types() -> dict[str, StructureType]:
    out = {}
    for row in data.rows("osp_structures", "structure"):
        out[row["slug"]] = StructureType(
            row["slug"], _kind(row["kind"]), row["label"],
            data.required(row, "inside_length", data.LENGTH_MM),
            data.required(row, "inside_width", data.LENGTH_MM),
            data.required(row, "inside_depth", data.LENGTH_MM),
            row.get("rating", ""), row["source"],
            data.value(row, "cover_length", data.LENGTH_MM) or 0.0,
            data.value(row, "cover_width", data.LENGTH_MM) or 0.0,
            int(row.get("cover_pieces", 0)),
            data.value(row, "cover_diameter", data.LENGTH_MM) or 0.0,
            data.value(row, "neck", data.LENGTH_MM) or 0.0,
            data.value(row, "wall", data.LENGTH_MM) or 0.0,
            row.get("use", ""))  # fmt: skip
    return out


def structure_types(kind: str = "") -> tuple[StructureType, ...]:
    """The structure types, in file order, or those of one ``kind``.

    Parameters
    ----------
    kind
        A kind of ``KINDS`` (or an alias, such as ``manhole``); empty for every type.

    Returns
    -------
    tuple[StructureType, ...]
        The types.

    Examples
    --------
    >>> [t.slug for t in structure_types("manhole")]
    ['mh-3x5x4-h20', 'mh-4x6x7-h20', 'mh-6x10x7-h20', 'mh-6x12x7-h20']
    """
    k = _kind(kind) if kind else ""
    return tuple(t for t in _types().values() if not k or t.kind == k)


def structure_type(slug: str) -> StructureType:
    """The structure type of a slug.

    Parameters
    ----------
    slug
        The type's slug in ``data/osp_structures.toml``.

    Returns
    -------
    StructureType
        The type.

    Raises
    ------
    StructureError
        There is no such type.
    """
    try:
        return _types()[slug]
    except KeyError:
        raise StructureError(
            f"Unknown structure type {slug!r}; one of {', '.join(_types())}."
        ) from None


@dataclass(frozen=True, slots=True)
class Rating:
    """A cover load rating: ``rank`` orders them from lightest to heaviest."""

    slug: str
    label: str
    rank: int
    design_load_n: float
    source: str


@cache
def _ratings() -> dict[str, Rating]:
    return {r["slug"]: Rating(r["slug"], r["label"], r["rank"],
                              data.required(r, "design_load", data.FORCE_N), r["source"])
            for r in data.rows("osp_structures", "rating")}  # fmt: skip


def ratings() -> tuple[Rating, ...]:
    """The load ratings, lightest first.

    Returns
    -------
    tuple[Rating, ...]
        The ratings.
    """
    return tuple(sorted(_ratings().values(), key=lambda r: r.rank))


def rating(slug: str) -> Rating:
    """The load rating of a slug.

    Parameters
    ----------
    slug
        The rating's slug, such as ``tier-15``.

    Returns
    -------
    Rating
        The rating.

    Raises
    ------
    StructureError
        There is no such rating.
    """
    try:
        return _ratings()[slug]
    except KeyError:
        raise StructureError(
            f"Unknown load rating {slug!r}; one of {', '.join(_ratings())}."
        ) from None


@dataclass(frozen=True, slots=True)
class Setting:
    """Where a structure sits, and the least load rating (``min_rating``) it asks for."""

    slug: str
    label: str
    min_rating: str
    source: str


@cache
def _settings() -> dict[str, Setting]:
    return {r["slug"]: Setting(r["slug"], r["label"], r["min_rating"], r["source"])
            for r in data.rows("osp_structures", "setting")}  # fmt: skip


def settings() -> tuple[Setting, ...]:
    """The settings a structure can sit in, lightest traffic first.

    Returns
    -------
    tuple[Setting, ...]
        The settings.
    """
    return tuple(_settings().values())


def setting(slug: str) -> Setting:
    """The setting of a slug.

    Parameters
    ----------
    slug
        The setting's slug, such as ``sidewalk``.

    Returns
    -------
    Setting
        The setting.

    Raises
    ------
    StructureError
        There is no such setting.
    """
    try:
        return _settings()[slug]
    except KeyError:
        raise StructureError(
            f"Unknown setting {slug!r}; one of {', '.join(_settings())}."
        ) from None


@dataclass(frozen=True, slots=True)
class PoleMaterial:
    """A pole material and its class designations (empty: any class its maker names)."""

    slug: str
    label: str
    classes: tuple[str, ...]
    source: str


@cache
def _materials() -> dict[str, PoleMaterial]:
    return {r["slug"]: PoleMaterial(r["slug"], r["label"], tuple(r["classes"]), r["source"])
            for r in data.rows("osp_structures", "pole_material")}  # fmt: skip


def pole_material(slug: str) -> PoleMaterial:
    """The pole material of a slug.

    Parameters
    ----------
    slug
        ``wood``, ``steel``, ``concrete`` or ``fiberglass``.

    Returns
    -------
    PoleMaterial
        The material.

    Raises
    ------
    StructureError
        There is no such material.
    """
    try:
        return _materials()[slug]
    except KeyError:
        raise StructureError(
            f"Unknown pole material {slug!r}; one of {', '.join(_materials())}."
        ) from None


@dataclass(frozen=True, slots=True)
class SettingDepth:
    """How deep a pole is set: ``fraction`` of its length plus ``add_mm``."""

    slug: str
    label: str
    fraction: float
    add_mm: float
    source: str

    def depth_m(self, length_m: float) -> float:
        """The setting depth of a pole ``length_m`` long, in m.

        Parameters
        ----------
        length_m
            The pole's length.

        Returns
        -------
        float
            The depth.
        """
        return length_m * self.fraction + self.add_mm / 1000


@cache
def setting_depth(slug: str = "typical") -> SettingDepth:
    """A setting depth rule of ``data/osp_structures.toml``.

    Parameters
    ----------
    slug
        The rule's slug.

    Returns
    -------
    SettingDepth
        The rule.

    Raises
    ------
    StructureError
        There is no such rule.

    Examples
    --------
    >>> from ictdesign.units import ft_to_m
    >>> round(setting_depth().depth_m(ft_to_m(40)), 3)  # 6 ft
    1.829
    """
    for r in data.rows("osp_structures", "setting_depth"):
        if r["slug"] == slug:
            return SettingDepth(r["slug"], r["label"], r["fraction"],
                                data.required(r, "add", data.LENGTH_MM), r["source"])  # fmt: skip
    raise StructureError(f"Unknown setting depth rule {slug!r}.")


WALLS = ("north", "south", "east", "west")  # as a structure faces unturned
WINDOW_KINDS = ("knockout", "window")


@dataclass(frozen=True, slots=True)
class Window:
    """An opening in a wall of a below-grade structure that ducts come in through: its
    ``tag``, its ``wall`` (one of ``WALLS``), its center ``u_mm`` along the wall from its left
    end, seen from inside, and ``z_mm`` below the ceiling, its ``width_mm`` and
    ``height_mm``, and its ``kind``: a ``knockout`` is a thinned panel cast into a precast wall,
    broken out only where a duct bank comes in, and a ``window`` is cast open and must be
    closed where none does. ``route`` names the duct route that comes in through it, which
    then enters centered on it (empty: none, or not yet assigned).

    >>> Window("KO-1", "north", 914, 760, 460, 360).label
    'KO-1 knockout 460 × 360 mm'
    """

    tag: str
    wall: str
    u_mm: float
    z_mm: float
    width_mm: float
    height_mm: float
    kind: str = "knockout"
    route: str = ""

    def __post_init__(self):
        if self.wall not in WALLS:
            raise StructureError(f"{self.tag}: a wall is one of {', '.join(WALLS)}, "
                                 f"not {self.wall!r}.")  # fmt: skip
        if self.kind not in WINDOW_KINDS:
            raise StructureError(f"{self.tag}: a window is one of {', '.join(WINDOW_KINDS)}, "
                                 f"not {self.kind!r}.")  # fmt: skip
        if self.width_mm <= 0 or self.height_mm <= 0:
            raise StructureError(f"{self.tag}: a window has a width and a height.")

    @property
    def label(self) -> str:
        """Its tag, kind and size."""
        return f"{self.tag} {self.kind} {self.width_mm:g} × {self.height_mm:g} mm"

    @property
    def box_mm(self) -> tuple[float, float, float, float]:
        """Its edges on its wall: left, right, top and bottom (``u`` and ``z``)."""
        w, h = self.width_mm / 2, self.height_mm / 2
        return (self.u_mm - w, self.u_mm + w, self.z_mm - h, self.z_mm + h)


@dataclass(frozen=True, slots=True)
class DuctSeal:
    """How one duct or innerduct end in a structure's wall is finished, where it differs from
    what ``pathways.penetrations.duct_ends`` picks: the ``duct`` by its ID (``W3``, or
    ``W3.2`` for an innerduct), its ``seal`` (a slug of the ``[[seal]]`` rows of
    ``data/vault_hardware.toml``, ``none`` for an end left open, empty to keep the one picked)
    and how far it stands out from the inside face of the wall (``projection_mm``).

    >>> DuctSeal("W3.2", "none").seal
    'none'
    """

    duct: str
    seal: str = ""
    projection_mm: float = 0.0

    def __post_init__(self):
        if self.projection_mm < 0:
            raise StructureError(f"{self.duct}: a duct end stands out from the wall, not into it.")


@dataclass
class Structure:
    """A placed hand hole, maintenance hole, pull box or pedestal: its ``tag``, where it is on
    the site plan (its center), its ``type`` (a slug of ``structure_types``), the ``setting``
    it sits in, the finished grade at its cover above the site datum (``grade_mm``) and how far
    its length is turned from east (``rotation_deg``, counter-clockwise as seen on the page)
    the ``windows`` (knockouts) cast in its walls, which ``pathways.penetrations`` checks
    the ducts, racks and cables against, and the ``seals`` of duct ends that differ from those
    it picks."""

    tag: str
    x_mm: float
    y_mm: float
    type: str
    setting: str = "sidewalk"
    grade_mm: float = 0.0
    rotation_deg: float = 0.0
    windows: tuple[Window, ...] = field(default=())
    seals: tuple[DuctSeal, ...] = field(default=())

    def __post_init__(self):
        t = structure_type(self.type)
        setting(self.setting)
        self.windows = tuple(self.windows)
        self.seals = tuple(self.seals)
        if self.windows and t.kind not in BELOW_GRADE:
            raise StructureError(f"{self.tag} is a {t.kind}: only a below-grade structure has "
                                 "walls with windows.")  # fmt: skip
        tags = [w.tag for w in self.windows]
        if len(set(tags)) < len(tags):
            raise StructureError(f"{self.tag}: each window has its own tag.")

    def wall_span_mm(self, wall: str) -> float:
        """A wall's inside length: the structure's length for ``north`` and ``south``, its
        width for ``east`` and ``west``."""
        t = self.structure_type
        if wall not in WALLS:
            raise StructureError(f"A wall is one of {', '.join(WALLS)}, not {wall!r}.")
        return t.inside_length_mm if wall in ("north", "south") else t.inside_width_mm

    def windows_in(self, wall: str) -> tuple[Window, ...]:
        """The windows in one of its walls."""
        return tuple(w for w in self.windows if w.wall == wall)

    @property
    def structure_type(self) -> StructureType:
        """Its type."""
        return structure_type(self.type)

    @property
    def kind(self) -> str:
        """Its type's kind."""
        return self.structure_type.kind

    @property
    def below_grade(self) -> bool:
        """True for a hand hole, maintenance hole or pull box; False for a pedestal."""
        return self.kind in BELOW_GRADE

    @property
    def point(self) -> tuple[float, float]:
        """Its center on the site plan."""
        return (self.x_mm, self.y_mm)

    def wall_of(self, route: DuctRoute) -> str:
        """The wall a duct route comes in through: ``east`` or ``west`` (the ends of its
        length) or ``north`` or ``south`` (its sides), as the structure faces unturned.

        Parameters
        ----------
        route
            A ``pathways.underground.DuctRoute`` that starts or ends at this structure.

        Returns
        -------
        str
            The wall.

        >>> from ictdesign.pathways.underground import DuctRoute
        >>> mh = Structure("MH-1", 0, 0, "mh-4x6x7-h20")
        >>> mh.wall_of(DuctRoute("D-1", ((-50000, 0), (0, 0)), a="HQ", b="MH-1"))
        'west'
        """
        p, q = (
            (route.points[0], route.points[1])
            if route.a == self.tag
            else (route.points[-1], route.points[-2])
        )
        a = math.radians(self.rotation_deg)
        vx, vy = q[0] - p[0], q[1] - p[1]  # from the structure out along the route
        along = vx * math.cos(a) - vy * math.sin(a)
        across = vx * math.sin(a) + vy * math.cos(a)  # +: south
        if abs(along) >= abs(across):
            return "east" if along > 0 else "west"
        return "south" if across > 0 else "north"

    def outline(self) -> tuple[tuple[float, float], ...]:
        """Its inside outline on the site plan, turned by ``rotation_deg``.

        Returns
        -------
        tuple[tuple[float, float], ...]
            The four corners.
        """
        t = self.structure_type
        a = math.radians(self.rotation_deg)
        c, s = math.cos(a), math.sin(a)
        hl, hw = t.inside_length_mm / 2, t.inside_width_mm / 2
        # y runs south on the plan, so a turn counter-clockwise on the page is -a in y
        return tuple((self.x_mm + u * c + v * s, self.y_mm - u * s + v * c)
                     for u, v in ((-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw)))  # fmt: skip


ATTACHMENT_KINDS = ("communication", "supply", "neutral", "streetlight")


@dataclass(frozen=True, slots=True)
class Attachment:
    """Something attached to a pole at ``height_m`` above its grade: a ``kind`` of
    ``ATTACHMENT_KINDS`` (a communication strand, supply conductors, an effectively grounded
    neutral, a streetlight bracket), its ``owner`` and a ``label``. List the other owners'
    attachments on the pole; a ``pathways.aerial.Span`` places its own strand by its
    ``heights_m``."""

    height_m: float
    kind: str = "communication"
    owner: str = ""
    label: str = ""

    def __post_init__(self):
        if self.kind not in ATTACHMENT_KINDS:
            raise StructureError(f"Unknown attachment kind {self.kind!r}; one of "
                                 f"{', '.join(ATTACHMENT_KINDS)}.")  # fmt: skip
        if self.height_m <= 0:
            raise StructureError("An attachment's height above grade must be more than 0 m.")


@dataclass(frozen=True, slots=True)
class Guy:
    """A down guy from a pole at ``height_m`` above its grade to an anchor ``lead_m`` away on
    the plan, toward ``bearing_deg`` (counter-clockwise from east as seen on the page), of
    ``strand`` (a row of ``data/strand.toml``), with its anchor's rated holding strength from
    its maker (``anchor_n``; None: not checked) and a ``label``."""

    height_m: float
    lead_m: float
    bearing_deg: float
    strand: str = "6m"
    anchor_n: float | None = None
    label: str = ""

    def __post_init__(self):
        if self.height_m <= 0 or self.lead_m <= 0:
            raise StructureError("A guy's height and lead must both be more than 0 m.")

    @property
    def direction(self) -> tuple[float, float]:
        """The unit vector on the site grid from the pole toward the anchor (y runs south)."""
        a = math.radians(self.bearing_deg)
        return (math.cos(a), -math.sin(a))

    @property
    def slope_factor(self) -> float:
        """The guy's tension per unit of horizontal pull: its length over its lead."""
        return math.hypot(self.height_m, self.lead_m) / self.lead_m


@dataclass
class Pole:
    """A placed utility pole: its ``tag``, where it is on the site plan, its ``length_m``,
    ``pole_class`` and ``material`` (a ``pole_material``), the finished grade at its base
    above the site datum (``grade_mm``), how deep it is set (``depth_m``; None: by the
    ``depth_rule`` of ``setting_depth``), what others have attached to it (``attachments``)
    and its down ``guys``."""

    tag: str
    x_mm: float
    y_mm: float
    length_m: float
    pole_class: str = "4"
    material: str = "wood"
    grade_mm: float = 0.0
    depth_m: float | None = None
    depth_rule: str = "typical"
    attachments: tuple[Attachment, ...] = ()
    guys: tuple[Guy, ...] = ()

    def __post_init__(self):
        m = pole_material(self.material)
        if m.classes and self.pole_class not in m.classes:
            raise StructureError(f"{self.tag}: a {m.label.lower()} pole's class is one of "
                                 f"{', '.join(m.classes)}, not {self.pole_class!r}.")  # fmt: skip
        if self.length_m <= 0:
            raise StructureError(f"{self.tag}: a pole's length must be more than 0 m.")
        if self.setting_depth_m >= self.length_m:
            raise StructureError(f"{self.tag}: set {self.setting_depth_m:g} m deep, a "
                                 f"{self.length_m:g} m pole has nothing above grade.")  # fmt: skip

    @property
    def kind(self) -> str:
        """``pole``."""
        return "pole"

    @property
    def point(self) -> tuple[float, float]:
        """Where it stands on the site plan."""
        return (self.x_mm, self.y_mm)

    @property
    def rule_depth_m(self) -> float:
        """The depth its ``depth_rule`` sets it, in m."""
        return setting_depth(self.depth_rule).depth_m(self.length_m)

    @property
    def setting_depth_m(self) -> float:
        """How deep it is set, in m: ``depth_m``, else by its rule."""
        return self.depth_m if self.depth_m is not None else self.rule_depth_m

    @property
    def height_m(self) -> float:
        """Its height above grade, in m."""
        return self.length_m - self.setting_depth_m

    @property
    def top_mm(self) -> float:
        """The height of its top above the site datum, in mm."""
        return self.grade_mm + self.height_m * 1000


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a site's structures: its ``kind`` (``rating``, ``setting-depth``),
    a ``message`` and the tags it concerns (``refs``)."""


def check(site: Site) -> list[Problem]:
    """What is wrong with a site's structures and poles: a below-grade structure whose cover is
    rated for less than its setting asks, and a pole set shallower than its rule (a warning).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    for s in site.structures:
        if not s.below_grade:
            continue
        t, need = s.structure_type, setting(s.setting)
        have, want = rating(t.rating), rating(need.min_rating)
        if have.rank < want.rank:
            out.append(Problem("rating", f"{s.tag} is a {t.label} ({have.label}); a structure in "
                               f"a {need.label.lower()} setting needs {want.label} or heavier.",
                               (s.tag,), source=need.source))  # fmt: skip
    for p in site.poles:
        if p.depth_m is not None and p.depth_m < p.rule_depth_m - EPS:
            rule = setting_depth(p.depth_rule)
            out.append(Problem("setting-depth", f"{p.tag} is set {p.depth_m:g} m deep; "
                               f"{rule.label} asks {p.rule_depth_m:.2f} m.", (p.tag,),
                               "warning", rule.source))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Tag", "Kind", "Type", "Setting", "Rating", "Inside L×W×D (mm)",
                   "Grade (m)")  # fmt: skip


def schedule(site: Site) -> list[tuple]:
    """The structure schedule: a row for each structure, then each pole, with the columns of
    ``SCHEDULE_HEADER``. A pole's row gives its material, length and class, and its height
    above grade and setting depth.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[tuple]
        The rows.

    Examples
    --------
    >>> from ictdesign.spaces.site import Site
    >>> site = Site("Campus", structures=[Structure("HH-1", 0, 0, "handhole-24x36x24-t15")])
    >>> schedule(site)
    [('HH-1', 'Hand hole', 'Hand hole 24 × 36 × 24 in, Tier 15', 'sidewalk', 'SCTE 77 Tier 15', \
'914 × 610 × 610', '0.00')]
    """
    out = []
    for s in site.structures:
        t = s.structure_type
        dims = " × ".join(f"{v:.0f}" for v in (t.inside_length_mm, t.inside_width_mm,
                                               t.inside_depth_mm))  # fmt: skip
        out.append((s.tag, KINDS[t.kind][1], t.label, s.setting,
                    rating(t.rating).label if t.rating else "", dims,
                    f"{s.grade_mm / 1000:.2f}"))  # fmt: skip
    for p in site.poles:
        m = pole_material(p.material)
        label = f"{m.label}, {m_to_ft(p.length_m):.0f} ft class {p.pole_class}"
        out.append((p.tag, "Pole", label, f"set {p.setting_depth_m:.2f} m",
                    "", f"{p.height_m:.2f} m above grade", f"{p.grade_mm / 1000:.2f}"))  # fmt: skip
    return out


def schedule_csv(site: Site) -> str:
    """The structure schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(site))
    return buffer.getvalue()
