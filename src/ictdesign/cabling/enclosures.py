"""Enclosures of the physical channel on the floor plan (#571, step 10): fiber splice closures,
wall-mount telecommunications enclosures (TEs) and zone distribution area (ZDA) enclosures,
with their capacity checked.

An ``Enclosure`` is a placed enclosure of a type from ``data/enclosures.toml``, kept in
``spaces.floor.Layout.enclosures``. A splice closure counts its splices (from a
``cabling.splices.SplicePlan`` or a number) against its trays and its cables against its
entries. A TE or a ZDA counts the jacks of the outlets it serves (each outlet whose
``served_from`` names the enclosure or its space) against its ports, and a ZDA is held to the
most connections ``tia-942`` allows. Each is checked to sit in a space of its kind and to be
served from a space that may serve it (``spaces.floor.SERVED_BY``).

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> te = Space("telecommunications-enclosure", "TE-1", rect(0, 0, 1000, 600))
>>> lay = Layout(Floor("Level 3", rect(0, 0, 20000, 10000)), spaces=[te])
>>> lay.enclosures.append(Enclosure("TE-1", 500, 300, "te-wall-6u"))
>>> lay.outlets += [Outlet(f"3-{i:03d}", 2000 + i * 500, 2000, served_from="TE-1")
...                 for i in range(30)]
>>> used(lay, lay.enclosures[0]), capacity(lay.enclosures[0])
(60, 48)
>>> [p.kind for p in check(lay)]
['ports']
"""

import csv
import io
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ..data import rows
from ..errors import ICTDesignError
from ..problems import Problem as BaseProblem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from ..spaces.floor import Layout


__all__ = ["KINDS", "EnclosureError", "EnclosureType", "enclosure_types", "enclosure_type",
           "zda_max_connections", "Enclosure", "capacity", "used", "served_outlets", "Problem",
           "check", "SCHEDULE_HEADER", "schedule", "schedule_csv", "schedule_table"]  # fmt: skip

KINDS = ("splice-closure", "te", "zda")
_SPACE_OF = {"te": "telecommunications-enclosure", "zda": "zda"}
LETTERS = {"splice-closure": "SC", "te": "TE", "zda": "ZDA"}


class EnclosureError(ICTDesignError):
    """An enclosure type the library doesn't have."""


@dataclass(frozen=True, slots=True)
class EnclosureType:
    """An enclosure type of ``data/enclosures.toml``; a splice closure may give its outside
    ``length_mm`` and ``width_mm`` (0: not given)."""

    slug: str
    name: str
    kind: str
    mounting: str
    trays: int
    splices_per_tray: int
    ports: int
    cable_entries: int
    source: str
    length_mm: float = 0.0  # outside, a splice closure's; 0 when not given
    width_mm: float = 0.0


@cache
def _types() -> dict[str, EnclosureType]:
    return {r["slug"]: EnclosureType(r["slug"], r["name"], r["kind"], r["mounting"],
                                     int(r.get("trays", 0)), int(r.get("splices_per_tray", 0)),
                                     int(r.get("ports", 0)), int(r["cable_entries"]), r["source"],
                                     float(r.get("length_mm", 0)), float(r.get("width_mm", 0)))
            for r in rows("enclosures", "enclosure")}  # fmt: skip


def enclosure_types(kind: str = "") -> tuple[EnclosureType, ...]:
    """The enclosure types, of one ``kind`` if given.

    Parameters
    ----------
    kind
        ``splice-closure``, ``te``, ``zda`` or empty for all.

    Returns
    -------
    tuple[EnclosureType, ...]
        The types.
    """
    return tuple(t for t in _types().values() if not kind or t.kind == kind)


def enclosure_type(slug: str) -> EnclosureType:
    """An enclosure type by its slug.

    Parameters
    ----------
    slug
        The slug.

    Returns
    -------
    EnclosureType
        The type.

    Raises
    ------
    EnclosureError
        There is no such type.
    """
    try:
        return _types()[slug]
    except KeyError:
        raise EnclosureError(
            f"Unknown enclosure type {slug!r}; one of {', '.join(_types())}."
        ) from None


def zda_max_connections(rule: str = "tia-942") -> int:
    """The most connections one ZDA may hold.

    Parameters
    ----------
    rule
        The rule row.

    Returns
    -------
    int
        The connections.

    >>> zda_max_connections()
    288
    """
    for r in rows("enclosures", "rule"):
        if r["slug"] == rule:
            return int(r["zda_max_connections"])
    raise EnclosureError(f"No enclosure rule {rule!r}.")


@dataclass
class Enclosure:
    """A placed enclosure: its ``tag``, where it is, its ``type`` (a slug of
    ``enclosure_types``), the ``space`` it is in (by name; empty: the space that holds its
    point) and the space it is cabled from (``served_from``). A splice closure takes its splices
    from a ``plan`` (``cabling.splices.SplicePlan``) or as a number (``splices``), and the
    cables that enter it from the plan or as ``cables``."""

    tag: str
    x_mm: float
    y_mm: float
    type: str
    space: str = ""
    served_from: str = ""
    plan: object = None
    splices: int = 0
    cables: int = 0

    def __post_init__(self):
        enclosure_type(self.type)

    @property
    def enclosure_type(self) -> EnclosureType:
        """Its type."""
        return enclosure_type(self.type)

    @property
    def kind(self) -> str:
        """Its type's kind."""
        return self.enclosure_type.kind


def _space_of(layout, e: Enclosure):
    pt = (e.x_mm, e.y_mm, e.x_mm, e.y_mm)
    for s in layout.spaces:
        if (s.name == e.space) if e.space else s.holds(pt):
            return s
    return None


def capacity(e: Enclosure) -> int:
    """What an enclosure holds: splices for a splice closure, ports for a TE or ZDA.

    Parameters
    ----------
    e
        The enclosure.

    Returns
    -------
    int
        The capacity.
    """
    t = e.enclosure_type
    return t.trays * t.splices_per_tray if t.kind == "splice-closure" else t.ports


def served_outlets(layout: "Layout", e: Enclosure) -> list:
    """The outlets a TE or ZDA serves: those whose ``served_from`` names it or its space.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    e
        The enclosure.

    Returns
    -------
    list
        The ``cabling.horizontal.Outlet`` objects.
    """
    if e.kind == "splice-closure":
        return []
    s = _space_of(layout, e)
    names = {e.tag} | ({s.name} if s is not None else set())
    return [o for o in layout.outlets if o.served_from in names]


def used(layout: "Layout", e: Enclosure) -> int:
    """How much of an enclosure is used: splices in a splice closure, the jacks of the
    outlets it serves in a TE or ZDA.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    e
        The enclosure.

    Returns
    -------
    int
        Splices or ports used.
    """
    if e.kind == "splice-closure":
        return len(e.plan.splices) if e.plan is not None else e.splices  # type: ignore[attr-defined]
    return sum(len(o.jacks) for o in served_outlets(layout, e))


def _cables(e: Enclosure) -> int:
    if e.plan is not None:
        return len(e.plan.a) + len(e.plan.b)  # type: ignore[attr-defined]
    return e.cables


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with an enclosure: its ``kind`` (``splices``, ``entries``, ``ports``,
    ``zda``, ``space``, ``served``), a ``message`` and the enclosure's tag (``refs``)."""


def check(layout: "Layout") -> list[Problem]:
    """What is wrong with the layout's enclosures: a splice closure with more splices than its
    trays hold or more cables than its entries; a TE or ZDA serving more jacks than it has
    ports, or a ZDA past the most connections ``tia-942`` allows; a TE or ZDA outside a space of
    its kind (a warning); and one served from a space that may not serve it.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from ..spaces.floor import SERVED_BY

    out: list[Problem] = []
    for e in layout.enclosures:
        t = e.enclosure_type
        n, cap = used(layout, e), capacity(e)
        if t.kind == "splice-closure":
            if n > cap:
                out.append(Problem("splices", f"{e.tag} holds {n} splices; its {t.trays} trays "
                                   f"take {cap}.", (e.tag,)))  # fmt: skip
            if _cables(e) > t.cable_entries:
                out.append(Problem("entries", f"{e.tag} has {_cables(e)} cables; it has "
                                   f"{t.cable_entries} cable entries.", (e.tag,)))  # fmt: skip
            continue
        if n > cap:
            out.append(Problem("ports", f"{e.tag} serves {n} jacks; the {t.name} has {cap} "
                               "ports.", (e.tag,)))  # fmt: skip
        if t.kind == "zda" and n > zda_max_connections():
            out.append(Problem("zda", f"{e.tag} serves {n} connections; a ZDA holds at most "
                               f"{zda_max_connections()}.", (e.tag,)))  # fmt: skip
        s = _space_of(layout, e)
        if s is None or s.kind != _SPACE_OF[t.kind]:
            where = f"{s.name}, a {s.kind.replace('-', ' ')}" if s is not None else "no space"
            out.append(Problem("space", f"{e.tag} ({t.kind.upper()}) is in {where}.", (e.tag,),
                               "warning"))  # fmt: skip
        if e.served_from:
            src = next((x for x in layout.spaces if x.name == e.served_from), None)
            allowed = SERVED_BY[_SPACE_OF[t.kind]]
            if src is not None and src.kind not in allowed:
                out.append(Problem("served", f"{e.tag} is served from {src.name}, a "
                                   f"{src.kind.replace('-', ' ')}; a {t.kind.upper()} is served "
                                   f"from {' or '.join(k.replace('-', ' ') for k in allowed)}.",
                                   (e.tag,)))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Tag", "Type", "Kind", "Space", "Served from", "Used", "Capacity")


def schedule(layout: "Layout") -> list[tuple]:
    """The enclosure schedule: a row for each enclosure, with the columns of
    ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out = []
    for e in layout.enclosures:
        s = _space_of(layout, e)
        unit = "splices" if e.kind == "splice-closure" else "ports"
        out.append((e.tag, e.enclosure_type.name, LETTERS[e.kind], s.name if s else "",
                    e.served_from, f"{used(layout, e)}", f"{capacity(e)} {unit}"))  # fmt: skip
    return out


def schedule_csv(layout: "Layout") -> str:
    """The enclosure schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.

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
    layout: "Layout", *, text_mm: float = 2.0, title: str = "Enclosure schedule"
) -> "Table":
    """The enclosure schedule as a ``draw.sheets.Table``, to place on a sheet.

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

    cols = [Column("Tag", 16), Column("Type", 60), Column("Kind", 12), Column("Space", 24),
            Column("Served from", 24), Column("Used", 12, "end"),
            Column("Capacity", 24, "end")]  # fmt: skip
    note = ("Generic enclosure types; a ZDA holds at most 288 connections after ANSI/TIA-942 "
            "(needs validation).")  # fmt: skip
    return Table(title, cols, schedule(layout), text_mm, notes=[note])
