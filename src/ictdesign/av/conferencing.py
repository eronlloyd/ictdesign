"""Conference cameras for A/V rooms: which seats each camera frames, the windows behind the
participants it sees, how steeply it looks down at the nearest face, and a camera plan.

A camera frames a seat when the seat is inside its widest horizontal field of view and close
enough that the participant still gets the pixels a readable face needs on the far end's screen.
``check`` finds the seats no camera frames:

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14)
>>> seats = arrange(room)
>>> hd = camera("fixed-hd")
>>> framing_reach_mm(hd)
4800.0
>>> [str(p) for p in check(room, [PlacedCamera("CAM-1", (3000, 100), hd)], seats)]
... # doctest: +NORMALIZE_WHITESPACE
['error (unframed): Conference 2.104: 5 seats (L5, L6, R5...) no camera frames: outside every
 field of view or too far for a readable face. Add a camera, or one with a narrower view.']

A PTZ camera's narrower widest view reaches every seat, and its zoom gives a close-up of any
talker:

>>> ptz = PlacedCamera("CAM-1", (3000, 100), camera("ptz-12x"))
>>> check(room, [ptz], seats)
[]

A window in the picture puts the participants against the light, and a camera mounted high
looks down on the nearest faces:

>>> from ictdesign.av.rooms import Opening
>>> sunny = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14,
...              openings=(Opening(3, 3000, 1500, kind="window", sill_mm=900),))
>>> high = PlacedCamera("CAM-1", (3000, 100), camera("ptz-12x"), height_mm=2100)
>>> for p in check(sunny, [high], seats):
...     print(p)  # doctest: +NORMALIZE_WHITESPACE
warning (backlit): Conference 2.104: CAM-1 looks toward the window on wall 3, so the
 participants sit against the light. Put the camera on the window wall, or shade the window
 during calls.
warning (camera-tilt): Conference 2.104: CAM-1 looks down 20.1° at the nearest face (L1), past
 15°. Mount it nearer eye height.

Every value is pending validation (#411).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from math import acos, atan2, cos, degrees, hypot, radians, sin, tan
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point, bounding_box
from ..precision import EPS, fmt
from .problems import Problem
from .rooms import Room
from .seating import Seat, SeatingPlan

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


__all__ = [
    "Camera",
    "CameraError",
    "PlacedCamera",
    "aim_deg",
    "camera",
    "camera_plan",
    "cameras",
    "check",
    "close_up_reach_mm",
    "framed",
    "framing_reach_mm",
    "px_per_m",
]

_GLAZING = ("window", "glazing")


class CameraError(ICTDesignError):
    """A camera or layout the library cannot make sense of."""


@dataclass(frozen=True, slots=True)
class Camera:
    """A conference camera class: its ``mount``, its widest horizontal field of view
    (``hfov_deg``), its narrowest fully zoomed in (``tele_hfov_deg``) and the pixels across its
    picture (``width_px``)."""

    slug: str
    name: str
    mount: str
    hfov_deg: float
    tele_hfov_deg: float
    width_px: int
    source: str

    @property
    def zooms(self) -> bool:
        """Whether it has an optical zoom."""
        return self.tele_hfov_deg < self.hfov_deg - EPS


@cache
def _cameras() -> dict[str, Camera]:
    return {
        r["slug"]: Camera(
            r["slug"],
            r["name"],
            r["mount"],
            float(r["hfov_deg"]),
            float(r["tele_hfov_deg"]),
            int(r["width_px"]),
            r["source"],
        )  # fmt: skip
        for r in data.rows("av_cameras", "camera")
    }


@cache
def _rule() -> dict:
    return data.rows("av_cameras", "rule")[0]


def cameras() -> list[Camera]:
    """Every camera class in ``data/av_cameras.toml``."""
    return list(_cameras().values())


def camera(slug: str) -> Camera:
    """A camera class by its slug, such as ``"ptz-12x"``."""
    try:
        return _cameras()[slug]
    except KeyError:
        raise CameraError(f"Unknown camera “{slug}”; one of {', '.join(_cameras())}.") from None


@dataclass(frozen=True, slots=True)
class PlacedCamera:
    """A camera in a room: its ``name``, ``position`` in plan (mm), class, the direction it
    points (``aim_deg``, counter-clockwise on the page from east; None: square into the room
    from its front wall) and its ``height_mm`` above the floor (None: the rule's default)."""

    name: str
    position: Point
    camera: Camera
    aim_deg: float | None = None
    height_mm: float | None = None


def aim_deg(room: Room, c: PlacedCamera) -> float:
    """The direction a camera points, in degrees counter-clockwise on the page from east."""
    if c.aim_deg is not None:
        return c.aim_deg
    nx, ny = room.front.outward
    return round(degrees(atan2(ny, -nx)), 3)  # into the room; the page's y points down


def px_per_m(cam: Camera, distance_mm: float) -> float:
    """The pixels across a meter at ``distance_mm`` in the camera's widest view."""
    if distance_mm <= 0:
        raise CameraError("Give a distance above zero.")
    return round(cam.width_px * 1000 / (2 * distance_mm * tan(radians(cam.hfov_deg / 2))), 1)


def framing_reach_mm(cam: Camera) -> float:
    """How far the camera's widest view keeps the least pixels per meter a readable face
    needs."""
    need = _rule()["min_px_per_m"]
    return round(cam.width_px * 1000 / (2 * need * tan(radians(cam.hfov_deg / 2))), 1)


def close_up_reach_mm(cam: Camera) -> float:
    """How far the camera, zoomed in all the way, still frames one talker head and
    shoulders."""
    return round(_rule()["close_up_mm"] / (2 * tan(radians(cam.tele_hfov_deg / 2))), 1)


def _off_axis_deg(room: Room, c: PlacedCamera, p: Point) -> tuple[float, float]:
    """A point's distance from the camera in plan and its angle off the camera's aim."""
    dx, dy = p[0] - c.position[0], p[1] - c.position[1]
    d = hypot(dx, dy)
    if d < EPS:
        return 0.0, 0.0
    a = radians(aim_deg(room, c))
    dot = (dx * cos(a) - dy * sin(a)) / d
    return d, degrees(acos(max(-1.0, min(1.0, dot))))


def _frames(room: Room, c: PlacedCamera, s: Seat) -> bool:
    d, off = _off_axis_deg(room, c, s.position)
    return off <= c.camera.hfov_deg / 2 + EPS and d <= framing_reach_mm(c.camera) + EPS


def framed(room: Room, cams: Sequence[PlacedCamera], seats: SeatingPlan) -> dict[str, list[str]]:
    """Each seat's label with the names of the cameras that frame it."""
    return {s.label: [c.name for c in cams if _frames(room, c, s)] for s in seats.seats}


def _shown(labels: Sequence[str]) -> str:
    return ", ".join(labels[:3]) + ("..." if len(labels) > 3 else "")


def check(room: Room, cams: Sequence[PlacedCamera], seats: SeatingPlan) -> list[Problem]:
    """The seats no camera frames (``unframed``), cameras that look toward a window
    (``backlit``), cameras that look down too steeply at the nearest face (``camera-tilt``) and
    zoom cameras that cannot close up on a talker in their view (``close-up``)."""
    rule = _rule()
    out: list[Problem] = []
    missed = [label for label, by in framed(room, cams, seats).items() if not by]
    if missed:
        out.append(Problem(
            "unframed",
            f"{room.name}: {len(missed)} seats ({_shown(missed)}) no camera frames: outside "
            "every field of view or too far for a readable face. Add a camera, or one with a "
            "narrower view.",
            refs=(room.name, *missed),
            source=cams[0].camera.source if cams else rule["source"],
        ))  # fmt: skip
    for c in cams:
        for o in room.openings:
            if o.kind not in _GLAZING:
                continue
            wall = room.wall(o.wall)
            a, b = o.jambs(wall)
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            if any(_off_axis_deg(room, c, p)[1] <= c.camera.hfov_deg / 2 + EPS
                   for p in (a, mid, b)):  # fmt: skip
                out.append(Problem(
                    "backlit",
                    f"{room.name}: {c.name} looks toward the {o.kind} on wall {o.wall}, so the "
                    "participants sit against the light. Put the camera on the window wall, or "
                    "shade the window during calls.",
                    refs=(room.name, c.name),
                    severity="warning",
                    source=rule["source"],
                ))  # fmt: skip
                break
        mine = [s for s in seats.seats if _frames(room, c, s)]
        height = rule["camera_mm"] if c.height_mm is None else c.height_mm
        near = min(mine, key=lambda s: _off_axis_deg(room, c, s.position)[0], default=None)
        d = max(_off_axis_deg(room, c, near.position)[0], EPS) if near else 0.0
        tilt = degrees(atan2(height - rule["eye_mm"], d)) if near else 0.0
        if near and tilt > rule["max_tilt_deg"] + EPS:
            out.append(Problem(
                "camera-tilt",
                f"{room.name}: {c.name} looks down {fmt(tilt, 'deg')} at the nearest face "
                f"({near.label}), past {rule['max_tilt_deg']}°. Mount it nearer eye height.",
                refs=(room.name, c.name, near.label),
                severity="warning",
                source=rule["source"],
            ))  # fmt: skip
        if c.camera.zooms:
            reach = close_up_reach_mm(c.camera)
            far = [s.label for s in seats.seats
                   if (v := _off_axis_deg(room, c, s.position))[1] <= c.camera.hfov_deg / 2 + EPS
                   and v[0] > reach + EPS]  # fmt: skip
            if far:
                out.append(Problem(
                    "close-up",
                    f"{room.name}: {c.name} cannot close up on {len(far)} seats "
                    f"({_shown(far)}): past {fmt(reach / 1000, 'm')} even "
                    "zoomed in. Add a camera nearer them, or one with more zoom.",
                    refs=(room.name, c.name, *far),
                    severity="warning",
                    source=rule["source"],
                ))  # fmt: skip
    return out


_FRAMED = "#1b64be"
MISSED = "#f18a59"
_GLASS = "#56a3d9"


def camera_plan(room: Room, cams: Sequence[PlacedCamera], seats: SeatingPlan) -> "Drawing":
    """The cameras' views in plan, as a fitted ``draw.Drawing`` in mm: the room's walls,
    windows and doors swinging (``spaces.walls.plan_shapes``), each camera's widest view out
    to its framing reach (stopped by the walls), each seat filled by whether a camera frames
    it, and a legend."""
    from ..draw import Circle, Drawing, Line, Polygon, Rect, Text
    from ..geometry.plan import fan_polygon, visibility
    from ..spaces.walls import plan_shapes

    d = Drawing(units="mm", stroke=20, font=250, title=f"{room.name}: camera views")
    walls = [(w.start, w.end) for w in room.walls]
    for c in cams:
        aim = aim_deg(room, c)
        half = c.camera.hfov_deg / 2
        rays = visibility(c.position, walls, radius_mm=framing_reach_mm(c.camera),
                          start_deg=aim - half, end_deg=aim + half, step_deg=2)  # fmt: skip
        d.add(Polygon(tuple(fan_polygon(c.position, rays)), stroke=_FRAMED, width=15,
                      fill="#dbe9fb", dash=True))  # fmt: skip
    hits = framed(room, cams, seats)
    for s in seats.seats:
        d.add(Rect(s.position[0] - 225, s.position[1] - 225, 450, 450,
                   fill=_FRAMED if hits[s.label] else MISSED, stroke="#0b0b0b",
                   width=10))  # fmt: skip
        d.add(Text(*s.position, s.label, 130, color="#ffffff", valign="middle"))
    d.add(*plan_shapes(room.walls, room.openings))
    for o in room.openings:
        if o.kind in _GLAZING:
            a, b = o.jambs(room.wall(o.wall))
            d.add(Line(*a, *b, stroke=_GLASS, width=120, layer="walls"))
    for c in cams:
        d.add(Circle(*c.position, 150, stroke="#ffffff", width=30, fill="#0b0b0b"))
        d.add(Text(c.position[0] + 250, c.position[1] + 250, c.name, 180, anchor="start"))
    x0 = bounding_box(room.outline)[0]
    y = (d.bounds() or (0, 0, 0, 0))[3] + 600
    missed = sum(1 for by in hits.values() if not by)
    count = "1 camera" if len(cams) == 1 else f"{len(cams)} cameras"
    d.add(Text(x0, y, f"{room.name} · {count} · {missed} of {len(seats.seats)} seats "
               "unframed", 220, anchor="start"))  # fmt: skip
    for k, (fill, text) in enumerate(((_FRAMED, "Seat a camera frames"),
                                      (MISSED, "Seat no camera frames"))):  # fmt: skip
        lx = x0 + k * 4200
        d.add(Rect(lx, y + 350, 300, 300, fill=fill, stroke="#0b0b0b", width=10))
        d.add(Text(lx + 400, y + 600, text, 180, anchor="start"))
    note = "Dashed: each camera's widest view, out to where a face is still readable."
    if any(o.kind in _GLAZING for o in room.openings):
        note += " Blue wall: window."
    if any(o.kind == "door" for o in room.openings):
        note += " Arc: door swing."
    d.add(Text(x0, y + 1150, note, 180, anchor="start"))
    return d.fit(400)
