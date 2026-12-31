"""Every arrangement of two kinds of block in a small room, by trying them all (X5 of #994).

Sizes are in units of 600 mm. It knows nothing of trays."""

from collections.abc import Callable, Sequence
from itertools import product

Column = tuple[int, int, int, int]
Size = tuple[int, int]
Need = tuple[int, int, int]  # the cabinets of an SU, the SUs, and the network cabinets


def _across(width: int, columns: Sequence[Column], sizes: Sequence[Size], aisle: Size,
            own: Sequence[int]) -> set[tuple]:  # fmt: skip
    """Every way to stand lines across the room: each line's kind and the columns in it."""
    found: set[tuple] = set()

    def clear(a: int, b: int) -> bool:
        return all(c[1] >= b or c[3] <= a or max(c[1] - a, b - c[3]) >= 1 for c in columns)

    def go(y: int, front: int, before: int | None, lines: tuple) -> None:
        if before is not None and width - y >= 1 and clear(y, width):
            found.add(lines)
        for kind, (_, depth) in enumerate(sizes):
            least, most = 1, width
            if before is not None:
                least = max(aisle[0], own[before], own[kind])
                most = max(aisle[1], least)
            for y0 in range(y + least, min(y + most, width - 1 - depth) + 1):
                if not clear(y, y0):
                    continue
                for way in (-front,) if front else (-1, 1):
                    tray = (y0, y0 + 1) if way < 0 else (y0 + depth - 1, y0 + depth)
                    if any(c[1] < tray[1] and c[3] > tray[0] for c in columns):
                        continue
                    hit = frozenset(c for c in columns if c[1] < y0 + depth and c[3] > y0)
                    go(y0 + depth, way, kind, (*lines, (kind, hit)))

    go(0, 0, None, ())
    return found


def _along(length: int, columns: Sequence[Column], sizes: Sequence[Size], corridor: Size,
           cabinets: Size) -> set[tuple]:  # fmt: skip
    """Every way to stand pairs of rows along the room: where each starts and how long it is."""
    found: set[tuple] = set()
    free, x = [], 0
    for a, b in sorted({(c[0], c[2]) for c in columns}):
        free += [(x, a)] if a > x else []
        x = max(x, b)
    free += [(x, length)] if x < length else []
    fewest, most = cabinets
    longs = sorted({w * n for w, _ in sizes for n in range(fewest, most + 1)
                    if all(fewest <= w * n // v <= most for v, _ in sizes)})  # fmt: skip

    def way(a: int, b: int, least: int) -> bool:
        return any(min(b, h) - max(a, g) >= least for g, h in free)

    def go(x: int, rows: tuple) -> None:
        if rows and len(rows) % 2 == 0 and way(x, length, 1):
            found.add(rows)
        for gap in range(corridor[0], corridor[1] + 1) if rows else range(1, length):
            if way(x, x + gap, corridor[0] if rows else 1):
                for long in longs:
                    if x + gap + long < length:
                        go(x + gap + long, (*rows, (x + gap, long)))

    go(0, ())
    return found


def _dealt(need: Sequence[Need], room: Callable[[tuple, int], int]
           ) -> Callable[[tuple, int], set[Size]]:  # fmt: skip
    """How many blocks of each kind the lines beside one corridor hold, every way to deal them."""
    known: dict[tuple, set[Size]] = {}

    def deal(lines: tuple, corridor: int) -> set[Size]:
        if not lines:
            return {(0, 0)}
        if (lines, corridor) not in known:
            out = set(deal(lines[1:], corridor))
            kind = lines[0][0]
            su, sus, network = need[kind]
            whole = places = 0
            for n, line in enumerate(lines, 1):
                if line[0] != kind:
                    break
                for row in (2 * corridor, 2 * corridor + 1):
                    whole += room(line, row) // su
                    places += room(line, row)
                if whole >= sus and places >= su * sus + network:
                    out |= {(a + (kind == 0), b + (kind == 1))
                            for a, b in deal(lines[n:], corridor)}  # fmt: skip
                    break
            known[lines, corridor] = out
        return known[lines, corridor]

    return deal


def every_count(length: int, width: int, columns: Sequence[Column], sizes: Sequence[Size],
                need: Sequence[Need], own: Sequence[int], *, aisle: Size = (2, 3),
                corridor: Size = (2, 3), cabinets: Size = (2, 6)) -> set[Size]:  # fmt: skip
    """How many blocks of each of the two kinds a room can hold together, every way there is.
    ``own`` is the narrowest aisle beside each kind."""
    lines = _across(width, columns, sizes, aisle, own)
    best: set[Size] = set()
    for rows in _along(length, columns, sizes, corridor, cabinets):

        def room(line: tuple, n: int, rows: tuple = rows) -> int:
            (kind, hit), (x, long) = line, rows[n]
            wide = sizes[kind][0]
            k = long // wide
            start = x if n % 2 else x + long - k * wide
            return sum(all(c[0] >= start + (i + 1) * wide or c[2] <= start + i * wide for c in hit)
                       for i in range(k))  # fmt: skip

        deal = _dealt(need, room)
        for across in lines:
            ways = {(0, 0)}
            for m in range(len(rows) // 2):
                ways = {(a + c, b + d) for (a, b), (c, d) in product(ways, deal(across, m))}
            best |= ways
    return best


def ruled_count(length: int, width: int, columns: Sequence[Column], sizes: Sequence[Size],
                need: Sequence[Need], own: Sequence[int], mda: tuple[int, set[int]],
                keep: set[int], *, aisle: Size = (2, 3), corridor: Size = (2, 3),
                cabinets: Size = (2, 6)) -> set[Size]:  # fmt: skip
    """The same with an MDA of so many cabinets of the first kind's size, in rows of its own from
    those numbered, and the second kind of block only in the rows ``keep`` (Y6 of #994)."""
    places, first = mda
    best: set[Size] = set()
    lines_of = _across(width, columns, sizes, aisle, own)
    for rows in _along(length, columns, sizes, corridor, cabinets):
        across = len(rows)
        for lines in lines_of:

            def room(n: int, row: int, lines: tuple = lines, rows: tuple = rows) -> int:
                (kind, hit), (x, long) = lines[n], rows[row]
                wide = sizes[kind][0]
                k = long // wide
                start = x if row % 2 else x + long - k * wide
                return sum(all(c[0] >= start + (i + 1) * wide or c[2] <= start + i * wide
                               for c in hit) for i in range(k))  # fmt: skip

            def deal(m: int, a: int, lines: tuple = lines, across: int = across) -> set[Size]:
                """Every number of blocks beside a corridor from a line on."""
                if a >= len(lines):
                    return {(0, 0)}
                out = set(deal(m, a + 1))
                kind = lines[a][0]
                su, sus, network = need[kind]
                whole = there = 0
                for z in range(a, len(lines)):
                    if lines[z][0] != kind or z * across + 2 * m + 1 in first:
                        break
                    for side in (0, 1):
                        number = z * across + 2 * m + side + 1
                        if kind == 0 or number in keep:
                            whole += room(z, 2 * m + side) // su
                            there += room(z, 2 * m + side)
                    if whole >= sus and there >= su * sus + network:
                        out |= {(p + (kind == 0), q + (kind == 1)) for p, q in deal(m, z + 1)}
                        break
                return out

            ways = {(0, 0)}
            for m in range(across // 2):
                ways = {(a + c, b + d) for (a, b), (c, d) in product(ways, deal(m, 0))}
            if best and all(any(a <= c and b <= d for c, d in best) for a, b in ways):
                continue
            # the MDA's rows are its own whether it uses them or not, so any place does
            if any(sum(room(n, 2 * m + side) for n in range(a, z) for side in (0, 1)) >= places
                   for m in range(across // 2) for a in range(len(lines))
                   for z in range(a + 1, len(lines) + 1)
                   if all(lines[n][0] == 0 and {n * across + 2 * m + 1, n * across + 2 * m + 2}
                          <= first for n in range(a, z))):  # fmt: skip
                best |= ways
    return best
