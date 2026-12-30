"""Seating for A/V rooms: seat layouts laid out in a room, the clear width between rows, and the
wheelchair spaces, companion seats and assistive listening receivers an assembly area needs.

``arrange`` lays a layout from ``data/av_seating.toml`` out in an ``av.rooms.Room``, facing
its front wall: theater rows of chairs, classroom rows of tables, a boardroom table, a U-shape
open to the front, or cabaret rounds. Rows are lettered from the front and seats numbered
along each row from the front wall's start. A layout's dimensions are design-practice
defaults; pass any of them to override it.

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Training 1.20", rect(0, 0, 9000, 12000), type="training", seats=30)
>>> plan = arrange(room)
>>> plan.layout.slug, plan.capacity, plan.rows
('classroom', 20, ('A', 'B', 'C', 'D', 'E'))
>>> [p.kind for p in check(plan)]
['capacity']

The center aisle costs a table a row. Without it, the side aisles serve every row:

>>> plan = arrange(room, aisles=0)
>>> plan.capacity, check(plan)
(30, [])
>>> plan.seats[0].label, plan.seats[0].position
('A1', (2212.5, 3765.0))

With fixed seating (a lecture hall's occupancy is its fixed seats) the plan holds the
wheelchair spaces the 2010 ADA Standards require for its capacity (221.2.1.1), each with a
companion seat beside it (221.3), placed at the aisle ends of the rear rows:

>>> hall = Room("Lecture 0.10", rect(0, 0, 14000, 16000), type="lecture-hall", seats=160)
>>> plan = arrange(hall)
>>> plan.fixed, plan.capacity, plan.wheelchair_spaces, plan.companion_seats
(True, 160, 5, 5)
>>> wheelchair_spaces_required(160), assistive_listening_required(160)
(5, (7, 2))

``check`` finds a plan that holds fewer people than the room is designed for or more than its
occupant load, rows too close for their length (IBC 2021 Chapter 10), rows too long, and too
few wheelchair spaces or companion seats:

>>> tight = arrange(hall, row_pitch_mm=850)
>>> sorted({p.kind for p in check(tight)})
['row-clearance']
>>> str(check(tight)[0])  # doctest: +NORMALIZE_WHITESPACE
'error (row-clearance): Lecture 0.10, row A, seats 1-9: 240 mm clear between rows, less
 than the 304.8 mm a row of 9 seats with an aisle at both ends needs.'

Every value from a standard or code is pending validation (#411).
"""

from dataclasses import dataclass, fields, replace
from functools import cache
from math import ceil, cos, floor, hypot, radians, sin
from typing import Any

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point
from ..precision import COINCIDENT_MM, EPS, at_least, fmt, within
from ..units import M_PER_FT, MM_PER_IN
from .problems import Problem
from .rooms import Room

__all__ = [
    "RowBlock",
    "Seat",
    "SeatLayout",
    "SeatingError",
    "SeatingPlan",
    "SeatingTable",
    "arrange",
    "assistive_listening_required",
    "check",
    "layout",
    "layouts",
    "row_clearance_required_mm",
    "wheelchair_spaces_required",
]

_SEAT_KINDS = ("seat", "companion", "wheelchair")
_WHEELCHAIR_WIDTH_MM = 915.0  # one space, 36 in (2010 ADA Standards 802.1.2); needs validation


class SeatingError(ICTDesignError):
    """A layout, plan or count the library cannot make."""


# --- data ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SeatLayout:
    """A seat layout and its planning dimensions in mm (see ``data/av_seating.toml``)."""

    slug: str
    name: str
    seat_width_mm: float
    row_pitch_mm: float
    chair_depth_mm: float
    table_depth_mm: float
    table_width_mm: float
    seats_per_table: int
    first_row_mm: float
    aisle_width_mm: float
    side_clearance_mm: float
    back_clearance_mm: float
    source: str


@cache
def _layouts() -> dict[str, SeatLayout]:
    names = [f.name for f in fields(SeatLayout)]
    return {
        r["slug"]: SeatLayout(**{n: r[n] for n in names}) for r in data.rows("av_seating", "layout")
    }


def layouts() -> list[SeatLayout]:
    """Every seat layout in ``data/av_seating.toml``."""
    return list(_layouts().values())


def layout(slug: str) -> SeatLayout:
    """A seat layout by its slug: ``theater``, ``classroom``, ``boardroom``, ``u-shape`` or
    ``cabaret``."""
    try:
        return _layouts()[slug]
    except KeyError:
        raise SeatingError(
            f"Unknown seat layout “{slug}”; one of {', '.join(_layouts())}."
        ) from None


def _tiered(table: str, seats: int) -> tuple[int, dict]:
    for row in data.rows("av_seating", table):
        top = row.get("max_seats")
        if row["min_seats"] <= seats and (top is None or seats <= top):
            n = row["base"]
            if row.get("per"):
                n += ceil((seats - row["over_seats"]) / row["per"])
            return n, row
    return 0, {}


def wheelchair_spaces_required(capacity: int) -> int:
    """The wheelchair spaces fixed seating for ``capacity`` people needs (2010 ADA Standards
    Table 221.2.1.1): none under 4 seats."""
    return _tiered("wheelchair_spaces", capacity)[0]


def assistive_listening_required(capacity: int) -> tuple[int, int]:
    """The assistive listening receivers an amplified assembly area for ``capacity`` people
    needs, and how many of them must be hearing-aid compatible (2010 ADA Standards Table
    219.3)."""
    n, row = _tiered("assistive_listening", capacity)
    if not n:
        return 0, 0
    if "hearing_aid_base" in row:
        return n, row["hearing_aid_base"]
    return n, ceil(n / row["hearing_aid_per"])


def _row_rule(ends: int) -> dict:
    for row in data.rows("av_seating", "row_clearance"):
        if row["ends"] == ends:
            return row
    raise SeatingError(f"No row clearance rule for a row with {ends} aisle ends.")


def row_clearance_required_mm(seats: int, ends: int = 2) -> float:
    """The least clear width between rows of ``seats`` seats with an aisle at ``ends`` (2 or
    1) ends, in mm (IBC 2021 Chapter 10)."""
    if ends not in (1, 2):
        raise SeatingError("A row reaches an aisle at one end or both.")
    r = _row_rule(ends)
    inches = min(r["base_in"] + r["per_seat_in"] * max(seats - r["base_seats"], 0), r["max_in"])
    return round(inches * MM_PER_IN, 1)


# --- seats and plans -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Seat:
    """A seat in plan: its ``position`` (mm), ``row`` and ``number`` in the row, its ``kind``
    (``seat``, ``companion`` or ``wheelchair`` for a wheelchair space) and the unit vector it
    ``facing``\\s."""

    position: Point
    row: str
    number: int
    kind: str = "seat"
    facing: Point = (0.0, -1.0)

    @property
    def label(self) -> str:
        return f"{self.row}{self.number}"


@dataclass(frozen=True, slots=True)
class SeatingTable:
    """A table in plan: its ``center``, ``width_mm`` along ``axis`` (a unit vector) and
    ``depth_mm`` across it, or a round table of diameter ``width_mm``. A piece of furniture,
    not a schedule table (that is :class:`ictdesign.draw.sheets.Table`)."""

    center: Point
    width_mm: float
    depth_mm: float
    axis: Point = (1.0, 0.0)
    round: bool = False


@dataclass(frozen=True, slots=True)
class RowBlock:
    """A run of seats in one row between aisles or walls: its ``row``, first and last seat
    numbers, and how many of its two ``ends`` reach an aisle."""

    row: str
    first: int
    last: int
    ends: int

    @property
    def count(self) -> int:
        return self.last - self.first + 1


@dataclass
class SeatingPlan:
    """A layout laid out in a room: its ``seats``, ``tables``, row ``blocks`` (for rows of
    seats), whether the seating is ``fixed`` and whether audio is ``amplified``."""

    room: Room
    layout: SeatLayout
    seats: tuple[Seat, ...]
    tables: tuple[SeatingTable, ...] = ()
    blocks: tuple[RowBlock, ...] = ()
    fixed: bool = False
    amplified: bool = True

    @property
    def rows(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(s.row for s in self.seats))

    @property
    def capacity(self) -> int:
        """Everyone the plan seats: seats, companion seats and wheelchair spaces."""
        return len(self.seats)

    @property
    def wheelchair_spaces(self) -> int:
        return sum(1 for s in self.seats if s.kind == "wheelchair")

    @property
    def companion_seats(self) -> int:
        return sum(1 for s in self.seats if s.kind == "companion")

    @property
    def clear_between_rows_mm(self) -> float:
        """The clear width between rows of chairs: row pitch less chair depth."""
        return self.layout.row_pitch_mm - self.layout.chair_depth_mm

    @property
    def assistive_listening(self) -> tuple[int, int]:
        """Receivers and hearing-aid compatible receivers needed (none when not amplified)."""
        return assistive_listening_required(self.capacity) if self.amplified else (0, 0)

    def row(self, label: str) -> tuple[Seat, ...]:
        return tuple(s for s in self.seats if s.row == label)


# --- the room's frame: s along the front wall, d into the room --------------------------------


def _inside(p: Point, poly) -> bool:
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


class _Frame:
    """A room seen from one of its walls (the front wall when none): ``s`` along the wall from
    its start, ``d`` into the room."""

    def __init__(self, room: Room, wall: int | None = None):
        w = room.front if wall is None else room.wall(wall)
        self.length_mm = w.length_mm
        length = hypot(w.end[0] - w.start[0], w.end[1] - w.start[1])
        self.a = w.start
        self.u = ((w.end[0] - w.start[0]) / length, (w.end[1] - w.start[1]) / length)
        n = (-self.u[1], self.u[0])
        cx = sum(x for x, _ in room.outline) / len(room.outline)
        cy = sum(y for _, y in room.outline) / len(room.outline)
        if (cx - self.a[0]) * n[0] + (cy - self.a[1]) * n[1] < 0:
            n = (-n[0], -n[1])
        self.n = n
        local = [self.local(p) for p in room.outline]
        self.s0, self.s1 = min(s for s, _ in local), max(s for s, _ in local)
        self.d1 = max(d for _, d in local)
        self.outline = list(room.outline)

    def local(self, p: Point) -> tuple[float, float]:
        rx, ry = p[0] - self.a[0], p[1] - self.a[1]
        return (rx * self.u[0] + ry * self.u[1], rx * self.n[0] + ry * self.n[1])

    def plan(self, s: float, d: float) -> Point:
        x = self.a[0] + s * self.u[0] + d * self.n[0]
        y = self.a[1] + s * self.u[1] + d * self.n[1]
        return (round(x, 1) + 0.0, round(y, 1) + 0.0)

    def vector(self, ds: float, dd: float) -> Point:
        x, y = ds * self.u[0] + dd * self.n[0], ds * self.u[1] + dd * self.n[1]
        m = hypot(x, y)
        return (round(x / m, 6) + 0.0, round(y / m, 6) + 0.0)

    def fits(self, s: float, d: float, half_s: float, half_d: float) -> bool:
        corners = [(s + i * half_s, d + j * half_d) for i in (-1, 1) for j in (-1, 1)]
        return all(_inside(self.plan(cs, cd), self.outline) for cs, cd in corners)


def _letters(n: int) -> str:
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


# --- layouts ---------------------------------------------------------------------------------


def _rows(f: _Frame, lay: SeatLayout, aisles: int, tables: bool):
    """Rows of chairs or of tables, in blocks between aisles: (row, [[(s, d)]], table list)."""
    unit = lay.table_width_mm if tables else lay.seat_width_mm
    per_unit = lay.seats_per_table if tables else 1
    s0, s1 = f.s0 + lay.side_clearance_mm, f.s1 - lay.side_clearance_mm
    width = s1 - s0 - aisles * lay.aisle_width_mm
    if width <= 0 or unit <= 0:
        return []
    block_w = width / (aisles + 1)
    units = floor(block_w / unit + EPS)
    depth = lay.table_depth_mm + lay.chair_depth_mm if tables else lay.chair_depth_mm
    out: list[tuple[str, list[list[tuple[float, float]]], list[SeatingTable]]] = []
    k = 0
    while True:
        front = lay.first_row_mm + k * lay.row_pitch_mm
        if (
            not within(front + depth + lay.back_clearance_mm, f.d1, COINCIDENT_MM)
            or lay.row_pitch_mm <= 0
        ):
            break
        d_seat = front + (lay.table_depth_mm if tables else 0.0) + lay.chair_depth_mm / 2
        blocks, row_tables = [], []
        for b in range(aisles + 1):
            left = s0 + b * (block_w + lay.aisle_width_mm) + (block_w - units * unit) / 2
            seats = []
            for i in range(units):
                if tables:
                    cs = left + (i + 0.5) * unit
                    cd = front + lay.table_depth_mm / 2
                    if not f.fits(cs, cd, unit / 2, lay.table_depth_mm / 2):
                        continue
                    row_tables.append(
                        SeatingTable(f.plan(cs, cd), unit, lay.table_depth_mm, f.vector(1, 0))
                    )
                for j in range(per_unit):
                    s = left + i * unit + (j + 0.5) * unit / per_unit
                    if f.fits(s, d_seat, unit / per_unit / 2, lay.chair_depth_mm / 2):
                        seats.append((s, d_seat))
            blocks.append(seats)
        if any(blocks):
            out.append((_letters(len(out)), blocks, row_tables))
        k += 1
    return out


def _wheelchairs(rows, lay: SeatLayout, needed, f: _Frame):
    """Turn aisle-end seats of the rear rows into wheelchair spaces with companions."""
    take = max(ceil(_WHEELCHAIR_WIDTH_MM / lay.seat_width_mm - EPS), 1)
    marks: dict[tuple[int, int, int], str] = {}
    removed: set[tuple[int, int, int]] = set()
    placed = 0
    for ri in range(len(rows) - 1, -1, -1):
        for bi, block in enumerate(rows[ri][1]):
            for end in (0, 1):
                if placed >= needed(placed):
                    return marks, removed
                idx = list(range(len(block))) if end == 0 else list(range(len(block) - 1, -1, -1))
                free = [i for i in idx if (ri, bi, i) not in marks and (ri, bi, i) not in removed]
                if len(free) < take + 1:
                    continue
                space = free[:take]
                marks[(ri, bi, space[0])] = "wheelchair"
                removed.update((ri, bi, i) for i in space[1:])
                marks[(ri, bi, free[take])] = "companion"
                placed += 1
    return marks, removed


def _arrange_rows(room, f, lay, aisles, tables, fixed, target):
    rows = _rows(f, lay, aisles, tables)
    take = max(ceil(_WHEELCHAIR_WIDTH_MM / lay.seat_width_mm - EPS), 1)
    if target is not None:
        keep = target + (take - 1) * wheelchair_spaces_required(target) if fixed else target
        trimmed, left = [], keep
        for label, blocks, row_tables in rows:
            if left <= 0:
                break
            new_blocks = []
            for seats in blocks:
                new_blocks.append(seats[: max(left, 0)])
                left -= len(new_blocks[-1])
            trimmed.append((label, new_blocks, row_tables))
        rows = trimmed
    marks, removed = {}, set()
    if fixed and not tables:
        total = sum(len(b) for _, blocks, _ in rows for b in blocks)

        def needed(placed: int) -> int:
            return wheelchair_spaces_required(total - placed * (take - 1))

        marks, removed = _wheelchairs(rows, lay, needed, f)
    seats, blocks_out, tables_out = [], [], []
    facing = f.vector(0, -1)
    for ri, (label, blocks, row_tables) in enumerate(rows):
        tables_out.extend(row_tables)
        number = 0
        for bi, block in enumerate(blocks):
            first = number + 1
            for i, (s, d) in enumerate(block):
                if (ri, bi, i) in removed:
                    continue
                kind = marks.get((ri, bi, i), "seat")
                if kind == "wheelchair":
                    span = [block[j][0] for j in range(i, min(i + take, len(block)))]
                    s = sum(span) / len(span)
                number += 1
                seats.append(Seat(f.plan(s, d), label, number, kind, facing))
            if number >= first:
                inner = (bi > 0) + (bi < len(blocks) - 1)
                outer = (bi == 0) + (bi == len(blocks) - 1)
                ends = inner + (outer if lay.side_clearance_mm >= lay.aisle_width_mm else 0)
                blocks_out.append(RowBlock(label, first, number, min(ends, 2)))
    return seats, tables_out, blocks_out


def _boardroom(f: _Frame, lay: SeatLayout, target):
    sw, cd, tw = lay.seat_width_mm, lay.chair_depth_mm, lay.table_width_mm
    mid = (f.s0 + f.s1) / 2
    if f.s1 - f.s0 < tw + 2 * (cd + lay.side_clearance_mm):
        return [], []
    d0 = lay.first_row_mm
    d1 = f.d1 - lay.back_clearance_mm - cd
    per_side = floor((d1 - d0) / sw + EPS)
    if target is not None:
        per_side = min(per_side, ceil(max(target - 1, 0) / 2))
    if per_side <= 0:
        return [], []
    d1 = d0 + per_side * sw
    seats = []
    for label, sign in (("L", -1), ("R", 1)):
        for i in range(per_side):
            d = d0 + (i + 0.5) * sw
            seats.append(
                Seat(
                    f.plan(mid + sign * (tw + cd) / 2, d), label, i + 1, "seat", f.vector(-sign, 0)
                )
            )
    if target is None or target > 2 * per_side:
        seats.append(Seat(f.plan(mid, d1 + cd / 2), "E", 1, "seat", f.vector(0, -1)))
    if target is not None:
        seats = seats[:target]
    table = SeatingTable(f.plan(mid, (d0 + d1) / 2), d1 - d0, tw, f.vector(0, 1))
    return seats, [table]


def _u_shape(f: _Frame, lay: SeatLayout, target):
    sw, cd, td, sc = (
        lay.seat_width_mm,
        lay.chair_depth_mm,
        lay.table_depth_mm,
        lay.side_clearance_mm,
    )
    s_left, s_right = f.s0 + sc + cd, f.s1 - sc - cd  # outer table edges
    d_base = f.d1 - lay.back_clearance_mm - cd  # the base table's back edge
    d0 = lay.first_row_mm
    if s_right - s_left < 2 * td + sw or d_base - td - d0 < sw:
        return [], []
    leg = floor((d_base - td - d0) / sw + EPS)
    base = floor((s_right - s_left - 2 * td) / sw + EPS)
    seats = []
    for i in range(leg):
        d = d0 + (i + 0.5) * sw
        seats.append(Seat(f.plan(s_left - cd / 2, d), "L", i + 1, "seat", f.vector(1, 0)))
    width = s_right - s_left - 2 * td
    for i in range(base):
        s = s_left + td + (width - base * sw) / 2 + (i + 0.5) * sw
        seats.append(Seat(f.plan(s, d_base + cd / 2), "B", i + 1, "seat", f.vector(0, -1)))
    for i in range(leg):
        d = d0 + (i + 0.5) * sw
        seats.append(Seat(f.plan(s_right + cd / 2, d), "R", i + 1, "seat", f.vector(-1, 0)))
    if target is not None:
        seats = seats[:target]
    d_mid = (d0 + d_base - td) / 2
    tables = [
        SeatingTable(f.plan(s_left + td / 2, d_mid), d_base - td - d0, td, f.vector(0, 1)),
        SeatingTable(
            f.plan((s_left + s_right) / 2, d_base - td / 2), s_right - s_left, td, f.vector(1, 0)
        ),
        SeatingTable(f.plan(s_right - td / 2, d_mid), d_base - td - d0, td, f.vector(0, 1)),
    ]
    return seats, tables


def _cabaret(f: _Frame, lay: SeatLayout, target):
    tw, cd, pitch, n = lay.table_width_mm, lay.chair_depth_mm, lay.row_pitch_mm, lay.seats_per_table
    reach = tw / 2 + cd  # center to chair back
    width = f.s1 - f.s0 - 2 * lay.side_clearance_mm
    if width < 2 * reach or pitch <= 0:
        return [], []
    cols = floor((width - 2 * reach) / pitch + EPS) + 1
    left = f.s0 + lay.side_clearance_mm + (width - (cols - 1) * pitch) / 2
    seats, tables, number = [], [], 0
    r = tw / 2 + cd / 2
    k = 0
    while True:
        d = lay.first_row_mm + reach + k * pitch
        if not within(d + reach + lay.back_clearance_mm, f.d1, COINCIDENT_MM):
            break
        for c in range(cols):
            s = left + c * pitch
            if not f.fits(s, d, reach, reach):
                continue
            number += 1
            tables.append(SeatingTable(f.plan(s, d), tw, tw, f.vector(1, 0), round=True))
            for j in range(n):
                a = radians(-135 + 270 * (j + 0.5) / n)
                ds, dd = r * sin(a), r * cos(a)
                seats.append(
                    Seat(f.plan(s + ds, d + dd), f"T{number}", j + 1, "seat", f.vector(-ds, -dd))
                )
        k += 1
    if target is not None:
        seats = seats[:target]
        used = {s.row for s in seats}
        tables = [t for i, t in enumerate(tables) if f"T{i + 1}" in used]
    return seats, tables


def arrange(
    room: Room,
    layout_slug: str | None = None,
    *,
    seats: int | None = None,
    aisles: int = 1,
    fixed: bool | None = None,
    amplified: bool = True,
    **overrides: Any,
) -> SeatingPlan:
    """Lay ``layout_slug`` (the room type's default layout when None) out in ``room``, facing
    its front wall, for ``seats`` people (the room's design seats, or as many as fit). Rows of
    chairs and of tables are split into blocks by ``aisles`` aisles. ``fixed`` seating (the
    room's occupancy says when None) gets its wheelchair spaces and companion seats;
    ``amplified`` audio needs assistive listening. Any dimension of the layout can be
    overridden by name, such as ``row_pitch_mm=1000``."""
    lay = layout(layout_slug or room.room_type.layout)
    dimensions = {f.name for f in fields(SeatLayout)} - {"slug", "name", "source"}
    bad = sorted(set(overrides) - dimensions)
    if bad:
        raise SeatingError(f"Not a layout dimension: {', '.join(bad)}.")
    if overrides:
        lay = replace(lay, **overrides)
    if aisles < 0:
        raise SeatingError("aisles cannot be negative.")
    target = seats if seats is not None else room.seats
    is_fixed = room.occupancy.fixed_seats if fixed is None else fixed
    f = _Frame(room)
    blocks: list[RowBlock] = []
    if lay.slug in ("theater", "classroom"):
        placed, tables, blocks = _arrange_rows(
            room, f, lay, aisles, lay.slug == "classroom", is_fixed, target
        )
    elif lay.slug == "boardroom":
        placed, tables = _boardroom(f, lay, target)
    elif lay.slug == "u-shape":
        placed, tables = _u_shape(f, lay, target)
    else:
        placed, tables = _cabaret(f, lay, target)
    return SeatingPlan(room, lay, tuple(placed), tuple(tables), tuple(blocks), is_fixed, amplified)


# --- checks ----------------------------------------------------------------------------------


def check(plan: SeatingPlan) -> list[Problem]:
    """What is wrong with a seating plan: fewer places than the room is designed for, more
    than its occupant load, rows of chairs closer than their length needs, rows too long, and
    (for fixed seating) too few wheelchair spaces or companion seats."""
    room, lay = plan.room, plan.layout
    out: list[Problem] = []
    if room.seats is not None and plan.capacity < room.seats:
        out.append(Problem(
            "capacity",
            f"{room.name}: the {lay.name.lower()} layout seats {plan.capacity}, not the "
            f"{room.seats} the room is designed for.",
            refs=(room.name,),
            source=lay.source,
        ))  # fmt: skip
    load = room.occupancy.load(room.area_m2, plan.capacity)
    if not room.occupancy.fixed_seats and load is not None and plan.capacity > load:
        out.append(Problem(
            "occupancy",
            f"{room.name}: the plan seats {plan.capacity}, more than its occupant load of "
            f"{load}.",
            refs=(room.name,),
            source=room.occupancy.source,
        ))  # fmt: skip
    if lay.slug == "theater":
        clear = plan.clear_between_rows_mm
        for b in plan.blocks:
            where = f"{room.name}, row {b.row}, seats {b.first}-{b.last}"
            if b.ends == 0:
                out.append(Problem(
                    "row-access",
                    f"{where}: no aisle at either end of the row.",
                    refs=(room.name, b.row),
                    source=_row_rule(1)["source"],
                ))  # fmt: skip
                continue
            rule = _row_rule(b.ends)
            need = row_clearance_required_mm(b.count, b.ends)
            if not at_least(clear, need, COINCIDENT_MM):
                ends = "both ends" if b.ends == 2 else "one end"
                out.append(Problem(
                    "row-clearance",
                    f"{where}: {clear:g} mm clear between rows, less than the {need:g} mm a row "
                    f"of {b.count} seats with an aisle at {ends} needs.",
                    refs=(room.name, b.row),
                    source=rule["source"],
                ))  # fmt: skip
            if b.ends == 2 and b.count > rule["max_seats"]:
                out.append(Problem(
                    "row-length",
                    f"{where}: {b.count} seats, more than the {rule['max_seats']} a row with "
                    "an aisle at both ends may hold.",
                    refs=(room.name, b.row),
                    source=rule["source"],
                ))  # fmt: skip
            path_mm = (b.count - 0.5) * lay.seat_width_mm
            limit_mm = rule.get("max_path_ft", 0) * M_PER_FT * 1000
            if b.ends == 1 and path_mm > limit_mm:
                out.append(Problem(
                    "row-length",
                    f"{where}: {fmt(path_mm / 1000, 'm')} from the far seat to the aisle, more "
                    f"than the {fmt(limit_mm / 1000, 'm')} a row with an aisle at one end allows.",
                    refs=(room.name, b.row),
                    source=rule["source"],
                ))  # fmt: skip
    if plan.fixed:
        need = wheelchair_spaces_required(plan.capacity)
        src = _tiered("wheelchair_spaces", max(plan.capacity, 4))[1].get("source", "")
        if plan.wheelchair_spaces < need:
            out.append(Problem(
                "wheelchair",
                f"{room.name}: {plan.wheelchair_spaces} wheelchair spaces for {plan.capacity} "
                f"seats; it needs {need}.",
                refs=(room.name,),
                source=src,
            ))  # fmt: skip
        if plan.companion_seats < plan.wheelchair_spaces:
            out.append(Problem(
                "companion",
                f"{room.name}: {plan.companion_seats} companion seats for "
                f"{plan.wheelchair_spaces} wheelchair spaces; each needs one beside it.",
                refs=(room.name,),
                source="2010 ADA Standards for Accessible Design, 221.3; needs validation (#411)",
            ))  # fmt: skip
    return out
