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
from dataclasses import dataclass, field
from functools import cache

from ..copper.components import categories
from ..data import rows
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..identifiers import IdentifierError
from ..identifiers import Port as PortId
from ..problems import Problem as BaseProblem
from ..spaces.floor import SPACE_KINDS, Layout, Space

__all__ = [
    "FIBER_MEDIA", "MOUNTINGS", "OTHER_MEDIA", "SERVING_KINDS", "USES",
    "FaceplateType", "HorizontalError", "Jack", "Mounting", "Outlet", "Problem", "WorkArea",
    "SCHEDULE_HEADER", "check", "faceplate", "faceplates", "jack_summary", "media", "mounting",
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


@dataclass(frozen=True, slots=True)
class WorkArea:
    """What each work area needs: at least ``min_ports`` outlet ports, the first cabled with
    twisted pair of ``min_category`` or better."""

    slug: str
    name: str
    min_ports: int
    min_category: str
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
    (``"2TR.A01-35:01"``), or empty until it is cabled."""

    media: str = "cat6a"
    link: str = ""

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
    building (building systems), av or security. ``tag`` is the project's name for it."""

    tag: str
    x_mm: float
    y_mm: float
    faceplate: str = "2-port-wall"
    jacks: tuple[Jack, ...] = field(default_factory=_two_jacks)
    height_mm: float | None = None
    space: str = ""
    served_from: str = ""
    use: str = "data"

    def __post_init__(self):
        if not self.tag:
            raise HorizontalError("An outlet needs a tag.")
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


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the outlets of a layout: its ``kind`` (``floor``, ``space``,
    ``duplicate``, ``served-from``, ``work-area``), a ``message`` and what it concerns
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
        missing or isn't a telecommunications space (``served-from``), and each work area with
        too few outlet ports, or whose best twisted pair is below the minimum category
        (``work-area``).
    """
    wa = work_area(rules)
    out: list[Problem] = []
    floor = Space("other", layout.floor.name or "floor", tuple(layout.floor.outline))
    tags: dict[str, int] = {}
    links: dict[str, str] = {}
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
            if j.link in links:
                out.append(
                    Problem(
                        "duplicate",
                        f"Panel port {j.link} is cabled to outlets {links[j.link]} and {o.tag}.",
                        (links[j.link], o.tag),
                    )
                )
            else:
                links[j.link] = o.tag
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
