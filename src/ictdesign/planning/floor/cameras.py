"""Security cameras over a hall: one to identify people at each door, and as few more as watch the
aisles and corridors (#1155).

``CameraNeeds`` says what they must achieve, and is the ``[cameras]`` table of a hall's file:
``doors`` is the task served at every door and ``floor`` the one over the open floor, both from
``security.video``, over at least ``covered_pct`` of it. ``place_cameras`` finds places where a
camera can hang (``planning.floor.hang``) and picks them:

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> door = Keepout("Way in", rect(0, 2000, 100, 1000), "door")
>>> room = Layout(Floor("Hall", rect(0, 0, 12000, 8000), [door], ceiling_mm=4000))
>>> found = place_cameras(room, CameraNeeds())
>>> [(c.name, c.job, c.placement.at, c.placement.facing_deg) for c in found.cameras][:1]
[('CAM-01', 'Way in', (3300.0, 2500.0), 180.0)]
>>> len(found.cameras), found.covered_pct, found.problems
(3, 99.4, ())

A camera sees no farther than its picture is sharp enough for the task, nor past a cabinet, a
column, a closed aisle's doors or a tray that hangs lower than it does. Cabinets are taken to block
the view whole, though a camera sees a little way over them, so the floor is covered at least as
well as it says. ``gaps`` is where it is not.

Give the camera's figures for poor light and ``place_cameras`` also says whether it has enough
(``security.lighting``). It takes the light on the face of a person who looks at the camera, from
the lights that ``planning.floor.lights`` hung: in the doorway for a door's camera, and at the
darkest place it covers for any other. Close under a camera, from over 45 degrees above, it takes
the light on top of the person instead, which is what the camera sees there.

The tasks' pixel densities are planning values from ``data/security_video.toml`` that need
validation (pending), and the camera is a made-up one: put your own in.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace

from ...cabling.devices import Device, DeviceType, device_type
from ...copper.poe import pse_type
from ...draw import Circle, Drawing, Group, Meta, Polygon, Rect, Style
from ...draw.tags import Tag, place
from ...geometry.plan import Box, Point, bounding_box, inside
from ...precision import EPS, PARALLEL
from ...problems import Problem
from ...security.coverage import GAP, Placement
from ...security.lighting import Sensitivity
from ...security.lighting import check as check_light
from ...security.video import Camera, Mount, target, task, task_range
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout
from .hang import (
    Body,
    Overhead,
    Spot,
    blocked_place,
    cable_problems,
    check_drops,
    hung_key,
    nearest_rack,
    open_points,
    stations,
)
from .lights import LightPlan
from .rules import RuleError
from .walks import _doorstep, _merged, _whole

__all__ = ["CameraNeeds", "CameraPlan", "HungCamera", "add_cameras", "check_cameras",
           "place_cameras"]  # fmt: skip

GRID_MM = 500.0  # how far apart the places on the floor are that must be seen
LIT_MM = 1000.0  # how fine the light on what a camera sees is looked at
_LOOKS_DEG = tuple(range(0, 360, 45))  # the ways a camera over the floor may face
_STEP_AWAY_MM = 300.0  # two cameras back to back each hang this far off the middle
IN_THE_DOORWAY_MM = 300.0  # where a person is identified, inside the wall
_ASKEW_DEG = 30  # the most a door's camera looks from the side: a face turned farther is not known
LAYER = "security/video"


@dataclass(frozen=True, slots=True)
class CameraNeeds:
    """What the cameras must do, and the camera: the task at every ``doors`` and over the ``floor``
    (either may be empty, for none), the share of the open floor it covers, the lens's height, the
    picture's size and how wide it looks. ``to`` names the racks a camera's cable may go to, ``*``
    standing for any letters, no farther than ``cable_m`` along the trays.

    ``type`` is a camera of ``data/devices.toml``, which says what power it takes over its cable,
    from a switch port of the type ``pse`` (``planning.floor.device_power``).

    ``color_lux`` is the least light the camera gives a usable color picture in, by its data sheet,
    0 for not asked; ``mono_lux`` the least in black and white, 0 when it has no such mode; and
    ``ir_range_m`` how far its own infrared reaches. ``light_factor`` multiplies both levels. With
    ``lights_off`` it must do its task in the dark as well."""

    doors: str = "identify"
    floor: str = "observe"
    covered_pct: float = 95.0
    height_mm: float = 2600.0
    h_px: int = 2560
    v_px: int = 1440
    hfov_deg: float = 90.0
    size_mm: float = 150.0
    weight_kg: float = 2.0
    to: tuple[str, ...] = ()
    cable_m: float = 90.0
    color_lux: float = 0.0
    mono_lux: float = 0.0
    ir_range_m: float = 0.0
    light_factor: float = 1.0
    lights_off: bool = False
    type: str = "camera-fixed"
    pse: str = "Type 3"

    def __post_init__(self) -> None:
        if self.device_type.kind != "camera":
            raise RuleError(f"cameras: {self.type} is not a camera.")
        pse_type(self.pse)
        for t in (self.doors, self.floor):
            if t:
                task(t)
        if not 0 < self.covered_pct <= 100:
            raise RuleError("cameras: covered_pct is over 0 and up to 100.")
        if self.height_mm <= target().face_m * 1000:
            raise RuleError("cameras: height_mm is to be over a person's face.")
        if min(self.color_lux, self.mono_lux, self.ir_range_m) < 0 or self.light_factor <= 0:
            raise RuleError("cameras: light_factor is over 0, and no figure for light is under.")
        if not self.color_lux and (self.mono_lux or self.ir_range_m or self.lights_off):
            raise RuleError("cameras: give color_lux too, to check the light.")
        if self.mono_lux > self.color_lux:
            raise RuleError("cameras: mono_lux is no more than color_lux.")

    @property
    def device_type(self) -> DeviceType:
        """The kind of camera, with the power it takes."""
        return device_type(self.type)

    @property
    def sensitivity(self) -> Sensitivity | None:
        """How little light the camera works in; None when it isn't asked."""
        if not self.color_lux:
            return None
        return Sensitivity(color_lux=self.color_lux, mono_lux=self.mono_lux or None,
                           ir_range_m=self.ir_range_m)  # fmt: skip

    def body(self) -> Body:
        """What hangs."""
        return Body("camera", self.size_mm, self.size_mm, self.size_mm, self.weight_kg, "pole")

    def camera(self, name: str = "camera") -> Camera:
        """The camera.

        Parameters
        ----------
        name
            Its name.
        """
        return Camera(name, h_px=self.h_px, v_px=self.v_px, hfov_deg=self.hfov_deg)


@dataclass(frozen=True, slots=True)
class HungCamera:
    """A camera in its place: how it looks (``placement``), where it hangs (``spot``), its ``job``
    (the door it watches, or ``floor``), and the ``rack`` its cable goes to, ``cable_m`` away.
    ``lux`` is the least light on a face it has to see, None when that isn't worked out."""

    placement: Placement
    spot: Spot
    job: str
    rack: str = ""
    cable_m: float = 0.0
    lux: float | None = None

    @property
    def name(self) -> str:
        """The camera's name."""
        return self.placement.name


@dataclass(frozen=True, slots=True)
class CameraPlan:
    """The ``cameras`` over a hall, the share of the open floor they cover, the places on it they do
    not (``gaps``, each the middle of a square ``GRID_MM`` wide) and the ``problems``. ``layout`` is
    the hall with them among its devices."""

    layout: Layout
    needs: CameraNeeds
    cameras: tuple[HungCamera, ...]
    covered_pct: float
    gaps: tuple[Point, ...]
    problems: tuple[Problem, ...]


class _Sight:
    """What stands between a lens at a height and a person's face."""

    def __init__(self, over: Overhead, z_mm: float):
        face = target().face_m * 1000
        boxes = [s.box_mm for s in over.solids if s.low_mm < z_mm - EPS and s.high_mm > face]
        # A closed aisle's doors are shut.
        for c in closures(over.layout):
            if c.containment.doors and c.containment.top_mm(over.layout) > face:
                boxes += [bounding_box((a, b)) for a, b, _ in c.ends()]
        self.boxes = _merged(iter({_whole(b) for b in boxes}))
        self.walls = _edges(over.layout.floor.outline)

    def reach(self, at: Point, angle_deg: float, far_mm: float) -> float:
        """How far a look goes that way."""
        x, y = at
        dx, dy = math.cos(math.radians(angle_deg)), -math.sin(math.radians(angle_deg))
        for a, b, c, d in self.boxes:
            near, away = 0.0, far_mm
            for p, v, lo, hi in ((x, dx, a, c), (y, dy, b, d)):
                if abs(v) < PARALLEL:
                    if not lo <= p <= hi:
                        near = math.inf
                    continue
                s, t = sorted(((lo - p) / v, (hi - p) / v))
                near, away = max(near, s), min(away, t)
            if near <= away:
                far_mm = near
        for (ax, ay), (bx, by) in self.walls:
            ex, ey = bx - ax, by - ay
            det = dx * ey - dy * ex
            if abs(det) > PARALLEL:
                t = ((ax - x) * ey - (ay - y) * ex) / det
                u = ((ax - x) * dy - (ay - y) * dx) / det
                if t > EPS and -EPS <= u <= 1 + EPS:
                    far_mm = min(far_mm, t)
        return far_mm

    def clear(self, at: Point, to: Point) -> bool:
        """Whether nothing stands between two places."""
        far = math.dist(at, to)
        return self.reach(at, _bearing(at, to), far) >= far - 1


@dataclass(frozen=True, slots=True)
class _View:
    """A camera that could hang: what it sees is a bit for each place on the floor."""

    placement: Placement
    spot: Spot
    sees: int


def place_cameras(layout: Layout, needs: CameraNeeds | None = None,
                  lit: LightPlan | None = None) -> CameraPlan:  # fmt: skip
    """Cameras at the doors and over the floor.

    Every door gets the camera that looks at it most squarely from where one can hang. The floor
    then gets, one at a time, the camera that sees most of what is not yet covered, until enough is;
    and any that the others made needless is taken away.

    Parameters
    ----------
    layout
        The hall as it is to be built: its aisles closed and its racking up.
    needs
        What the cameras must do; the usual when left out.
    lit
        The lights over the hall, for the light on what each camera looks at.

    Returns
    -------
    CameraPlan
        The cameras, with a problem for each door that can't be watched, for a floor covered less
        than asked, for a cable too long, for a support over its rating and, when ``needs`` has the
        camera's figures, for too little light.
    """
    needs = needs or CameraNeeds()
    over, body = Overhead(layout), needs.body()
    sight: dict[float, _Sight] = {}
    problems: list[Problem] = []
    chosen: list[tuple[Placement, Spot, str]] = []
    doorways: list[Point] = []  # where a person stands at each door that has a camera
    floor = list(open_points(layout, GRID_MM))

    def see(z: float) -> _Sight:
        if z not in sight:
            sight[z] = _Sight(over, z)
        return sight[z]

    doors = [k for k in layout.floor.keepouts if k.kind == "door"] if needs.doors else []
    for k in doors:
        found = _at_door(over, needs, body, see, k)
        if found is None:
            problems.append(Problem(
                "door-camera", f"{k.name}: no camera can hang where it would {needs.doors} a "
                "person in the doorway.", (k.name,)))  # fmt: skip
            continue
        over.hang(body, found[1])
        chosen.append((*found, k.name))
        doorways.append(_doorstep(bounding_box(k.outline), layout.floor.outline,
                                  IN_THE_DOORWAY_MM)[0])  # fmt: skip

    if needs.floor and floor:
        have = 0
        for p, s, _ in chosen:
            have |= _sees(see(s.z_mm), needs, p, floor)
        picked, _ = _cover(list(_views(over, needs, body, see, floor)), have, len(floor),
                              needs.covered_pct, over, body)  # fmt: skip
        chosen += [(v.placement, v.spot, "floor") for v in picked]
    named = [(replace(p, camera=needs.camera(f"CAM-{n:02d}")), s, job)
             for n, (p, s, job) in enumerate(chosen, 1)]  # fmt: skip
    return _judged(layout, needs, named, doorways, lit, problems, see, floor)


def check_cameras(layout: Layout, needs: CameraNeeds, cameras: Sequence[HungCamera],
                  lit: LightPlan | None = None) -> CameraPlan:  # fmt: skip
    """What cameras do from where they hang already, such as after the layout under them changed.

    Parameters
    ----------
    layout
        The hall, without the cameras.
    needs
        What they must do.
    cameras
        The cameras. None is moved, added or taken away; their cables are found again.
    lit
        The lights over the hall, for the light on what each camera looks at.

    Returns
    -------
    CameraPlan
        The cameras, with the problems ``place_cameras`` gives, and one for each camera with
        something in its place.
    """
    over, body, sight = Overhead(layout), needs.body(), dict[float, _Sight]()
    problems: list[Problem] = []
    doorways: list[Point] = []

    def see(z: float) -> _Sight:
        if z not in sight:
            sight[z] = _Sight(over, z)
        return sight[z]

    doors = {k.name: k for k in layout.floor.keepouts if k.kind == "door"} if needs.doors else {}
    chosen = []
    # The cameras at doors come first, as place_cameras has them.
    for c in sorted(cameras, key=lambda c: c.job == "floor"):
        if why := over.why_not(body, c.spot.at, c.spot.z_mm):
            problems.append(blocked_place(c.name, why))
        over.hang(body, c.spot)
        chosen.append((c.placement, c.spot, c.job))
        if c.job == "floor":
            continue
        door = doors.pop(c.job, None)
        if door is None:
            raise RuleError(f"{c.name} watches door {c.job}, which the layout doesn't have.")
        person = _doorstep(bounding_box(door.outline), layout.floor.outline, IN_THE_DOORWAY_MM)[0]
        doorways.append(person)
        serves = task_range(c.placement.camera, c.placement.mount, needs.doors)
        far = math.dist(c.placement.at, person)
        turn = (_bearing(c.placement.at, person) - c.placement.facing_deg + 180) % 360 - 180
        if (serves is None or not serves[0] * 1000 <= far <= serves[1] * 1000
                or abs(turn) > c.placement.camera.hfov_deg / 2
                or not see(c.spot.z_mm).clear(c.placement.at, person)):  # fmt: skip
            problems.append(Problem(
                "door-camera", f"{door.name}: {c.name} doesn't {needs.doors} a person in the "
                "doorway from where it hangs.", (door.name,)))  # fmt: skip
    problems += [Problem("door-camera", f"{name}: no camera watches it.", (name,))
                 for name in doors]  # fmt: skip
    floor = list(open_points(layout, GRID_MM))
    return _judged(layout, needs, chosen, doorways, lit, problems, see, floor)


def _judged(layout: Layout, needs: CameraNeeds, chosen: Sequence[tuple[Placement, Spot, str]],
            doorways: Sequence[Point], lit: LightPlan | None, problems: list[Problem],
            see: Callable[[float], _Sight], floor: Sequence[Point]) -> CameraPlan:  # fmt: skip
    """The plan for named cameras in their places, those at ``doorways`` first."""
    covered, gaps = 100.0, tuple[Point, ...]()
    if needs.floor and floor:
        have = 0
        for p, s, _ in chosen:
            have |= _sees(see(s.z_mm), needs, p, floor)
        gaps = tuple(q for n, q in enumerate(floor) if not have >> n & 1)
        covered = math.floor(1000 * (1 - len(gaps) / len(floor))) / 10
        if covered < needs.covered_pct:
            problems.append(Problem(
                "camera-gap", f"The cameras {needs.floor} people over {covered:g} % of the open "
                f"floor; {needs.covered_pct:g} % is asked for.", (needs.floor,)))  # fmt: skip

    cameras, body = [], needs.body()
    for p, s, job in chosen:
        name = p.name
        rack, long = nearest_rack(layout, needs.to, s)
        cameras.append(HungCamera(p, s, job, rack, long))
        problems += cable_problems("camera-cable", name, needs.to, rack, long, needs.cable_m)
    problems += check_drops([(c.name, body, c.spot) for c in cameras])
    if needs.sensitivity:
        if lit:
            faces = [[q] for q in doorways]
            faces += [_thin(floor, _sees(see(c.spot.z_mm), needs, c.placement, floor))
                      for c in cameras[len(doorways):]]  # fmt: skip
            cameras = _lit(cameras, faces, lit)
        problems += _too_dark(cameras, needs)
    devices = [Device(c.name, c.spot.at[0], c.spot.at[1], needs.type, height_mm=c.spot.z_mm)
               for c in cameras]  # fmt: skip
    out = replace(layout, devices=[*layout.devices, *devices])
    return CameraPlan(out, needs, tuple(cameras), covered, gaps, tuple(problems))


def _thin(floor: Sequence[Point], sees: int) -> list[Point]:
    """One of the places a camera sees in each square of ``LIT_MM``."""
    out: dict[tuple[int, int], Point] = {}
    for n, q in enumerate(floor):
        if sees >> n & 1:
            out.setdefault((math.floor(q[0] / LIT_MM), math.floor(q[1] / LIT_MM)), q)
    return list(out.values())


def _lit(cameras: Sequence[HungCamera], places: Sequence[Sequence[Point]],
         lit: LightPlan) -> list[HungCamera]:  # fmt: skip
    """The cameras, each with the least light on a face that looks at it from its places. From
    over 45 degrees above, it sees the top of a person more than the face, so that counts there."""
    z = target().face_m * 1000
    looks = [(q, z, None if math.dist(q, c.placement.at) < c.spot.z_mm - z
              else _bearing(q, c.placement.at))
             for c, at in zip(cameras, places, strict=True) for q in at]  # fmt: skip
    levels = iter(lit.on_faces(looks))
    return [replace(c, lux=min((next(levels) for _ in at), default=None))
            for c, at in zip(cameras, places, strict=True)]  # fmt: skip


def _too_dark(cameras: Sequence[HungCamera], needs: CameraNeeds) -> list[Problem]:
    """What keeps cameras from their tasks in the light they have, once for all alike."""
    asked = needs.sensitivity
    out: list[Problem] = []
    if asked is None or not cameras:
        return out
    if any(c.lux is None for c in cameras) and not needs.lights_off:
        out.append(Problem("camera-light", "The light for the cameras isn't worked out: no lights "
                           "are planned.", severity="warning"))  # fmt: skip
    for off in (False, True) if needs.lights_off else (False,):
        alike: dict[tuple[str, str], list[Problem]] = {}
        for c in cameras:
            lux = 0.0 if off else c.lux
            if lux is None:
                continue
            job = needs.floor if c.job == "floor" else needs.doors
            for p in check_light(c.placement, asked, lux=lux, task=job, margin=needs.light_factor):
                alike.setdefault((p.kind, p.message.removeprefix(c.name)), []).append(p)
        for (kind, said), of in alike.items():
            more = f" and {len(of) - 1} more" if of[1:] else ""
            when = "With the lights off, " if off else ""
            out.append(Problem(f"camera-{kind}", f"{when}{of[0].refs[0]}{more}{said}",
                               tuple(p.refs[0] for p in of), of[0].severity))  # fmt: skip
    return out


def _edges(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    return list(zip(outline, [*outline[1:], outline[0]], strict=True))


def _bearing(a: Point, b: Point) -> float:
    """The way from one place to another in degrees, 0 east and 90 north."""
    return math.degrees(math.atan2(a[1] - b[1], b[0] - a[0])) % 360


def _tilt(needs: CameraNeeds, z_mm: float, far_mm: float) -> float:
    """How far down a camera looks so that the top of its picture meets the floor ``far_mm`` off."""
    half = needs.camera().vfov_deg / 2
    return round(min(90.0, half + math.degrees(math.atan2(z_mm, far_mm))), 1)


def _at_door(over: Overhead, needs: CameraNeeds, body: Body, see: Callable[[float], _Sight],
             door: Keepout) -> tuple[Placement, Spot] | None:  # fmt: skip
    """The camera that looks most squarely at a door."""
    outline = over.layout.floor.outline
    person, wall = _doorstep(bounding_box(door.outline), outline, IN_THE_DOORWAY_MM)
    square = _bearing(wall, person)
    camera, z = needs.camera(), needs.height_mm
    most = camera.distance_m(needs.doors) * 1000
    tries = [(abs(askew), abs(far - most * 0.6), askew, far)
             for askew in range(-_ASKEW_DEG, _ASKEW_DEG + 1, 10)
             for far in range(1000, math.ceil(most), 250)]  # fmt: skip
    for _, _, askew, far in sorted(tries):
        a = math.radians(square + askew)
        at = round(person[0] + far * math.cos(a), 1), round(person[1] - far * math.sin(a), 1)
        if not inside(at, outline):
            continue
        mount = Mount(height_m=z / 1000, tilt_deg=_tilt(needs, z, far + 1000))
        serves = task_range(camera, mount, needs.doors)
        if serves is None or not serves[0] * 1000 <= far <= serves[1] * 1000:
            continue
        spot = over.place(body, at, z)
        if spot and see(z).clear(at, person):
            return Placement(camera, mount, at, facing_deg=round(_bearing(at, person), 1)), spot
    return None


def _views(over: Overhead, needs: CameraNeeds, body: Body, see: Callable[[float], _Sight],
           floor: Sequence[Point]) -> Iterator[_View]:  # fmt: skip
    """Every camera that could hang over the floor, with what it sees."""
    camera = needs.camera()
    reach = camera.distance_m(needs.floor) * 1000
    done = set()
    for x, y in stations(over.layout):
        z = over.under_roof(body, (x, y), needs.height_mm)
        if z <= target().face_m * 1000:
            continue
        for look in _LOOKS_DEG:
            a = math.radians(look)
            ahead = x + _STEP_AWAY_MM * math.cos(a), y - _STEP_AWAY_MM * math.sin(a)
            spot = over.near(body, ahead, z)
            if spot is None or (spot.at, look) in done:
                continue
            done.add((spot.at, look))
            mount = Mount(height_m=z / 1000, tilt_deg=_tilt(needs, z, reach))
            p = Placement(camera, mount, spot.at, facing_deg=float(look))
            yield _View(p, spot, _sees(see(z), needs, p, floor))


def _sees(sight: _Sight, needs: CameraNeeds, p: Placement, floor: Sequence[Point]) -> int:
    """The places on the floor a camera serves the floor's task at, a bit for each."""
    serves = task_range(p.camera, p.mount, needs.floor)
    if serves is None:
        return 0
    near, far = serves[0] * 1000, serves[1] * 1000
    half = math.floor(p.camera.hfov_deg / 2)
    fan = [sight.reach(p.at, p.facing_deg + a, far) for a in range(-half, half + 1)]
    out = 0
    (x, y), face = p.at, p.facing_deg
    for n, (u, v) in enumerate(floor):
        away = math.hypot(u - x, v - y)
        if not near <= away <= far:
            continue
        off = (math.degrees(math.atan2(y - v, u - x)) - face + 180) % 360 - 180 + half
        if not 0 <= off <= 2 * half:
            continue
        # Between two looks, it sees as far as the shorter of them.
        if away <= min(fan[math.floor(off)], fan[math.ceil(off)]):
            out |= 1 << n
    return out


def _cover(views: list[_View], have: int, count: int, asked_pct: float, over: Overhead,
           body: Body) -> tuple[list[_View], int]:  # fmt: skip
    """The fewest views, picked one at a time, that see enough of the floor."""
    start, picked = have, list[_View]()
    enough = math.ceil(count * asked_pct / 100 - EPS)
    while have.bit_count() < enough and views:
        best = max(views, key=lambda v: (v.sees & ~have).bit_count())
        if not best.sees & ~have:
            break
        views.remove(best)
        if over.why_not(body, best.spot.at, best.spot.z_mm):
            continue  # a camera picked before hangs there
        over.hang(body, best.spot)
        picked.append(best)
        have |= best.sees
    for v in list(picked):
        rest = start
        for w in picked:
            rest |= w.sees if w is not v else 0
        if rest.bit_count() >= min(enough, have.bit_count()):
            picked.remove(v)
            have = rest
    return sorted(picked, key=lambda v: (v.spot.at[1], v.spot.at[0], v.placement.facing_deg)), have


def add_cameras(d: Drawing, plan: CameraPlan, *, fans: bool = True, avoid: Sequence[Box] = ()
                ) -> Drawing:  # fmt: skip
    """Draw the cameras on a hall's plan, with what each sees and the gaps.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it.
    plan
        The cameras.
    fans
        Whether to shade what each camera sees and mark the gaps.
    avoid
        Boxes the cameras' tags keep off.

    Returns
    -------
    Drawing
        The same drawing.
    """
    over, seen = Overhead(plan.layout), dict[float, _Sight]()
    symbols: list[Box] = []
    d.styles["camera-view"] = Style(opacity=0.12)
    for c in plan.cameras:
        p, z = c.placement, c.spot.z_mm
        slug = plan.needs.floor if c.job == "floor" else plan.needs.doors
        serves = task_range(p.camera, p.mount, slug)
        if fans and serves:
            sight = seen.setdefault(z, _Sight(over, z))
            half = p.camera.hfov_deg / 2
            looks = [p.start_deg + 2 * half * i / 90 for i in range(91)]
            far = [(a, sight.reach(p.at, a, serves[1] * 1000)) for a in looks]
            edge = tuple((p.at[0] + r * math.cos(math.radians(a)),
                          p.at[1] - r * math.sin(math.radians(a))) for a, r in far)  # fmt: skip
            color = "#2563eb" if c.job == "floor" else "#c2410c"
            d.add(Polygon((p.at, *edge), fill=color, stroke=None, style="camera-view", layer=LAYER))
    side = 0.4 * GRID_MM
    d.add(*(Rect(x - side, y - side, 2 * side, 2 * side, fill=GAP, stroke=None, layer="checks")
            for x, y in (plan.gaps if fans else ())))  # fmt: skip
    for c in plan.cameras:
        (x, y), a = c.placement.at, math.radians(c.placement.facing_deg)
        color = "#1d4ed8" if c.job == "floor" else "#9a3412"
        ux, uy = math.cos(a), -math.sin(a)
        nose = tuple((x + ux * f - uy * s, y + uy * f + ux * s)
                     for f, s in ((0, 0), (520, 260), (520, -260)))  # fmt: skip
        d.add(Group((Polygon(nose, fill=color, layer=LAYER),
                     Circle(x, y, 170, fill=color, layer=LAYER)),
                    title=c.name, meta=Meta.of(hung_key("camera", c.name), "camera")))  # fmt: skip
        symbols.append((x - 170, y - 170, x + 170, y + 170))
    tags = [Tag(c.placement.at, c.name, shape="box", layer=LAYER) for c in plan.cameras]
    for t in place(tags, size=260, obstacles=(*symbols, *avoid), rings=12):
        x0, y0, x1, y1 = t.box
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill="#ffffff", layer=LAYER), *t.shapes())
    return d
