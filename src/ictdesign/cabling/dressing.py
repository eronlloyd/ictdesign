"""Dressing a switch rack: which side each cable leaves by, its bundles, their ties and labels,
and the order they go in (#925, step 2). Rules from ``data/dressing.toml``.

A fabric switch has no room for its cables in front of its neighbors, so each switch's cables
split: the left half of its cages goes to the left side of the rack and the right half to the
right. On each side the cables to one far rack make one bundle. ``dress`` works that out for a
rack of a ``network.netbox.Build``:

>>> from ictdesign.network.netbox import superpod_build
>>> r = dress(superpod_build("dgx-b200"), "SU1-NET")
>>> len(r.bundles), sum(b.count for b in r.bundles)
(80, 508)
>>> first = r.bundles[0]
>>> first.number, first.switch, first.side, first.far, first.count, first.ports
(1, 'su1-r8-leaf1', 'left', 'SU1-R01', 4, ('p1', 'p2', 'p3', 'p4'))

Bundles are numbered in the order to install them: the cables that leave the rack before those
that stay in it, and the lowest switch first, so no bundle has to pass behind one already in
place. Each bundle knows its size and its ties:

>>> first.diameter_mm, first.strap_mm, first.ties(10)
(9.0, 49, 14)

``check`` compares the rack with the room cables need, ``label_rows`` gives both ends' labels,
and ``dressing_drawing`` draws the rack's front with every bundle on its side. A switch's first
half of cages is taken to be its left half: check that against the front of your switch.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ..data import by_slug
from ..draw import (
    INK,
    MUTED,
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    Curve,
    Dim,
    Drawing,
    Line,
    Rect,
    Text,
    standard_layers,
    wrap,
)
from ..errors import ICTDesignError
from ..precision import fmt
from ..problems import Problem
from ..schedules import csv_text
from .constructions import bundle_mm
from .interconnects import cord

if TYPE_CHECKING:
    from ..network.netbox import Build

__all__ = ["DressingError", "Bundle", "RackDressing", "dress", "check", "label_rows",
           "label_csv", "dressing_drawing"]  # fmt: skip

SIDES = ("left", "right")
MOST = 32  # cables in one bundle


class DressingError(ICTDesignError):
    """A rack whose cables can't be dressed."""


@cache
def _rules() -> dict[str, float]:
    return {k: r["value"] for k, r in by_slug("dressing", "rule").items()}


@dataclass(frozen=True, slots=True)
class Bundle:
    """The cables from one side of one switch to one far rack: its place in the install order
    (``number``), its ``ports`` and, in the same order, the ``far_ends`` they go to, and one
    cable's diameter and weight."""

    number: int
    switch: str
    lowest_u: float
    side: str
    far: str
    ports: tuple[str, ...]
    far_ends: tuple[str, ...]
    od_mm: float
    weight_kg_per_m: float | None = None
    inside: bool = False  # both ends in this rack
    ids: tuple[str, ...] = ()  # its cables' ids, in the order of its ports

    @property
    def count(self) -> int:
        """Its cables."""
        return len(self.ports)

    @property
    def diameter_mm(self) -> float:
        """Its diameter with the cables packed round."""
        return round(bundle_mm(self.count, self.od_mm), 1)

    @property
    def strap_mm(self) -> int:
        """The hook-and-loop strap to cut for each tie."""
        return math.ceil(math.pi * self.diameter_mm + _rules()["strap-extra-mm"])

    def ties(self, length_m: float) -> int:
        """The ties a bundle ``length_m`` long takes: one near each end, the rest evenly
        between.

        Raises
        ------
        DressingError
            The length isn't above 0.
        """
        if length_m <= 0:
            raise DressingError("Give a length above 0.")
        between = length_m * 1000 - 2 * _rules()["first-tie-mm"]
        if between <= 0:
            return 1
        return math.ceil(round(between / _rules()["tie-spacing-mm"], 6)) + 1


@dataclass(frozen=True, slots=True)
class RackDressing:
    """A rack's bundles in the order to install them, its height in units, and the units each
    of its devices takes (its lowest, and how many)."""

    rack: str
    bundles: tuple[Bundle, ...]
    u_height: int
    devices: dict[str, tuple[float, float]]

    @property
    def spares(self) -> int:
        """The spare cables to stock for this rack: one for every 200 cable ends in it."""
        ends = sum(b.count * (2 if b.inside else 1) for b in self.bundles)
        return math.ceil(ends / _rules()["ends-per-spare"])

    def side(self, name: str) -> tuple[Bundle, ...]:
        """The bundles on the ``"left"`` or the ``"right"``."""
        return tuple(b for b in self.bundles if b.side == name)

    def area_mm2(self, side: str) -> float:
        """The cross-section of a side's bundles where they are all together."""
        return round(sum(math.pi / 4 * b.diameter_mm**2 for b in self.side(side)), 1)


def _half(build: Build, device: str, port: str) -> tuple[str, int]:
    """The side of the switch a port is on, and its place across the front."""
    for t in build.devices[device].interfaces:
        names = t.names()
        if port in names:
            i = names.index(port)
            return SIDES[0 if i < len(names) / 2 else 1], i
    raise DressingError(f"{device} has no port {port}.")


def dress(build: Build, rack: str, *, fabrics: Sequence[str] = ("compute", "ethernet"),
          kind: str = "mpo12-cord", most: int = MOST,
          u_height: int = 48) -> RackDressing:  # fmt: skip
    """The bundles of the switches in ``rack``.

    Parameters
    ----------
    build
        The cluster, with its devices in positions.
    rack
        The rack's name.
    fabrics
        The fabrics to dress; the out-of-band network's copper is dressed on its own.
    kind
        The cord, from ``cabling.interconnects.cords``.
    most
        The most cables in one bundle.
    u_height
        The rack's height, in units.

    Returns
    -------
    RackDressing
        The bundles, in the order to install them.

    Raises
    ------
    DressingError
        The rack has no cabled switch, a switch has no position, or ``most`` is under 1.
    """
    if most < 1:
        raise DressingError("A bundle holds at least one cable.")
    cable = cord(kind)
    groups: dict[tuple[str, str, str], list[tuple[int, str, str, str]]] = {}
    for n, c in enumerate(build.cables, 1):
        if c.fabric not in fabrics:
            continue
        near = [e for e in ((c.a, c.b), (c.b, c.a)) if build.racks.get(e[0][0]) == rack]
        for (device, port), (other, far_port) in near:
            role = build.devices[device].role
            if role is None or "server" in role.slug:
                continue
            side, i = _half(build, device, port)
            far = build.racks.get(other) or other
            groups.setdefault((device, side, far), []).append(
                (i, port, f"{other}:{far_port}", f"cable:{c.fabric}-{n}")
            )
    if not groups:
        raise DressingError(f"Rack {rack!r} has no switch with cables on {', '.join(fabrics)}.")
    missing = sorted({d for d, _, _ in groups if d not in build.positions})
    if missing:
        raise DressingError(f"{', '.join(missing)} has no position in {rack}.")

    def order(key: tuple[str, str, str]):
        device, side, far = key
        return far == rack, build.positions[device][0], SIDES.index(side), min(groups[key])[0]

    out: list[Bundle] = []
    for key in sorted(groups, key=order):
        device, side, far = key
        ends = sorted(groups[key])
        for k in range(0, len(ends), most):
            part = ends[k : k + most]
            out.append(Bundle(len(out) + 1, device, build.positions[device][0], side, far,
                              tuple(x[1] for x in part), tuple(x[2] for x in part),
                              cable.od_mm, cable.weight_kg_per_m, far == rack,
                              tuple(x[3] for x in part)))  # fmt: skip
    devices = {d: (at[0], build.devices[d].u_height) for d, at in build.positions.items()
               if build.racks.get(d) == rack}  # fmt: skip
    return RackDressing(rack, tuple(out), u_height, devices)


def check(r: RackDressing, *, side_space_mm: float | None = None,
          depth_mm: float = 150.0) -> list[Problem]:  # fmt: skip
    """Whether the rack leaves its cables room.

    Parameters
    ----------
    r
        The rack's dressing.
    side_space_mm
        The width between the mounting rails and the rack's side; 100 mm by default.
    depth_mm
        The depth of that space given to these cables.

    Returns
    -------
    list[Problem]
        Problems of kind ``"free units"`` (under 4U clear above or below the equipment,
        advice) and ``"side space"`` (a side's bundles fill over half of it, advice too:
        round bundles rarely lie closer than that).
    """
    out: list[Problem] = []
    free = _rules()["free-units-u"]
    source = by_slug("dressing", "rule")["free-units-u"]["source"]
    top = r.u_height + 1 - max(u + h for u, h in r.devices.values())
    bottom = min(u for u, _ in r.devices.values()) - 1
    for name, units in (("top", top), ("bottom", bottom)):
        if units < free:
            out.append(Problem("free units", f"{r.rack} has {units:g}U clear at the {name}: "
                               f"leave about {free:g}U for the cables to turn.",
                               (r.rack, name), "warning", source))  # fmt: skip
    space = _rules()["side-space-mm"] if side_space_mm is None else side_space_mm
    for side in SIDES:
        need = r.area_mm2(side)
        # Bundles lie in the space as round things in a box: they fill about half of it.
        if need > space * depth_mm / 2:
            out.append(Problem("side space", f"{r.rack}'s {side} side carries {fmt(need, 'mm2')} "
                               f"of bundles, over half of its {space:g} × {depth_mm:g} mm.",
                               (r.rack, side), "warning"))  # fmt: skip
    return out


def label_rows(r: RackDressing) -> list[tuple[str, str, str, str]]:
    """Each cable's bundle number, near end, far end and side, in the order to install them.

    Examples
    --------
    >>> from ictdesign.network.netbox import superpod_build
    >>> label_rows(dress(superpod_build("dgx-b200"), "SU1-NET"))[0]
    ('1', 'su1-r8-leaf1:p1', 'node1:ib8', 'left')
    """
    return [(str(b.number), f"{b.switch}:{p}", far, b.side)
            for b in r.bundles for p, far in zip(b.ports, b.far_ends, strict=True)]  # fmt: skip


def label_csv(r: RackDressing) -> str:
    """``label_rows`` as CSV for a label printer, with a heading row and each cable's id first: the
    one ``netbox.with_ids`` gives it."""
    ids = [key for b in r.bundles for key in b.ids]
    return csv_text(("bundle", "near_end", "far_end", "side"), label_rows(r), ids)


# -- the drawing ------------------------------------------------------------------------------

OUT, _IN_RACK = "#2a78d6", "#1f9d6b"  # bundles that leave the rack, and those that stay
_SPACE_MM = 110.0  # each side's cable space, as drawn
TEXT_MM = 13.0
_TURN_MM = 45.0  # how far a bundle runs along the side space as it turns into it
NOTE_MM = 330.0  # the notes beside each side


def _spans(numbers: Sequence[int]) -> str:
    """Whole numbers as ranges.

    >>> _spans([68, 69, 70, 75, 80])
    '68 to 70, 75, 80'
    """
    out: list[list[int]] = []
    for n in numbers:
        if out and n == out[-1][-1] + 1:
            out[-1].append(n)
        else:
            out.append([n])
    return ", ".join(f"{r[0]} to {r[-1]}" if len(r) > 1 else str(r[0]) for r in out)


def _runs(bundles: Sequence[Bundle]) -> list[str]:
    """A switch side's bundles as lines of text."""
    total = sum(b.count for b in bundles)
    head = f"Bundle{'s' * (len(bundles) > 1)} {_spans([b.number for b in bundles])}"
    ends = list(dict.fromkeys(b.far for b in bundles))
    to = f"{len(ends)} racks, {ends[0]} first" if len(ends) > 2 else " and ".join(ends)
    return [f"{head}: {total} cables", f"to {to}"]


def dressing_drawing(r: RackDressing, *, feed: str = "top") -> Drawing:
    """The front of the rack with each bundle leaving its half of the switch, turning into the
    cable space on its side and running to the ``feed``. Only the units with equipment are
    drawn, with the clear units above and below them.

    Parameters
    ----------
    r
        The rack's dressing.
    feed
        ``"top"`` or ``"bottom"``: where the cables leave the rack.

    Returns
    -------
    Drawing
        The elevation, in mm.

    Raises
    ------
    DressingError
        ``feed`` isn't one of the two.
    """
    if feed not in ("top", "bottom"):
        raise DressingError("Cables feed from the top or the bottom.")
    low = min(b.lowest_u for b in r.bundles)
    high = max(sum(r.devices[b.switch]) for b in r.bundles)
    lo = max(low - _rules()["free-units-u"], 1)
    hi = min(high + _rules()["free-units-u"], r.u_height + 1)

    def y(u: float) -> float:
        return (hi - u) * RACK_UNIT_MM

    height = y(lo)
    up = feed == "top"
    items: list = []
    for x in (-_SPACE_MM, RACK_WIDTH_MM):
        items.append(Rect(x, 0, _SPACE_MM, height, fill="#f4f3ef", stroke=MUTED, width=0.6,
                          layer="equipment", title="Cable space"))  # fmt: skip
    items.append(Rect(0, 0, RACK_WIDTH_MM, height, fill="#ffffff", stroke=INK, width=1.2,
                      layer="equipment"))  # fmt: skip
    for k in range(math.ceil(hi - lo)):
        u = lo + k
        items.append(Line(0, y(u), RACK_WIDTH_MM, y(u), stroke="#e3e3df", width=0.4,
                          layer="equipment"))  # fmt: skip
    dressed = {b.switch for b in r.bundles}
    for name, (u, h) in r.devices.items():
        if u + h <= lo or u >= hi:
            continue
        mine = name in dressed
        items.append(Rect(1, y(u + h) + 1, RACK_WIDTH_MM - 2, h * RACK_UNIT_MM - 2, rx=2,
                          fill="#e4e7ec" if mine else "#efeeea", stroke="#52514e", width=0.7,
                          layer="equipment", title=name))  # fmt: skip
        items.append(Text(RACK_WIDTH_MM / 2, y(u + h) + RACK_UNIT_MM / 2, f"{name} · U{u:g}",
                          TEXT_MM, color=INK, layer="equipment/labels"))  # fmt: skip

    half = RACK_WIDTH_MM / 2 - 95  # clear of the name
    for side in SIDES:
        mine_ = r.side(side)
        pitch = (_SPACE_MM - 14) / max(len(mine_), 1)
        for n, b in enumerate(mine_):
            u, h = r.devices[b.switch]
            local = [x for x in mine_ if x.switch == b.switch]
            k = local.index(b)
            # The first bundle in takes the lane by the rack's side, so later ones lie over it.
            lane = -_SPACE_MM + 7 + pitch * (n + 0.5)
            port = 14 + half * (k + 0.5) / len(local)
            at = y(u + h) + h * RACK_UNIT_MM * (0.18 + 0.64 * (k + 0.5) / len(local))
            if side == "right":
                lane, port = RACK_WIDTH_MM - lane, RACK_WIDTH_MM - port
            end, down = (0.0, False) if up else (height, True)
            if b.inside:  # to the device it lands on, or toward it when that isn't drawn
                other = r.devices[b.far_ends[0].rsplit(":", 1)[0]]
                end = min(max(y(other[0] + other[1] / 2), 0.0), height)
                down = end > at
            edge = at + _TURN_MM if down else at - _TURN_MM
            if (down and edge > end) or (not down and edge < end):
                edge = end
            bend = lane + (30 if side == "left" else -30)
            items.append(Curve(((port, at), (bend, at), (lane, at), (lane, edge),
                                (lane, edge + (end - edge) / 3),
                                (lane, edge + (end - edge) * 2 / 3), (lane, end)),
                               stroke=_IN_RACK if b.inside else OUT,
                               width=max(min(pitch * 0.7, b.diameter_mm), 0.6),
                               layer="cabling", title=f"Bundle {b.number}: {b.switch} to {b.far}, "
                               f"{b.count} cables"))  # fmt: skip
        for name in dict.fromkeys(b.switch for b in mine_):
            u, h = r.devices[name]
            local = [x for x in mine_ if x.switch == name]
            mid = y(u + h / 2)
            edge_x = -_SPACE_MM - 12 if side == "left" else RACK_WIDTH_MM + _SPACE_MM + 12
            for j, line in enumerate(_runs(local)):
                items.append(Text(edge_x, mid + (j - 0.5) * TEXT_MM * 1.25, line, TEXT_MM,
                                  color=INK if j == 0 else MUTED,
                                  anchor="end" if side == "left" else "start",
                                  layer="cabling/labels"))  # fmt: skip

    x0, x1 = -_SPACE_MM - NOTE_MM, RACK_WIDTH_MM + _SPACE_MM + NOTE_MM
    top = -74.0
    items.append(Text(x0, top, f"{r.rack}: cables leave by the {feed}, half of each switch to "
                      "each side", 20, color=INK, anchor="start", layer="notes"))  # fmt: skip
    where = -24.0 if up else height + 24.0
    for side, x in (("left", -_SPACE_MM / 2), ("right", RACK_WIDTH_MM + _SPACE_MM / 2)):
        count = sum(b.count for b in r.side(side))
        items.append(Text(x, where, f"{side.capitalize()}: {count} cables", TEXT_MM, color=INK,
                          layer="cabling/labels"))  # fmt: skip
    base = height + (24 if up else 48)
    items.append(Dim(0, base + 10, RACK_WIDTH_MM, base + 10,
                     f"{RACK_WIDTH_MM:g} mm rack face", 0, layer="equipment"))  # fmt: skip
    base += 46
    sizes = sorted({(b.count, b.diameter_mm, b.strap_mm) for b in r.bundles})
    size_text = "; ".join(
        f"{n} cable{'s' * (n > 1)}, {across:g} mm across, {s} mm strap"
        for n, across, s in sizes[:4]
    )
    note = (f"Install in number order: the lowest switch first. {size_text}. Tie each bundle "
            f"{_rules()['first-tie-mm']:g} mm from its end, then every "
            f"{_rules()['tie-spacing-mm']:g} mm.")  # fmt: skip
    lines = wrap(note, TEXT_MM, (x1 - x0) * 0.6)
    for j, line in enumerate(lines):
        items.append(Text(x0, base + j * TEXT_MM * 1.35, line, TEXT_MM, color=INK, anchor="start",
                          layer="notes"))  # fmt: skip
    key = [(OUT, "Bundle to another rack")]
    if any(b.inside for b in r.bundles):
        key.append((_IN_RACK, "Bundle that stays in the rack"))
    kx = x1 - 260
    for j, (color, text) in enumerate(key):
        ky = base + j * TEXT_MM * 1.6
        items.append(Line(kx, ky, kx + 34, ky, stroke=color, width=3, layer="notes"))
        items.append(Text(kx + 44, ky, text, TEXT_MM, color=INK, anchor="start", layer="notes"))
    d = Drawing(units="mm", title=f"Cable dressing of {r.rack}",
                desc=f"{len(r.bundles)} bundles, {sum(b.count for b in r.bundles)} cables, "
                f"feeding from the {feed}.", font=TEXT_MM, stroke=0.6,
                layers=standard_layers())  # fmt: skip
    d.add(*items)
    return d.fit(16)
