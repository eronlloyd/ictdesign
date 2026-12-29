"""What hides what: the order to paint flat faces in, so that every one covers what is behind it.

A picture of solids is painted from the back to the front. Sorting faces by how far away their
middles are is quick, and wrong as soon as a long face passes a short one: a beam's middle can be
nearer than a post's while the beam itself runs behind the post. ``paint_order`` compares faces
only where they cover the same part of the picture, and there the answer is exact. Faces that
hide each other in a ring, or that run through each other, are cut along the plane of one of them
(Newell, Newell and Sancha's cut, chosen as in a binary space partition), so an order always
exists. Every other face stays whole, which keeps the drawing small, vector and editable.

Points are in the view: x to the right, y down the page, depth growing away from the viewer, as
``ifc.view.projection`` gives them.

>>> post = Surface(((0, -10, 5), (2, -10, 5), (2, 10, 5), (0, 10, 5)))
>>> beam = Surface(((-90, 0, -80), (3, 0, 8), (3, 2, 8), (-90, 2, -80)))
>>> [p.index for p in paint_order([post, beam])]  # the beam's middle is nearer, its end is not
[1, 0]

Three bars laid over each other in a ring have no order until one is cut:

>>> def bar(x0, y0, z0, x1, y1, z1):
...     return Surface(((x0, y0, z0), (x1, y1, z1), (x1 + 1, y1 + 1, z1), (x0 + 1, y0 + 1, z0)))
>>> ring = [bar(0, 0, 0, 10, 0.5, 9), bar(9, -1, 0, 5, 9, 9), bar(6, 9, 0, 1, -1, 9)]
>>> pieces = paint_order(ring)
>>> len(pieces), sum(p.whole for p in pieces)
(4, 2)
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from ..precision import COINCIDENT_MM

__all__ = ["Piece", "Surface", "paint_order"]

Point = tuple[float, float]  # x, y on the page
ViewPoint = tuple[float, float, float]  # x, y down the page, depth away from the viewer

TOUCH_MM = 0.05  # faces nearer than this to one plane are taken as in it, not one before the other
_PIVOTS = 6  # the faces tried as the one to cut a ring by
_BIN = 1.5  # a cell of the search grid, in typical face sizes


@dataclass(frozen=True, slots=True)
class Surface:
    """A flat face, or a round line when it has a ``width``.

    Attributes
    ----------
    outline
        The face's corners in the view, or a line's two ends.
    holes
        The corners of each hole.
    width
        A line's width; 0 for a face.
    """

    outline: tuple[ViewPoint, ...]
    holes: tuple[tuple[ViewPoint, ...], ...] = ()
    width: float = 0.0


@dataclass(frozen=True, slots=True)
class Piece:
    """One thing to paint: a surface, or a part of one.

    Attributes
    ----------
    index
        Which surface it is of.
    whole
        Whether it is all of the surface, which can then be painted from its own outline.
    parts
        The convex parts that make it up, as points on the page (a line's two ends for a line).
    edges
        The lines along it that are on the surface's own edge, not a cut.
    loop
        On the first piece of a face, all of the face: its outline, joined to each hole by a way
        there and back. Fill it before the piece's edges, whole or not. Nothing painted by then is
        in front of any of it, and the pieces that follow then show no gap where they meet.
    """

    index: int
    whole: bool
    parts: tuple[tuple[tuple[float, float], ...], ...]
    edges: tuple[tuple[tuple[float, float], tuple[float, float]], ...]
    loop: tuple[tuple[float, float], ...] = ()


# a convex part: its corners on the page, and whether the side from each corner to the next is on
# the surface's edge
_Part = tuple[list[Point], list[bool]]
_Loop = list[tuple[Point, bool]]  # an outline: each corner, and whether its side is an edge


@dataclass(slots=True)
class _Face:
    index: int
    parts: list[_Part]
    plane: tuple[float, float, float]  # depth = a x + b y + c
    norm: float  # turns a difference in depth into a distance from the plane
    box: tuple[float, float, float, float]
    width: float = 0.0
    line: tuple[Point, Point] | None = None
    whole: bool = True
    loop: tuple[Point, ...] = ()  # its outline, joined to its holes
    behind: set[int] = field(default_factory=set)  # faces it hides
    before: set[int] = field(default_factory=set)  # faces that hide it


def _box(parts: list[_Part]) -> tuple[float, float, float, float]:
    xs = [x for pts, _ in parts for x, _ in pts]
    ys = [y for pts, _ in parts for _, y in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _turn(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _area2(pts: Sequence[Point]) -> float:
    return sum(pts[i - 1][0] * p[1] - p[0] * pts[i - 1][1] for i, p in enumerate(pts))


def _plane(outline: Sequence[ViewPoint]) -> tuple[float, float, float] | None:
    """The plane of a face as depth over the page, or None when it is seen on edge."""
    nx = ny = nz = 0.0
    for i, (x1, y1, z1) in enumerate(outline):
        x0, y0, z0 = outline[i - 1]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    if abs(nz) <= COINCIDENT_MM * math.sqrt(nx * nx + ny * ny + nz * nz):
        return None
    a, b = -nx / nz, -ny / nz
    n = len(outline)
    c = sum(z - a * x - b * y for x, y, z in outline) / n
    return a, b, c


def _bridged(outer: list[Point], holes: list[list[Point]]) -> _Loop:
    """An outline with its holes joined to it by cuts, as one loop of (point, on the edge)."""
    loop = [(p, True) for p in outer]
    for hole in sorted(holes, key=lambda h: -max(p[0] for p in h)):
        k = max(range(len(hole)), key=lambda i: hole[i][0])
        ring = [(p, True) for p in hole[k:] + hole[:k]]
        start = ring[0][0]

        def clear(i: int, loop: _Loop = loop, start: Point = start) -> bool:
            p, n = loop[i][0], len(loop)
            before, after = loop[i - 1][0], loop[(i + 1) % n][0]
            if _turn(before, p, after) >= 0:  # the cut leaves inside the corner
                ok = _turn(before, p, start) > 0 and _turn(p, after, start) > 0
            else:
                ok = _turn(before, p, start) > 0 or _turn(p, after, start) > 0
            return ok and not any(
                _turn(p, start, loop[j][0]) * _turn(p, start, loop[(j + 1) % n][0]) < 0
                and _turn(loop[j][0], loop[(j + 1) % n][0], p)
                * _turn(loop[j][0], loop[(j + 1) % n][0], start)
                < 0
                for j in range(n)
            )

        near = sorted(range(len(loop)), key=lambda i: math.dist(loop[i][0], start))
        i = next((i for i in near if clear(i)), near[0])
        loop = [
            *loop[:i], (loop[i][0], False),
            *ring[:-1], ring[-1], (start, False),
            *loop[i:],
        ]  # fmt: skip
    return loop


def _convex(loop: _Loop) -> list[_Part]:
    """Convex parts of a loop of (point, whether the side to the next is on the edge)."""
    pts = [p for p, _ in loop]
    n = len(pts)
    if all(_turn(pts[i - 2], pts[i - 1], pts[i]) >= -COINCIDENT_MM for i in range(n)):
        return [(pts, [e for _, e in loop])]
    left = list(loop)
    parts: list[_Part] = []
    while len(left) > 3:
        n = len(left)
        for i in range(n):
            (a, _), (b, eb), (c, _) = left[i - 1], left[i], left[(i + 1) % n]
            if _turn(a, b, c) <= COINCIDENT_MM:
                continue
            if any(
                _turn(a, b, p) >= 0 and _turn(b, c, p) >= 0 and _turn(c, a, p) >= 0
                for p, _ in left
                if p not in (a, b, c)
            ):
                continue
            _join(parts, ([a, b, c], [left[i - 1][1], eb, False]))
            left[i - 1] = (a, False)
            del left[i]
            break
        else:  # what is left has no area, or is not a simple outline
            i = min(range(n), key=lambda i: abs(_turn(left[i - 1][0], left[i][0],
                                                      left[(i + 1) % n][0])))  # fmt: skip
            left[i - 1] = (left[i - 1][0], left[i - 1][1] and left[i][1])
            del left[i]
    if abs(_area2([p for p, _ in left])) > COINCIDENT_MM:
        _join(parts, ([p for p, _ in left], [e for _, e in left]))
    return parts


def _join(parts: list[_Part], new: _Part) -> None:
    """Add a part, joined to the last one when the two are convex together."""
    if parts:
        pts, edge = parts[-1]
        new_pts, new_edge = new
        n, m = len(pts), len(new_pts)
        for i in range(n):
            for j in range(m):
                if (edge[i] or new_edge[j] or pts[i] != new_pts[(j + 1) % m]
                        or pts[(i + 1) % n] != new_pts[j]):  # fmt: skip
                    continue
                k = [(i + 1 + t) % n for t in range(n)]
                q = [(j + 1 + t) % m for t in range(m)]
                both = [pts[t] for t in k[:-1]] + [new_pts[t] for t in q[:-1]]
                edges = [edge[t] for t in k[:-1]] + [new_edge[t] for t in q[:-1]]
                size = len(both)
                if all(_turn(both[t - 2], both[t - 1], both[t]) >= 0 for t in range(size)):
                    parts[-1] = (both, edges)
                    return
    parts.append(new)


def _ribbon(a: Point, b: Point, width: float) -> list[_Part]:
    """The strip a line of ``width`` covers on the page."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    ux, uy = -dy / n * width / 2, dx / n * width / 2
    pts = [(a[0] - ux, a[1] - uy), (b[0] - ux, b[1] - uy),
           (b[0] + ux, b[1] + uy), (a[0] + ux, a[1] + uy)]  # fmt: skip
    return [(pts, [False] * 4)]


def _face(index: int, s: Surface) -> _Face | None:
    if s.width > 0:
        (x0, y0, z0), (x1, y1, z1) = s.outline
        across = (x1 - x0) ** 2 + (y1 - y0) ** 2
        if across <= COINCIDENT_MM:
            return None  # seen from its end
        k = (z1 - z0) / across
        a, b = k * (x1 - x0), k * (y1 - y0)
        c = z0 - a * x0 - b * y0 - s.width / 2 * math.sqrt(1 + a * a + b * b)  # its near side
        line = ((x0, y0), (x1, y1))
        parts = _ribbon(*line, s.width)
        return _Face(index, parts, (a, b, c), math.sqrt(1 + a * a + b * b), _box(parts),
                     s.width, line)  # fmt: skip
    plane = _plane(s.outline)
    if plane is None:
        return None
    outer = [(x, y) for x, y, _ in s.outline]
    holes = [[(x, y) for x, y, _ in h] for h in s.holes]
    if _area2(outer) < 0:
        outer.reverse()
    holes = [h if _area2(h) < 0 else h[::-1] for h in holes]
    loop = _bridged(outer, holes) if holes else [(p, True) for p in outer]
    parts = _convex(loop)
    if all(_thin(p) for p, _ in parts):
        return None
    a, b, _ = plane
    return _Face(index, parts, plane, math.sqrt(1 + a * a + b * b), _box(parts),
                 loop=tuple(p for p, _ in loop))  # fmt: skip


def _thin(p: Sequence[Point]) -> bool:
    """Whether a part is too thin on the page to say what it hides, as a pipe's side is when it is
    seen almost on edge. Its lines would show over what is in front of it, so it is not painted."""
    xs, ys = [x for x, _ in p], [y for _, y in p]
    return abs(_area2(p)) <= 2 * TOUCH_MM * max(max(xs) - min(xs), max(ys) - min(ys))


def _overlap(p: list[Point], q: list[Point]) -> list[tuple[float, float]]:
    """Where two convex parts cover the same part of the page; empty when they only touch."""
    out = p
    for i, b in enumerate(q):
        ax, ay = q[i - 1]
        dx, dy = b[0] - ax, b[1] - ay
        side = [dx * (y - ay) - dy * (x - ax) for x, y in out]
        if min(side) >= 0:
            continue
        if max(side) <= 0:
            return []
        src, out = out, []
        for j, s in enumerate(side):
            t = side[j - 1]
            if (s < 0) != (t < 0):
                k = t / (t - s)
                (x0, y0), (x1, y1) = src[j - 1], src[j]
                out.append((x0 + k * (x1 - x0), y0 + k * (y1 - y0)))
            if s >= 0:
                out.append(src[j])
        if len(out) < 3:
            return []
    return [] if _thin(out) else out


def _compare(f: _Face, g: _Face) -> tuple[bool, bool]:
    """Whether ``f`` hides some of ``g``, and whether ``g`` hides some of ``f``."""
    a, b, c = (g.plane[k] - f.plane[k] for k in range(3))
    tol = TOUCH_MM * max(f.norm, g.norm)
    low = high = 0.0
    for p, _ in f.parts:
        for q, _ in g.parts:
            gaps = [a * x + b * y + c for x, y in _overlap(p, q)]
            if gaps:
                low, high = min(low, *gaps), max(high, *gaps)
    if f.width and g.width:  # two round lines cross without cutting each other
        return high > -low, -low > high
    return high > tol, low < -tol


def _relate(f: _Face, g: _Face, f_id: int, g_id: int) -> None:
    a, b = f.box, g.box
    if a[0] >= b[2] or b[0] >= a[2] or a[1] >= b[3] or b[1] >= a[3]:
        return
    f_hides, g_hides = _compare(f, g)
    if f_hides:
        f.behind.add(g_id)
        g.before.add(f_id)
    if g_hides:
        g.behind.add(f_id)
        f.before.add(g_id)


def _relate_all(faces: list[_Face]) -> None:
    """Compare the faces that share a cell of a grid over the page."""
    if len(faces) < 2:
        return
    sizes = sorted(max(f.box[2] - f.box[0], f.box[3] - f.box[1]) for f in faces)
    cell = max(sizes[len(sizes) // 2] * _BIN, sizes[-1] / 64, TOUCH_MM)
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    corner = []
    for i, f in enumerate(faces):
        x0, y0, x1, y1 = (math.floor(v / cell) for v in f.box)
        corner.append((x0, y0))
        for u in range(x0, x1 + 1):
            for v in range(y0, y1 + 1):
                grid[u, v].append(i)
    for (u, v), here in grid.items():
        for n, i in enumerate(here):
            for j in here[n + 1 :]:
                # a pair is compared once, in the first cell the two share
                if u == max(corner[i][0], corner[j][0]) and v == max(corner[i][1], corner[j][1]):
                    _relate(faces[i], faces[j], i, j)


def _rings(faces: list[_Face], members: list[int]) -> list[list[int]]:
    """The members from the back to the front, those that hide each other in a ring together
    (Tarjan's strongly connected components)."""
    inside = set(members)
    seen: dict[int, int] = {}
    low: dict[int, int] = {}
    stack: list[int] = []
    waiting: set[int] = set()
    out: list[list[int]] = []
    for root in members:
        if root in seen:
            continue
        seen[root] = low[root] = len(seen)
        stack.append(root)
        waiting.add(root)
        walk = [(root, iter(sorted(faces[root].behind & inside)))]
        while walk:
            i, hidden = walk[-1]
            for j in hidden:
                if j not in seen:
                    seen[j] = low[j] = len(seen)
                    stack.append(j)
                    waiting.add(j)
                    walk.append((j, iter(sorted(faces[j].behind & inside))))
                    break
                if j in waiting:
                    low[i] = min(low[i], seen[j])
            else:
                walk.pop()
                if walk:
                    low[walk[-1][0]] = min(low[walk[-1][0]], low[i])
                if low[i] == seen[i]:
                    ring = []
                    while True:
                        j = stack.pop()
                        waiting.discard(j)
                        ring.append(j)
                        if j == i:
                            break
                    out.append(sorted(ring))
    return out


def _side(f: _Face, pivot: _Face) -> tuple[bool, bool]:
    """Whether some of ``f`` is behind the pivot's plane, and some in front of it."""
    a, b, c = (f.plane[k] - pivot.plane[k] for k in range(3))
    tol = TOUCH_MM * max(f.norm, pivot.norm)
    gaps = [a * x + b * y + c for pts, _ in f.parts for x, y in pts]
    return max(gaps) > tol, min(gaps) < -tol


def _cut(f: _Face, pivot: _Face) -> list[_Face]:
    """``f`` cut along the pivot's plane: the part behind it, then the part in front."""
    a, b, c = (f.plane[k] - pivot.plane[k] for k in range(3))
    out = []
    if f.line:
        (x0, y0), (x1, y1) = f.line
        g0, g1 = a * x0 + b * y0 + c, a * x1 + b * y1 + c
        if g0 * g1 >= 0:  # only the strip's side is cut, which a line can't show
            return []
        k = g0 / (g0 - g1)
        m = (x0 + k * (x1 - x0), y0 + k * (y1 - y0))
        ends = ((f.line[0], m), (m, f.line[1]))
        for line in ends if g0 > 0 else ends[::-1]:
            if math.dist(*line) <= TOUCH_MM:
                return []
            strip = _ribbon(line[0], line[1], f.width)
            out.append(_Face(f.index, strip, f.plane, f.norm, _box(strip), f.width, line, False))
        return out
    for sign in (1.0, -1.0):
        parts: list[_Part] = []
        for pts, edge in f.parts:
            gaps = [sign * (a * x + b * y + c) for x, y in pts]
            new, new_edge, n = [], [], len(pts)
            for i in range(n):
                j = (i + 1) % n
                here, there = gaps[i], gaps[j]
                if here >= 0:
                    new.append(pts[i])
                    new_edge.append(edge[i])
                if (here < 0) != (there < 0):
                    k = here / (here - there)
                    (x0, y0), (x1, y1) = pts[i], pts[j]
                    new.append((x0 + k * (x1 - x0), y0 + k * (y1 - y0)))
                    new_edge.append(edge[i] if here < 0 else False)
            if len(new) >= 3 and abs(_area2(new)) > COINCIDENT_MM:
                parts.append((new, new_edge))
        if not parts:
            return []
        out.append(_Face(f.index, parts, f.plane, f.norm, _box(parts), whole=False,
                         loop=f.loop))  # fmt: skip
    return out


def _box_area(f: _Face) -> float:
    """The area of the box a face fits in on the page."""
    x0, y0, x1, y1 = f.box
    return (x1 - x0) * (y1 - y0)


def _split(faces: list[_Face], ring: list[int]) -> tuple[list[int], list[int], list[int]]:
    """A ring as what is behind one of its faces, that face, and what is in front of it."""

    def size(i: int) -> tuple[bool, float, int]:
        return faces[i].width > 0, -_box_area(faces[i]), i

    tried = sorted(ring, key=size)
    tried = tried[:: max(1, len(tried) // _PIVOTS)][:_PIVOTS]
    # A cut shows as a hairline when the picture is drawn small, so the small faces are cut and not
    # the slab that they go through.
    cuts = {i: sum(_box_area(faces[j]) for j in ring if j != i and all(_side(faces[j], faces[i])))
            for i in tried}  # fmt: skip
    at = min(tried, key=lambda i: (cuts[i], tried.index(i)))
    pivot = faces[at]
    back: list[int] = []
    middle = [at]
    front: list[int] = []
    added: list[int] = []
    for i in ring:
        if i == at:
            continue
        f = faces[i]
        behind, before = _side(f, pivot)
        halves = _cut(f, pivot) if behind and before else []
        if halves:
            for half, into in zip(halves, (back, front), strict=True):
                into.append(len(faces))
                added.append(len(faces))
                near = (f.behind | f.before) & (set(ring) | set(added[:-1]))
                faces.append(half)
                for j in near:
                    if faces[j].index != half.index:
                        _relate(half, faces[j], len(faces) - 1, j)
        elif behind and before:  # a strip cut along its side goes where its middle is
            (x0, y0), (x1, y1) = f.line or ((0.0, 0.0), (0.0, 0.0))
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            gap = sum((f.plane[k] - pivot.plane[k]) * v for k, v in enumerate((x, y, 1.0)))
            (back if gap > 0 else front).append(i)
        else:
            (back if behind else front if before else middle).append(i)
        if halves:
            # the pieces that follow must be compared with these, not with the face they were
            for j in f.behind | f.before:
                (faces[j].behind if j in f.before else faces[j].before).update(added[-2:])
    return back, middle, front


def paint_order(surfaces: Iterable[Surface]) -> list[Piece]:
    """The surfaces from the back to the front, cut only where no order exists without.

    Surfaces seen on edge, or so nearly that nothing shows of them, are left out. Two in one plane
    may come in either order.

    Parameters
    ----------
    surfaces
        The faces and lines, in the view.

    Returns
    -------
    list[Piece]
        What to paint, in order. The same surfaces always give the same order.
    """
    found = [f for i, s in enumerate(surfaces) if (f := _face(i, s)) is not None]
    _relate_all(found)
    out: list[Piece] = []
    begun: set[int] = set()
    todo: list[tuple[bool, list[int]]] = [(False, list(range(len(found))))] if found else []
    while todo:
        done, members = todo.pop()
        if done or len(members) == 1:
            for i in members:
                f = found[i]
                shown = f.parts if f.whole else [(p, e) for p, e in f.parts if not _thin(p)]
                if not shown:
                    continue
                parts = (f.line,) if f.line else tuple(tuple(p) for p, _ in shown)
                edges = tuple((p[k], p[(k + 1) % len(p)])
                              for p, edge in shown for k in range(len(p)) if edge[k])  # fmt: skip
                out.append(Piece(f.index, f.whole, parts, edges,
                                 () if f.index in begun else f.loop))  # fmt: skip
                begun.add(f.index)
            continue
        rings = _rings(found, members)
        if len(rings) > 1:
            todo.extend((False, ring) for ring in reversed(rings))
            continue
        back, middle, front = _split(found, rings[0])
        todo.extend((kind, part) for kind, part in ((False, front), (True, middle), (False, back))
                    if part)  # fmt: skip
    return out
