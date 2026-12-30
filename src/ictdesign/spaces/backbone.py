"""A building's backbone cabling: its telecommunications spaces floor by floor, the backbone
cables between them and the pathways they run in, checked.

The backbone joins the main cross-connect (in the entrance or equipment room) to each
telecommunications room's horizontal cross-connect, through risers: sleeves or conduits
between floors. ``check`` finds:

* a cable longer than ANSI/TIA-568 lets a backbone of its media run (``data/backbone.toml``);
* a pathway filled past the NEC Chapter 9 limit, by ``pathways.conduit``;
* a space with no backbone, or one reached by a single path where the building asks for
  diverse ones (``diverse=True``, as TIA-942 and BICSI 002 ask from Class 3): its cables'
  paths (``path="A"``, ``"B"``) must differ and share no pathway.

On floor plans (#571, step 13) each riser is a ``Riser`` where a riser pathway passes through
a floor, kept in ``spaces.floor.Layout.risers``. ``building`` makes a ``BuildingBackbone`` from
the floors' plans: their telecommunications spaces and the riser pathways their risers stack
into. ``plan_check`` finds risers of one pathway that don't line up from floor to floor, and
``schedule`` lists each backbone cable with the panels it lands on.

>>> b = BuildingBackbone("HQ")
>>> b.spaces += [BackboneSpace("ER-1", 1, kind="entrance-room"), BackboneSpace("TR-2", 2)]
>>> b.pathways.append(RiserPathway("SLV-1", "emt", 103))
>>> b.cables.append(BackboneCable("BB-2", "ER-1", "TR-2", "smf-os2", 24, length_m=40,
...                               pathways=("SLV-1",), od_mm=12.0))
>>> report = check(b)
>>> report.problems, round(report.fills["SLV-1"].fill_pct, 1)
((), 1.2)
"""

import itertools
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .._compat import alias
from ..cabling.cables import CableLine
from ..errors import UnknownNameError
from ..identifiers import IdentifierError
from ..identifiers import Panel as PanelId
from ..pathways import conduit
from ..precision import fmt
from ..problems import Problem as BaseProblem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from .floor import Layout


__all__ = ["BackboneSpace", "RiserPathway", "BackboneCable", "BuildingBackbone", "Problem",
           "BackboneReport", "media_family", "max_length_m", "check", "Riser", "BACKBONE_SPACES",
           "building", "plan_check", "SCHEDULE_HEADER", "schedule", "schedule_csv",
           "schedule_table"]  # fmt: skip


@dataclass
class BackboneSpace:
    """A telecommunications space: its name, floor (1 for the ground floor) and kind, from
    ``spaces.floor.SPACE_KINDS``. The space with the main cross-connect is ``main=True``, or
    else the first of kind entrance room, equipment room or MDA."""

    name: str
    floor: int
    kind: str = "telecommunications-room"
    main: bool = False


@dataclass
class RiserPathway:
    """A pathway backbones run in: a conduit or sleeve of a ``conduit`` type
    (``pathways.conduit.CONDUIT_TYPES``) and metric ``size``, from ``floors[0]`` to
    ``floors[1]`` if given."""

    name: str
    conduit: str = "emt"
    size: int = 103
    floors: tuple[int, int] | None = None


@dataclass
class BackboneCable:
    """A backbone cable from space ``a`` to space ``b``: its ``media`` as a NetBox cable type
    (``"smf-os2"``, ``"mmf-om4"``, ``"cat6a"``, ``"cat3"``), its strand or pair ``count``, its
    ``length_m``, the ``pathways`` it runs in, its outside diameter (``od_mm``, to fill them),
    whether it carries only voice (``voice``), the redundant ``path`` it is on (``"A"``,
    ``"B"``), and the patch panels it lands on at each end (``a_panel``, ``b_panel``: ANSI/TIA-606
    panel identifiers such as ``1ER.A01-40``)."""

    name: str
    a: str
    b: str
    media: str
    count: int
    length_m: float
    pathways: tuple[str, ...] = ()
    od_mm: float | None = None
    voice: bool = False
    path: str = ""
    a_panel: str = ""  # the TIA-606 panel it lands on at a, such as 1ER.A01-40
    b_panel: str = ""

    @property
    def family(self) -> str:
        return media_family(self.media, voice=self.voice)


@dataclass
class BuildingBackbone:
    """A building's backbone: its spaces, pathways and cables. ``diverse=True`` asks for
    every space other than the main one to be reached on two paths, in separate pathways."""

    name: str
    spaces: list[BackboneSpace] = field(default_factory=list)
    pathways: list[RiserPathway] = field(default_factory=list)
    cables: list[BackboneCable] = field(default_factory=list)
    diverse: bool = False

    def space(self, name: str) -> BackboneSpace:
        """The space called ``name``."""
        for s in self.spaces:
            if s.name == name:
                return s
        raise UnknownNameError(f"No space {name!r} in {self.name}.")

    @property
    def main_space(self) -> BackboneSpace | None:
        """The space with the main cross-connect."""
        marked = [s for s in self.spaces if s.main]
        if marked:
            return marked[0]
        main_kinds = ("entrance-room", "equipment-room", "mda")
        return next((s for s in self.spaces if s.kind in main_kinds), None)


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong: its ``kind`` ("length", "fill", "pathway", "connect", "diversity" or
    "panel"; on plans "align", "stack" or "space"), a ``message``, and the cable, pathway, space
    or riser it concerns (``refs``, its name). ``concerns`` is the deprecated name of that
    name."""

    concerns = alias("Problem", "concerns", "refs", lambda p: p.refs[0] if p.refs else "")


def _problem(kind: str, message: str, concerns: str = "") -> Problem:
    return Problem(kind, message, (concerns,) if concerns else ())


@dataclass(frozen=True, slots=True)
class BackboneReport:
    """What ``check`` finds: each pathway's fill, and the problems."""

    fills: dict[str, conduit.ConduitFillResult]
    problems: tuple[Problem, ...]

    def about(self, name: str) -> list[Problem]:
        """The problems that concern a cable, pathway or space."""
        return [p for p in self.problems if name in p.refs]


def media_family(media: str, *, voice: bool = False) -> str:
    """The family a NetBox cable type's backbone limit is set by: ``"smf"``, ``"mmf"``,
    ``"copper"``, ``"copper-voice"`` or ``""`` (none, for coax and others).

    Parameters
    ----------
    media
        A NetBox cable type.
    voice
        Whether a copper cable carries voice only.

    Returns
    -------
    str
        The family, or ``""``.

    Examples
    --------
    >>> media_family("mmf-om4"), media_family("cat3", voice=True)
    ('mmf', 'copper-voice')
    """
    if media.startswith("smf"):
        return "smf"
    if media.startswith("mmf"):
        return "mmf"
    if media.startswith("cat"):
        return "copper-voice" if voice else "copper"
    return ""


def max_length_m(family: str) -> float | None:
    """The longest backbone of a media family, or None if there is no limit for it.

    Parameters
    ----------
    family
        The media family.

    Returns
    -------
    float | None
        The longest backbone, in meters, or None.
    """
    from ..data import rows

    return next((row["max_length_m"] for row in rows("backbone", "limit")
                 if row["family"] == family), None)  # fmt: skip


def check(building: BuildingBackbone) -> BackboneReport:
    """Check each cable's length, each pathway's fill, and that every space is connected,
    on diverse paths where the building asks for them.

    Parameters
    ----------
    building
        The building's backbone.

    Returns
    -------
    BackboneReport
        The report.
    """
    problems: list[Problem] = []
    names = {s.name for s in building.spaces}
    pathways = {p.name: p for p in building.pathways}
    for c in building.cables:
        missing = [n for n in (c.a, c.b) if n not in names]
        if missing:
            raise UnknownNameError(
                f"{c.name} ends at spaces not in the building: {', '.join(missing)}."
            )
        limit = max_length_m(c.family)
        if limit is not None and c.length_m > limit:
            problems.append(_problem("length", f"{c.name} is {c.length_m:g} m; a {c.family} "
                                    f"backbone runs at most {limit:g} m.", c.name))  # fmt: skip
        for end in (c.a_panel, c.b_panel):
            if end:
                try:
                    PanelId.parse(end)
                except IdentifierError as e:
                    problems.append(_problem("panel", f"{c.name}: {e}", c.name))
        unknown = [p for p in c.pathways if p not in pathways]
        if unknown:
            problems.append(_problem("pathway", f"{c.name} runs in pathways not in the "
                                    f"building: {', '.join(unknown)}.", c.name))  # fmt: skip

    fills = {}
    for p in building.pathways:
        lines = [CableLine.custom(c.od_mm, 1, label=c.name) for c in building.cables
                 if p.name in c.pathways and c.od_mm]  # fmt: skip
        if not lines:
            continue
        fill = conduit.calculate(p.conduit, p.size, lines)
        fills[p.name] = fill
        if not fill.passes:
            message = (f"{p.name} is {fmt(fill.fill_pct, 'pct')} full; NEC Chapter 9 allows "
                       f"{fmt(fill.limit_pct, 'pct')}.")  # fmt: skip
            problems.append(_problem("fill", message, p.name))

    main = building.main_space
    if main is None:
        problems.append(_problem("connect", f"{building.name} has no main cross-connect space.",
                                building.name))  # fmt: skip
    for s in building.spaces:
        if s is main:
            continue
        reaching = [c for c in building.cables if s.name in (c.a, c.b)]
        if not reaching:
            problems.append(_problem("connect", f"{s.name} has no backbone.", s.name))
            continue
        if not building.diverse:
            continue
        paths = {c.path for c in reaching if c.path}
        if len(paths) < 2:
            problems.append(_problem("diversity", f"{s.name} is reached on one path; diverse "
                                    "backbones need two.", s.name))  # fmt: skip
            continue
        by_path: dict[str, set[str]] = {}
        for c in reaching:
            by_path.setdefault(c.path, set()).update(c.pathways)
        groups = [v for k, v in by_path.items() if k]
        shared = {p for a, b in itertools.combinations(groups, 2) for p in a & b}
        if shared:
            problems.append(_problem("diversity", f"{s.name}'s paths share "
                                    f"{', '.join(sorted(shared))}.", s.name))  # fmt: skip
    return BackboneReport(fills, tuple(problems))


# --- the backbone on floor plans (#571, step 13) -----------------------------------------------

BACKBONE_SPACES = ("entrance-room", "equipment-room", "telecommunications-room",
                   "telecommunications-enclosure", "mda", "ida", "hda")  # fmt: skip
_ALIGN_MM = 100.0  # how far a riser may sit from the one below it and still stack


@dataclass
class Riser:
    """Where a riser pathway passes through a floor: its ``tag``, the point on the plan, the
    ``pathway`` (its name, the ``RiserPathway`` it is part of), and the pathway's ``conduit``
    type and metric ``size``."""

    tag: str
    x_mm: float
    y_mm: float
    pathway: str
    conduit: str = "emt"
    size: int = 103


def _level(layout, n: int) -> int:
    return layout.floor.level if layout.floor.level is not None else n


def building(
    name: str,
    layouts: "Sequence[Layout]",
    cables: Iterable[BackboneCable] = (),
    *,
    diverse: bool = False,
) -> BuildingBackbone:
    """A building's backbone from its floors' plans: a ``BackboneSpace`` for each
    telecommunications space on each floor (on the floor's ``level``, or its place in
    ``layouts`` counted from 1), a ``RiserPathway`` for each pathway the floors' risers name,
    from the lowest floor with one to the highest, and the ``cables``.

    Parameters
    ----------
    name
        The building's name.
    layouts
        The floors' ``spaces.floor.Layout``, lowest first.
    cables
        The backbone cables.
    diverse
        Whether every space needs two diverse paths.

    Returns
    -------
    BuildingBackbone
        The backbone, for ``check``.
    """
    b = BuildingBackbone(name, diverse=diverse, cables=list(cables))
    reach: dict[str, list] = {}
    for n, lay in enumerate(layouts, 1):
        level = _level(lay, n)
        b.spaces += [BackboneSpace(s.name, level, s.kind) for s in lay.spaces
                     if s.kind in BACKBONE_SPACES]  # fmt: skip
        for r in lay.risers:
            reach.setdefault(r.pathway, []).append((level, r))
    for pathway, found in reach.items():
        levels = [lv for lv, _ in found]
        first = found[0][1]
        b.pathways.append(RiserPathway(pathway, first.conduit, first.size,
                                       (min(levels), max(levels))))  # fmt: skip
    return b


def plan_check(layouts: "Sequence[Layout]") -> list[Problem]:
    """What is wrong with the risers on the floors' plans: a riser more than 100 mm from the one
    of its pathway on the floor below (``align``), a riser pathway on one floor only (``stack``,
    a warning) and a riser outside any telecommunications space (``space``, a warning).

    Parameters
    ----------
    layouts
        The floors' ``spaces.floor.Layout``, lowest first.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from math import hypot

    out: list[Problem] = []
    last: dict[str, tuple[str, Riser]] = {}
    count: dict[str, int] = {}
    for lay in layouts:
        for r in lay.risers:
            count[r.pathway] = count.get(r.pathway, 0) + 1
            if r.pathway in last:
                below_floor, below = last[r.pathway]
                gap = hypot(r.x_mm - below.x_mm, r.y_mm - below.y_mm)
                if gap > _ALIGN_MM:
                    out.append(Problem("align", f"{r.tag} on {lay.floor.name} is {fmt(gap, 'mm')} "
                                       f"off {below.tag} on {below_floor}, below it on "
                                       f"{r.pathway}.", (r.tag, below.tag)))  # fmt: skip
            last[r.pathway] = (lay.floor.name, r)
            pt = (r.x_mm, r.y_mm, r.x_mm, r.y_mm)
            if not any(s.kind in BACKBONE_SPACES and s.holds(pt) for s in lay.spaces):
                out.append(Problem("space", f"{r.tag} on {lay.floor.name} is in no "
                                   "telecommunications space.", (r.tag,), "warning"))  # fmt: skip
    for pathway, n in count.items():
        if n < 2:
            out.append(Problem("stack", f"Riser pathway {pathway} is on one floor only.",
                               (pathway,), "warning"))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Cable", "From", "Panel", "To", "Panel", "Media", "Count", "Length (m)",
                   "Pathways")  # fmt: skip


def schedule(building: BuildingBackbone) -> list[tuple]:
    """The backbone cable schedule: a row for each cable, with the columns of
    ``SCHEDULE_HEADER``.

    Parameters
    ----------
    building
        The backbone.

    Returns
    -------
    list[tuple]
        The rows.
    """
    return [(c.name, c.a, c.a_panel, c.b, c.b_panel, c.media, c.count, f"{c.length_m:g}",
             ", ".join(c.pathways)) for c in building.cables]  # fmt: skip


def schedule_csv(building: BuildingBackbone) -> str:
    """The backbone cable schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    building
        The backbone.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(building))
    return buffer.getvalue()


def schedule_table(
    building: BuildingBackbone, *, text_mm: float = 2.0, title: str = "Backbone cable schedule"
) -> "Table":
    """The backbone cable schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    building
        The backbone.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    draw.sheets.Table
        The schedule.
    """
    from ..draw.sheets import Column, Table

    cols = [Column("Cable", 16), Column("From", 16), Column("Panel", 28), Column("To", 16),
            Column("Panel", 28), Column("Media", 18), Column("Count", 14, "end"),
            Column("Length", 18, "end"), Column("Pathways", 30)]  # fmt: skip
    rows_: list[tuple[str, ...]] = [(*r[:6], str(r[6]), f"{r[7]} m", r[8])
                                    for r in schedule(building)]  # fmt: skip
    note = "Backbone lengths after ANSI/TIA-568 (data/backbone.toml; needs validation)."
    return Table(title, cols, rows_, text_mm, notes=[note])
