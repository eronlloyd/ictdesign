"""Frames of strut: members, the rods and anchors that hold them, and the joints between them.

A ``Frame`` is described in its own coordinates in mm, x and y in plan and z up, and placed in
a building with a ``Placement``. ``Member``s are level; ``Hanger``s are vertical rods. A hanger
holds every member its rod passes through, so one pair of rods carries every tier of a trapeze:

>>> t = trapeze("T1", (Tier(3000, 600), Tier(2700, 450)), top_mm=4000)
>>> [m.name for m in t.members], [h.name for h in t.hangers]
(['tier-1', 'tier-2'], ['rod-1', 'rod-2'])
>>> [(at, h.name) for at, h in t.hung_on("tier-2")]
[(30, 'rod-1'), (824, 'rod-2')]

``cut_list`` is what to cut, and ``parts.assembly.bom`` counts a frame like any assembly:

>>> for row in cut_list([t]):
...     print(row)
(2, 'Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted', 854)
(2, 'Threaded rod, 3/8 in', 1392)
>>> from ictdesign.parts.assembly import Occurrence, bom
>>> for qty, unit, _, name, _ in bom([Occurrence("support:T1", t)]):
...     print(qty, unit, name)
1.708 m Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted
2.7826 m Threaded rod, 3/8 in
2 each Beam clamp, 3/8 in rod
8 each Hex nut, 3/8 in
8 each Square washer, 3/8 in

Other ways to hold a member: a ``Joint`` hangs it under another member with channel nuts, a
hanger's ``hung_from`` hangs the rod from a member instead of the structure, and a ``Seat``
fixes the member straight to the structure. ``supports.checks`` checks the loads.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from ..parts.assembly import Line, PartType
from ..precision import PARALLEL, snap
from .strut import Profile, SupportError, anchor, hole_factor, nut, profile, rod

__all__ = ["Member", "Hanger", "Joint", "Seat", "Frame", "Tier", "trapeze", "anchor_part",
           "cut_list"]  # fmt: skip

_TOL_MM = 1.0  # how far off a member's axis a rod still passes through it
OVERHANG_MM = 127.0  # a trapeze strut past each side of what it carries: 5 in (trapeze-width)
INSET_MM = 30.0  # a trapeze rod from its strut's end
ROD_TAIL_MM = 50.0  # rod below the lowest strut's underside, for its nut and washer
Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Member:
    """A level length of channel from ``start`` to ``end`` in plan, its top at ``z_mm``.
    ``braced`` says it is held sideways all along (by tray clamps close together, say)."""

    name: str
    start: Point
    end: Point
    z_mm: float
    profile: str = "41x41-12ga"
    hole: str = "slotted"
    braced: bool = False

    def __post_init__(self):
        profile(self.profile)
        hole_factor(self.hole)
        if self.length_mm < _TOL_MM:
            raise SupportError(f"{self.name}: a member needs a length.")

    @property
    def length_mm(self) -> float:
        """Its cut length."""
        return math.dist(self.start, self.end)

    @property
    def section(self) -> Profile:
        """Its channel profile."""
        return profile(self.profile)

    @property
    def underside_mm(self) -> float:
        """The height of its underside."""
        return self.z_mm - self.section.height_mm

    def along(self, x_mm: float, y_mm: float) -> float | None:
        """How far along it from ``start`` a plan point is, or ``None`` off its axis."""
        (ax, ay), (bx, by) = self.start, self.end
        n = self.length_mm
        ux, uy = (bx - ax) / n, (by - ay) / n
        t = (x_mm - ax) * ux + (y_mm - ay) * uy
        off = abs((x_mm - ax) * uy - (y_mm - ay) * ux)
        return None if off > _TOL_MM or not -_TOL_MM <= t <= n + _TOL_MM else round(t, 3)

    def point(self, at_mm: float) -> Point:
        """The plan point ``at_mm`` along it."""
        k = at_mm / self.length_mm
        return (self.start[0] + (self.end[0] - self.start[0]) * k,
                self.start[1] + (self.end[1] - self.start[1]) * k)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Hanger:
    """A vertical threaded rod at a plan point, from ``top_mm`` down to ``bottom_mm``. It hangs
    from the structure by its ``anchor`` type, or from the member named ``hung_from``."""

    name: str
    x_mm: float
    y_mm: float
    top_mm: float
    bottom_mm: float
    size: str = "3/8"
    anchor: str = "beam-clamp"
    hung_from: str = ""

    def __post_init__(self):
        rod(self.size)
        if not self.hung_from:
            anchor(self.anchor).load_kg(self.size)
        if self.top_mm <= self.bottom_mm:
            raise SupportError(f"{self.name}: a hanger's top must be above its bottom.")

    @property
    def length_mm(self) -> float:
        """Its cut length."""
        return self.top_mm - self.bottom_mm


@dataclass(frozen=True, slots=True)
class Joint:
    """``member`` hung under the member ``on`` where the two cross, by ``nuts`` channel nuts of
    a ``size``."""

    member: str
    on: str
    nuts: int = 1
    size: str = "1/2"

    def __post_init__(self):
        if self.nuts < 1:
            raise SupportError(f"{self.member} on {self.on}: a joint needs at least one nut.")


@dataclass(frozen=True, slots=True)
class Seat:
    """A member fixed straight to the structure ``at_mm`` along it, by an ``anchor`` type."""

    name: str
    member: str
    at_mm: float
    anchor: str = "beam-seat"
    size: str = "1/2"

    def __post_init__(self):
        anchor(self.anchor).load_kg(self.size)


@dataclass(frozen=True, slots=True)
class Frame:
    """Members with what holds them. It counts as an assembly of its ``parts``."""

    name: str
    members: tuple[Member, ...]
    hangers: tuple[Hanger, ...] = ()
    joints: tuple[Joint, ...] = ()
    seats: tuple[Seat, ...] = ()
    kind: str = field(default="strut-frame", init=False)

    def __post_init__(self):
        names = Counter(p.name for p in (*self.members, *self.hangers, *self.seats))
        twice = [n for n, count in names.items() if count > 1]
        if twice:
            raise SupportError(f"{self.name}: {', '.join(twice)} is named twice.")
        for h in self.hangers:
            if h.hung_from:
                m = self.member(h.hung_from)
                if m.along(h.x_mm, h.y_mm) is None:
                    raise SupportError(f"{self.name}: {h.name} is not under {m.name}.")
                nut(h.size, m.section.gauge)
        for j in self.joints:
            self.crossing(j)
            nut(j.size, self.member(j.on).section.gauge)
        for s in self.seats:
            if not 0 <= s.at_mm <= self.member(s.member).length_mm + _TOL_MM:
                raise SupportError(f"{self.name}: {s.name} is off the end of {s.member}.")
        self.order()

    def member(self, name: str) -> Member:
        """The member with this name."""
        for m in self.members:
            if m.name == name:
                return m
        raise SupportError(f"{self.name} has no member {name!r}.")

    def crossing(self, j: Joint) -> tuple[float, float]:
        """Where a joint is: how far along its ``member``, and how far along ``on``."""
        a, b = self.member(j.member), self.member(j.on)
        (ax, ay), (bx, by) = a.start, b.start
        dax, day = a.end[0] - ax, a.end[1] - ay
        dbx, dby = b.end[0] - bx, b.end[1] - by
        det = dax * dby - day * dbx
        if abs(det) > PARALLEL * a.length_mm * b.length_mm:
            k = ((bx - ax) * dby - (by - ay) * dbx) / det
            p = (ax + dax * k, ay + day * k)
            ta, tb = a.along(*p), b.along(*p)
            if ta is not None and tb is not None:
                return ta, tb
        raise SupportError(f"{self.name}: {a.name} and {b.name} do not cross.")

    def hung_on(self, member: str) -> list[tuple[float, Hanger]]:
        """The hangers that hold a member, each with how far along the member it is."""
        m = self.member(member)
        out = []
        for h in self.hangers:
            t = m.along(h.x_mm, h.y_mm)
            if t is not None and h.hung_from != m.name and h.bottom_mm < m.underside_mm < h.top_mm:
                out.append((int(t) if t == int(t) else t, h))
        return sorted(out, key=lambda p: (p[0], p[1].name))

    def holders(self, member: str) -> list[str]:
        """The members a member hangs from, by a joint or a rod."""
        found = [j.on for j in self.joints if j.member == member]
        found += [h.hung_from for _, h in self.hung_on(member) if h.hung_from]
        return list(dict.fromkeys(found))

    def order(self) -> list[Member]:
        """The members with each before the ones that hold it, as their loads add up."""
        done: dict[str, Member] = {}

        def visit(name: str, path: tuple[str, ...]) -> None:
            if name in path:
                raise SupportError(f"{self.name}: {' holds '.join((*path, name))}.")
            if name not in done:
                for up in self.holders(name):
                    visit(up, (*path, name))
                done[name] = self.member(name)

        for m in self.members:
            visit(m.name, ())
        return list(done.values())[::-1]

    def parts(self) -> tuple[Line, ...]:
        """Its channel and rod by length, anchors, nuts and washers. A rod has a nut and a
        square washer above and below each member it holds."""
        length: dict[PartType, float] = {}
        count: dict[PartType, int] = {}

        def add(p: PartType, n: int) -> None:
            count[p] = count.get(p, 0) + n

        for m in self.members:
            p = _channel(m)
            length[p] = length.get(p, 0) + m.length_mm / 1000
        for h in self.hangers:
            r = rod(h.size)
            p = PartType(
                f"generic:rod-{_flat(h.size)}", r.name, "rod", "accessory", "m", source=r.source
            )
            length[p] = length.get(p, 0) + h.length_mm / 1000
            if h.hung_from:
                add(_nut(h.size), 1)
            else:
                add(anchor_part(h.anchor, h.size), 1)
        for s in self.seats:
            add(anchor_part(s.anchor, s.size), 1)
        for m in self.members:
            for _, h in self.hung_on(m.name):
                for kind, label in (("hex-nut", "Hex nut"), ("square-washer", "Square washer")):
                    add(PartType(f"generic:{kind}-{_flat(h.size)}", f"{label}, {h.size} in", kind,
                                 "hardware"), 2)  # fmt: skip
        for j in self.joints:
            add(_nut(j.size), j.nuts)
            add(PartType(f"generic:strut-bolt-{_flat(j.size)}", f"Hex bolt, {j.size} in",
                         "strut-bolt", "hardware"), j.nuts)  # fmt: skip
        return (*(Line(p, round(q, 4)) for p, q in length.items()),
                *(Line(p, n) for p, n in count.items()))  # fmt: skip


def _flat(size: str) -> str:
    return size.replace("/", "-")


def _channel(m: Member) -> PartType:
    s = m.section
    holes = "" if m.hole == "solid" else f", {m.hole.replace('-', ' ')}"
    return PartType(f"generic:strut-{s.slug}-{m.hole}", s.name + holes, "strut",
                    "accessory", "m", source=s.source)  # fmt: skip


def anchor_part(slug: str, size: str) -> PartType:
    """What an anchor is counted as.

    Parameters
    ----------
    slug
        Its type (``supports.strut.anchors``).
    size
        Its rod's size, in inches: ``3/8``.

    Returns
    -------
    PartType
        The part, such as ``generic:beam-clamp-3-8``.
    """
    a = anchor(slug)
    return PartType(f"generic:{slug}-{_flat(size)}", f"{a.name}, {size} in rod", "anchor",
                    "hardware", source=a.source)  # fmt: skip


def _nut(size: str) -> PartType:
    return PartType(f"generic:channel-nut-{_flat(size)}", f"Channel nut, {size} in",
                    "channel-nut", "hardware")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Tier:
    """One level of a trapeze: the height of its strut's top, and the width of what it carries."""

    z_mm: float
    width_mm: float


def trapeze(name: str, tiers: Sequence[Tier], top_mm: float, *, profile: str = "41x41-12ga",
            hole: str = "slotted", size: str = "3/8", anchor: str = "beam-clamp",
            braced: bool = False, inner_rods_mm: Sequence[float] = (),
            tier_profiles: Sequence[str] = ()) -> Frame:  # fmt: skip
    """A trapeze: a strut under each tier on one pair of rods, centered on the origin along x.
    A wide or heavy one may take more rods between the two, and a different strut on some
    tiers: fiberglass, which doesn't conduct, or two back to back.

    Parameters
    ----------
    name
        The frame's name.
    tiers
        Its levels; every strut is as long as the widest needs.
    top_mm
        The height the rods hang from.
    profile, hole, size, anchor
        The struts' channel and hole pattern, the rods' size, and what holds them.
    braced
        The struts are held sideways all along.
    inner_rods_mm
        How far from the middle each rod between the outer two is: in a gap between the trays.
    tier_profiles
        The channel of each tier from the top, in place of ``profile``; the tiers past the last
        one given take ``profile``.

    Returns
    -------
    Frame
        The frame, its struts ``tier-1``, ``tier-2`` from the top and its rods ``rod-1``,
        ``rod-2`` from the start of the struts.
    """
    if not tiers:
        raise SupportError(f"{name}: a trapeze needs at least one tier.")
    if len(tier_profiles) > len(tiers):
        raise SupportError(f"{name}: {len(tier_profiles)} tier profiles for {len(tiers)} tiers.")
    half = max(t.width_mm for t in tiers) / 2 + OVERHANG_MM
    levels = sorted(tiers, key=lambda t: -t.z_mm)
    made_of = [*tier_profiles, *[profile] * (len(tiers) - len(tier_profiles))]
    members = tuple(Member(f"tier-{i}", (-half, 0), (half, 0), t.z_mm, made_of[i - 1], hole, braced)
                    for i, t in enumerate(levels, 1))  # fmt: skip
    bottom = members[-1].underside_mm - ROD_TAIL_MM
    reach = half - INSET_MM
    if any(abs(x) >= reach for x in inner_rods_mm):
        raise SupportError(f"{name}: an inner rod must be between the outer two.")
    places = [-reach, *sorted(inner_rods_mm), reach]
    hangers = tuple(Hanger(f"rod-{i}", x, 0, top_mm, bottom, size, anchor)
                    for i, x in enumerate(places, 1))  # fmt: skip
    return Frame(name, members, hangers)


def _cut_mm(length_mm: float) -> int:
    """A length to cut, up to the next whole mm, float noise aside."""
    return math.ceil(snap(length_mm))


def cut_list(frames: Iterable[Frame]) -> list[tuple[int, str, int]]:
    """The channel and rod to cut for some frames: (quantity, part, length in mm), channel
    first, longest first."""
    channel: Counter = Counter()
    rod_cuts: Counter = Counter()
    for f in frames:
        channel.update((_channel(m).name, _cut_mm(m.length_mm)) for m in f.members)
        rod_cuts.update((rod(h.size).name, _cut_mm(h.length_mm)) for h in f.hangers)
    rows = []
    for c in (channel, rod_cuts):
        rows += [(c[k], *k) for k in sorted(c, key=lambda k: (k[0], -k[1]))]
    return rows
