"""Entrance facilities on the floor plan (#571, step 9): the conduits that bring access
providers' and campus cables into the building, the cables in them, their primary protectors and
the demarcation point, checked.

An ``EntranceConduit`` runs from the point of entrance at the building wall (its first point)
to the entrance room. An ``EntranceCable`` names the conduit it is in and the protector or
demarcation point it ends at. A ``Protector`` is the primary protector block where a cable with
metal in it (copper, coax, conductive fiber) ends, and a ``Demarc`` is where a provider's network
ends and the owner's begins. They are kept in ``spaces.floor.Layout.entrance``.

``check`` holds them to ``data/entrance.toml``: enough entrance conduits of the least size and a
spare, each within its fill, a metallic cable ending at a protector, an unlisted outside plant
cable ending within 15 m of the point of entrance, a demarcation point for every provider, and
each protector bonded to a busbar of ``spaces.bonding``.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> er = Space("entrance-room", "ER-1", rect(0, 0, 4000, 4000))
>>> lay = Layout(Floor("Level 1", rect(0, 0, 20000, 10000)), spaces=[er])
>>> lay.entrance += [
...     EntranceConduit("EC-1", ((0, 1000), (2000, 1000)), provider="Telco"),
...     EntranceConduit("EC-2", ((0, 1500), (2000, 1500)), spare=True),
...     EntranceCable("OSP-1", "Telco", "copper", "EC-1", od_mm=30, end="PR-1"),
...     Protector("PR-1", 2500, 1000, "Telco", pairs=100),
...     Demarc("DM-1", 2500, 2000, "Telco"),
... ]
>>> [p.kind for p in check(lay)]
['bond']
"""

import itertools
from dataclasses import dataclass
from functools import cache
from math import hypot
from typing import TYPE_CHECKING

from ..data import rows
from ..errors import ICTDesignError
from ..precision import fmt
from ..problems import Problem as BaseProblem
from ..schedules import csv_text

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from ..pathways.conduit import ConduitFillResult
    from .floor import Layout


__all__ = ["EntranceError", "Rules", "rules", "Media", "media", "media_kinds",
           "EntranceConduit", "EntranceCable", "Protector", "Demarc", "inside_length_m",
           "conduit_fill", "Problem", "check", "SCHEDULE_HEADER", "schedule", "schedule_csv",
           "schedule_table"]  # fmt: skip

_ENTRANCE_SPACES = ("entrance-room", "equipment-room", "telecommunications-room", "mda")


class EntranceError(ICTDesignError):
    """An entrance item the library can't take."""


@dataclass(frozen=True, slots=True)
class Rules:
    """The numbers ``check`` uses (``data/entrance.toml``)."""

    slug: str
    min_conduits: int
    min_size: int
    spare_conduits: int
    unlisted_max_m: float
    protector_bond_max_m: float
    source: str


@dataclass(frozen=True, slots=True)
class Media:
    """A kind of entrance cable and whether it has metal that needs a primary protector."""

    slug: str
    name: str
    metallic: bool
    source: str


@cache
def rules(slug: str = "tia-569") -> Rules:
    """The entrance rules of ``data/entrance.toml``.

    Parameters
    ----------
    slug
        The rule row.

    Returns
    -------
    Rules
        The rules.

    >>> rules().unlisted_max_m
    15.0
    """
    for r in rows("entrance", "rule"):
        if r["slug"] == slug:
            return Rules(r["slug"], int(r["min_conduits"]), int(r["min_size"]),
                         int(r["spare_conduits"]), float(r["unlisted_max_m"]),
                         float(r["protector_bond_max_m"]), r["source"])  # fmt: skip
    raise EntranceError(f"No entrance rules {slug!r}.")


@cache
def _media() -> dict[str, Media]:
    return {r["slug"]: Media(r["slug"], r["name"], bool(r["metallic"]), r["source"])
            for r in rows("entrance", "media")}  # fmt: skip


def media_kinds() -> tuple[Media, ...]:
    """Every kind of entrance cable.

    Returns
    -------
    tuple[Media, ...]
        The kinds.
    """
    return tuple(_media().values())


def media(slug: str) -> Media:
    """A kind of entrance cable by its slug.

    Parameters
    ----------
    slug
        ``copper``, ``coax``, ``fiber`` or ``fiber-conductive``.

    Returns
    -------
    Media
        The kind.

    Raises
    ------
    EntranceError
        There is no such kind.
    """
    try:
        return _media()[slug]
    except KeyError:
        raise EntranceError(
            f"Unknown entrance media {slug!r}; one of {', '.join(_media())}."
        ) from None


@dataclass
class EntranceConduit:
    """An entrance conduit: its ``tag``, its path on the plan from the point of entrance (the
    first point, at the building wall) to the entrance room, its trade ``size`` (metric
    designator) and ``conduit`` type (a ``pathways.conduit`` slug), the ``provider`` it is for
    (empty: shared or campus) and whether it is kept ``spare``."""

    tag: str
    points: tuple[tuple[float, float], ...]
    size: int = 103
    conduit: str = "pvc40"
    provider: str = ""
    spare: bool = False

    def __post_init__(self):
        if len(self.points) < 2:
            raise EntranceError(f"{self.tag}: a conduit runs between two points or more.")

    @property
    def length_m(self) -> float:
        """Its length on the plan, in m."""
        return round(sum(hypot(b[0] - a[0], b[1] - a[1])
                         for a, b in itertools.pairwise(self.points)) / 1000, 1)  # fmt: skip


@dataclass
class EntranceCable:
    """A cable entering the building: its ``tag``, ``provider``, ``media`` (a slug of
    ``media_kinds``), the entrance ``conduit`` it is in (a tag), its outside diameter, the
    protector or demarcation point it ends at (``end``, a tag), whether it is a ``listed``
    premises cable, and its pair count (copper)."""

    tag: str
    provider: str
    media: str
    conduit: str
    od_mm: float = 20.0
    end: str = ""
    listed: bool = False
    pairs: int = 0

    def __post_init__(self):
        media(self.media)


@dataclass
class Protector:
    """A primary protector block where metallic entrance cables end: its ``tag``, where it is,
    its ``provider`` and the ``pairs`` it can take."""

    tag: str
    x_mm: float
    y_mm: float
    provider: str = ""
    pairs: int = 25


@dataclass
class Demarc:
    """The demarcation point of a ``provider``: where its network ends and the owner's begins."""

    tag: str
    x_mm: float
    y_mm: float
    provider: str = ""


def _items(layout, kind):
    return [x for x in layout.entrance if isinstance(x, kind)]


def _end_point(layout, tag: str) -> tuple[float, float] | None:
    for x in layout.entrance:
        if isinstance(x, (Protector, Demarc)) and x.tag == tag:
            return x.x_mm, x.y_mm
    return None


def inside_length_m(layout: "Layout", cable: EntranceCable) -> float:
    """How far a cable runs inside the building: along its conduit from the point of entrance,
    then straight to the protector or demarcation point it ends at.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    cable
        The cable.

    Returns
    -------
    float
        The length, in m, to 0.1 m.
    """
    c = next((c for c in _items(layout, EntranceConduit) if c.tag == cable.conduit), None)
    if c is None:
        return 0.0
    total = c.length_m * 1000
    end = _end_point(layout, cable.end)
    if end is not None:
        lx, ly = c.points[-1]
        total += hypot(end[0] - lx, end[1] - ly)
    return round(total / 1000, 1)


def conduit_fill(layout: "Layout", c: EntranceConduit) -> "ConduitFillResult | None":
    """The fill of an entrance conduit with the cables in it, from ``pathways.conduit``; None
    when it holds none.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    c
        The conduit.

    Returns
    -------
    pathways.conduit.ConduitFillResult or None
        The fill.
    """
    from ..cabling.cables import CableLine
    from ..pathways.conduit import calculate

    lines = [CableLine.custom(k.od_mm, 1, label=k.tag) for k in _items(layout, EntranceCable)
             if k.conduit == c.tag]  # fmt: skip
    return calculate(c.conduit, c.size, lines) if lines else None


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong at the entrance: its ``kind`` (``count``, ``size``, ``spare``, ``fill``,
    ``conduit``, ``protector``, ``listed``, ``demarc``, ``bond``), a ``message`` and the tags it
    concerns (``refs``)."""


def check(layout: "Layout", rule: str = "tia-569") -> list[Problem]:
    """What is wrong with the layout's entrance facilities: fewer entrance conduits than the
    rules ask, or smaller, or none kept spare (warnings); a conduit past its fill; a cable in a
    conduit the plan doesn't have; a metallic cable that ends at no protector, or a protector
    with more pairs than it takes; an unlisted outside plant cable that runs too far inside; a
    provider with no demarcation point, or one outside the entrance, equipment or
    telecommunications rooms (a warning); a protector with no bond to a busbar (``spaces.bonding``),
    or a bond longer than the rules like (a warning).

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    rule
        The rule row of ``data/entrance.toml``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    r = rules(rule)
    out: list[Problem] = []
    conduits = _items(layout, EntranceConduit)
    cables = _items(layout, EntranceCable)
    protectors = {p.tag: p for p in _items(layout, Protector)}
    demarcs = _items(layout, Demarc)
    if conduits and len(conduits) < r.min_conduits:
        out.append(
            Problem(
                "count",
                f"{len(conduits)} entrance conduit"
                f"{'s' if len(conduits) > 1 else ''}; the rules ask for at least "
                f"{r.min_conduits}.",
                tuple(c.tag for c in conduits),
                "warning",
            )
        )
    for c in conduits:
        if c.size < r.min_size:
            out.append(
                Problem(
                    "size",
                    f"Entrance conduit {c.tag} is trade size {c.size}; the "
                    f"rules ask for {r.min_size} or larger.",
                    (c.tag,),
                    "warning",
                )
            )
        fill = conduit_fill(layout, c)
        if fill is not None and not fill.passes:
            out.append(Problem("fill", f"Entrance conduit {c.tag} is {fmt(fill.fill_pct, 'pct')} "
                               f"full; the most is "
                               f"{fmt(fill.limit_pct, 'pct')}.", (c.tag,)))  # fmt: skip
    used = {k.conduit for k in cables}
    spare = [c for c in conduits if c.spare and c.tag not in used]
    if conduits and len(spare) < r.spare_conduits:
        out.append(Problem("spare", f"{len(spare)} spare entrance conduit"
                           f"{'s' if len(spare) != 1 else ''}; keep at least "
                           f"{r.spare_conduits} empty.", tuple(c.tag for c in conduits),
                           "warning"))  # fmt: skip
    tags = {c.tag for c in conduits}
    pairs: dict[str, int] = {}
    for k in cables:
        if k.conduit not in tags:
            out.append(Problem("conduit", f"{k.tag} is in {k.conduit or 'no conduit'}, which "
                               "isn't an entrance conduit of the plan.", (k.tag,)))  # fmt: skip
        if media(k.media).metallic and k.end not in protectors:
            out.append(Problem("protector", f"{k.tag} ({media(k.media).name.lower()}) ends at "
                               f"{k.end or 'nothing'}, not at a primary protector.",
                               (k.tag,)))  # fmt: skip
        if k.end in protectors:
            pairs[k.end] = pairs.get(k.end, 0) + k.pairs
        length = inside_length_m(layout, k)
        if not k.listed and length > r.unlisted_max_m:
            out.append(Problem("listed", f"{k.tag} runs {length:g} m inside the building "
                               f"unlisted; end it or change to listed cable within "
                               f"{r.unlisted_max_m:g} m of the point of entrance.",
                               (k.tag,)))  # fmt: skip
    for tag, n in pairs.items():
        if n > protectors[tag].pairs:
            out.append(Problem("protector", f"Protector {tag} takes {protectors[tag].pairs} "
                               f"pairs; {n} end on it.", (tag,)))  # fmt: skip
    providers = sorted({k.provider for k in cables if k.provider})
    have = {d.provider for d in demarcs}
    for p in providers:
        if p not in have:
            out.append(Problem("demarc", f"{p} has no demarcation point.",
                               tuple(k.tag for k in cables if k.provider == p)))  # fmt: skip
    for d in demarcs:
        pt = (d.x_mm, d.y_mm, d.x_mm, d.y_mm)
        if not any(s.kind in _ENTRANCE_SPACES and s.holds(pt) for s in layout.spaces):
            out.append(Problem("demarc", f"Demarcation point {d.tag} is in no entrance, equipment "
                               "or telecommunications room.", (d.tag,), "warning"))  # fmt: skip
    from .bonding import bond_length_m, bonds

    to = {b.to: b for b in bonds(layout)}
    for tag in protectors:
        b = to.get(tag)
        if b is None:
            out.append(Problem("bond", f"Protector {tag} has no bond to a busbar.", (tag,)))
        elif bond_length_m(layout, b) > r.protector_bond_max_m:
            out.append(
                Problem(
                    "bond",
                    f"Protector {tag}'s bond {b.tag} is "
                    f"{bond_length_m(layout, b):g} m; keep it under "
                    f"{r.protector_bond_max_m:g} m.",
                    (tag, b.tag),
                    "warning",
                )
            )
    return out


SCHEDULE_HEADER = ("Tag", "Item", "Provider", "Detail", "Inside (m)", "Ends at")


def schedule(layout: "Layout") -> list[tuple]:
    """The entrance schedule: a row for each conduit, cable, protector and demarcation point,
    with the columns of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out: list[tuple] = []
    for c in _items(layout, EntranceConduit):
        fill = conduit_fill(layout, c)
        detail = f"{c.size} {c.conduit}" + (f", {fmt(fill.fill_pct, 'pct')} full" if fill else
                                            ", spare" if c.spare else ", empty")  # fmt: skip
        out.append((c.tag, "Entrance conduit", c.provider, detail, f"{c.length_m:g}", ""))
    for k in _items(layout, EntranceCable):
        detail = f"{media(k.media).name}" + (f", {k.pairs} pairs" if k.pairs else "") + (
            ", listed" if k.listed else ", unlisted OSP")  # fmt: skip
        out.append((k.tag, f"Cable in {k.conduit}", k.provider, detail,
                    f"{inside_length_m(layout, k):g}", k.end))  # fmt: skip
    for p in _items(layout, Protector):
        out.append((p.tag, "Primary protector", p.provider, f"{p.pairs} pairs", "", ""))
    for d in _items(layout, Demarc):
        out.append((d.tag, "Demarcation point", d.provider, "", "", ""))
    return out


def schedule_csv(layout: "Layout") -> str:
    """The entrance schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    from .keys import item_key

    order = (EntranceConduit, EntranceCable, Protector, Demarc)  # as in schedule
    parts = [it for kind in order for it in _items(layout, kind)]
    return csv_text(SCHEDULE_HEADER, schedule(layout), map(item_key, parts))


def schedule_table(
    layout: "Layout", *, text_mm: float = 2.0, title: str = "Entrance schedule"
) -> "Table":
    """The entrance schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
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

    cols = [Column("Tag", 16), Column("Item", 32), Column("Provider", 22), Column("Detail", 60),
            Column("Inside", 18, "end"), Column("Ends at", 16)]  # fmt: skip
    rows_ = [(*r[:4], f"{r[4]} m" if r[4] else "", r[5]) for r in schedule(layout)]
    note = ("Entrance conduits after ANSI/TIA-569; protectors and the unlisted cable limit after "
            "NFPA 70 Articles 770, 800 and 820 (needs validation).")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[note])
