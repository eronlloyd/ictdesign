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

The tasks' pixel densities are planning values from ``data/security_video.toml`` that need
validation (pending), and the camera is a made-up one: put your own in.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase

from ...cabling.devices import Device
from ...draw import Circle, Drawing, Polygon, Rect, Style
from ...draw.tags import Tag, place
from ...geometry.plan import Box, Point, bounding_box, grow_box, inside
from ...precision import EPS
from ...problems import Problem
from ...security.coverage import GAP, Placement
from ...security.video import Camera, Mount, target, task, task_range
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout
from ...spaces.hall import top_mm
from ...spaces.keys import rack_name
from .hang import STRUT_MM, Body, Overhead, Spot, check_drops
from .open_floor import _corridors
from .rules import RuleError
from .walks import _doorstep, _merged, _whole

__all__ = ["CameraNeeds", "CameraPlan", "HungCamera", "add_cameras", "place_cameras"]

GRID_MM = 500.0  # how far apart the places on the floor are that must be seen
LOOKS_DEG = tuple(range(0, 360, 45))  # the ways a camera over the floor may face
STEP_AWAY_MM = 300.0  # two cameras back to back each hang this far off the middle
ALONG_MM = 9000.0  # how far apart the places tried along a corridor are
IN_THE_DOORWAY_MM = 300.0  # where a person is identified, inside the wall
ASKEW_DEG = 30  # the most a door's camera looks from the side: a face turned farther is not known
BESIDE_MM = 200.0  # a person's middle comes no nearer than this to a cabinet
LAYER = "security/video"


@dataclass(frozen=True, slots=True)
class CameraNeeds:
    """What the cameras must do, and the camera: the task at every ``doors`` and over the ``floor``
    (either may be empty, for none), the share of the open floor it covers, the lens's height, the
    picture's size and how wide it looks. ``to`` names the racks a camera's cable may go to, ``*``
    standing for any letters, no farther than ``cable_m`` along the trays."""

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
    anchor: str = "beam-clamp"

    def __post_init__(self) -> None:
        for t in (self.doors, self.floor):
            if t:
                task(t)
        if not 0 < self.covered_pct <= 100:
            raise RuleError("cameras: covered_pct is over 0 and up to 100.")
        if self.height_mm <= target().face_m * 1000:
            raise RuleError("cameras: height_mm is to be over a person's face.")

    def body(self) -> Body:
        """What hangs."""
        return Body("camera", self.size_mm, self.size_mm, self.size_mm, self.weight_kg)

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
    (the door it watches, or ``floor``), and the ``rack`` its cable goes to, ``cable_m`` away."""

    placement: Placement
    spot: Spot
    job: str
    rack: str = ""
    cable_m: float = 0.0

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
                if abs(v) < 1e-12:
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
            if abs(det) > 1e-9:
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


def place_cameras(layout: Layout, needs: CameraNeeds | None = None) -> CameraPlan:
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

    Returns
    -------
    CameraPlan
        The cameras, with a problem for each door that can't be watched, for a floor covered less
        than asked, for a cable too long and for a support over its rating.
    """
    needs = needs or CameraNeeds()
    over, body = Overhead(layout), needs.body()
    sight: dict[float, _Sight] = {}
    problems: list[Problem] = []
    chosen: list[tuple[Placement, Spot, str]] = []
    floor = list(_open_points(layout))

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

    covered, gaps = 100.0, tuple[Point, ...]()
    if needs.floor and floor:
        have = 0
        for p, s, _ in chosen:
            have |= _sees(see(s.z_mm), needs, p, floor)
        picked, have = _cover(list(_views(over, needs, body, see, floor)), have, len(floor),
                              needs.covered_pct, over, body)  # fmt: skip
        chosen += [(v.placement, v.spot, "floor") for v in picked]
        gaps = tuple(q for n, q in enumerate(floor) if not have >> n & 1)
        covered = math.floor(1000 * (1 - len(gaps) / len(floor))) / 10
        if covered < needs.covered_pct:
            problems.append(Problem(
                "camera-gap", f"The cameras {needs.floor} people over {covered:g} % of the open "
                f"floor; {needs.covered_pct:g} % is asked for.", (needs.floor,)))  # fmt: skip

    cameras = []
    for n, (p, s, job) in enumerate(chosen, 1):
        name = f"CAM-{n:02d}"
        p = replace(p, camera=needs.camera(name))
        rack, long = _nearest(layout, needs.to, s)
        cameras.append(HungCamera(p, s, job, rack, long))
        if needs.to and not rack:
            problems.append(Problem(
                "camera-cable", f"{name}: no rack is named {' or '.join(needs.to)}.",
                (name,)))  # fmt: skip
        elif long > needs.cable_m:
            problems.append(Problem(
                "camera-cable", f"{name}: its cable to {rack} is {long:g} m long; the most is "
                f"{needs.cable_m:g} m.", (name,)))  # fmt: skip
    problems += check_drops([(c.name, body, c.spot) for c in cameras], anchor=needs.anchor)
    devices = [Device(c.name, c.spot.at[0], c.spot.at[1], "camera-fixed", height_mm=c.spot.z_mm)
               for c in cameras]  # fmt: skip
    out = replace(layout, devices=[*layout.devices, *devices])
    return CameraPlan(out, needs, tuple(cameras), covered, gaps, tuple(problems))


def _edges(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    return list(zip(outline, [*outline[1:], outline[0]], strict=True))


def _bearing(a: Point, b: Point) -> float:
    """The way from one place to another in degrees, 0 east and 90 north."""
    return math.degrees(math.atan2(a[1] - b[1], b[0] - a[0])) % 360


def _open_points(layout: Layout) -> Iterator[Point]:
    """The middle of each square of floor a person can stand on."""
    x0, y0, x1, y1 = layout.floor.bounds
    solid = _merged(_whole(r.box_mm) for r in layout.racks)
    solid += [bounding_box(k.outline) for k in layout.floor.keepouts
              if k.on_floor and k.kind not in ("door", "working-space", "reserved")]  # fmt: skip
    solid = [grow_box(b, BESIDE_MM) for b in solid]
    for j in range(math.ceil((y1 - y0) / GRID_MM)):
        for i in range(math.ceil((x1 - x0) / GRID_MM)):
            q = x0 + (i + 0.5) * GRID_MM, y0 + (j + 0.5) * GRID_MM
            if inside(q, layout.floor.outline) and not any(
                    a <= q[0] <= c and b <= q[1] <= d for a, b, c, d in solid):  # fmt: skip
                yield q


def _tilt(needs: CameraNeeds, z_mm: float, far_mm: float) -> float:
    """How far down a camera looks so that the top of its picture meets the floor ``far_mm`` off."""
    half = needs.camera().vfov_deg / 2
    return round(min(90.0, half + math.degrees(math.atan2(z_mm, far_mm))), 1)


def _at_door(over: Overhead, needs: CameraNeeds, body: Body, see, door: Keepout
             ) -> tuple[Placement, Spot] | None:  # fmt: skip
    """The camera that looks most squarely at a door."""
    outline = over.layout.floor.outline
    person, wall = _doorstep(bounding_box(door.outline), outline, IN_THE_DOORWAY_MM)
    square = _bearing(wall, person)
    camera, z = needs.camera(), needs.height_mm
    most = camera.distance_m(needs.doors) * 1000
    tries = [(abs(askew), abs(far - most * 0.6), askew, far)
             for askew in range(-ASKEW_DEG, ASKEW_DEG + 1, 10)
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


def _places(layout: Layout) -> list[Point]:
    """Where a camera over the floor may do well: the ends of every aisle, inside and just outside,
    and along the corridors and the walls."""
    out: list[Point] = []

    def along(box: Box, ends: Sequence[float]) -> None:
        x0, y0, x1, y1 = box
        k = 0 if x1 - x0 >= y1 - y0 else 1
        lo, hi = box[k], box[k + 2]
        mid = (box[1 - k] + box[3 - k]) / 2
        n = max(1, math.ceil((hi - lo) / ALONG_MM))
        for v in [lo + e for e in ends] + [hi - e for e in ends] + [
                lo + (hi - lo) * i / n for i in range(1, n)]:  # fmt: skip
            out.append((v, mid) if k == 0 else (mid, v))

    for *_, box in layout.aisles():
        along(box, (-600.0, 400.0))
    room = _whole(layout.floor.bounds, out=False)
    x0, y0, x1, y1 = room
    boxes = [r.box_mm for r in layout.racks]
    if not boxes:
        return [(x, y) for x in (x0 + 400, (x0 + x1) / 2, x1 - 400)
                for y in (y0 + 400, (y0 + y1) / 2, y1 - 400)]  # fmt: skip
    a, b = min(r[0] for r in boxes), min(r[1] for r in boxes)
    c, d = max(r[2] for r in boxes), max(r[3] for r in boxes)
    strips = [(x0, y0, a, y1), (c, y0, x1, y1), (x0, y0, x1, b), (x0, d, x1, y1)]
    for box in [*strips, *_corridors(layout, room, 6000)]:
        if min(box[2] - box[0], box[3] - box[1]) >= 600:
            along(box, (400.0,))
    return list(dict.fromkeys(out))


NUDGES = [(0.0, 0.0), *((x * m, y * m) for m in (300.0, 600.0, 900.0)
                        for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1)))]  # fmt: skip


def _views(over: Overhead, needs: CameraNeeds, body: Body, see,
           floor: Sequence[Point]) -> Iterator[_View]:  # fmt: skip
    """Every camera that could hang over the floor, with what it sees."""
    camera = needs.camera()
    reach = camera.distance_m(needs.floor) * 1000
    done = set()
    for x, y in _places(over.layout):
        z = min([needs.height_mm, *(r.low_mm - STRUT_MM - body.height_mm for r in over.roofs
                                    if r.box_mm[0] <= x <= r.box_mm[2]
                                    and r.box_mm[1] <= y <= r.box_mm[3])])  # fmt: skip
        if z <= target().face_m * 1000:
            continue
        for look in LOOKS_DEG:
            a = math.radians(look)
            u, v = x + STEP_AWAY_MM * math.cos(a), y - STEP_AWAY_MM * math.sin(a)
            tries = (over.place(body, (round(u + i, 1), round(v + j, 1)), z) for i, j in NUDGES)
            spot = next((s for s in tries if s), None)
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


def _nearest(layout: Layout, names: Iterable[str], spot: Spot) -> tuple[str, float]:
    """The nearest rack so named, and how long a cable to the foot of it is: up to the highest tray,
    along the trays square to the walls, and down."""
    tray = max((w.elevation_mm for w in layout.pathways), default=layout.floor.ceiling_mm)
    best = "", 0.0
    for r in layout.racks:
        name = rack_name(layout, r)
        if not any(fnmatchcase(name, n) for n in names):
            continue
        a, b, c, d = r.box_mm
        flat = abs((a + c) / 2 - spot.at[0]) + abs((b + d) / 2 - spot.at[1])
        long = round((flat + abs(tray - spot.z_mm) + max(tray, top_mm(r))) / 1000, 1)
        if not best[0] or long < best[1]:
            best = name, long
    return best


def add_cameras(d: Drawing, plan: CameraPlan, *, fans: bool = True) -> Drawing:
    """Draw the cameras on a hall's plan, with what each sees and the gaps.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it.
    plan
        The cameras.
    fans
        Whether to shade what each camera sees.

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
            for x, y in plan.gaps))  # fmt: skip
    for c in plan.cameras:
        (x, y), a = c.placement.at, math.radians(c.placement.facing_deg)
        color = "#1d4ed8" if c.job == "floor" else "#9a3412"
        ux, uy = math.cos(a), -math.sin(a)
        nose = tuple((x + ux * f - uy * s, y + uy * f + ux * s)
                     for f, s in ((0, 0), (520, 260), (520, -260)))  # fmt: skip
        d.add(Polygon(nose, fill=color, layer=LAYER), Circle(x, y, 170, fill=color, layer=LAYER))
        symbols.append((x - 170, y - 170, x + 170, y + 170))
    tags = [Tag(c.placement.at, c.name, shape="box", layer=LAYER) for c in plan.cameras]
    for t in place(tags, size=260, obstacles=tuple(symbols), rings=12):
        x0, y0, x1, y1 = t.box
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill="#ffffff", layer=LAYER), *t.shapes())
    return d
