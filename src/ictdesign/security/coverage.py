"""Camera coverage on a plan: each camera's field of view in bands of the observation tasks it
serves (identify nearest, then recognize, observe and detect), cut short behind walls and
columns, and the gaps where no camera serves a task.

A ``Placement`` puts a ``video.Camera`` on a ``video.Mount`` at a point of the plan (mm, y down
the page), facing a direction (degrees counter-clockwise on the page, 0 east). ``bands`` says,
along the floor, where it serves each task for a standing person, from ``video.task_range``:

>>> from ictdesign.security.video import Camera, Mount
>>> cam = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
>>> c1 = Placement(cam, Mount(height_m=3.0, tilt_deg=15), (300, 300), facing_deg=-45)
>>> for t, a, b in bands(c1):
...     print(f"{t:10} {a / 1000:5.1f} {b / 1000:5.1f} m")
identify     1.2   4.9 m
recognize    4.9  10.1 m
observe     10.1  20.4 m
detect      20.4  51.2 m

``gaps`` samples the floor inside an outline on a grid and reports what share of it some
camera serves a task at, seen past the occluders (walls, as point pairs), and where it does
not:

>>> from ictdesign.spaces.floor import rect
>>> room = rect(0, 0, 12000, 8000)
>>> g = gaps([c1], room, "recognize", grid_mm=500)
>>> g.covered_pct, len(g.uncovered) > 0
(68.2, True)

``coverage_plan`` draws it: the walls, each camera's bands, and the gaps for a task marked.
Every task value is a planning value marked ``needs_validation`` in its source.
"""

from dataclasses import KW_ONLY, dataclass
from math import atan2, degrees, hypot

from ..draw import Circle, Drawing, Line, Rect, Text
from ..draw.drawing import INK, annotation, standard_layers
from ..draw.fans import fan_bands
from ..geometry.plan import Point, inside, visibility
from ..problems import Problem as BaseProblem
from .video import DORI, Camera, Mount, VideoError, task, task_range

__all__ = [
    "COLORS",
    "Gaps",
    "Placement",
    "Problem",
    "bands",
    "check",
    "coverage_plan",
    "gaps",
    "tasks_at_least",
]

COLORS = {"identify": "#b2182b", "recognize": "#ef8a62", "observe": "#fddbc7",
          "detect": "#d1e5f0", "monitor": "#eef4f8", "inspect": "#67001f"}  # fmt: skip


class Problem(BaseProblem):
    """A coverage problem: ``refs`` name the task and the cameras."""


@dataclass(frozen=True, slots=True)
class Placement:
    """A ``camera`` on its ``mount`` at the plan point ``at`` (mm), facing ``facing_deg``."""

    camera: Camera
    mount: Mount
    at: Point
    _: KW_ONLY
    facing_deg: float = 0.0

    @property
    def name(self) -> str:
        return self.camera.name

    @property
    def start_deg(self) -> float:
        return self.facing_deg - self.camera.hfov_deg / 2

    @property
    def end_deg(self) -> float:
        return self.facing_deg + self.camera.hfov_deg / 2


def bands(placement: Placement, tasks=DORI) -> list[tuple[str, float, float]]:
    """Where along the floor, in mm from the point under the camera, it serves each of
    ``tasks`` and no more demanding one: (task, near, far), the most demanding (nearest) first.
    A task it serves nowhere is left out."""
    start = None
    banded: list[tuple[str, float, float]] = []
    # The most demanding task is served nearest; each band starts where the one before ends.
    for t in sorted(tasks, key=lambda t: -task(t).px_per_m):
        r = task_range(placement.camera, placement.mount, t)
        if r is None:
            continue
        near, far = r[0] * 1000, r[1] * 1000
        a = near if start is None else max(near, start)
        if far > a:
            banded.append((t, a, far))
            start = far
    return banded


def tasks_at_least(slug: str) -> tuple[str, ...]:
    """``slug`` and the DORI tasks more demanding than it: a camera serving any of them serves
    ``slug`` too.

    >>> tasks_at_least("observe")
    ('observe', 'recognize', 'identify')
    """
    return DORI[DORI.index(slug) :] if slug in DORI else (slug,)


def _sees(p: Placement, q: Point, occluders, near_mm: float, far_mm: float) -> bool:
    dx, dy = q[0] - p.at[0], q[1] - p.at[1]
    d = hypot(dx, dy)
    if not near_mm <= d <= far_mm:
        return False
    angle = degrees(atan2(-dy, dx))
    off = (angle - p.start_deg) % 360
    if off > p.camera.hfov_deg:
        return False
    (_, reach), *_ = visibility(p.at, occluders, radius_mm=d + 1, start_deg=angle,
                                end_deg=angle, step_deg=1)  # fmt: skip
    return reach >= d - 1


@dataclass(frozen=True, slots=True)
class Gaps:
    """How much of an area some camera serves a task at: the ``task``, the share of grid
    points ``covered_pct``, and the ``uncovered`` points."""

    task: str
    covered_pct: float
    uncovered: tuple[Point, ...]
    grid_mm: float


def gaps(
    placements,
    outline,
    task: str,
    *,
    occluders=(),
    keep_out=(),
    grid_mm: float = 500.0,
) -> Gaps:
    """Sample the floor inside ``outline`` every ``grid_mm`` and find where no camera serves
    ``task`` (or a more demanding one), seen past ``occluders``. Points inside any outline of
    ``keep_out`` (a column, a shaft) are not floor and are not sampled."""
    if grid_mm <= 0:
        raise VideoError("Give a grid above zero.")
    pts = [(float(x), float(y)) for x, y in outline]
    holes = [[(float(x), float(y)) for x, y in k] for k in keep_out]
    wanted = tasks_at_least(task)
    reach = []
    for p in placements:
        served = [b for b in bands(p, wanted) if b[0] in wanted]
        if served:
            reach.append((p, min(b[1] for b in served), max(b[2] for b in served)))
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    total = 0
    missed: list[Point] = []
    y = min(ys) + grid_mm / 2
    while y < max(ys):
        x = min(xs) + grid_mm / 2
        while x < max(xs):
            q = (x, y)
            if inside(q, pts) and not any(inside(q, k) for k in holes):
                total += 1
                if not any(_sees(p, q, occluders, a, b) for p, a, b in reach):
                    missed.append(q)
            x += grid_mm
        y += grid_mm
    pct = round(100 * (total - len(missed)) / total, 1) if total else 0.0
    return Gaps(task, pct, tuple(missed), grid_mm)


def check(
    placements,
    outline,
    task: str,
    *,
    occluders=(),
    keep_out=(),
    required_pct: float = 100.0,
    grid_mm: float = 500.0,
) -> list[Problem]:
    """A problem when the cameras serve ``task`` over less than ``required_pct`` of the area."""
    g = gaps(placements, outline, task, occluders=occluders, keep_out=keep_out, grid_mm=grid_mm)
    if g.covered_pct >= required_pct:
        return []
    names = tuple(p.name for p in placements)
    return [Problem(
        "gap",
        f"The cameras serve {task} over {g.covered_pct:g} % of the area; {required_pct:g} % "
        f"is asked for. {len(g.uncovered)} sample points of {g.grid_mm:g} mm are not served.",
        (task, *names),
    )]  # fmt: skip


def coverage_plan(
    room_walls,
    placements,
    *,
    occluders=(),
    keep_out=(),
    task: str | None = None,
    outline=None,
    title: str = "Camera coverage",
    grid_mm: float = 500.0,
    step_deg: float = 1.0,
) -> Drawing:
    """The plan of ``room_walls`` (``spaces.walls``) with each camera's bands, cut short behind
    the walls and ``occluders``, and, for ``task``, its gaps inside ``outline`` (less
    ``keep_out``) marked."""
    from ..spaces.walls import plan_shapes

    walls_as_segments = [(w.start, w.end) for w in room_walls]
    block = [*walls_as_segments, *occluders]
    d = Drawing(units="mm", title=title, layers=standard_layers("spaces", "labels"))
    for p in placements:
        bs = bands(p)
        if not bs:
            continue
        rays = visibility(p.at, block, radius_mm=bs[-1][2], start_deg=p.start_deg,
                          end_deg=p.end_deg, step_deg=step_deg)  # fmt: skip
        legend = [(far, t.capitalize(), COLORS.get(t, "#cccccc")) for t, _, far in bs]
        shapes, styles = fan_bands(p.at, rays, legend, start_mm=bs[0][1],
                                   layer="security/video", prefix=f"{p.name}-fan")  # fmt: skip
        d.styles.update(styles)
        d.add(*shapes)
    d.add(*plan_shapes(room_walls))
    for a, b in occluders:
        d.add(Line(a[0], a[1], b[0], b[1], stroke=INK, width=60.0, layer="spaces/walls"))
    if task and outline is not None:
        g = gaps(placements, outline, task, occluders=block, keep_out=keep_out, grid_mm=grid_mm)
        h = grid_mm * 0.3
        for x, y in g.uncovered:
            d.add(Rect(x - h, y - h, 2 * h, 2 * h, fill="#d7301f", layer="checks"))
    for p in placements:
        x, y = p.at
        d.add(Circle(x, y, 150, fill=INK, layer="security/video"))
        d.add(Text(x + 250, y + 250, p.name, 250, color=INK, anchor="start",
                   layer=annotation("security/video")))  # fmt: skip
    return d.fit(500)
