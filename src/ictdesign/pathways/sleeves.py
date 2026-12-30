"""Sleeves and firestop devices as parts: what goes in the hole a cable takes through a wall or a
floor, how many a count of cables needs, and what to order (#1163).

``pathways.drops.Sleeve`` is the opening on the plan. Give it a ``product`` and it is a part as
well, counted in the bill of materials and modeled in 3D and IFC: a length of conduit with a bushing
on each end (``conduit:emt-103``), or a firestop device that is opened to add a cable, such as
``sti-ez-path-44``, one or several side by side behind one plate (``ways``).

``choose`` says how many a count of cables takes. A device holds what its maker's table says, and a
conduit what its fill limit lets it:

>>> from ictdesign.cabling.cables import CableLine
>>> cat6a = CableLine.custom(7.5, 260, label="Cat 6A")
>>> choice = choose("sti-ez-path-44", [cat6a])
>>> choice.ways, choice.each_holds, choice.openings_mm
(3, (90,), ((309.0, 118.0),))
>>> choose("conduit:emt-103", [cat6a]).ways
4

With spare ways for the cables to come, in plates the maker sells:

>>> more = choose("sti-ez-path-44", [cat6a], spare_ways=3)
>>> more.ways, more.spare_ways, [p.part_number for p in more.plates]
(6, 3, ['EZP544W', 'EZP144W'])

``place`` stands them in a row where a tray or a line of J-hooks stops at a wall, each a
``Sleeve`` to add to a layout's ``pathway_items``.

The devices are in ``data/sleeves.toml``, facts from their makers' public documents that need
validation. A device goes in a rated wall only as its listed system shows it, and
``pathways.firestop`` gives the category that system has to be in.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING

from ..cabling.cables import CableLine
from ..data import rows
from ..errors import ICTDesignError
from ..parts.assembly import AssemblyType, Line, PartType
from ..precision import EPS, fmt, round_down, round_up
from .components import product as conduit_product
from .conduit import fill_limit

if TYPE_CHECKING:
    from ..draw import Drawing
    from .drops import Sleeve

__all__ = ["Choice", "Device", "Plate", "SleeveError", "assembly", "choose", "cover_mm",
           "device", "devices", "holds", "length_mm", "openings_drawing", "plate_of", "plates",
           "place", "problems"]  # fmt: skip

PAST_MM = 75.0  # how far a conduit sleeve stands out of each face, usual practice
_BETWEEN_MM = 50.0  # the least room between two sleeves' openings, usual practice
MARGIN_MM = 38.0  # how far a plate whose size isn't published is taken to go past its devices
KINDS = ("wall", "floor")


class SleeveError(ICTDesignError):
    """A sleeve or a device the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class Device:
    """A firestop device: its size outside and the way through it (width and height), its length,
    the ``area_mm2`` its maker gives for cables, the thickest barrier it goes through with no
    extension (``most_barrier_mm``, None when not published) and how many cables of each diameter it
    holds (``counts``: diameter and cables, empty when not published)."""

    slug: str
    name: str
    part_number: str
    round: bool
    outer_mm: tuple[float, float]
    inner_mm: tuple[float, float]
    length_mm: float
    area_mm2: float
    counts: tuple[tuple[float, int], ...] = ()
    most_barrier_mm: float | None = None
    flange_mm: float | None = None
    weight_kg: float | None = None
    source: str = ""


@dataclass(frozen=True, slots=True)
class Plate:
    """What holds ``ways`` devices side by side, and the opening they need: its width and height, or
    its diameter twice when it is ``round``. ``size_mm`` is the plate's own, None when not
    published."""

    name: str
    device: str
    ways: int
    part_number: str
    opening_mm: tuple[float, float]
    round: bool = False
    size_mm: tuple[float, float] | None = None
    source: str = ""


@cache
def _devices() -> dict[str, Device]:
    out = {}
    for r in rows("sleeves", "device"):
        two = [(float(v[0]), float(v[-1])) for v in (r["outer_mm"], r["inner_mm"])]
        ring = r["shape"] == "round"
        area = r.get("area_mm2") or math.pi / 4 * two[1][0] ** 2
        counts = zip(r.get("od_mm", ()), r.get("cables", ()), strict=True)
        out[r["slug"]] = Device(
            r["slug"], r["name"], r["part_number"], ring, two[0], two[1], float(r["length_mm"]),
            round(float(area), 1), tuple((float(d), int(n)) for d, n in counts),
            r.get("most_barrier_mm"), r.get("flange_mm"), r.get("weight_kg"),
            r["source"])  # fmt: skip
    return out


def devices() -> tuple[Device, ...]:
    """The firestop devices of ``data/sleeves.toml``.

    Returns
    -------
    tuple[Device, ...]
        The devices.
    """
    return tuple(_devices().values())


def device(slug: str) -> Device:
    """A firestop device.

    Parameters
    ----------
    slug
        Its slug.

    Returns
    -------
    Device
        The device.

    Raises
    ------
    SleeveError
        There is none so named.
    """
    found = _devices().get(slug)
    if found is None:
        raise SleeveError(f"No sleeve or firestop device “{slug}”: name a conduit such as "
                          f"conduit:emt-103, or one of {', '.join(_devices())}.")  # fmt: skip
    return found


@cache
def plates(slug: str, barrier: str = "wall") -> tuple[Plate, ...]:
    """The plates a device goes in with, the smallest first.

    Parameters
    ----------
    slug
        The device's slug.
    barrier
        ``wall`` or ``floor``.

    Returns
    -------
    tuple[Plate, ...]
        The plates; none when the maker sells none for that barrier or its opening isn't published.
    """
    device(slug)
    out = []
    for r in rows("sleeves", "plate"):
        if r["device"] != slug or barrier not in r["barriers"]:
            continue
        ring = "opening_diameter_mm" in r
        size = r.get("plate_mm")
        for i, (n, number) in enumerate(zip(r["ways"], r["part_numbers"], strict=True)):
            wide = r["opening_diameter_mm"] if ring else r["opening_w_mm"][i]
            high = wide if ring else r["opening_h_mm"]
            out.append(Plate(r["name"], slug, n, number, (float(wide), float(high)), ring,
                             (float(size[0]), float(size[1])) if size else None,
                             r["source"]))  # fmt: skip
    return tuple(sorted(out, key=lambda p: p.ways))


def holds(product: str, od_mm: float) -> int:
    """How many cables of one diameter go through one conduit sleeve or device.

    A device's count is its maker's for the next diameter up. Where the maker gives one count,
    for one diameter, other cables count by their area. A device with no counts, and a conduit, are
    filled to 40 % of their inside area when there are three cables or more.

    Parameters
    ----------
    product
        ``conduit:emt-103``, or a device's slug.
    od_mm
        The cable's outside diameter.

    Returns
    -------
    int
        The cables; 0 when it takes none.

    Examples
    --------
    >>> holds("sti-ez-path-44", 7.0), holds("sti-ez-path-44", 7.5), holds("conduit:emt-103", 7.5)
    (156, 90, 86)
    """
    if od_mm <= 0:
        raise SleeveError("A cable's diameter is over 0.")
    if not product.startswith("conduit:"):
        d = device(product)
        if len(d.counts) == 1:
            [(one_mm, n)] = d.counts
            return round_down(n * (one_mm / od_mm) ** 2)
        if d.counts:
            return next((n for at_mm, n in d.counts if at_mm >= od_mm - EPS), 0)
        area = d.area_mm2
    else:
        area = math.pi / 4 * conduit_product(product).width_mm ** 2
    cable = math.pi / 4 * od_mm**2
    n = round_down(area * fill_limit(3) / cable)
    return n if n >= 3 else max(k for k in (0, 1, 2) if not k or k * cable <= area * fill_limit(k))


def _share(product: str, lines: Sequence[CableLine]) -> float:
    """How many of a product the cables take, as a number that need not be whole."""
    out = 0.0
    for line in lines:
        each = holds(product, line.od_mm)
        if not each:
            raise SleeveError(f"{product} takes no {line.label}, "
                              f"{fmt(line.od_mm, 'od_mm')} across.")  # fmt: skip
        out += line.count / each
    return out


@dataclass(frozen=True, slots=True)
class Choice:
    """How many of a ``product`` a count of cables takes. ``each_holds`` is how many of each kind of
    cable one takes, ``ways`` how many there are with the ``spare_ways`` among them, and
    ``openings_mm`` the opening each plate or sleeve needs (width and height)."""

    product: str
    barrier: str
    ways: int
    spare_ways: int
    each_holds: tuple[int, ...]
    openings_mm: tuple[tuple[float, float], ...]
    plates: tuple[Plate, ...] = ()


def choose(product: str, lines: Sequence[CableLine], *, spare_ways: int = 0,
           barrier: str = "wall") -> Choice:  # fmt: skip
    """How many sleeves or devices cables take, and in which plates.

    Parameters
    ----------
    product
        ``conduit:emt-103``, or a device's slug.
    lines
        The cables.
    spare_ways
        How many more to leave empty at least. A plate with more ways than are asked for adds to
        them.
    barrier
        ``wall`` or ``floor``.

    Returns
    -------
    Choice
        The sleeves or devices.

    Raises
    ------
    SleeveError
        A cable is too large for one, or there is no plate for that barrier.
    """
    if spare_ways < 0 or barrier not in KINDS:
        raise SleeveError("Spare ways are 0 or more, and a barrier is a wall or the floor.")
    if not lines:
        raise SleeveError("Give the cables that go through.")
    used = max(1, round_up(_share(product, lines)))
    each = tuple(holds(product, line.od_mm) for line in lines)
    need = used + spare_ways
    if product.startswith("conduit:"):
        od = conduit_product(product).outer_mm
        return Choice(product, barrier, need, spare_ways, each, ((od, od),) * need)
    sold = plates(product, barrier)
    if not sold:
        raise SleeveError(f"No plate for {device(product).name} in a {barrier} is in the data.")
    picked, left = [], need
    while left > 0:
        plate = next((p for p in sold if p.ways >= left), sold[-1])
        picked.append(plate)
        left -= plate.ways
    ways = sum(p.ways for p in picked)
    return Choice(product, barrier, ways, ways - used, each, tuple(p.opening_mm for p in picked),
                  tuple(picked))  # fmt: skip


def place(choice: Choice, tag: str, at: tuple[float, float], *, lines: Sequence[CableLine] = (),
          facing_deg: float = 0.0, elevation_mm: float | None = None, barrier_mm: float = 0.0,
          rated: bool = False) -> list[Sleeve]:  # fmt: skip
    """The sleeves of a choice in a row, centered on a point, to add to ``Layout.pathway_items``.

    The cables are shared among them as evenly as whole cables go.

    Parameters
    ----------
    choice
        What ``choose`` gave.
    tag
        The row's tag. Each sleeve's is this with ``-1``, ``-2`` and so on, unless there is
        only one.
    at
        The middle of the row on the plan.
    lines
        The cables that go through.
    facing_deg
        The way through a wall on the plan, 0 for east and 90 for north. The row runs square to it.
    elevation_mm
        The height of their middles in a wall.
    barrier_mm
        How thick the wall or the floor is.
    rated
        Whether the barrier is fire-rated.

    Returns
    -------
    list[Sleeve]
        The sleeves, one for each conduit or plate.

    Examples
    --------
    >>> cables = CableLine.custom(7.5, 260, label="Cat 6A")
    >>> row = place(choose("conduit:emt-103", [cables]), "S-1", (5000, 0), lines=[cables],
    ...             facing_deg=90, elevation_mm=2700, barrier_mm=150)
    >>> [(s.tag, s.x_mm, s.extra[0].count) for s in row]
    [('S-1-1', 4753.6, 65), ('S-1-2', 4917.9, 65), ('S-1-3', 5082.1, 65), ('S-1-4', 5246.4, 65)]
    """
    from .drops import Sleeve

    ways = [p.ways for p in choice.plates] or [1] * choice.ways
    # Neither the openings nor the plates over them may run into each other.
    wide = [max(w, cover_mm(choice.product, k, choice.barrier)[0] - _BETWEEN_MM)
            for (w, _), k in zip(choice.openings_mm, ways, strict=True)]  # fmt: skip
    run = sum(wide) + _BETWEEN_MM * (len(wide) - 1)
    a = math.radians(facing_deg)
    ux, uy = math.sin(a), math.cos(a)  # along the wall; the plan's y runs south
    loads = _deal(lines, ways)
    out, start = [], -run / 2
    for n, (w, k) in enumerate(zip(wide, ways, strict=True), 1):
        off = start + w / 2
        start += w + _BETWEEN_MM
        out.append(Sleeve(
            tag if len(wide) == 1 else f"{tag}-{n}", round(at[0] + off * ux, 1),
            round(at[1] + off * uy, 1), "sleeve" if not choice.plates else "device",
            choice.barrier, extra=loads[n - 1], rated=rated, product=choice.product, ways=k,
            barrier_mm=barrier_mm, facing_deg=facing_deg, elevation_mm=elevation_mm))  # fmt: skip
    return out


def _deal(lines: Sequence[CableLine], ways: Sequence[int]) -> list[tuple[CableLine, ...]]:
    """Cables shared among sleeves by how many ways each has."""
    out: list[list[CableLine]] = [[] for _ in ways]
    for line in lines:
        left, spare = line.count, sum(ways)
        for mine, k in zip(out, ways, strict=True):
            n = min(left, math.ceil(left * k / spare))
            left, spare = left - n, spare - k
            if n:
                mine.append(replace(line, count=n))
    return [tuple(x) for x in out]


def length_mm(sleeve: Sleeve) -> float:
    """How long a sleeve's product is: a conduit's is the barrier's thickness and 75 mm past each
    face, and a device's is its own.

    Parameters
    ----------
    sleeve
        A sleeve with a ``product``.

    Returns
    -------
    float
        Its length.
    """
    if sleeve.product.startswith("conduit:"):
        return round(sleeve.barrier_mm + 2 * PAST_MM, 1)
    return device(sleeve.product).length_mm


def plate_of(sleeve: Sleeve) -> Plate | None:
    """The plate a sleeve's devices are in.

    Parameters
    ----------
    sleeve
        A sleeve with a ``product``.

    Returns
    -------
    Plate | None
        The plate; None for a conduit, and for ways no plate in the data has.
    """
    if sleeve.product.startswith("conduit:"):
        return None
    return next((p for p in plates(sleeve.product, sleeve.barrier) if p.ways == sleeve.ways), None)


def cover_mm(product: str, ways: int = 1, barrier: str = "wall") -> tuple[float, float]:
    """The room a sleeve takes on the face of the wall or floor: its plate or flange, or a conduit's
    outside. A plate whose size isn't published is taken as its devices and 38 mm around them.

    Parameters
    ----------
    product
        ``conduit:emt-103``, or a device's slug.
    ways
        How many devices side by side.
    barrier
        ``wall`` or ``floor``.

    Returns
    -------
    tuple[float, float]
        The width and height.
    """
    if product.startswith("conduit:"):
        od = conduit_product(product).outer_mm
        return od, od
    d = device(product)
    if d.flange_mm:
        return d.flange_mm, d.flange_mm
    plate = next((p for p in plates(product, barrier) if p.ways == ways), None)
    if plate and plate.size_mm:
        return plate.size_mm
    w, h = d.outer_mm
    return ways * w + 2 * MARGIN_MM, h + 2 * MARGIN_MM


def assembly(sleeve: Sleeve) -> AssemblyType:
    """What to order for a sleeve: a cut length of conduit and two bushings, or its devices and
    their plate.

    Parameters
    ----------
    sleeve
        A sleeve with a ``product``.

    Returns
    -------
    AssemblyType
        The parts and how many of each.
    """
    from .conduit_parts import part_lines

    long = length_mm(sleeve)
    if sleeve.product.startswith("conduit:"):
        prod = conduit_product(sleeve.product)
        name = f"{sleeve.product}-sleeve"
        pipe = PartType(name, f"Conduit cut for a sleeve, {sleeve.product}", "sleeve", unit="m",
                        source=prod.source)  # fmt: skip
        lines = [Line(pipe, round(long / 1000 * sleeve.ways, 3))]
        lines += [Line(p, n * 2 * sleeve.ways) for p, n in part_lines("end", prod)
                  if p.kind == "bushing"]  # fmt: skip
        return AssemblyType(f"{name}-{long:g}mm", f"Sleeve, {sleeve.product}, {long:g} mm",
                            "sleeve", tuple(lines))  # fmt: skip
    d, plate = device(sleeve.product), plate_of(sleeve)
    slug = f"firestop:{d.slug}"
    one = PartType(slug, f"{d.name}, {d.part_number}", "firestop-device", source=d.source)
    lines = [Line(one, sleeve.ways)]
    if plate and plate.part_number:
        lines.append(Line(PartType(f"firestop:{plate.part_number.lower()}",
                                   f"{plate.name}, {plate.part_number}", "firestop-plate",
                                   "accessory", source=plate.source)))  # fmt: skip
    return AssemblyType(f"{slug}-{sleeve.ways}-way", f"{d.name}, {sleeve.ways}-way",
                        "firestop-device", tuple(lines))  # fmt: skip


def openings_drawing(sleeves: Sequence[Sleeve]) -> Drawing:
    """The openings to cut for the sleeves of a wall, seen square to it from the side their cables
    leave, each with its tag, its size and its height off the floor, and the outline of the plate or
    flange that covers it dashed.

    Parameters
    ----------
    sleeves
        Sleeves with a ``product`` in one wall, facing one way.

    Returns
    -------
    Drawing
        The drawing, in millimeters.
    """
    from ..draw import Circle, Dim, Drawing, Rect, Text

    if not sleeves or any(not s.product or s.barrier != "wall" for s in sleeves):
        raise SleeveError("Give sleeves in a wall that name their product.")
    if len({s.facing_deg % 360 for s in sleeves}) > 1:
        raise SleeveError("Draw the sleeves of one wall at a time.")
    a, first = math.radians(sleeves[0].facing_deg), sleeves[0]

    def along(s: Sleeve) -> float:
        # Seen from where the cables leave, looking back against them.
        return -((s.x_mm - first.x_mm) * math.sin(a) + (s.y_mm - first.y_mm) * math.cos(a))

    def outline(ring: bool, u: float, z: float, size: tuple[float, float], cover: bool,
                title: str = "") -> Circle | Rect:  # fmt: skip
        color, width = ("#6b7280", 1.5) if cover else ("#111827", 3.0)
        w, h = size
        if ring:
            return Circle(u, z, w / 2, stroke=color, width=width, dash=cover, title=title)
        return Rect(u - w / 2, z - h / 2, w, h, stroke=color, width=width, dash=cover, title=title)

    d = Drawing()
    rows_: dict[float, list[Sleeve]] = {}
    for s in sorted(sleeves, key=along):
        rows_.setdefault(s.elevation_mm or 0.0, []).append(s)
        u, z, plate = along(s), -(s.elevation_mm or 0.0), plate_of(s)
        cover = cover_mm(s.product, s.ways)
        ring = s.product.startswith("conduit:") or device(s.product).round
        cut = plate.opening_mm if plate else cover
        d.add(outline(ring, u, z, cut, False, s.tag))
        if cover != cut:
            d.add(outline(ring, u, z, cover, True))
        size = f"⌀{cut[0]:g}" if ring else f"{cut[0]:g} × {cut[1]:g}"
        d.add(Text(u, z - cover[1] / 2 - 40, s.tag, 22), Text(u, z - cover[1] / 2 - 14, size, 18))
    for up, row in rows_.items():
        low = -up + max(cover_mm(s.product, s.ways)[1] for s in row) / 2 + 45
        for s, t in pairwise(row):
            d.add(Dim(along(s), low, along(t), low, f"{along(t) - along(s):.0f}", 0, size=18))
        end = along(row[-1]) + cover_mm(row[-1].product, row[-1].ways)[0] / 2
        d.add(Text(end + 30, -up + 7, f"middle {up:g} above the floor", 18, anchor="start"))
    return d.fit(40)


def problems(sleeve: Sleeve, lines: Sequence[CableLine]) -> list[str]:
    """What is wrong with a sleeve's product: too many cables, a cable that doesn't fit, a wall too
    thick, or ways no plate has.

    Parameters
    ----------
    sleeve
        A sleeve with a ``product``.
    lines
        The cables through it.

    Returns
    -------
    list[str]
        A sentence for each.
    """
    out = []
    try:
        share = _share(sleeve.product, lines)
    except SleeveError as e:
        return [f"{sleeve.tag}: {e}"]
    if share > sleeve.ways + EPS:
        out.append(f"{sleeve.tag} needs {round_up(share)} of {sleeve.product} for its "
                   f"{sum(x.count for x in lines)} cables and has {sleeve.ways}.")  # fmt: skip
    if sleeve.product.startswith("conduit:"):
        return out
    d = device(sleeve.product)
    if d.most_barrier_mm and sleeve.barrier_mm > d.most_barrier_mm + EPS:
        thick, most = (fmt(v, "barrier_mm") for v in (sleeve.barrier_mm, d.most_barrier_mm))
        out.append(f"{sleeve.tag}: the {sleeve.barrier} is {thick} thick, and {d.name} takes "
                   f"{most} with no extension.")  # fmt: skip
    if plate_of(sleeve) is None:
        sold = ", ".join(str(p.ways) for p in plates(d.slug, sleeve.barrier)) or "none"
        out.append(f"{sleeve.tag}: no plate holds {sleeve.ways} of {d.name} in a "
                   f"{sleeve.barrier}; the ways in the data are {sold}.")  # fmt: skip
    return out
