"""Camera geometry for video surveillance: what a camera sees, how many pixels it puts on a
meter of target at each distance, and how far it serves each observation task (DORI: detect,
observe, recognize, identify), from ``[[task]]`` in ``data/security_video.toml``.

A ``Camera`` is its resolution and its horizontal field of view, given directly or worked out
from the lens focal length and the sensor width. The pixel density at a target falls with
distance, so each task has a farthest distance:

>>> cam = Camera("C1", h_px=1920, v_px=1080, hfov_deg=90)
>>> round(cam.width_m(10), 2), round(cam.px_per_m(10), 1)
(20.0, 96.0)
>>> {t: round(d, 1) for t, d in dori(cam).items()}
{'detect': 38.4, 'observe': 15.4, 'recognize': 7.7, 'identify': 3.8}

A lens gives the field of view: 4 mm on a 1/2.8 in sensor (5.6 mm wide) is 70 degrees:

>>> round(Camera("C2", h_px=2560, v_px=1440, focal_mm=4, sensor_w_mm=5.6).hfov_deg, 1)
70.0

A ``Mount`` puts the camera at a height, tilted down. ``view`` says where on the floor a
standing person (``[[target]]``) comes into view and where the camera loses their feet, and
``task_range`` the stretch of floor where the person's face is seen well enough for a task.
Distances are along the floor from the point under the camera; pixel density is taken at the
slant distance to the face, which is the planning approximation the observation categories are
used with:

>>> m = Mount(height_m=3.0, tilt_deg=20)
>>> v = view(cam, m)
>>> round(cam.vfov_deg, 1), round(v.near_m, 2), v.far_m
(58.7, 1.03, inf)
>>> [round(x, 2) for x in task_range(cam, m, "recognize")]
[1.03, 7.55]

The top of this view is above level, so a person is seen however far away they stand; tilted
down 35 degrees the camera loses their feet 30 m out:

>>> round(view(cam, Mount(height_m=3.0, tilt_deg=35)).far_m, 1)
30.4

Every task value is a planning value marked ``needs_validation`` in its source.
"""

from dataclasses import KW_ONLY, dataclass
from functools import cache
from math import atan, degrees, hypot, inf, radians, sqrt, tan

from ..data import rows
from ..errors import ICTDesignError
from ..precision import EPS

__all__ = [
    "DORI",
    "Camera",
    "GroundView",
    "Mount",
    "Target",
    "Task",
    "VideoError",
    "dori",
    "slant_m",
    "target",
    "task",
    "task_range",
    "tasks",
    "view",
]

DORI = ("detect", "observe", "recognize", "identify")


class VideoError(ICTDesignError):
    """A camera, mount or task that cannot be."""


@dataclass(frozen=True, slots=True)
class Task:
    """An observation task and the horizontal pixel density at the target it needs."""

    slug: str
    name: str
    px_per_m: float
    order: int
    source: str
    needs_validation: bool = False


@dataclass(frozen=True, slots=True)
class Target:
    """A target's planning heights above the floor: the top of the head and the face."""

    slug: str
    name: str
    head_m: float
    face_m: float
    source: str
    needs_validation: bool = False


@cache
def _tasks() -> dict[str, Task]:
    found = [Task(**{k: r[k] for k in Task.__slots__ if k in r})
             for r in rows("security_video", "task")]  # fmt: skip
    return {t.slug: t for t in sorted(found, key=lambda t: t.order)}


def tasks() -> list[Task]:
    """Every observation task, from the least pixel density to the most."""
    return list(_tasks().values())


def task(slug: str | Task) -> Task:
    """The task called ``slug`` (a ``Task`` is returned as it is)."""
    if isinstance(slug, Task):
        return slug
    try:
        return _tasks()[slug]
    except KeyError:
        raise VideoError(f"No task {slug!r}; use one of {', '.join(_tasks())}.") from None


@cache
def _targets() -> dict[str, Target]:
    return {r["slug"]: Target(**{k: r[k] for k in Target.__slots__ if k in r})
            for r in rows("security_video", "target")}  # fmt: skip


def target(slug: str = "person") -> Target:
    """The target called ``slug``."""
    try:
        return _targets()[slug]
    except KeyError:
        raise VideoError(f"No target {slug!r}; use one of {', '.join(_targets())}.") from None


@dataclass(frozen=True, slots=True)
class Camera:
    """A camera: its ``name``, its resolution (``h_px`` by ``v_px``) and its horizontal field of
    view, as ``hfov_deg`` or from ``focal_mm`` and ``sensor_w_mm``. The vertical field of view
    is ``vfov_deg``, or follows from the horizontal one and the aspect of the resolution."""

    name: str
    _: KW_ONLY
    h_px: int
    v_px: int
    hfov_deg: float = 0.0
    vfov_deg: float = 0.0
    focal_mm: float = 0.0
    sensor_w_mm: float = 0.0

    def __post_init__(self):
        if self.h_px <= 0 or self.v_px <= 0:
            raise VideoError(f"Camera {self.name}: give a resolution above zero.")
        if not self.hfov_deg:
            if self.focal_mm <= 0 or self.sensor_w_mm <= 0:
                raise VideoError(f"Camera {self.name}: give hfov_deg, or focal_mm and sensor_w_mm.")
            object.__setattr__(
                self, "hfov_deg", degrees(2 * atan(self.sensor_w_mm / (2 * self.focal_mm)))
            )
        if not 0 < self.hfov_deg < 180:
            raise VideoError(f"Camera {self.name}: hfov_deg must be between 0 and 180.")
        if not self.vfov_deg:
            half = atan(tan(radians(self.hfov_deg) / 2) * self.v_px / self.h_px)
            object.__setattr__(self, "vfov_deg", degrees(2 * half))
        if not 0 < self.vfov_deg < 180:
            raise VideoError(f"Camera {self.name}: vfov_deg must be between 0 and 180.")

    def width_m(self, distance_m: float) -> float:
        """How wide the view is at ``distance_m``, square to the camera's axis."""
        return 2 * distance_m * tan(radians(self.hfov_deg) / 2)

    def px_per_m(self, distance_m: float) -> float:
        """The horizontal pixel density on a target ``distance_m`` away."""
        if distance_m <= 0:
            raise VideoError("Give a distance above zero.")
        return self.h_px / self.width_m(distance_m)

    def distance_m(self, need: str | Task | float) -> float:
        """The farthest distance at which the camera gives a task's pixel density (or a
        density in px/m given as a number)."""
        ppm = need if isinstance(need, int | float) else task(need).px_per_m
        if ppm <= 0:
            raise VideoError("Give a pixel density above zero.")
        return self.h_px / (ppm * 2 * tan(radians(self.hfov_deg) / 2))


def dori(camera: Camera) -> dict[str, float]:
    """The farthest distance, in m, for each of the four DORI tasks."""
    return {t: camera.distance_m(t) for t in DORI}


@dataclass(frozen=True, slots=True)
class Mount:
    """Where a camera is mounted: its lens ``height_m`` above the floor and how far it is
    tilted down from level, ``tilt_deg``."""

    _: KW_ONLY
    height_m: float
    tilt_deg: float = 0.0

    def __post_init__(self):
        if self.height_m <= 0:
            raise VideoError("A mount needs a height above the floor.")
        if not -90 < self.tilt_deg <= 90:
            raise VideoError("tilt_deg must be above -90 and at most 90.")


@dataclass(frozen=True, slots=True)
class GroundView:
    """What a mounted camera sees of a target along the floor: ``near_m``, where the target's
    head comes into the bottom of the view, and ``far_m``, where its feet leave the top (inf
    when the top of the view is at or above level)."""

    near_m: float
    far_m: float

    @property
    def blind_m(self) -> float:
        """The floor under and in front of the camera where the target's head is not seen."""
        return self.near_m


def _down(angle_deg: float) -> float:
    return radians(angle_deg)


def view(camera: Camera, mount: Mount, *, target: str | Target = "person") -> GroundView:
    """Where along the floor a camera at ``mount`` sees a whole standing target."""
    t = globals()["target"](target) if isinstance(target, str) else target
    bottom = _down(mount.tilt_deg + camera.vfov_deg / 2)  # the lowest ray, below level
    top = _down(mount.tilt_deg - camera.vfov_deg / 2)  # the highest ray, below level
    drop = mount.height_m - t.head_m
    if bottom >= radians(90) - EPS:
        near = 0.0
    elif drop <= 0:
        # Mounted at or below head height: the head is in view as soon as it is in front of
        # the lowest ray, which rises toward it.
        near = 0.0 if bottom >= 0 else -drop / tan(-bottom)
    else:
        near = drop / tan(bottom) if bottom > 0 else inf
    far = mount.height_m / tan(top) if top > EPS else inf
    return GroundView(near, far)


def task_range(
    camera: Camera,
    mount: Mount,
    need: str | Task | float,
    *,
    target: str | Target = "person",
) -> tuple[float, float] | None:
    """The stretch of floor, nearest and farthest distance from the point under the camera,
    where a standing target is in view and its face gets ``need``'s pixel density, or None
    where there is none."""
    t = globals()["target"](target) if isinstance(target, str) else target
    v = view(camera, mount, target=t)
    reach = camera.distance_m(need)
    rise = abs(mount.height_m - t.face_m)
    if reach <= rise:
        return None
    far = min(v.far_m, sqrt(reach * reach - rise * rise))
    near = v.near_m
    if far <= near:
        return None
    return (near, far)


def slant_m(mount: Mount, ground_m: float, height_m: float) -> float:
    """The distance from the lens to a point ``height_m`` above the floor, ``ground_m`` along
    it."""
    return hypot(ground_m, mount.height_m - height_m)
