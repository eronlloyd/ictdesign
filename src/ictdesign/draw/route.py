"""Orthogonal connector routing: paths of horizontal and vertical runs that go around boxes,
and nudging that spreads parallel runs sharing a channel so they do not lie on one another.

``orthogonal`` searches a sparse grid made from the ends and the boxes' sides (pushed out by
``margin``) with A*, counting length and a penalty per bend, so a route takes few turns and keeps
clear of the boxes. ``nudge`` then finds runs of several routes on the same line that overlap
and spaces them ``spacing`` apart about it, keeping each route's end points where they are.
This is the usual approach to orthogonal connector routing (a visibility graph, a shortest path
with bend costs, then a nudging pass), in pure Python.

>>> orthogonal((0, 3), (30, 3), [(10, 0, 10, 10)], margin=2)  # over the box: nearer
[(0, 3), (0, -2), (30, -2), (30, 3)]
"""

import heapq
import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable

from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, close

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x, y, width, height
_State = tuple[Point, tuple[int, int] | None]  # a point and the direction that reached it
_EPS = COINCIDENT_MM
_STEP_MM = 0.01  # points nearer than this are one point to a bend's measure


class RouteError(ICTDesignError, ValueError):
    """A bend that does not fit the room it is given."""


def _inside(x: float, y: float, b: Box) -> bool:
    bx, by, bw, bh = b
    return bx + _EPS < x < bx + bw - _EPS and by + _EPS < y < by + bh - _EPS


def crosses(p: Point, q: Point, b: Box) -> bool:
    """Whether the level or upright run from ``p`` to ``q`` passes through the inside of box
    ``b`` (x, y, width, height); a run along its edge doesn't.

    Parameters
    ----------
    p
        The run's start.
    q
        The run's end, level with or above or below ``p``.
    b
        The box, (x, y, width, height).

    Returns
    -------
    bool
        Whether it passes through the box.
    """
    bx, by, bw, bh = b
    (x1, y1), (x2, y2) = p, q
    if y1 == y2:
        lo, hi = sorted((x1, x2))
        return by + _EPS < y1 < by + bh - _EPS and lo < bx + bw - _EPS and hi > bx + _EPS
    lo, hi = sorted((y1, y2))
    return bx + _EPS < x1 < bx + bw - _EPS and lo < by + bh - _EPS and hi > by + _EPS


def simplify(points: list[Point]) -> list[Point]:
    """Drop repeated points and points in the middle of a straight run.

    Parameters
    ----------
    points
        The route's points.

    Returns
    -------
    list[tuple[float, float]]
        The points that are kept.
    """
    out: list[Point] = []
    for p in points:
        if out and math.isclose(out[-1][0], p[0]) and math.isclose(out[-1][1], p[1]):
            continue
        if len(out) >= 2:
            (ax, ay), (bx, by) = out[-2], out[-1]
            if (math.isclose(ax, bx) and math.isclose(bx, p[0])) or (
                math.isclose(ay, by) and math.isclose(by, p[1])
            ):
                out[-1] = p
                continue
        out.append(p)
    return out


@keywords("margin", "bend", "lines")
def orthogonal(start: Point, end: Point, boxes: list[Box], *, margin: float = 4.0,
               bend: float | None = None, lines: tuple[list[float], list[float]] = ([], []),
               ) -> list[Point]:  # fmt: skip
    """The shortest route of horizontal and vertical runs from ``start`` to ``end`` that keeps
    out of ``boxes``, with ``bend`` (default: twice the margin plus 10) added for each turn.
    ``lines`` adds x and y lines the route may run along, such as the middle of a channel.
    The ends must lie outside the boxes. Raises ValueError when no route exists.

    Parameters
    ----------
    start
        The route's start.
    end
        Its end.
    boxes
        Boxes to keep out of, (x, y, width, height) each.
    margin
        How far to keep from them.
    bend
        The cost of a turn; twice the margin plus 10 by default.
    lines
        x and y lines the route may run along.

    Returns
    -------
    list[tuple[float, float]]
        The route's points.

    Raises
    ------
    ValueError
        When no route exists.
    """
    for p in (start, end):
        if any(_inside(*p, b) for b in boxes):
            raise ICTDesignError(f"{p} is inside a box: route from outside it.")
    bend = 2 * margin + 10 if bend is None else bend
    xs = {start[0], end[0], *lines[0]}
    ys = {start[1], end[1], *lines[1]}
    for bx, by, bw, bh in boxes:
        xs |= {bx - margin, bx + bw + margin}
        ys |= {by - margin, by + bh + margin}
    xs_, ys_ = sorted(xs), sorted(ys)

    def free(x: float, y: float) -> bool:
        return not any(_inside(x, y, b) for b in boxes)

    def step(p: Point, axis: int, sign: int) -> Point | None:
        """The next grid point from p along an axis, if the run there is clear."""
        coords = xs_ if axis == 0 else ys_
        v = p[axis]
        k = bisect_right(coords, v) if sign > 0 else bisect_left(coords, v) - 1
        if not 0 <= k < len(coords):
            return None
        q = (coords[k], p[1]) if axis == 0 else (p[0], coords[k])
        if not free(*q) or any(crosses(p, q, b) for b in boxes):
            return None
        return q

    def h(p: Point) -> float:
        return abs(p[0] - end[0]) + abs(p[1] - end[1])

    # A* over (point, direction); direction is (axis, sign) or None at the start.
    start_state: _State = (start, None)
    best: dict[_State, float] = {start_state: 0.0}
    came: dict = {}
    heap: list[tuple[float, float, int, Point, tuple[int, int] | None]] = [
        (h(start), 0.0, 0, start, None)
    ]
    tie = 1
    while heap:
        _, cost, _, p, d = heapq.heappop(heap)
        if p == end:
            path = [p]
            state = (p, d)
            while state in came:
                state = came[state]
                path.append(state[0])
            return simplify(path[::-1])
        if cost > best.get((p, d), math.inf):
            continue
        for axis in (0, 1):
            for sign in (1, -1):
                if d is not None and d == (axis, -sign):
                    continue  # no doubling back
                q = step(p, axis, sign)
                if q is None:
                    continue
                nd = (axis, sign)
                c = cost + abs(q[0] - p[0]) + abs(q[1] - p[1])
                if d is not None and d != nd:
                    c += bend
                if c < best.get((q, nd), math.inf):
                    best[(q, nd)] = c
                    came[(q, nd)] = (p, d)
                    heapq.heappush(heap, (c + h(q), c, tie, q, nd))
                    tie += 1
    raise ICTDesignError(f"No route from {start} to {end} around the boxes.")


def nudge(routes: list[list[Point]], spacing: float) -> list[list[Point]]:
    """Routes with their overlapping parallel runs spread ``spacing`` apart about the line they
    shared, ordered so routes keep their order across the channel. A route's first and last
    points stay put, so the runs that end on them are not moved.

    Parameters
    ----------
    routes
        The routes.
    spacing
        The distance between runs that shared a line.

    Returns
    -------
    list[list[tuple[float, float]]]
        The routes, spread apart.
    """
    out = [list(r) for r in routes]
    for axis in (0, 1):  # 0: vertical runs (x fixed), 1: horizontal runs (y fixed)
        runs: dict[float, list[tuple[int, int, float, float]]] = {}
        for i, r in enumerate(out):
            for k in range(1, len(r) - 2):  # not the first or last run
                p, q = r[k], r[k + 1]
                if math.isclose(p[axis], q[axis]):
                    lo, hi = sorted((p[1 - axis], q[1 - axis]))
                    runs.setdefault(round(p[axis], 6), []).append((i, k, lo, hi))
        for at, found in runs.items():
            for cluster in _clusters(found):
                if len({i for i, *_ in cluster}) < 2:
                    continue
                # Order across the channel by where each route starts, then where it ends.
                cluster.sort(key=lambda s: (out[s[0]][0][1 - axis], out[s[0]][-1][1 - axis]))
                n = len(cluster)
                for j, (i, k, _, _) in enumerate(cluster):
                    v = at + (j - (n - 1) / 2) * spacing
                    for m in (k, k + 1):
                        x, y = out[i][m]
                        out[i][m] = (v, y) if axis == 0 else (x, v)
    return out


def _clusters(runs: list[tuple[int, int, float, float]]) -> list[list]:
    """Runs on one line grouped where their spans overlap."""
    runs = sorted(runs, key=lambda s: s[2])
    out: list[list] = []
    reach = -math.inf
    for s in runs:
        if out and s[2] < reach - _EPS:
            out[-1].append(s)
            reach = max(reach, s[3])
        else:
            out.append([s])
            reach = s[3]
    return out


@keywords("steps")
def s_curve(start: Point, end: Point, *, steps: int = 24) -> list[Point]:
    """A smooth S from ``start`` to ``end``, leaving and arriving level (a cubic Bézier with
    its control points half way across), as points for a polyline: how a cable fans out from a
    furcation to its legs, or gathers into a bundle.

    Parameters
    ----------
    start
        Where it starts.
    end
        Where it ends.
    steps
        How many straight steps.

    Returns
    -------
    list[tuple[float, float]]
        The points.

    Examples
    --------
    >>> s_curve((0, 0), (10, 4), steps=2)
    [(0.0, 0.0), (5.0, 2.0), (10.0, 4.0)]
    """
    (x0, y0), (x3, y3) = start, end
    xm = (x0 + x3) / 2
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3 * x0 + 3 * u * u * t * xm + 3 * u * t * t * xm + t**3 * x3
        y = u**3 * y0 + 3 * u * u * t * y0 + 3 * u * t * t * y3 + t**3 * y3
        out.append((round(x, 4), round(y, 4)))
    return out


def s_bend_run_mm(rise_mm: float, radius_mm: float) -> float:
    """The least run an S bend (``s_bend``) of radius ``radius_mm`` needs to rise
    ``rise_mm``: two quarter circles where it rises twice the radius or more, less where it
    rises less.

    Parameters
    ----------
    rise_mm
        How far the bend moves across, either way.
    radius_mm
        The radius of its two arcs.

    Returns
    -------
    float
        The least run, along.

    Examples
    --------
    >>> s_bend_run_mm(60, 25), round(s_bend_run_mm(10, 25), 3), s_bend_run_mm(0, 25)
    (50, 30.0, 0.0)
    """
    h = abs(rise_mm)
    if h >= 2 * radius_mm:
        return 2 * radius_mm
    return 2 * math.sqrt(max(0.0, radius_mm * h - h * h / 4))


def s_bend(start: Point, end: Point, radius_mm: float, *, step_deg: float = 5.0) -> list[Point]:
    """A cable's S bend from ``start`` to ``end``, leaving and arriving level, as it lies on a
    bench: an arc of ``radius_mm``, a straight, and an arc of ``radius_mm`` back, so it bends
    no tighter than that radius anywhere (unlike ``s_curve``, whose ends can bend tight). The
    run between the points must be at least ``s_bend_run_mm``.

    Parameters
    ----------
    start
        Where it starts.
    end
        Where it ends.
    radius_mm
        The radius of its arcs, to the cable's center line.
    step_deg
        The angle of each straight step on the arcs.

    Returns
    -------
    list[tuple[float, float]]
        The points.

    Raises
    ------
    RouteError
        The run is too short to rise that far at that radius.

    Examples
    --------
    >>> pts = s_bend((0, 0), (50, 60), 25)
    >>> pts[0], pts[-1], round(least_radius_mm(pts), 1)
    ((0.0, 0.0), (50.0, 60.0), 25.0)
    """
    (x0, y0), (x1, y1) = start, end
    run, h = abs(x1 - x0), abs(y1 - y0)
    sx = 1.0 if x1 >= x0 else -1.0
    sy = 1.0 if y1 >= y0 else -1.0
    r = float(radius_mm)
    if h < _EPS:
        return [(float(x0), float(y0)), (float(x1), float(y1))]
    need = s_bend_run_mm(h, r)
    if run < need - _EPS:
        raise RouteError(f"An S bend of radius {r:g} rising {h:g} needs a run of {need:.4g}, "
                         f"not {run:g}.")  # fmt: skip
    hi = math.pi / 2 if h >= 2 * r else math.acos(1 - h / (2 * r))
    lo = 0.0

    def along(t: float) -> float:  # the run an angle t gives, falling as t grows
        if t <= 0:
            return math.inf
        return 2 * r * math.sin(t) + (h - 2 * r * (1 - math.cos(t))) / math.tan(t)

    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if along(mid) > run else (lo, mid)
    t = hi
    n = max(6, math.ceil(math.degrees(t) / step_deg))  # smooth however gentle
    local = [(r * math.sin(t * k / n), r * (1 - math.cos(t * k / n))) for k in range(n + 1)]
    local += [(run - r * math.sin(t * k / n), h - r * (1 - math.cos(t * k / n)))
              for k in range(n, -1, -1)]  # fmt: skip
    out = [(float(x0), float(y0))]
    for x, y in local[1:-1]:
        q = (round(x0 + sx * x, 6), round(y0 + sy * y, 6))
        if math.dist(q, out[-1]) > _STEP_MM:  # the arcs meet where there is no straight
            out.append(q)
    return [*out, (float(x1), float(y1))]  # the ends exactly


def least_radius_mm(points: Iterable[Point]) -> float:
    """The tightest bend along a polyline: the least radius of a circle through three points
    in a row, to the line's center (``math.inf`` for a straight line). A curve drawn as a
    polyline of short steps gives its least radius of curvature.

    Parameters
    ----------
    points
        The polyline's points.

    Returns
    -------
    float
        The least radius.

    Examples
    --------
    >>> least_radius_mm([(0, 0), (10, 0), (20, 0)])
    inf
    >>> least_radius_mm([(10, 0), (0, 10), (-10, 0)])
    10.0
    """
    pts: list = []
    for p in points:  # a point drawn twice, or as good as, bends nothing
        if not pts or math.dist(p, pts[-1]) > _STEP_MM:
            pts.append(p)
    least = math.inf
    for a, b, c in zip(pts, pts[1:], pts[2:], strict=False):
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if close(cross, 0.0):
            continue
        r = math.dist(a, b) * math.dist(b, c) * math.dist(c, a) / (2 * abs(cross))
        least = min(least, r)
    return round(least, 4) if math.isfinite(least) else least


__all__ = [
    "Box",
    "Point",
    "RouteError",
    "crosses",
    "least_radius_mm",
    "nudge",
    "orthogonal",
    "s_bend",
    "s_bend_run_mm",
    "s_curve",
    "simplify",
]
