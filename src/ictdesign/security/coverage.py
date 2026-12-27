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

``pixel_density`` is the most any camera gives a standing person's face at a point, in px/m,
seen past the occluders, and ``dori_scale`` steps it by the DORI tasks, so
``draw.heat.heat_grid`` draws it over a floor:

>>> round(pixel_density([c1], (4000, 4000)))
236
>>> dori_scale().names()
['Under detect', 'Detect', 'Observe', 'Recognize', 'Identify']

Every task value is a planning value marked ``needs_validation`` in its source.
"""

from collections.abc import Iterable, Sequence
from dataclasses import KW_ONLY, dataclass
from math import atan2, cos, degrees, hypot, radians, sin
from typing import TYPE_CHECKING

from ..draw import Circle, Drawing, Line, Polygon, Rect, Text
from ..draw.drawing import INK, annotation, standard_layers
from ..draw.fans import fan_bands
from ..draw.tags import Tag, place
from ..geometry.plan import Point, inside, visibility
from ..problems import Problem as BaseProblem
from .video import DORI, Camera, Mount, VideoError, slant_m, target, task, task_range, view

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.heat import StepScale
    from ..spaces.walls import Wall


__all__ = [
    "COLORS",
    "Gaps",
    "Placement",
    "Problem",
    "bands",
    "check",
    "coverage_plan",
    "dori_scale",
    "gaps",
    "pixel_density",
    "tasks_at_least",
]

COLORS = {"identify": "#b2182b", "recognize": "#ef8a62", "observe": "#fddbc7",
          "detect": "#d1e5f0", "monitor": "#eef4f8", "inspect": "#67001f"}  # fmt: skip
SYMBOL_MM = 450.0  # a camera symbol's length on the plan
TAG_MM = 250.0  # a camera tag's text height on the plan
GAP = "#542788"  # purple: apart from the red-to-blue bands
KEEP_OUT = "#bdbdbd"  # gray: floor that is not floor (a column, a shaft)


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


def bands(placement: Placement, tasks: Sequence[str] = DORI) -> list[tuple[str, float, float]]:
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


def pixel_density(
    placements: Iterable[Placement],
    at: Point,
    *,
    occluders: Sequence[tuple[Point, Point]] = (),
    person: str = "person",
) -> float | None:
    """The most pixel density (px/m) any of ``placements`` gives the face of a standing
    ``person`` (a ``video.target``) at the plan point ``at``, seen past ``occluders``; None
    where no camera sees a face there (outside every view, behind a wall or in the blind
    zone under a camera)."""
    t = target(person)
    best: float | None = None
    for p in placements:
        v = view(p.camera, p.mount, target=t)
        if not _sees(p, at, occluders, v.near_m * 1000, v.far_m * 1000):
            continue
        ground_m = hypot(at[0] - p.at[0], at[1] - p.at[1]) / 1000
        ppm = p.camera.px_per_m(slant_m(p.mount, ground_m, t.face_m))
        best = ppm if best is None else max(best, ppm)
    return best


def dori_scale(tasks: Sequence[str] = DORI) -> "StepScale":
    """A ``draw.heat.StepScale`` of pixel density with an edge at each of ``tasks``' px/m,
    colored as the coverage bands, each step named by the task it serves."""
    from ..draw.heat import StepScale

    ordered = sorted(tasks, key=lambda t: task(t).px_per_m)
    edges = tuple(task(t).px_per_m for t in ordered)
    colors = ("#f0f0f0", *(COLORS.get(t, "#cccccc") for t in ordered))
    labels = (f"Under {ordered[0]}", *(t.capitalize() for t in ordered))
    return StepScale(edges, colors, "px/m", labels)


@dataclass(frozen=True, slots=True)
class Gaps:
    """How much of an area some camera serves a task at: the ``task``, the share of grid
    points ``covered_pct``, and the ``uncovered`` points."""

    task: str
    covered_pct: float
    uncovered: tuple[Point, ...]
    grid_mm: float


def gaps(
    placements: Iterable[Placement],
    outline: Iterable[Point],
    task: str,
    *,
    occluders: Sequence[tuple[Point, Point]] = (),
    keep_out: Iterable[Sequence[Point]] = (),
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
    placements: Sequence[Placement],
    outline: Iterable[Point],
    task: str,
    *,
    occluders: Sequence[tuple[Point, Point]] = (),
    keep_out: Iterable[Sequence[Point]] = (),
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
    room_walls: "Sequence[Wall]",
    placements: Sequence[Placement],
    *,
    occluders: Sequence[tuple[Point, Point]] = (),
    keep_out: Iterable[Sequence[Point]] = (),
    task: str | None = None,
    outline: Sequence[Point] | None = None,
    title: str = "Camera coverage",
    grid_mm: float = 500.0,
    step_deg: float = 1.0,
    legend: bool = True,
) -> Drawing:
    """The plan of ``room_walls`` (``spaces.walls``) with each camera's bands, cut short behind
    the walls and ``occluders``, and, for ``task``, its gaps inside ``outline`` (less
    ``keep_out``) marked. With ``legend``, a legend to the east names each band, the gap
    marker and the share of the area served."""
    from ..spaces.walls import plan_shapes

    walls_as_segments = [(w.start, w.end) for w in room_walls]
    block = [*walls_as_segments, *occluders]
    d = Drawing(units="mm", title=title, layers=standard_layers("spaces", "security", "labels"))
    for p in placements:
        bs = bands(p)
        if not bs:
            continue
        rays = visibility(p.at, block, radius_mm=bs[-1][2], start_deg=p.start_deg,
                          end_deg=p.end_deg, step_deg=step_deg)  # fmt: skip
        keyed = [(far, t.capitalize(), COLORS.get(t, "#cccccc")) for t, _, far in bs]
        shapes, styles = fan_bands(p.at, rays, keyed, start_mm=bs[0][1],
                                   layer="security/video", prefix=f"{p.name}-fan")  # fmt: skip
        d.styles.update(styles)
        d.add(*shapes)
    d.add(*plan_shapes(room_walls))
    for a, b in occluders:
        d.add(Line(a[0], a[1], b[0], b[1], stroke=INK, width=60.0, layer="spaces/walls"))
    for k in keep_out:  # a column or shaft: not floor, drawn gray so its blank isn't a gap
        d.add(Polygon(tuple((float(x), float(y)) for x, y in k), fill=KEEP_OUT, stroke=INK,
                      width=20.0, layer="spaces/walls"))  # fmt: skip
    g = None
    if task and outline is not None:
        g = gaps(placements, outline, task, occluders=block, keep_out=keep_out, grid_mm=grid_mm)
        h = grid_mm * 0.3
        for x, y in g.uncovered:
            d.add(Rect(x - h, y - h, 2 * h, 2 * h, fill=GAP, layer="checks"))
    # Each camera: a symbol pointing where it faces, and its name in a box tag placed inside
    # the room, clear of every symbol (with a leader when it had to move off its camera).
    symbols = [_symbol(p.at, p.facing_deg) for p in placements]
    for shapes in symbols:
        d.add(*shapes)
    xs = [c for w in room_walls for c in (w.start[0], w.end[0])]
    ys = [c for w in room_walls for c in (w.start[1], w.end[1])]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    big, wall = 1e7, 300.0
    outside = (
        (x0 - big, y0 - big, x0 + wall, y1 + big),
        (x1 - wall, y0 - big, x1 + big, y1 + big),
        (x0 - big, y0 - big, x1 + big, y0 + wall),
        (x0 - big, y1 - wall, x1 + big, y1 + big),
    )
    boxes = tuple(_box(shapes) for shapes in symbols)
    tags = [Tag(p.at, p.name, shape="box", layer="security/video") for p in placements]
    for t in place(tags, size=TAG_MM, obstacles=boxes + outside, rings=12):
        bx0, by0, bx1, by1 = t.box
        d.add(Rect(bx0, by0, bx1 - bx0, by1 - by0, fill="#ffffff",
                   layer=annotation("security/video")))  # fmt: skip
        d.add(*t.shapes())
    if legend:
        used = [t for t in DORI[::-1] if any(t == b[0] for p in placements for b in bands(p))]
        d.add(*_legend(d, used, g, keep_out=bool(keep_out)))
    return d.fit(500)


def _symbol(at: Point, facing_deg: float, size_mm: float = SYMBOL_MM) -> list:
    """A camera on the plan: a dot at its mount and a wedge pointing the way it faces."""
    x, y = at

    def toward(deg: float, r: float) -> Point:
        return (x + r * cos(radians(deg)), y - r * sin(radians(deg)))

    wedge = (toward(facing_deg + 90, size_mm * 0.25), toward(facing_deg - 30, size_mm),
             toward(facing_deg + 30, size_mm), toward(facing_deg - 90, size_mm * 0.25))  # fmt: skip
    return [
        Polygon((wedge[0], wedge[3], wedge[1], wedge[2]), fill=INK, layer="security/video"),
        Circle(x, y, size_mm * 0.3, fill=INK, layer="security/video"),
    ]


def _box(shapes: list) -> tuple[float, float, float, float]:
    pts = [pt for s in shapes if isinstance(s, Polygon) for pt in s.points]
    pts += [(s.cx + k * s.r, s.cy + k * s.r) for s in shapes if isinstance(s, Circle)
            for k in (-1, 1)]  # fmt: skip
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))  # fmt: skip


def _legend(
    d: Drawing, used: list[str], g: Gaps | None, font: float = 250.0, *, keep_out: bool = False
) -> list:
    """The legend's shapes, its top left 1 m east of what ``d`` holds so far."""
    b = d.bounds()
    x, y = (b[2] + 1000, b[1]) if b else (0.0, 0.0)
    rows: list[tuple[str, str]] = [(COLORS.get(t, "#cccccc"), t.capitalize()) for t in used]
    if g is not None:
        rows.append((GAP, f"{g.task.capitalize()} not served"))
    if keep_out:
        rows.append((KEEP_OUT, "Not floor (kept out)"))
    notes = [f"{g.task.capitalize()}: {g.covered_pct:g} % of the area"] if g else []
    lines = ["Camera coverage", "Camera, pointing the way it faces", *[r[1] for r in rows], *notes]
    w = font * (2.4 + 0.62 * max(len(s) for s in lines))
    h = font * (1.6 * len(lines) + 0.8)
    out: list = [Rect(x, y, w, h, fill="#ffffff", stroke=INK, width=font / 12, layer="notes")]
    out.append(Text(x + font * 0.6, y + font * 1.2, lines[0], font, anchor="start", color=INK,
                    layer="notes"))  # fmt: skip
    cy = y + font * (1.2 + 1.6)
    out += [_scaled(sh, x + font * 0.75, cy - font * 0.3, font * 0.9 / SYMBOL_MM)
            for sh in _symbol((0.0, 0.0), 0.0)]  # fmt: skip
    out.append(Text(x + font * 2, cy, lines[1], font, anchor="start", color=INK, layer="notes"))
    for k, (color, name) in enumerate(rows, start=2):
        ty = y + font * (1.2 + 1.6 * k)
        out.append(Rect(x + font * 0.6, ty - font * 0.75, font, font, fill=color, stroke=INK,
                        width=font / 20, layer="notes"))  # fmt: skip
        out.append(Text(x + font * 2, ty, name, font, anchor="start", color=INK, layer="notes"))
    for k, note in enumerate(notes, start=len(rows) + 2):
        out.append(Text(x + font * 0.6, y + font * (1.2 + 1.6 * k), note, font, anchor="start",
                        color=INK, layer="notes"))  # fmt: skip
    return out


def _scaled(shape, dx: float, dy: float, k: float):
    """A legend copy of a symbol shape, scaled by ``k`` and moved by (dx, dy), on notes."""
    if isinstance(shape, Polygon):
        pts = tuple((dx + px * k, dy + py * k) for px, py in shape.points)
        return Polygon(pts, fill=shape.fill, layer="notes")
    return Circle(dx + shape.cx * k, dy + shape.cy * k, shape.r * k, fill=shape.fill,
                  layer="notes")  # fmt: skip
