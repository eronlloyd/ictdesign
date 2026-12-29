"""Telecommunications outlets placed on a floor, the start of the horizontal subsystem (#571).

An ``Outlet`` is a faceplate or outlet box at a point of the plan, with its ``Jack``\\s: the
ports its horizontal cables land on, each with its media and, once cabled, the patch panel
port at the other end (``link``, in the ANSI/TIA-606 form of ``ictdesign.identifiers``). Its
``FaceplateType`` (``data/outlets.toml``) says how many ports it takes and where it mounts:
on a wall, on the surface, in a floor box, in furniture or at the ceiling, as a wireless
access point's outlet is. An outlet's ``tag`` is the project's own name for it; the label on
each jack is the panel port its cable lands on, so the outlet and the panel read the same.

Outlets are held by the floor's ``spaces.floor.Layout`` (``layout.outlets``), in its plan
coordinates: millimeters, x to the east and y to the south. ``check`` finds outlets off the
floor or outside the space they name, tags and links used twice, outlets served from a space
that isn't a telecommunications space, and work areas with too few outlet ports
(``work_area``: ANSI/TIA-568.1's minimum as specifications reproduce it, needs validation).

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> tr = Space("telecommunications-room", "TR-2", rect(8000, 0, 2000, 3000))
>>> office = Space("work-area", "Office 201", rect(0, 0, 4000, 3000))
>>> layout = Layout(Floor("Level 2", rect(0, 0, 10000, 6000)), spaces=[tr, office])
>>> layout.outlets.append(Outlet("201-A", 2000, 100, served_from="TR-2",
...                              jacks=(Jack("cat6a", "2TR.A01-35:01"), Jack("cat6a"))))
>>> o = layout.outlets[0]
>>> o.mounting, o.center_height_mm, o.labels()
('wall', 457.0, ('2TR.A01-35:01', ''))
>>> check(layout)
[]
>>> layout.spaces.append(Space("work-area", "Office 202", rect(4000, 0, 4000, 3000)))
>>> [str(p) for p in check(layout)]
['error (work-area): Work area Office 202 has 0 outlet ports; it needs at least 2.']
"""

import csv
import io
import itertools
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache

from ..copper.components import categories
from ..data import rows
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..identifiers import IdentifierError, Panel, panel_of
from ..identifiers import Port as PortId
from ..problems import Problem as BaseProblem
from ..spaces.floor import SPACE_KINDS, Layout, Space
from ..spaces.racks import Device as RackDevice
from ..spaces.racks import RackType

__all__ = [
    "FIBER_MEDIA", "MOUNTINGS", "OTHER_MEDIA", "SERVING_KINDS", "USES",
    "ConsolidationPoint", "FaceplateType", "HorizontalError", "Jack", "Link", "LinkRules",
    "Mounting", "Outlet", "Problem", "WorkArea", "link_rules", "links",
    "CABLE_SCHEDULE_HEADER", "SCHEDULE_HEADER", "cable_schedule", "cable_schedule_csv",
    "cable_schedule_table", "check", "faceplate", "faceplates", "jack_summary", "media", "mounting",
    "schedule", "schedule_csv", "schedule_table", "work_area",
]  # fmt: skip

FIBER_MEDIA = ("om3", "om4", "om5", "os2")
OTHER_MEDIA = ("coax",)
USES = ("data", "voice", "wireless", "building", "av", "security")
# The spaces a horizontal cable may come from: where its horizontal cross-connect is.
SERVING_KINDS = (
    "telecommunications-room", "telecommunications-enclosure", "equipment-room", "hda", "zda",
    "mda", "entrance-room",
)  # fmt: skip


class HorizontalError(ICTDesignError):
    """An outlet, faceplate or jack the library can't use."""


@dataclass(frozen=True, slots=True)
class Mounting:
    """Where an outlet mounts, and its center's usual height above the finished floor
    (``height_mm``; None at the ceiling, which takes the ceiling's height)."""

    slug: str
    name: str
    height_mm: float | None
    source: str


@dataclass(frozen=True, slots=True)
class FaceplateType:
    """A faceplate or outlet box: its ``ports`` (jack positions), its ``gangs`` and where it
    mounts (a ``Mounting`` slug)."""

    slug: str
    name: str
    ports: int
    gangs: int
    mounting: str
    source: str
    mutoa: bool = False


@dataclass(frozen=True, slots=True)
class WorkArea:
    """What each work area needs: at least ``min_ports`` outlet ports, the first cabled with
    twisted pair of ``min_category`` or better."""

    slug: str
    name: str
    min_ports: int
    min_category: str
    source: str


@dataclass(frozen=True, slots=True)
class LinkRules:
    """The horizontal link's limits: the longest permanent link, the least distance from a
    consolidation point to its room, the most work areas a CP or a MUTOA serves, and the slack
    a length estimate adds at the room and at the outlet."""

    slug: str
    name: str
    max_permanent_link_m: float
    cp_min_from_room_m: float
    cp_max_work_areas: int
    mutoa_max_work_areas: int
    slack_room_m: float
    slack_outlet_m: float
    source: str


@cache
def _mountings() -> dict[str, Mounting]:
    return {
        r["slug"]: Mounting(r["slug"], r["name"], r.get("height_mm"), r["source"])
        for r in rows("outlets", "mounting")
    }


@cache
def _faceplates() -> dict[str, FaceplateType]:
    out = {}
    for r in rows("outlets", "faceplate"):
        if r["mounting"] not in _mountings():
            raise HorizontalError(f"Faceplate {r['slug']}: unknown mounting {r['mounting']!r}.")
        out[r["slug"]] = FaceplateType(**r)
    return out


@cache
def _work_areas() -> dict[str, WorkArea]:
    return {r["slug"]: WorkArea(**r) for r in rows("outlets", "work_area")}


MOUNTINGS = tuple(_mountings())


def mounting(slug: str) -> Mounting:
    """The mounting called ``slug``.

    Parameters
    ----------
    slug
        One of ``MOUNTINGS``: wall, surface, floor, furniture or ceiling.

    Returns
    -------
    Mounting
        The mounting.

    Raises
    ------
    HorizontalError
        No such mounting.
    """
    try:
        return _mountings()[slug]
    except KeyError:
        raise HorizontalError(
            f"Unknown mounting {slug!r}; one of {', '.join(_mountings())}."
        ) from None


def faceplates(mounting: str | None = None) -> tuple[FaceplateType, ...]:
    """Every faceplate type, or those that mount one way.

    Parameters
    ----------
    mounting
        A mounting slug, or None for all.

    Returns
    -------
    tuple[FaceplateType, ...]
        The faceplate types.

    >>> [f.slug for f in faceplates("ceiling")]
    ['2-port-ceiling']
    """
    return tuple(f for f in _faceplates().values() if mounting in (None, f.mounting))


def faceplate(slug: str) -> FaceplateType:
    """The faceplate type called ``slug``.

    Parameters
    ----------
    slug
        Its slug, such as ``"2-port-wall"``.

    Returns
    -------
    FaceplateType
        The faceplate type.

    Raises
    ------
    HorizontalError
        No such faceplate.
    """
    try:
        return _faceplates()[slug]
    except KeyError:
        raise HorizontalError(
            f"Unknown faceplate {slug!r}; one of {', '.join(_faceplates())}."
        ) from None


def work_area(slug: str = "commercial") -> WorkArea:
    """What each work area needs, by building type.

    Parameters
    ----------
    slug
        The row, ``"commercial"`` by default.

    Returns
    -------
    WorkArea
        The minimums.

    Raises
    ------
    HorizontalError
        No such row.

    >>> work_area().min_ports, work_area().min_category
    (2, 'cat5e')
    """
    try:
        return _work_areas()[slug]
    except KeyError:
        raise HorizontalError(
            f"Unknown work area row {slug!r}; one of {', '.join(_work_areas())}."
        ) from None


@cache
def _link_rules() -> dict[str, LinkRules]:
    return {r["slug"]: LinkRules(**r) for r in rows("outlets", "link_rule")}


def link_rules(slug: str = "commercial") -> LinkRules:
    """The horizontal link's limits, by building type.

    Parameters
    ----------
    slug
        The row, ``"commercial"`` by default.

    Returns
    -------
    LinkRules
        The limits.

    Raises
    ------
    HorizontalError
        No such row.

    >>> r = link_rules()
    >>> r.max_permanent_link_m, r.cp_min_from_room_m, r.cp_max_work_areas
    (90, 15, 12)
    """
    try:
        return _link_rules()[slug]
    except KeyError:
        raise HorizontalError(
            f"Unknown link rules {slug!r}; one of {', '.join(_link_rules())}."
        ) from None


def media() -> tuple[str, ...]:
    """The media a jack may take: twisted-pair categories (``copper.components``), fiber
    types and coax.

    Returns
    -------
    tuple[str, ...]
        The media slugs.
    """
    return (*(c.slug for c in categories()), *FIBER_MEDIA, *OTHER_MEDIA)


@dataclass(frozen=True, slots=True)
class Jack:
    """One port of an outlet: its ``media`` (``"cat6a"``, ``"os2"``) and ``link``, the patch
    panel port its horizontal cable lands on, as a TIA-606 port identifier
    (``"2TR.A01-35:01"``), or empty until it is cabled. ``cp`` names the consolidation point
    its cable passes through, if any."""

    media: str = "cat6a"
    link: str = ""
    cp: str = ""

    def __post_init__(self):
        if self.media not in media():
            raise HorizontalError(
                f"Unknown jack media {self.media!r}; one of {', '.join(media())}."
            )
        if self.link:
            try:
                PortId.parse(self.link)
            except IdentifierError as e:
                raise HorizontalError(f"Jack link {self.link!r}: {e}") from None


def _two_jacks() -> tuple[Jack, ...]:
    return (Jack(), Jack())


@dataclass
class Outlet:
    """A telecommunications outlet at (``x_mm``, ``y_mm``) on the plan: a ``faceplate`` with
    its ``jacks``, its center ``height_mm`` above the finished floor (the mounting's
    usual height when None), the work area it serves (``space``, a ``Space`` name; found from its
    point when empty) and the telecommunications space its cables come from
    (``served_from``). ``use`` says what it serves: data, voice, wireless (an access point),
    building (building systems), av or security. ``tag`` is the project's name for it.
    ``work_areas`` is how many work areas it serves: more than one only for a MUTOA."""

    tag: str
    x_mm: float
    y_mm: float
    faceplate: str = "2-port-wall"
    jacks: tuple[Jack, ...] = field(default_factory=_two_jacks)
    height_mm: float | None = None
    space: str = ""
    served_from: str = ""
    use: str = "data"
    work_areas: int = 1

    def __post_init__(self):
        if not self.tag:
            raise HorizontalError("An outlet needs a tag.")
        if self.work_areas < 1:
            raise HorizontalError(f"Outlet {self.tag} serves at least one work area.")
        plate = faceplate(self.faceplate)
        if not self.jacks:
            raise HorizontalError(f"Outlet {self.tag} has no jacks.")
        if len(self.jacks) > plate.ports:
            raise HorizontalError(
                f"Outlet {self.tag}: {len(self.jacks)} jacks don't fit a {plate.name.lower()} "
                f"({plate.ports} ports)."
            )
        if self.use not in USES:
            raise HorizontalError(
                f"Outlet {self.tag}: unknown use {self.use!r}; one of {', '.join(USES)}."
            )
        if self.height_mm is not None and self.height_mm < 0:
            raise HorizontalError(f"Outlet {self.tag} can't be below the floor.")

    @property
    def type(self) -> FaceplateType:
        """Its faceplate type."""
        return faceplate(self.faceplate)

    @property
    def mounting(self) -> str:
        """Where it mounts (a ``Mounting`` slug)."""
        return self.type.mounting

    @property
    def center_height_mm(self) -> float | None:
        """Its center's height above the finished floor: ``height_mm``, or the mounting's usual
        height; None at a ceiling, where the ceiling's height applies."""
        if self.height_mm is not None:
            return float(self.height_mm)
        h = mounting(self.mounting).height_mm
        return None if h is None else float(h)

    def labels(self) -> tuple[str, ...]:
        """Each jack's label: the panel port its cable lands on, or empty."""
        return tuple(j.link for j in self.jacks)


@dataclass
class ConsolidationPoint:
    """A consolidation point (CP): where horizontal cables from the room are joined, in a box
    at (``x_mm``, ``y_mm``), to the cables that run on to the outlets, so the outlets can move
    without recabling to the room. ``height_mm`` is above the finished floor (None: at the
    ceiling); ``ports`` is how many links it joins."""

    tag: str
    x_mm: float
    y_mm: float
    ports: int = 24
    height_mm: float | None = None
    served_from: str = ""

    def __post_init__(self):
        if not self.tag:
            raise HorizontalError("A consolidation point needs a tag.")
        if self.ports < 1:
            raise HorizontalError(f"Consolidation point {self.tag} needs at least one port.")


Point3 = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class Link:
    """A horizontal link: from ``panel_port`` (TIA-606) to jack ``jack`` (counted from 1) of
    outlet ``outlet``, of ``media``, through consolidation point ``cp`` if any. ``points_mm``
    is its estimated path, (x, y, z) from the outlet up to the ceiling, across (through the
    CP) and down to the top of the panel's rack, or empty when the far end can't be placed;
    the lengths are in meters, None when unknown. Every length here is an estimate, square
    across the ceiling with slack at both ends, until a route through the pathways replaces
    it."""

    outlet: str
    jack: int
    panel_port: str
    media: str
    cp: str
    points_mm: tuple[Point3, ...]
    horizontal_m: float | None
    vertical_m: float | None
    slack_m: float | None

    @property
    def length_m(self) -> float | None:
        """The estimated length, or None when unknown."""
        if self.horizontal_m is None or self.vertical_m is None or self.slack_m is None:
            return None
        return round(self.horizontal_m + self.vertical_m + self.slack_m, 3)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the outlets of a layout: its ``kind`` (``floor``, ``space``,
    ``duplicate``, ``served-from``, ``link``, ``work-area``), a ``message`` and what it concerns
    (``refs``: outlet tags or space names)."""


def _space(layout: Layout, name: str) -> Space | None:
    return next((s for s in layout.spaces if s.name == name), None)


def _holds(space: Space, x: float, y: float) -> bool:
    return space.holds((x, y, x, y))


def _work_area_of(layout: Layout, o: Outlet) -> Space | None:
    if o.space:
        return _space(layout, o.space)
    return next(
        (s for s in layout.spaces if s.kind == "work-area" and _holds(s, o.x_mm, o.y_mm)), None
    )


def _ceiling_mm(layout: Layout, space: Space | None) -> float:
    if space is not None and space.ceiling_mm is not None:
        return float(space.ceiling_mm)
    return float(layout.floor.ceiling_mm)


def _rack_end(layout: Layout, panel_port: str, served_from: str) -> Point3 | None:
    """The top of the rack that holds ``panel_port``, found by its grid tile or name, or the
    middle of the serving space at the ceiling; None when neither is known."""
    from ..spaces.rack_views import frame

    tile = PortId.parse(panel_port).panel.rack.tile
    for p in layout.racks:
        if tile in (layout.location(p), p.rack.name):
            x0, y0, x1, y1 = p.box_mm
            return (x0 + x1) / 2, (y0 + y1) / 2, frame(p.rack.rack_type).height_mm
    space = _space(layout, served_from) if served_from else None
    if space is None:
        return None
    xs = [q[0] for q in space.outline]
    ys = [q[1] for q in space.outline]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, _ceiling_mm(layout, space)


def _outlets(tags: Iterable[str]) -> str:
    """The outlets a message is about, the first few by name."""
    tags = list(dict.fromkeys(tags))
    more = f" and {len(tags) - 3} more" if len(tags) > 4 else ""
    return ("outlet " if len(tags) == 1 else "outlets ") + ", ".join(
        tags[:3] if more else tags) + more  # fmt: skip


def _link_problems(layout: Layout) -> list[Problem]:
    """Links that end where nothing can take them: in a rack the room doesn't hold, at a unit
    with no panel or on a port past the panel's last. A room with no racks yet, and a rack
    with no devices, say nothing: that part of the design isn't drawn."""
    ends: dict[tuple[str, str], dict[Panel, list[tuple[PortId, str]]]] = {}
    for o in layout.outlets:
        for j in o.jacks:
            if j.link:
                port = PortId.parse(j.link)
                rack = ends.setdefault((o.served_from, port.panel.rack.tile), {})
                rack.setdefault(port.panel, []).append((port, o.tag))
    out: list[Problem] = []
    for (room, tile), panels in ends.items():
        space = _space(layout, room) if room else None
        near = [p for p in layout.racks if not room or (space is not None and (
            p.space is space or _holds(space, *_middle(p.box_mm))))]  # fmt: skip
        placed = [p for p in layout.racks if tile in (layout.location(p), p.rack.name)]
        if not placed:
            if near:
                tags = [tag for cabled in panels.values() for _, tag in cabled]
                out.append(Problem("link", f"Rack {tile}, where the cables of {_outlets(tags)} "
                                   f"end, isn't in {room or 'the layout'}.",
                                   tuple(dict.fromkeys(tags))))  # fmt: skip
            continue
        devices = [(d, p.rack.rack_type) for p in placed for d in p.rack.devices
                   if d.position is not None]  # fmt: skip
        if devices:
            for panel, cabled in panels.items():
                out += _panel_problems(tile, panel, cabled, devices)
    return out


def _middle(box: tuple[float, float, float, float]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _panel_problems(tile: str, panel: Panel, cabled: list[tuple[PortId, str]],
                    devices: list[tuple[RackDevice, RackType]]) -> list[Problem]:  # fmt: skip
    """What is wrong with the cables on one panel of a rack that is in the layout."""
    if not panel.unit.isdecimal():
        return []  # named by the project's own scheme, not by its unit
    tags = [tag for _, tag in cabled]
    refs = tuple(dict.fromkeys(tags))
    named = [(d, int(panel_of(panel.rack, d, rt).unit)) for d, rt in devices]
    here = [d for d, unit in named if unit == int(panel.unit)]
    panels = [d for d in here if d.ports_type.front_ports]
    if panels:
        most = max(sum(t.count for t in d.ports_type.front_ports) for d in panels)
        return [Problem("link", f"Outlet {tag} is cabled to {port}, but {panels[0].label} has "
                        f"{most} ports.", (tag,))
                for port, tag in cabled
                if (last := port.last or port.port).isdecimal()
                and not 1 <= int(last) <= most]  # fmt: skip
    where = f"{tile} unit {panel.unit}, where the cables of {_outlets(tags)} end,"
    if here:
        if any(d.ports_type.interfaces for d in here):
            return [Problem("link", f"{where} holds {here[0].label}, not a patch panel.", refs)]
        return []  # a panel whose type doesn't say how many ports it has
    # A panel is named by its top unit, and its position in the rack is its lowest
    for d, unit in named:
        if d.ports_type.front_ports and unit - d.device_type.u_height < int(panel.unit) < unit:
            return [Problem("link", f"{where} is inside {d.label}: a panel is named by its top "
                            f"unit, {unit}.", refs)]  # fmt: skip
    return [Problem("link", f"{where} holds no patch panel.", refs)]


def _square(a: Point3, b: Point3, z: float) -> list[Point3]:
    """From plan point ``a`` to ``b`` at height ``z``, along x then y."""
    out = [(a[0], a[1], z)]
    if a[0] != b[0] and a[1] != b[1]:
        out.append((b[0], a[1], z))
    out.append((b[0], b[1], z))
    return out


def _cp_of(layout: Layout, tag: str) -> ConsolidationPoint | None:
    return next((c for c in layout.consolidation_points if c.tag == tag), None)


def links(layout: Layout, *, rules: str = "commercial") -> list[Link]:
    """Every horizontal link of the layout: one for each jack with a ``link``, in outlet
    order, with its estimated path and length.

    Parameters
    ----------
    layout
        The floor layout.
    rules
        The ``link_rules`` row whose slack applies.

    Returns
    -------
    list[Link]
        The links.

    >>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
    >>> tr = Space("telecommunications-room", "TR-2", rect(20000, 0, 4000, 4000))
    >>> lay = Layout(Floor("Level 2", rect(0, 0, 24000, 12000)), spaces=[tr])
    >>> lay.outlets.append(Outlet("2-001", 2000, 10000, served_from="TR-2",
    ...                           jacks=(Jack(link="2TR.A01-35:01"),)))
    >>> [lk] = links(lay)
    >>> lk.horizontal_m, lk.vertical_m, lk.slack_m, lk.length_m
    (28.0, 2.543, 3.3, 33.843)
    """
    lr = link_rules(rules)
    out = []
    for o in layout.outlets:
        here = _work_area_of(layout, o)
        ceiling = _ceiling_mm(layout, here)
        h = o.center_height_mm
        h = ceiling if h is None else h
        for n, j in enumerate(o.jacks, 1):
            if not j.link:
                continue
            end = _rack_end(layout, j.link, o.served_from)
            cp = _cp_of(layout, j.cp) if j.cp else None
            if end is None:
                out.append(Link(o.tag, n, j.link, j.media, j.cp, (), None, None, None))
                continue
            start = (o.x_mm, o.y_mm, h)
            pts: list[Point3] = [start]
            stops = [(cp.x_mm, cp.y_mm, 0.0)] if cp else []
            plan = [start, *stops, end]
            for a, b in itertools.pairwise(plan):
                for q in _square(a, b, ceiling):
                    if q != pts[-1]:
                        pts.append(q)
            pts.append(end)
            horizontal = sum(
                abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in itertools.pairwise(plan)
            )
            vertical = max(0.0, ceiling - h) + max(0.0, ceiling - end[2])
            out.append(
                Link(
                    o.tag,
                    n,
                    j.link,
                    j.media,
                    j.cp,
                    tuple(pts),
                    round(horizontal / 1000, 3),
                    round(vertical / 1000, 3),
                    round(lr.slack_room_m + lr.slack_outlet_m, 3),
                )
            )
    return out


def check(layout: Layout, *, rules: str = "commercial") -> list[Problem]:
    """What is wrong with ``layout.outlets``.

    Parameters
    ----------
    layout
        The floor layout, its outlets in ``layout.outlets``.
    rules
        The ``work_area`` row whose minimums apply.

    Returns
    -------
    list[Problem]
        Each outlet off the floor (``floor``) or outside the space it names (``space``), each
        tag or panel port used twice (``duplicate``), each outlet served from a space that is
        missing or isn't a telecommunications space (``served-from``), each link that ends in a
        rack, unit or port that isn't there, once the room has racks (``link``), and each work
        area with too few outlet ports, or whose best twisted pair is below the minimum category
        (``work-area``); estimated links longer than a permanent link may be (``length``);
        consolidation points unknown, too near their room or serving too many work areas
        (``cp``); and MUTOAs serving too many work areas, or other outlets serving more than
        one (``mutoa``).
    """
    wa = work_area(rules)
    out: list[Problem] = []
    floor = Space("other", layout.floor.name or "floor", tuple(layout.floor.outline))
    tags: dict[str, int] = {}
    used: dict[str, str] = {}
    for o in layout.outlets:
        tags[o.tag] = tags.get(o.tag, 0) + 1
        if not _holds(floor, o.x_mm, o.y_mm):
            out.append(Problem("floor", f"Outlet {o.tag} is off the floor.", (o.tag,)))
        if o.space:
            s = _space(layout, o.space)
            if s is None:
                out.append(
                    Problem(
                        "space",
                        f"Outlet {o.tag} names a space, {o.space}, that isn't in the layout.",
                        (o.tag,),
                    )
                )
            elif not _holds(s, o.x_mm, o.y_mm):
                out.append(
                    Problem(
                        "space",
                        f"Outlet {o.tag} is outside {o.space}, the space it serves.",
                        (o.tag,),
                    )
                )
        if o.served_from:
            s = _space(layout, o.served_from)
            if s is None:
                out.append(
                    Problem(
                        "served-from",
                        f"Outlet {o.tag} is served from "
                        f"{o.served_from}, which isn't in the layout.",
                        (o.tag,),
                    )
                )
            elif s.kind not in SERVING_KINDS:
                out.append(
                    Problem(
                        "served-from",
                        f"Outlet {o.tag} is served from "
                        f"{o.served_from} ({SPACE_KINDS[s.kind][1].lower()}): a "
                        "horizontal cable comes from a telecommunications room, "
                        "enclosure or distribution area.",
                        (o.tag,),
                    )
                )
        for j in o.jacks:
            if not j.link:
                continue
            if j.link in used:
                out.append(
                    Problem(
                        "duplicate",
                        f"Panel port {j.link} is cabled to outlets {used[j.link]} and {o.tag}.",
                        (used[j.link], o.tag),
                    )
                )
            else:
                used[j.link] = o.tag
    out += _link_problems(layout)
    for tag, n in tags.items():
        if n > 1:
            out.append(Problem("duplicate", f"Outlet tag {tag} is used {n} times.", (tag,)))
    order = [c.slug for c in categories()]
    for s in layout.spaces:
        if s.kind != "work-area":
            continue
        jacks = [j for o in layout.outlets if _work_area_of(layout, o) is s for j in o.jacks]
        if len(jacks) < wa.min_ports:
            out.append(
                Problem(
                    "work-area",
                    f"Work area {s.name} has {len(jacks)} outlet ports; "
                    f"it needs at least {wa.min_ports}.",
                    (s.name,),
                    source=wa.source,
                )
            )
            continue
        copper = [order.index(j.media) for j in jacks if j.media in order]
        if not copper or max(copper) < order.index(wa.min_category):
            out.append(
                Problem(
                    "work-area",
                    f"Work area {s.name} has no twisted-pair port of {wa.min_category} or better.",
                    (s.name,),
                    source=wa.source,
                )
            )
    lr = link_rules(rules)
    for lk in links(layout, rules=rules):
        if lk.length_m is not None and lk.length_m > lr.max_permanent_link_m:
            out.append(
                Problem(
                    "length",
                    f"The link from {lk.panel_port} to outlet {lk.outlet} "
                    f"jack {lk.jack} is about {lk.length_m:g} m (estimated); a "
                    f"permanent link may be {lr.max_permanent_link_m:g} m.",
                    (lk.outlet,),
                    source=lr.source,
                )
            )
    cp_areas: dict[str, set[str]] = {}
    for o in layout.outlets:
        wa_space = _work_area_of(layout, o)
        for j in o.jacks:
            if not j.cp:
                continue
            if _cp_of(layout, j.cp) is None:
                out.append(
                    Problem(
                        "cp",
                        f"Outlet {o.tag} names a consolidation point, {j.cp}, "
                        "that isn't in the layout.",
                        (o.tag,),
                    )
                )
                continue
            cp_areas.setdefault(j.cp, set()).add(wa_space.name if wa_space else o.tag)
        fp = o.type
        if fp.mutoa and o.work_areas > lr.mutoa_max_work_areas:
            out.append(
                Problem(
                    "mutoa",
                    f"MUTOA {o.tag} serves {o.work_areas} work areas; at "
                    f"most {lr.mutoa_max_work_areas}.",
                    (o.tag,),
                    source=lr.source,
                )
            )
        elif not fp.mutoa and o.work_areas > 1:
            out.append(
                Problem(
                    "mutoa",
                    f"Outlet {o.tag} serves {o.work_areas} work areas: only "
                    "a MUTOA serves more than one.",
                    (o.tag,),
                )
            )
    for c in layout.consolidation_points:
        n = len(cp_areas.get(c.tag, ()))
        if n > lr.cp_max_work_areas:
            out.append(
                Problem(
                    "cp",
                    f"Consolidation point {c.tag} serves {n} work areas; at "
                    f"most {lr.cp_max_work_areas}.",
                    (c.tag,),
                    source=lr.source,
                )
            )
        port = next(
            (j.link for o in layout.outlets for j in o.jacks if j.cp == c.tag and j.link), ""
        )
        end = _rack_end(layout, port, c.served_from) if port else None
        if end is None and c.served_from:
            s = _space(layout, c.served_from)
            if s is not None:
                xs = [q[0] for q in s.outline]
                ys = [q[1] for q in s.outline]
                end = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, 0.0)
        if end is not None:
            d_m = (abs(c.x_mm - end[0]) + abs(c.y_mm - end[1])) / 1000
            if d_m < lr.cp_min_from_room_m:
                out.append(
                    Problem(
                        "cp",
                        f"Consolidation point {c.tag} is about {d_m:g} m from "
                        f"its room; it must be at least {lr.cp_min_from_room_m:g} m.",
                        (c.tag,),
                        source=lr.source,
                    )
                )
    return out


SCHEDULE_HEADER = ("Tag", "Space", "Served from", "Use", "Faceplate", "Mounting",
                   "Height (mm)", "Jacks", "Labels", "X (mm)", "Y (mm)")  # fmt: skip


def jack_summary(outlet: Outlet) -> str:
    """An outlet's jacks counted by media, in the order they first appear: ``"2 × cat6a"``.

    Parameters
    ----------
    outlet
        The outlet.

    Returns
    -------
    str
        The summary, media joined by ``" + "``.

    >>> jack_summary(Outlet("A", 0, 0, faceplate="4-port-wall",
    ...                     jacks=(Jack(), Jack(), Jack("os2"))))
    '2 × cat6a + 1 × os2'
    """
    counts: dict[str, int] = {}
    for j in outlet.jacks:
        counts[j.media] = counts.get(j.media, 0) + 1
    return " + ".join(f"{n} × {m}" for m, n in counts.items())


def schedule(layout: Layout) -> list[tuple]:
    """The outlet schedule: a row for each outlet, sorted by tag, with the columns of
    ``SCHEDULE_HEADER``. The space is the one the outlet names or the work area it is in;
    a ceiling outlet's height is the floor's ceiling.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out = []
    for o in sorted(layout.outlets, key=lambda o: o.tag):
        space = _work_area_of(layout, o)
        h = o.center_height_mm
        if h is None:
            h = space.ceiling_mm if space is not None and space.ceiling_mm is not None else None
            h = layout.floor.ceiling_mm if h is None else h
        out.append(
            (
                o.tag,
                space.name if space else o.space,
                o.served_from,
                o.use,
                o.type.name,
                o.mounting,
                round(h),
                jack_summary(o),
                " ".join(x for x in o.labels() if x),
                round(o.x_mm),
                round(o.y_mm),
            )
        )
    return out


def schedule_csv(layout: Layout) -> str:
    """The outlet schedule as CSV text: a header row, then ``schedule``'s rows.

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
    layout: Layout, *, text_mm: float = 2.0, title: str = "Outlet schedule"
) -> Table:
    """The outlet schedule as a ``draw.sheets.Table``, to place on a sheet.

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
    cols = [Column("Tag", 22), Column("Space", 32), Column("Served from", 22), Column("Use", 16),
            Column("Faceplate", 46), Column("Height", 14, "end"), Column("Jacks", 30),
            Column("Labels", 50)]  # fmt: skip
    rows: list[tuple[str, ...]] = [
        tuple(str(c) for c in (r[0], r[1], r[2], r[3], r[4], f"{r[6]} mm", r[7], r[8]))
        for r in schedule(layout)
    ]
    return Table(title, cols, rows, text_mm, notes=["Heights are to the outlet's center above "
                                                 "the finished floor."])  # fmt: skip


CABLE_SCHEDULE_HEADER = ("Cable", "Outlet", "Jack", "Media", "CP", "Horizontal (m)",
                         "Vertical (m)", "Slack (m)", "Length (m)", "Basis")  # fmt: skip


def cable_schedule(layout: Layout, *, rules: str = "commercial") -> list[tuple]:
    """The horizontal cable schedule: a row for each link (``links``), sorted by panel port,
    with the columns of ``CABLE_SCHEDULE_HEADER``. A cable is named by its panel port, as its
    labels at both ends read; every length is an estimate until routed.

    Parameters
    ----------
    layout
        The floor layout.
    rules
        The ``link_rules`` row whose slack applies.

    Returns
    -------
    list[tuple]
        The rows.
    """

    def m(v: float | None) -> str:
        return "" if v is None else f"{v:.1f}"

    return [
        (lk.panel_port, lk.outlet, lk.jack, lk.media, lk.cp, m(lk.horizontal_m), m(lk.vertical_m),
         m(lk.slack_m), m(lk.length_m), "estimated" if lk.length_m is not None else "unknown")
        for lk in sorted(links(layout, rules=rules), key=lambda lk: lk.panel_port)
    ]  # fmt: skip


def cable_schedule_csv(layout: Layout, *, rules: str = "commercial") -> str:
    """The horizontal cable schedule as CSV text: a header row, then ``cable_schedule``'s rows.

    Parameters
    ----------
    layout
        The floor layout.
    rules
        The ``link_rules`` row whose slack applies.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CABLE_SCHEDULE_HEADER)
    writer.writerows(cable_schedule(layout, rules=rules))
    return buffer.getvalue()


def cable_schedule_table(
    layout: Layout, *, text_mm: float = 2.0, title: str = "Horizontal cable schedule",
    rules: str = "commercial",
) -> Table:  # fmt: skip
    """The horizontal cable schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        The floor layout.
    text_mm
        The text height on paper.
    title
        The table's title.
    rules
        The ``link_rules`` row whose slack applies.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Cable", 40), Column("Outlet", 22), Column("Jack", 10, "end"),
            Column("Media", 14), Column("CP", 16), Column("Horizontal", 20, "end"),
            Column("Vertical", 18, "end"), Column("Slack", 14, "end"),
            Column("Length", 18, "end")]  # fmt: skip
    rows_: list[tuple[str, ...]] = [
        tuple(
            str(c) for c in (r[0], r[1], r[2], r[3], r[4], *(f"{v} m" if v else "" for v in r[5:9]))
        )
        for r in cable_schedule(layout, rules=rules)
    ]
    lr = link_rules(rules)
    return Table(title, cols, rows_, text_mm, notes=[
        "Lengths are estimates: square across the ceiling from the outlet (through its CP) to "
        f"the top of the panel's rack, with {lr.slack_room_m:g} m of slack in the room and "
        f"{lr.slack_outlet_m:g} m at the outlet."])  # fmt: skip
