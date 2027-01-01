"""Cameras, access points and lights that go with a changed layout: ``move_devices`` (#1155).

Rows shift, an aisle gets wider, a door goes somewhere else. The devices planned over the hall
before then hang in the wrong places. ``move_devices`` takes the changed layout and the plans of the
old one (``place_cameras``, ``place_access_points``, ``place_lights``). It takes each device along
and says what no longer holds.

* A camera at a door goes with the door, and hangs as far from it as before.
* A device over an aisle stays at the same share of the aisle's length and width.
* Any other device within 3 m of a cabinet goes with the nearest one.
* The rest stay where they are over the floor.

A device that would then hang in something's way takes the nearest clear place, up to 900 mm away.
One that finds none is left out, and so is a camera whose door is gone. The devices keep their
names, and none is added: plan the hall again (``place_cameras`` and the others) for the fewest
that do.

Then everything is checked again: what the cameras cover and see at the doors, the signal, the
light, the cables and the supports. ``MovedDevices.problems`` has only what held before and doesn't
now; each plan's own ``problems`` has the rest.

Cabinets and rows are told by their names, so a changed layout has to keep them.

>>> from dataclasses import replace
>>> from ictdesign.planning.floor.lights import LightNeeds, place_lights
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> def hall(second_row_mm):
...     cabinet, rows = rack_type("generic-cabinet-42u-600x1070"), (("A", 2400, "south"),
...                                                                 ("B", second_row_mm, "north"))
...     return Layout(Floor("Hall", rect(0, 0, 9000, 9000), ceiling_mm=4000), racks=[
...         PlacedRack(Rack(cabinet, name=f"{r}{i}"), 2400 + 600 * i, y, way, RackGroup(r, r))
...         for r, y, way in rows for i in range(7)])
>>> lights = place_lights(hall(4700), LightNeeds(lux=300, face_lux=0))
>>> # The second row goes 600 mm south, and the lights over the aisle half as far
>>> after = move_devices(hall(5300), lights=lights)
>>> print(after.moves[0])
L-004 goes 0.3 m south with the aisle between A and B.
>>> [p.message for p in after.problems]
[]
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

from ...geometry.plan import Box, Point, bounding_box
from ...precision import fmt
from ...problems import Problem
from ...spaces.floor import Layout
from ...spaces.keys import rack_name
from .cameras import CameraPlan, check_cameras
from .hall_wifi import WirelessPlan, check_access_points
from .hang import Body, Overhead, Spot
from .lights import LightPlan, check_lights
from .rules import RuleError

__all__ = ["DeviceMove", "MovedDevices", "move_devices"]

NEAR_MM = 3000.0  # a device farther than this from every cabinet goes with none
_STILL_MM = 1.0  # less than this is no move


@dataclass(frozen=True, slots=True)
class DeviceMove:
    """A device that hangs somewhere else: its ``name``, where its middle ``was`` in plan and is
    ``now`` (None when it is left out), and ``why``."""

    name: str
    was: Point
    now: Point | None
    why: str

    def __str__(self) -> str:
        if self.now is None:
            return f"{self.name} is left out: {self.why}."
        east, south = self.now[0] - self.was[0], self.now[1] - self.was[1]
        ways = [f"{fmt(abs(v) / 1000, 'm')} {way}" for v, way in (
            (east, "east" if east > 0 else "west"), (south, "south" if south > 0 else "north"))
            if abs(v) >= _STILL_MM]  # fmt: skip
        return f"{self.name} goes {' and '.join(ways) or 'up or down'} {self.why}."


@dataclass(frozen=True, slots=True)
class MovedDevices:
    """The devices over a changed layout: the ``layout`` with them in it, the plan of each kind
    (None for a kind that wasn't given), the ``moves``, and as ``problems`` what held before and no
    longer does."""

    layout: Layout
    cameras: CameraPlan | None = None
    wireless: WirelessPlan | None = None
    lights: LightPlan | None = None
    moves: tuple[DeviceMove, ...] = ()
    problems: tuple[Problem, ...] = ()

    @property
    def holds(self) -> bool:
        """Whether everything that held before still does."""
        return not self.problems

    def __str__(self) -> str:
        lines = [str(m) for m in self.moves] or ["No device moves."]
        if self.holds:
            return "\n".join([*lines, "Everything that held before still does."])
        return "\n".join([*lines, "No longer so:", *(f"- {p.message}" for p in self.problems)])


def move_devices(layout: Layout, *, cameras: CameraPlan | None = None,
                 wireless: WirelessPlan | None = None, lights: LightPlan | None = None
                 ) -> MovedDevices:  # fmt: skip
    """The devices of an old layout over a changed one, and what no longer holds.

    Parameters
    ----------
    layout
        The changed layout, with its aisles closed and its racking up. It is left as it is, and may
        still have the old devices: they are taken out first.
    cameras
        The cameras over the old layout.
    wireless
        The access points over the old layout.
    lights
        The lights over the old layout.

    Returns
    -------
    MovedDevices
        The devices in their places over the changed layout.

    Raises
    ------
    RuleError
        No plan is given.
    """
    if not (cameras or wireless or lights):
        raise RuleError("Give the cameras, the access points or the lights to move.")
    old = {c.name for c in cameras.cameras} if cameras else set[str]()
    old |= {p.name for p in wireless.points} if wireless else set()
    lit = {e.name for e in lights.lights} if lights else set[str]()
    now = replace(
        layout, devices=[d for d in layout.devices if d.tag not in old],
        floor=replace(layout.floor, keepouts=[
            k for k in layout.floor.keepouts if k.kind != "lighting" or k.name not in lit]),
    )  # fmt: skip
    moves: list[DeviceMove] = []
    # The same order as they were put up in: lights, then cameras, then access points.
    if lights:
        over, way = _start(now), _Way(lights.layout, now)
        kept = []
        for e in lights.lights:
            if spot := _hang(over, lights.needs.body(e.along_x), e.name, e.spot,
                             lights.needs.height_mm, way.of(e.spot.at), moves):  # fmt: skip
                kept.append(replace(e, spot=spot))
        now = (lit_now := check_lights(now, lights.needs, kept)).layout
    else:
        lit_now = None
    if cameras:
        over, way, seen = Overhead(now), _Way(cameras.layout, now), []
        for c in cameras.cameras:
            to = way.of(c.spot.at) if c.job == "floor" else way.of_door(c.spot.at, c.job)
            if spot := _hang(over, cameras.needs.body(), c.name, c.spot, cameras.needs.height_mm,
                             to, moves):  # fmt: skip
                mount = replace(c.placement.mount, height_m=spot.z_mm / 1000)
                seen.append(
                    replace(c, spot=spot, placement=replace(c.placement, at=spot.at, mount=mount))
                )
        cameras_now = check_cameras(now, cameras.needs, seen, lit_now)
        now = cameras_now.layout
    else:
        cameras_now = None
    if wireless:
        over, way = _start(now), _Way(wireless.layout, now)
        points = []
        for p in wireless.points:
            if spot := _hang(over, wireless.needs.body(), p.name, p.spot, wireless.needs.height_mm,
                             way.of(p.spot.at), moves):  # fmt: skip
                points.append(replace(p, spot=spot))
        wireless_now = check_access_points(now, wireless.needs, points)
        now = wireless_now.layout
    else:
        wireless_now = None
    lost = [Problem("device-lost", str(m), (m.name,)) for m in moves if m.now is None]
    pairs = ((lights, lit_now), (cameras, cameras_now), (wireless, wireless_now))
    new = [p for was, is_ in pairs if was and is_ for p in _new(was.problems, is_.problems)]
    return MovedDevices(now, cameras_now, wireless_now, lit_now, tuple(moves), (*lost, *new))


def _new(was: Sequence[Problem], now: Sequence[Problem]) -> Iterator[Problem]:
    """The problems there are now that there weren't: of another kind, or about something else."""
    before = {(p.kind, r) for p in was for r in p.refs or ("",)}
    return (p for p in now if any((p.kind, r) not in before for r in p.refs or ("",)))


def _start(layout: Layout) -> Overhead:
    over = Overhead(layout)
    over.keep_clear_of_devices()
    return over


def _hang(over: Overhead, body: Body, name: str, was: Spot, high_mm: float,
          to: tuple[Point | None, str], moves: list[DeviceMove]) -> Spot | None:  # fmt: skip
    """A device in the place it goes to, or the nearest clear one."""
    at, why = to
    if at is None:
        moves.append(DeviceMove(name, was.at, None, why))
        return None
    z = over.under_roof(body, at, high_mm)
    spot = over.place(body, at, z)
    if spot is None:
        stop = over.why_not(body, at, z)
        spot = over.near(body, at, z)
        if spot is None:
            why = f"{stop} is in the way, and nothing near is clear"
            moves.append(DeviceMove(name, was.at, None, why))
            return None
        why = f"{why}, clear of {stop}" if why else f"to clear {stop}"
    over.hang(body, spot)
    if math.dist(spot.at, was.at) >= _STILL_MM or abs(spot.z_mm - was.z_mm) >= _STILL_MM:
        moves.append(DeviceMove(name, was.at, spot.at, why or "with what is over it"))
    return spot


class _Way:
    """Where a place over one layout is over another."""

    def __init__(self, was: Layout, now: Layout):
        self.aisles, self.aisles_now = _aisles(was), _aisles(now)
        self.racks, self.racks_now = _racks(was), _racks(now)
        self.doors, self.doors_now = _doors(was), _doors(now)

    def of(self, at: Point) -> tuple[Point | None, str]:
        """The same place, with what it goes with."""
        for (a, b), box in self.aisles.items():
            if (to := self.aisles_now.get((a, b))) and _far(at, box) == 0:
                share = [(at[i] - box[i]) / (box[i + 2] - box[i]) for i in (0, 1)]
                x, y = (round(to[i] + share[i] * (to[i + 2] - to[i]), 1) for i in (0, 1))
                return (x, y), f"with the aisle between {a} and {b}"
        near = min(((_far(at, box), name) for name, box in self.racks.items()
                    if name in self.racks_now), default=None)  # fmt: skip
        if near is None or near[0] > NEAR_MM:
            return at, ""
        return _by(at, self.racks[near[1]], self.racks_now[near[1]]), f"with {near[1]}"

    def of_door(self, at: Point, door: str) -> tuple[Point | None, str]:
        """The place as far from a door as it was."""
        if door not in self.doors_now:
            return None, f"door {door} is gone"
        return _by(at, self.doors[door], self.doors_now[door]), f"with door {door}"


def _aisles(layout: Layout) -> dict[tuple[str, str], Box]:
    return {(a, b): box for a, b, _, _, box in layout.aisles()}


def _racks(layout: Layout) -> dict[str, Box]:
    names = [rack_name(layout, p) for p in layout.racks]
    alone = {n for n, count in Counter(names).items() if count == 1}
    return {n: p.box_mm for n, p in zip(names, layout.racks, strict=True) if n in alone}


def _doors(layout: Layout) -> dict[str, Box]:
    return {k.name: bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "door"}


def _far(at: Point, box: Box) -> float:
    """How far a place is from a box; 0 in it."""
    return math.hypot(*(max(box[i] - at[i], 0.0, at[i] - box[i + 2]) for i in (0, 1)))


def _by(at: Point, was: Box, now: Box) -> Point:
    """A place moved as far as the middle of a box went."""
    x, y = (round(at[i] + (now[i] + now[i + 2] - was[i] - was[i + 2]) / 2, 1) for i in (0, 1))
    return x, y
