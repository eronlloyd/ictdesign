"""A project's own copy of the catalog parts it was designed with (#1041).

The library's catalog moves on, and a design must not move with it. ``ProjectParts`` keeps a
copy of every part a project uses, beside the catalog's row as it was when it was taken. The
project may change its own copy of a row, if it says where the new value comes from:

>>> from ictdesign.spaces.racks import device_type
>>> ours = ProjectParts("Main Street").take(device_type("server-2u"))
>>> ours = ours.override("server-2u", "weighed on site, 2027-01-02", weight_kg=30)
>>> ours["server-2u"].weight_kg, device_type("server-2u").weight_kg
(30, 27.0)
>>> for c in ours.own_changes():
...     print(c)
Server, 2U: weight_kg is 30, where the catalog gave 27

``catalog_changes`` says what the catalog has changed since, and ``update`` takes the changes of one
part in, keeping the project's own values. ``check`` has both, with what ``part_checks`` finds.
``ictdesign.serialize`` saves the parts with the project and loads them back.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, replace
from typing import Any

from ..problems import Problem
from .part_checks import check_parts
from .rack_equipment import Equipment, equipment_items
from .racks import DeviceType, RackError, device_types

__all__ = ["KeptPart", "PartChange", "ProjectParts", "catalog_parts"]

_TEXT = ("slug", "source")  # fields that are not values


def catalog_parts() -> dict[str, Equipment | DeviceType]:
    """Every part of the library's catalog that goes in a rack, by slug: its device types and its
    rack equipment.

    >>> len(catalog_parts()) == len(device_types()) + len(equipment_items())
    True
    """
    return {**device_types(), **equipment_items()}


@dataclass(frozen=True, slots=True)
class PartChange:
    """A value that is not what it was: ``field`` of the part ``slug`` was ``old`` in the catalog's
    row when the project took it, and is ``new``, in the project's copy (``own``) or in the
    catalog of today."""

    slug: str
    name: str
    field: str
    old: Any
    new: Any
    own: bool = False

    def __str__(self) -> str:
        if not (_plain(self.old) and _plain(self.new)):
            return (f"{self.name}: {self.field} is the project's own" if self.own
                    else f"{self.name}: the catalog has changed {self.field}")  # fmt: skip
        new, old = _shown(self.new), _shown(self.old)
        if self.own:
            return f"{self.name}: {self.field} is {new}, where the catalog gave {old}"
        return f"{self.name}: the catalog now gives {self.field} as {new}, and gave {old}"


@dataclass(frozen=True, slots=True)
class KeptPart:
    """One part of a project: the copy it is designed with (``part``), and the catalog's row as it
    was when it was taken (``row``), None for a part that is the project's own."""

    part: Equipment | DeviceType
    row: Equipment | DeviceType | None = None

    def __post_init__(self) -> None:
        if not self.part.slug:
            raise RackError(f"{_name(self.part)} has no slug: a project keeps its parts by slug.")
        if self.row is not None and (type(self.row) is not type(self.part)
                                     or self.row.slug != self.part.slug):  # fmt: skip
            raise RackError(f"{_name(self.part)}: its catalog row is of another part.")


@dataclass(frozen=True, slots=True)
class ProjectParts:
    """The parts of a project, by slug. Every change gives a new ``ProjectParts``; the catalog
    itself never changes."""

    name: str
    kept: tuple[KeptPart, ...] = ()

    def __post_init__(self) -> None:
        slugs = [k.part.slug for k in self.kept]
        if twice := sorted({s for s in slugs if slugs.count(s) > 1}):
            raise RackError(f"{self.name} keeps {', '.join(twice)} more than once.")

    def __getitem__(self, slug: str) -> Equipment | DeviceType:
        """The project's copy of a part."""
        return self._kept(slug).part

    def _kept(self, slug: str) -> KeptPart:
        for k in self.kept:
            if k.part.slug == slug:
                return k
        raise RackError(f"{self.name} has no part “{slug}”: it has "
                        f"{', '.join(k.part.slug for k in self.kept) or 'none'}.")  # fmt: skip

    def _with(self, new: KeptPart) -> ProjectParts:
        slug = new.part.slug
        if all(k.part.slug != slug for k in self.kept):
            return replace(self, kept=(*self.kept, new))
        return replace(self, kept=tuple(new if k.part.slug == slug else k for k in self.kept))

    def take(self, *parts: Equipment | DeviceType) -> ProjectParts:
        """With a copy of each part. One that differs from the catalog's row of its slug, such as
        ``equipment_sheets.Comparison.decided`` gives, is kept with its own values; one the
        catalog doesn't have is the project's own. A part the project has already is left as it
        is: ``override`` and ``update`` change it.

        Parameters
        ----------
        parts
            The parts, each with a slug.

        Returns
        -------
        ProjectParts
            The parts with these.
        """
        out, rows = self, catalog_parts()
        have = {k.part.slug for k in self.kept}
        for part in parts:
            if part.slug in have:
                continue
            row = rows.get(part.slug)
            out = out._with(KeptPart(part, row if type(row) is type(part) else None))
            have.add(part.slug)
        return out

    def override(self, slug: str, source: str, /, **values: Any) -> ProjectParts:
        """With some values of a part changed in the project's own copy.

        Parameters
        ----------
        slug
            The part, which the project has already.
        source
            Where the new values come from: a data sheet, a measurement, a person's decision.
        values
            The values by field, as ``weight_kg=30``.

        Returns
        -------
        ProjectParts
            The parts with the change, its source beside the one the part had.

        Raises
        ------
        RackError
            There is no source or no value, or the part has no such field.
        """
        kept = self._kept(slug)
        name = _name(kept.part)
        known = [f.name for f in fields(kept.part) if f.name not in _TEXT]
        if strange := [v for v in values if v not in known]:
            raise RackError(f"{name} has no {strange[0]} to change: use {', '.join(known)}.")
        if not values or not source.strip():
            raise RackError(f"{name}: give the values to change and where they come from.")
        said = f"{', '.join(values)}: {source.strip()}"
        before = kept.part.source.strip()
        part = replace(kept.part, **values,
                       source=f"{before.rstrip('.')}. {said}" if before else said)  # fmt: skip
        return self._with(replace(kept, part=part))

    def own_changes(self) -> list[PartChange]:
        """The values the project has changed in its own copies."""
        return [PartChange(k.part.slug, _name(k.part), f, old, new, own=True)
                for k in self.kept if k.row is not None
                for f, old, new in _differences(k.row, k.part)]  # fmt: skip

    def catalog_changes(
        self, catalog: Mapping[str, Equipment | DeviceType] | None = None
    ) -> list[PartChange]:
        """The values the catalog has changed since the project took its parts.

        Parameters
        ----------
        catalog
            The catalog of today by slug, ``catalog_parts()`` if not given.

        Returns
        -------
        list[PartChange]
            The changes, part by part. A row the catalog no longer has is in ``check``.
        """
        rows = catalog_parts() if catalog is None else catalog
        return [PartChange(k.part.slug, _name(k.part), f, old, new)
                for k in self.kept if k.row is not None
                and type(rows.get(k.part.slug)) is type(k.row)
                for f, old, new in _differences(k.row, rows[k.part.slug])]  # fmt: skip

    def update(
        self, slug: str, catalog: Mapping[str, Equipment | DeviceType] | None = None
    ) -> ProjectParts:
        """With the catalog's row of today for one part, keeping the values that the project has
        changed itself, and their sources.

        Parameters
        ----------
        slug
            The part.
        catalog
            The catalog of today by slug, ``catalog_parts()`` if not given.

        Returns
        -------
        ProjectParts
            The parts with the new row.

        Raises
        ------
        RackError
            The part is the project's own, or the catalog no longer has it.
        """
        kept = self._kept(slug)
        rows = catalog_parts() if catalog is None else catalog
        row = rows.get(slug)
        if kept.row is None or row is None or type(row) is not type(kept.row):
            raise RackError(f"{_name(kept.part)} is not in the catalog: there is no row to take.")
        own = {f: new for f, _, new in _differences(kept.row, kept.part)}
        if own:
            # What the project added to the old row's source goes after the new row's.
            was, now = kept.row.source.strip().rstrip("."), kept.part.source
            said = now.removeprefix(was).lstrip(". ") if now.startswith(was) else now
            own["source"] = f"{row.source.strip().rstrip('.')}. {said}"
        return self._with(KeptPart(replace(row, **own), row))

    def check(
        self,
        catalog: Mapping[str, Equipment | DeviceType] | None = None,
        *,
        used: Iterable[Equipment | DeviceType] = (),
    ) -> list[Problem]:
        """What a person has to look at in the project's parts.

        Parameters
        ----------
        catalog
            The catalog of today by slug, ``catalog_parts()`` if not given.
        used
            The parts that the project's racks hold, to compare with these.

        Returns
        -------
        list[Problem]
            What ``part_checks.check_parts`` finds; a value changed with no source of its own
            (``source``); and as warnings, a row that the catalog has changed or dropped since
            (``catalog``), and a part in a rack that is not as the project has it (``used``).
        """
        rows = catalog_parts() if catalog is None else catalog
        out = check_parts(k.part for k in self.kept)
        for k in self.kept:
            name, ref = _name(k.part), (k.part.slug,)
            if k.row is None:
                continue
            own = [f for f, _, _ in _differences(k.row, k.part)]
            if own and k.part.source == k.row.source:
                out.append(Problem("source", f"{name} has its own {', '.join(own)} and the "
                                   "catalog's source: say where the values come from.",
                                   ref))  # fmt: skip
            if type(rows.get(k.part.slug)) is not type(k.row):
                out.append(Problem("catalog", f"{name} is no longer in the catalog: the project "
                                   "keeps its copy.", ref, "warning"))  # fmt: skip
        out += [Problem("catalog", f"{c}. The project keeps its copy.", (c.slug,), "warning")
                for c in self.catalog_changes(rows)]  # fmt: skip
        have = {k.part.slug: k.part for k in self.kept}
        seen = set()
        for part in used:
            if part.slug in seen or have.get(part.slug) == part:
                continue
            seen.add(part.slug)
            why = ("is not as the project has it" if part.slug in have
                   else "is in a rack and not among the project's parts")  # fmt: skip
            out.append(Problem("used", f"{_name(part)} {why}.", (part.slug,), "warning"))
        return out


def _name(part: Equipment | DeviceType) -> str:
    return part.model if isinstance(part, DeviceType) else part.name


def _plain(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float))


def _shown(value: Any) -> str:
    if value is None:
        return "nothing"
    return f"{value:.10g}" if type(value) in (int, float) else str(value) or "nothing"


def _differences(
    a: Equipment | DeviceType, b: Equipment | DeviceType
) -> list[tuple[str, Any, Any]]:
    """The values that differ between two records of a part: the field, and both."""
    return [(f.name, getattr(a, f.name), getattr(b, f.name)) for f in fields(a)
            if f.name not in _TEXT and getattr(a, f.name) != getattr(b, f.name)]  # fmt: skip
