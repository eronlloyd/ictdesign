"""How far people walk in a laid-out hall: from anywhere on its floor to the nearest door (#994).

``walks`` reads a ``spaces.floor.Layout``: its outline, its racks, and its keepouts, of which the
doors are the ways out. People walk square to the building, around racks, columns and anything else
that stands on the floor, and only where the way is at least ``way_mm`` wide. A walk runs along the
middle of such a way, so nobody starts nearer to a wall or a rack than half its width, and it goes
out through the middle of the door. Walking square makes a walk no shorter than the path a person
would cut across an open floor.

``Walks.longest`` is the walk from the farthest place on the whole floor, not only from the racks or
from points on a grid: distances are worked out at every corner a walk can turn (with the search the
cables use, ``routing.core``), and the farthest place between corners follows from them, to the
millimeter. ``without`` blocks a door, ``to_rack`` gives the walk from a rack's front, and
``add_walk`` draws one on a floor plan.

A building code sets how far the longest may be, by occupancy group and sprinklers (IBC Table
1017.2). Which row applies, and how a walk is measured there, is for the architect and the authority
having jurisdiction to say. A rule file can hold the limit (``planning.floor.rules``, measure
``walk_m``).

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> door = Keepout("Exit", rect(0, 4500, 100, 1000), "door")
>>> room = Layout(Floor("Hall", rect(0, 0, 20_000, 10_000), [door]))
>>> far = walks(room).longest
>>> far.door, far.length_m, far.points[0]
('Exit', 24.085, (19542.5, 9542.5))
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cached_property
from itertools import pairwise, product

from ...draw import Circle, Drawing, Layer, Polyline, Text
from ...geometry.plan import Box, Point, bounding_box, inside
from ...routing.core import Found, search
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout, PlacedRack
from ...spaces.keys import rack_name
from .rules import RuleError

__all__ = ["OPEN_KINDS", "Walk", "Walks", "add_walk", "walks"]

OPEN_KINDS = ("door", "working-space")  # keepouts a person can walk through

Spot = tuple[int, int]  # a place where two lines cross: the numbers of its x and y lines


@dataclass(frozen=True, slots=True)
class Walk:
    """A walk to a ``door``: its ``length_mm``, and the ``points`` it starts at, turns at and ends
    at. ``containment_doors`` counts the doors of contained aisles it goes through on the way
    (``spaces.containment``), which make it no longer."""

    door: str
    length_mm: float
    points: tuple[Point, ...]
    containment_doors: int = 0

    @property
    def length_m(self) -> float:
        return self.length_mm / 1000


@dataclass(frozen=True)
class Walks:
    """Every walk to the ``doors`` of a ``layout``, along ways at least ``way_mm`` wide. Made by
    ``walks``."""

    layout: Layout
    doors: tuple[str, ...]
    way_mm: float
    _floor: _Open = field(repr=False, compare=False)

    @cached_property
    def _found(self) -> Found:
        return self._floor.search(self.doors)

    @cached_property
    def longest(self) -> Walk:
        """The walk from the place farthest from every door. Floor no walk reaches is left out:
        see ``cut_off``."""
        return self.walk(*self._floor.farthest(self._found.labels))

    @cached_property
    def cut_off(self) -> tuple[str, ...]:
        """The racks with no place in front of them that a walk reaches, by name. A column before a
        rack doesn't cut it off while there is a way beside the column."""
        return tuple(rack_name(self.layout, r) for r in self.layout.racks
                     if self._floor.front(r, self._found.labels) is None)  # fmt: skip

    def walk(self, x_mm: float, y_mm: float) -> Walk:
        """The walk from a place on the floor to the nearest door.

        Parameters
        ----------
        x_mm, y_mm
            The place. A place nearer to a rack, a column or a wall than half a way starts from the
            nearest point of the way.

        Returns
        -------
        Walk
            The walk.
        """
        return self._floor.walk((x_mm, y_mm), self._found.labels, self.doors)

    def to_rack(self, rack: str | PlacedRack) -> Walk:
        """The walk from the front of a rack to the nearest door.

        Parameters
        ----------
        rack
            The rack, or its name.

        Returns
        -------
        Walk
            The walk, from in front of the rack.

        Raises
        ------
        RuleError
            No rack has that name, or no walk reaches its front.
        """
        if isinstance(rack, str):
            found = next((r for r in self.layout.racks if rack_name(self.layout, r) == rack), None)
            if found is None:
                raise RuleError(f"No rack is called {rack}.")
            rack = found
        near = self._floor.front(rack, self._found.labels)
        if near is None:
            raise RuleError(f"No walk reaches the front of {rack_name(self.layout, rack)}.")
        return self.walk(*near)

    def without(self, door: str) -> Walks:
        """The walks with a door blocked.

        Parameters
        ----------
        door
            The door's name.

        Returns
        -------
        Walks
            The walks to the other doors.

        Raises
        ------
        RuleError
            There is no such door, no other, or no way to the others.
        """
        if door not in self.doors:
            raise RuleError(f"No door is called {door}; there are {', '.join(self.doors)}.")
        left = tuple(d for d in self.doors if d != door)
        if not left:
            raise RuleError(f"With {door} blocked, there is no way out.")
        return _made(self.layout, left, self.way_mm, self._floor)


def walks(layout: Layout, doors: str = "*", *, way_mm: float = 915) -> Walks:
    """The walks from anywhere on a layout's floor to its doors.

    Parameters
    ----------
    layout
        The layout. Its doors are the keepouts of kind ``"door"``.
    doors
        The doors to walk to, by name; ``*`` stands for any letters.
    way_mm
        The narrowest way people walk through. The default, 915 mm (36 in), is the clear width of an
        accessible route (ADA 2010 Standards, 403.5.1).

    Returns
    -------
    Walks
        The walks.

    Raises
    ------
    RuleError
        The layout has no such door, none can be reached, or its walls aren't square to the axes.
    """
    if way_mm <= 0:
        raise RuleError("A way has a width.")
    ways_out = [k for k in layout.floor.keepouts if k.kind == "door" and k.on_floor]
    if not ways_out:
        raise RuleError(f"{layout.floor.name} has no door, so no walk leads out of it.")
    names = tuple(dict.fromkeys(k.name for k in ways_out if fnmatchcase(k.name, doors)))
    if not names:
        raise RuleError(f"No door is called {doors}; there are "
                        f"{', '.join(k.name for k in ways_out)}.")  # fmt: skip
    return _made(layout, names, way_mm, _Open(layout, ways_out, way_mm))


def _made(layout: Layout, doors: tuple[str, ...], way_mm: float, floor: _Open) -> Walks:
    out = Walks(layout, doors, way_mm, floor)
    if not out._found.labels:
        raise RuleError(f"No way {way_mm:g} mm wide leads to {', '.join(doors)}.")
    return out


def add_walk(d: Drawing, walk: Walk, *, color: str = "#c2410c", layer: str = "walks") -> Drawing:
    """Draw a walk on a floor plan: its path, a ring where it starts, and its length there.

    Parameters
    ----------
    d
        The plan, from ``spaces.floor.floor_plan``.
    walk
        The walk.
    color
        The color.
    layer
        The layer to draw on, over the plan's own, so that a reader can hide it.

    Returns
    -------
    Drawing
        The plan, with the walk added.
    """
    d.layers.setdefault(layer, Layer(label="Walks"))
    said = f"{walk.length_m:.1f} m to {walk.door}"
    x, y = walk.points[0]
    d.add(Polyline(walk.points, stroke=color, width=60, dash=True, layer=layer, title=said))
    d.add(Circle(x, y, 220, fill="#ffffff", stroke=color, width=60, layer=layer, title=said))
    box = d.bounds()
    left = box is None or x < (box[0] + box[2]) / 2
    d.add(Text(x + (400 if left else -400), y, said, 420, color=color, layer=layer,
               anchor="start" if left else "end", halo="#ffffff"))  # fmt: skip
    return d


class _Open:
    """The floor the middle of a person's way can be on: the room and all that stands in it, with
    half a way taken off around each. Its lines run along every edge, so a shortest walk needs to
    turn only where two cross."""

    def __init__(self, layout: Layout, doors: Sequence[Keepout], way: float):
        self.half = half = way / 2
        outline = layout.floor.outline
        x0, y0, x1, y1 = _whole(bounding_box(outline), out=False)
        solid = _outside(outline)
        solid += _merged(_whole(r.box_mm) for r in layout.racks)
        solid += [_whole(bounding_box(k.outline)) for k in layout.floor.keepouts
                  if k.on_floor and k.kind not in OPEN_KINDS]  # fmt: skip
        self.solid = [(a - half, b - half, c + half, d + half) for a, b, c, d in solid]
        self.doors = [(k.name, *_doorstep(_whole(bounding_box(k.outline)), outline, half))
                      for k in doors]  # fmt: skip
        self.gates = [(a, b) for c in closures(layout) if c.containment.doors
                      for a, b, _ in c.ends()]  # fmt: skip
        xs = {x0 + half, x1 - half}
        ys = {y0 + half, y1 - half}
        for a, b, c, d in self.solid:
            xs |= {a, c}
            ys |= {b, d}
        for _, (x, y), _ in self.doors:
            xs.add(x)
            ys.add(y)
        self.xs = sorted(x for x in xs if x0 + half <= x <= x1 - half)
        self.ys = sorted(y for y in ys if y0 + half <= y <= y1 - half)
        nx, ny = len(self.xs), len(self.ys)
        # whether each cell between lines, and each piece of a line, is shut
        self.cell = [[False] * ny for _ in range(nx)]
        self.across = [[False] * ny for _ in range(nx)]  # from (i, j) to (i + 1, j)
        self.along = [[False] * ny for _ in range(nx)]  # from (i, j) to (i, j + 1)
        self.spot = [[False] * ny for _ in range(nx)]
        for a, b, c, d in self.solid:
            i0, i1 = bisect_left(self.xs, a), bisect_left(self.xs, c)
            j0, j1 = bisect_left(self.ys, b), bisect_left(self.ys, d)
            # lines strictly inside the box
            in_x = range(i0 + (i0 < nx and self.xs[i0] == a), i1)
            in_y = range(j0 + (j0 < ny and self.ys[j0] == b), j1)
            for i in range(i0, min(i1, nx)):
                for j in range(j0, min(j1, ny)):
                    self.cell[i][j] = True
                for j in in_y:
                    self.across[i][j] = True
            for i in in_x:
                for j in range(j0, min(j1, ny)):
                    self.along[i][j] = True
                for j in in_y:
                    self.spot[i][j] = True

    def search(self, doors: Sequence[str]) -> Found:
        """The way from every spot to the nearest of the doors."""
        starts = []
        for name, (x, y), _ in self.doors:
            i, j = bisect_left(self.xs, x), bisect_left(self.ys, y)
            if name in doors and i < len(self.xs) and j < len(self.ys) and (
                    self.at((i, j)) == (x, y) and not self.spot[i][j]):  # fmt: skip
                starts.append(((i, j), self.half))
        return search(starts, self._steps)

    def _steps(self, at: Spot, far: float) -> Iterator[tuple[Spot, float, None]]:
        """The next spot each way along an open line, and how far that one then is."""
        (i, j), xs, ys = at, self.xs, self.ys
        if i + 1 < len(xs) and not self.across[i][j]:
            yield (i + 1, j), far + xs[i + 1] - xs[i], None
        if i and not self.across[i - 1][j]:
            yield (i - 1, j), far + xs[i] - xs[i - 1], None
        if j + 1 < len(ys) and not self.along[i][j]:
            yield (i, j + 1), far + ys[j + 1] - ys[j], None
        if j and not self.along[i][j - 1]:
            yield (i, j - 1), far + ys[j] - ys[j - 1], None

    def _path(self, spot: Spot, far: dict[Spot, float], step: Point) -> list[Point]:
        """A shortest way to a door from a spot, straight on where it can be. ``step`` is the way
        the walk was going when it got there."""
        out = [self.at(spot)]
        while far[spot] > self.half:
            x, y = out[-1]
            on = [
                q for q, long, _ in self._steps(spot, far[spot]) if far[q] + long == 2 * far[spot]
            ]
            ways = [(self.xs[i] - x, self.ys[j] - y) for i, j in on]
            straight = [u * step[0] + v * step[1] > 0 for u, v in ways]
            k = straight.index(True) if True in straight else 0
            spot, step = on[k], ways[k]
            out.append(self.at(spot))
        return out

    def _pieces(self, far: dict[Spot, float],
                near: Box | None = None) -> Iterator[tuple[Spot, ...]]:  # fmt: skip
        """The spots, open pieces of line and open cells a walk reaches (``near`` a box, and some
        around it), each by its corners."""
        nx, ny = len(self.xs), len(self.ys)
        spots: Iterable[Spot] = far
        if near:
            a, b, c, d = near
            columns = range(max(0, bisect_left(self.xs, a) - 1), bisect_right(self.xs, c))
            rows = range(max(0, bisect_left(self.ys, b) - 1), bisect_right(self.ys, d))
            spots = (s for s in product(columns, rows) if s in far)
        for i, j in spots:
            yield ((i, j),)
            right = i + 1 < nx and not self.across[i][j]
            down = j + 1 < ny and not self.along[i][j]
            if right:
                yield (i, j), (i + 1, j)
            if down:
                yield (i, j), (i, j + 1)
            if i + 1 < nx and j + 1 < ny and not self.cell[i][j]:
                yield (i, j), (i + 1, j), (i, j + 1), (i + 1, j + 1)

    def farthest(self, far: dict[Spot, float]) -> Point:
        """The place farthest from the doors, given how far each spot is.

        A walk from inside an open cell leaves by one of its corners, so its length is the least of
        four that grow from the corners one for one. It is longest where the opposite corners are
        in balance: half the smaller of the two sums below."""
        best, longest = (0.0, 0.0), -1.0
        for corners in self._pieces(far):
            x0, y0 = self.at(corners[0])
            x1, y1 = self.at(corners[-1])
            w, h = x1 - x0, y1 - y0
            p, c = far[corners[0]], far[corners[-1]]
            a, b = (far[corners[1]], far[corners[2]]) if len(corners) == 4 else (
                (c, p) if w else (p, c))  # fmt: skip
            most = (min(p + c, a + b) + w + h) / 2
            if most > longest:
                longest = most
                best = (x0 + (c - p + a - b + 2 * w) / 4, y0 + (c - p + b - a + 2 * h) / 4)
        return best

    def at(self, spot: Spot) -> Point:
        return self.xs[spot[0]], self.ys[spot[1]]

    def front(self, r: PlacedRack, far: dict[Spot, float]) -> Point | None:
        """The place a walk reaches that is nearest to half a way before the middle of a rack's
        front: no farther to either side of the rack than a way, nor than two before it."""
        a, b, c, d = _whole(r.box_mm)
        h, x, y = self.half, (a + c) / 2, (b + d) / 2
        middle, zone = {
            "south": ((x, d + h), (a - 2 * h, d, c + 2 * h, d + 4 * h)),
            "north": ((x, b - h), (a - 2 * h, b - 4 * h, c + 2 * h, b)),
            "east": ((c + h, y), (c, b - 2 * h, c + 4 * h, d + 2 * h)),
            "west": ((a - h, y), (a - 4 * h, b - 2 * h, a, d + 2 * h)),
        }[r.facing]
        near = []
        for corners in self._pieces(far, zone):
            lo = [max(u, v) for u, v in zip(self.at(corners[0]), zone[:2], strict=True)]
            hi = [min(u, v) for u, v in zip(self.at(corners[-1]), zone[2:], strict=True)]
            if lo[0] <= hi[0] and lo[1] <= hi[1]:
                px, py = (min(max(m, u), v) for m, u, v in zip(middle, lo, hi, strict=True))
                near.append((_apart((px, py), middle), (px, py)))
        return min(near)[1] if near else None

    def walk(self, at: Point, far: dict[Spot, float], doors: Sequence[str]) -> Walk:
        """The walk from a place, or from the nearest one a walk reaches."""

        def by(corners: tuple[Spot, ...]) -> tuple[float, float, Point, Spot]:
            (x0, y0), (x1, y1) = self.at(corners[0]), self.at(corners[-1])
            here = min(max(at[0], x0), x1), min(max(at[1], y0), y1)
            long, spot = min((far[q] + _apart(here, self.at(q)), q) for q in corners)
            return _apart(at, here), long, here, spot

        _, long, here, spot = min(map(by, self._pieces(far)))
        x, y = self.at(spot)
        step = (0.0, y - here[1]) if y != here[1] else (x - here[0], 0.0)
        spots = self._path(spot, far, step)
        name, end = next((n, end) for n, step, end in self.doors
                         if n in doors and step == spots[-1])  # fmt: skip
        points = [here]
        for q in ((spots[0][0], here[1]), *spots, end):
            if q == points[-1]:
                continue
            if len(points) > 1 and _straight(points[-2], points[-1], q):
                points.pop()
            points.append(q)
        through = sum(_through(p, q, *gate) for p, q in pairwise(points) for gate in self.gates)
        return Walk(name, long, tuple(points), through)


def _through(p: Point, q: Point, a: Point, b: Point) -> bool:
    """Whether a straight stretch goes through the opening from ``a`` to ``b``."""
    flat = 0 if a[0] == b[0] else 1  # which of x and y the opening keeps
    lo, hi = sorted((p[flat], q[flat]))
    return lo < a[flat] <= hi and p[1 - flat] == q[1 - flat] and (
        a[1 - flat] < p[1 - flat] < b[1 - flat])  # fmt: skip


def _apart(p: Point, q: Point) -> float:
    return abs(p[0] - q[0]) + abs(p[1] - q[1])


def _straight(a: Point, b: Point, c: Point) -> bool:
    return a[0] == b[0] == c[0] or a[1] == b[1] == c[1]


def _whole(b: Sequence[float], *, out: bool = True) -> Box:
    """A box in whole millimeters, grown to them or shrunk."""
    a, b0, c, d = (round(v, 3) for v in b)
    low, high = (math.floor, math.ceil) if out else (math.ceil, math.floor)
    return low(a), low(b0), high(c), high(d)


def _merged(boxes: Iterator[Box]) -> list[Box]:
    """Racks side by side as one box each row."""
    out = sorted(boxes)
    for along in (0, 1):
        across = 1 - along
        out.sort(key=lambda b: (b[across], b[across + 2], b[along]))
        rows: list[Box] = []
        for b in out:
            last = rows[-1] if rows else (0, 0, 0, 0)
            if rows and (last[across], last[across + 2]) == (b[across], b[across + 2]) and (
                    b[along] <= last[along + 2]):  # fmt: skip
                c, d = max(last[2], b[2]), max(last[3], b[3])
                rows[-1] = last[0], last[1], c, d
            else:
                rows.append(b)
        out = rows
    return out


def _walls(outline: Sequence[Point]) -> list[tuple[Point, Point]]:
    around = [*outline, outline[0]]
    return [(p, q) for p, q in pairwise(around) if p != q]


def _outside(outline: Sequence[Point]) -> list[Box]:
    """What a room's bounds take in that the room doesn't."""
    if any(min(abs(p[0] - q[0]), abs(p[1] - q[1])) > 1 for p, q in _walls(outline)):
        raise RuleError("Walks need a room whose walls are square to the axes.")
    xs, ys = (sorted({round(p[k]) for p in outline}) for k in (0, 1))
    return [(a, b, c, d) for a, c in pairwise(xs) for b, d in pairwise(ys)
            if not inside(((a + c) / 2, (b + d) / 2), outline)]  # fmt: skip


def _doorstep(door: Box, outline: Sequence[Point], half: float) -> tuple[Point, Point]:
    """The middle of a door, half a way inside it and in the wall it stands in."""
    a, b, c, d = door
    mx, my = (a + c) / 2, (b + d) / 2

    def off(wall: tuple[Point, Point]) -> float:
        (x0, y0), (x1, y1) = wall
        x, y = min(max(mx, min(x0, x1)), max(x0, x1)), min(max(my, min(y0, y1)), max(y0, y1))
        return math.hypot(mx - x, my - y)

    (x0, y0), (x1, y1) = min(_walls(outline), key=off)
    if abs(x0 - x1) < abs(y0 - y1):
        inward = half if inside((x0 + 2, (y0 + y1) / 2), outline) else -half
        return (round(x0) + inward, my), (round(x0), my)
    inward = half if inside(((x0 + x1) / 2, y0 + 2), outline) else -half
    return (mx, round(y0) + inward), (mx, round(y0))
