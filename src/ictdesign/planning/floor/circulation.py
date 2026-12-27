"""The open floor of a room as a network of lines, which walks and equipment both search (#994).

A ``Grid`` runs a line along every edge of what stands in a room. A shortest way square to the
building needs to turn only where two of its lines cross, so searching the crossings
(``routing.core.search``) gives exact lengths with few places to look at. What moves is a
point: each thing that stands in the room is first made larger by half of what has to pass it, along
x and along y.

``planning.floor.walks`` makes them larger by half a way all round. ``planning.floor.equipment``
has a grid for a load that points along x and one for a load that points along y, and joins them
where it can turn.

>>> grid = Grid((0, 0, 10, 10), [(4, -1, 6, 8)])
>>> grid.xs, grid.ys
([0, 4, 6, 10], [0, 8, 10])
>>> [grid.at(spot) for spot, _, _ in grid.steps((1, 0), 0)]
[(0, 0), (4, 8)]
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Iterator, Sequence

from ...geometry.plan import Box, Point

__all__ = ["Grid", "Spot"]

Spot = tuple[int, int]  # a place where two lines cross: the numbers of its x and y lines


class Grid:
    """The floor inside ``bounds`` that the ``solid`` boxes leave open, with a line along each of
    their edges and at each of the ``xs`` and ``ys`` asked for. A box's own edge is open."""

    def __init__(self, bounds: Box, solid: Sequence[Box], xs: Iterable[float] = (),
                 ys: Iterable[float] = ()):  # fmt: skip
        x0, y0, x1, y1 = bounds
        self.solid = solid
        all_x, all_y = {x0, x1, *xs}, {y0, y1, *ys}
        for a, b, c, d in solid:
            all_x |= {a, c}
            all_y |= {b, d}
        self.xs = sorted(x for x in all_x if x0 <= x <= x1)
        self.ys = sorted(y for y in all_y if y0 <= y <= y1)
        nx, ny = len(self.xs), len(self.ys)
        # whether each cell between lines, and each piece of a line, is shut
        self.cell = [[False] * ny for _ in range(nx)]
        self.across = [[False] * ny for _ in range(nx)]  # from (i, j) to (i + 1, j)
        self.along = [[False] * ny for _ in range(nx)]  # from (i, j) to (i, j + 1)
        self.spot = [[False] * ny for _ in range(nx)]
        for a, b, c, d in solid:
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

    def at(self, spot: Spot) -> Point:
        """Where a spot is."""
        return self.xs[spot[0]], self.ys[spot[1]]

    def find(self, place: Point) -> Spot | None:
        """The open spot at a place, if both its lines run there."""
        i, j = bisect_left(self.xs, place[0]), bisect_left(self.ys, place[1])
        if i < len(self.xs) and j < len(self.ys) and self.at((i, j)) == place and (
                not self.spot[i][j]):  # fmt: skip
            return i, j
        return None

    def steps(self, at: Spot, far_mm: float) -> Iterator[tuple[Spot, float, None]]:
        """The next spot each way along an open line, and how far that one then is."""
        (i, j), xs, ys = at, self.xs, self.ys
        if i + 1 < len(xs) and not self.across[i][j]:
            yield (i + 1, j), far_mm + xs[i + 1] - xs[i], None
        if i and not self.across[i - 1][j]:
            yield (i - 1, j), far_mm + xs[i] - xs[i - 1], None
        if j + 1 < len(ys) and not self.along[i][j]:
            yield (i, j + 1), far_mm + ys[j + 1] - ys[j], None
        if j and not self.along[i][j - 1]:
            yield (i, j - 1), far_mm + ys[j] - ys[j - 1], None
