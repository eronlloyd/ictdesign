"""What the rooms of a building are for: offices, shops, apartments, corridors and the rest, with
the areas each takes on every floor and for every tenant.

``spaces.floor.SPACE_KINDS`` names the spaces that cabling standards name. A commercial or
mixed-use building is mostly other rooms, and a designer needs to know which is which before
anything is placed. A ``Space`` can say so in two fields: its ``use``, one of
``data/room_uses.toml``, and its ``tenant``, the suite, shop or apartment it is part of.

``guess`` finds the use in a room's name, as ``ifc.site`` does with an architect's model:

>>> [guess(n).slug for n in ("Office 201", "Retail Storage", "Elevator Lobby", "TR-2")]
['office', 'storage', 'lobby', 'telecom-room']
>>> guess("Room 118") is None
True

``areas`` adds the rooms up, over one floor or a whole building:

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> ground = Layout(Floor("Level 1", rect(0, 0, 20000, 10000), level=1), [
...     Space("work-area", "Shop 1", rect(0, 0, 12000, 10000), use="retail", tenant="Bakery"),
...     Space("other", "Lobby", rect(12000, 0, 8000, 10000), use="lobby")])
>>> [(a.floor, a.name, a.rooms, a.area_m2) for a in areas(ground)]
[('Level 1', 'Shop', 1, 120.0), ('Level 1', 'Lobby or reception', 1, 80.0)]
>>> [(a.name, a.area_m2) for a in areas(ground, by="tenant")]
[('Bakery', 120.0), ('No tenant', 80.0)]

``spaces.floor.floor_plan(layout, spaces_by="use")`` draws a floor in the colors of its uses, and
``spaces_by="tenant"`` in one color for each tenant.

A guess is only that. Give a room its use yourself where the name misleads: set ``space.use``, or
pass ``uses=`` when the model is read. ``unknown`` lists the rooms that still have none.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Literal

from .._frozen import read_only
from ..data import by_slug
from ..errors import ICTDesignError

if TYPE_CHECKING:  # typed here only: floor imports nothing from this module
    from ..draw.sheets import Table
    from .floor import Layout, Space

__all__ = ["By", "Group", "Use", "UseError", "groups", "uses", "use", "guess", "use_of",
           "unknown", "Area", "areas", "SCHEDULE_HEADER", "schedule", "schedule_csv",
           "schedule_table"]  # fmt: skip

By = Literal["use", "group", "tenant"]
"""What ``areas`` adds rooms up by."""
_NO_USE = "Use not known"
_NO_TENANT = "No tenant"


class UseError(ICTDesignError):
    """A room use the library doesn't know, or a way of adding up it can't use."""


@dataclass(frozen=True, slots=True)
class Group:
    """A family of uses, such as *Workplace*, and its ``color`` on a plan."""

    slug: str
    name: str
    color: str
    source: str


@dataclass(frozen=True, slots=True)
class Use:
    """What a room is for: its ``group``, the space ``kind`` a room of this use is
    (``spaces.floor.SPACE_KINDS``), the ``kinds`` that mean this use by themselves, and the
    ``words`` that name it, looked for in the ``order`` given."""

    slug: str
    name: str
    group: str
    kind: str
    kinds: tuple[str, ...]
    words: tuple[str, ...]
    order: int
    source: str


@cache
@read_only
def groups() -> dict[str, Group]:
    """The groups of ``data/room_uses.toml``, by slug.

    Returns
    -------
    dict[str, Group]
        The groups, in the order a schedule lists them.
    """
    return {k: Group(**r) for k, r in by_slug("room_uses", "group").items()}


@cache
@read_only
def uses() -> dict[str, Use]:
    """The uses of ``data/room_uses.toml``, by slug.

    Returns
    -------
    dict[str, Use]
        The uses.
    """
    return {k: Use(**{**r, "kinds": tuple(r["kinds"]), "words": tuple(r["words"])})
            for k, r in by_slug("room_uses", "use").items()}  # fmt: skip


def use(slug: str) -> Use:
    """The use with this slug.

    Parameters
    ----------
    slug
        A slug of ``data/room_uses.toml``.

    Returns
    -------
    Use
        The use.

    Raises
    ------
    UseError
        There is no such use.

    >>> use("retail").kind
    'work-area'
    """
    try:
        return uses()[slug]
    except KeyError:
        raise UseError(f"Unknown room use “{slug}”; one of {', '.join(uses())}.") from None


@cache
def _patterns() -> tuple[tuple[re.Pattern[str], Use], ...]:
    def pattern(word: str) -> str:
        text = r"[\s_-]*".join(re.escape(w) for w in re.split(r"[\s-]+", word.rstrip("*")))
        return rf"(?<![^\W\d_]){text}" + (r"\w*" if word.endswith("*") else
                                          r"s?(?:\d+[A-Za-z]?)?(?![^\W_])")  # fmt: skip

    return tuple((re.compile(pattern(w), re.IGNORECASE), u) for u in uses().values()
                 for w in u.words)  # fmt: skip


def guess(*names: str) -> Use | None:
    """The use a room's names say it has. The words are those of ``data/room_uses.toml``, which
    says how one is chosen when several fit.

    Parameters
    ----------
    names
        The room's names, such as an IFC space's name and long name.

    Returns
    -------
    Use or None
        The use, or None when no word fits.

    >>> guess("104", "Training Room").slug, guess("B-12", "Trash").slug
    ('meeting', 'back-of-house')
    """
    text = " ".join(n for n in names if n)
    found = [(-u.order, m.end(), m.end() - m.start(), u)
             for p, u in _patterns() for m in p.finditer(text)]  # fmt: skip
    return max(found, key=lambda f: f[:3])[3] if found else None


@cache
def _by_kind() -> dict[str, Use]:
    return {k: u for u in uses().values() for k in u.kinds}


def use_of(space: Space) -> Use | None:
    """A space's use: the one it gives, else the one its kind means (a telecommunications room's
    use is *Telecom room*). The name is not looked at: see ``guess``.

    Parameters
    ----------
    space
        A ``spaces.floor.Space``.

    Returns
    -------
    Use or None
        The use; None for a work area or other space that gives none.
    """
    return use(space.use) if space.use else _by_kind().get(space.kind)


def _rooms(layout: Layout) -> list[Space]:
    """The spaces with none inside them, so no area is counted twice."""
    outer = {id(s.parent) for s in layout.spaces if s.parent is not None}
    return [s for s in layout.spaces if id(s) not in outer]


def _listed(layouts: Layout | Iterable[Layout]) -> list[Layout]:
    from .floor import Layout

    return [layouts] if isinstance(layouts, Layout) else list(layouts)


def unknown(layouts: Layout | Iterable[Layout]) -> list[tuple[str, str]]:
    """The rooms whose use isn't known, for someone to say.

    Parameters
    ----------
    layouts
        One floor, or a building's floors.

    Returns
    -------
    list[tuple[str, str]]
        Each room's floor and name.
    """
    return [(lay.floor.name, s.name) for lay in _listed(layouts) for s in _rooms(lay)
            if use_of(s) is None]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Area:
    """Rooms added up: the ``floor`` they are on, the ``name`` of their use, group or tenant, how
    many ``rooms`` and their net ``area_m2``. ``slug`` is the use's or group's, else empty."""

    floor: str
    name: str
    rooms: int
    area_m2: float
    slug: str = ""


def _line(s: Space, by: By) -> tuple[str, str, int]:
    """The slug and name of the line a room is counted on, and the line's place in the list."""
    if by == "tenant":
        return "", s.tenant or _NO_TENANT, 0 if s.tenant else 1
    u = use_of(s)
    if u is None:
        return "", _NO_USE, len(uses())
    if by == "group":
        g = groups()[u.group]
        return g.slug, g.name, list(groups()).index(g.slug)
    return u.slug, u.name, list(uses()).index(u.slug)


def areas(layouts: Layout | Iterable[Layout], *, by: By = "use") -> list[Area]:
    """The net area of each use, group of uses or tenant on each floor. A space with others
    inside it is left out, since they are counted.

    Parameters
    ----------
    layouts
        One floor, or a building's floors in the order to list them.
    by
        ``use``, ``group`` or ``tenant``.

    Returns
    -------
    list[Area]
        The areas, floor by floor: uses and groups in the order of ``data/room_uses.toml``,
        tenants by name.

    Raises
    ------
    UseError
        ``by`` is none of these, or a space gives a use that doesn't exist.
    """
    if by not in ("use", "group", "tenant"):
        raise UseError(f"Areas are added up by use, group or tenant, not “{by}”.")
    out = []
    for lay in _listed(layouts):
        lines: dict[tuple[int, str, str], list[float]] = {}
        for s in _rooms(lay):
            slug, name, place = _line(s, by)
            lines.setdefault((place, name, slug), []).append(s.area_m2)
        out += [Area(lay.floor.name, name, len(v), round(sum(v), 1), slug)
                for (_, name, slug), v in sorted(lines.items())]  # fmt: skip
    return out


SCHEDULE_HEADER = ("Floor", "Use", "Rooms", "Area (m²)")
_HEADS = {"use": "Use", "group": "Group", "tenant": "Tenant"}


def schedule(layouts: Layout | Iterable[Layout], *, by: By = "use") -> list[tuple]:
    """The area schedule: a row for each line of ``areas``, then the building's total. The
    columns are those of ``SCHEDULE_HEADER``, the second named for ``by``.

    Parameters
    ----------
    layouts
        One floor, or a building's floors.
    by
        ``use``, ``group`` or ``tenant``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    found = areas(layouts, by=by)
    rows = [(a.floor, a.name, f"{a.rooms}", f"{a.area_m2:g}") for a in found]
    total = round(sum(a.area_m2 for a in found), 1)
    return [*rows, ("Total", "", f"{sum(a.rooms for a in found)}", f"{total:g}")]


def schedule_csv(layouts: Layout | Iterable[Layout], *, by: By = "use") -> str:
    """The area schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layouts
        One floor, or a building's floors.
    by
        ``use``, ``group`` or ``tenant``.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    rows = schedule(layouts, by=by)
    writer.writerow((SCHEDULE_HEADER[0], _HEADS[by], *SCHEDULE_HEADER[2:]))
    writer.writerows(rows)
    return buffer.getvalue()


def schedule_table(layouts: Layout | Iterable[Layout], *, by: By = "use", text_mm: float = 2.0,
                   title: str = "Areas") -> Table:  # fmt: skip
    """The area schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layouts
        One floor, or a building's floors.
    by
        ``use``, ``group`` or ``tenant``.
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

    rows = schedule(layouts, by=by)
    cols = [Column(SCHEDULE_HEADER[0], 24), Column(_HEADS[by], 48),
            Column(SCHEDULE_HEADER[2], 16, "end"),
            Column(SCHEDULE_HEADER[3], 22, "end")]  # fmt: skip
    note = "Net areas, to the inside of each room as the model draws it."
    return Table(title, cols, rows, text_mm, notes=[note])
