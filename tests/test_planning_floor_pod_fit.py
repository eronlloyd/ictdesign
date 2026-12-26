"""The most pods a room can hold (E8, E9, E10, E11, E13 and E14 of the test catalog of #994)."""

import dataclasses
import random

import pytest

from ictdesign.planning.floor.mirror import mirror_room
from ictdesign.planning.floor.pod_fit import _candidates, fit_pods
from ictdesign.planning.floor.pods import PodRacks, _deal, pod_plans
from ictdesign.planning.floor.rows import Door, Room, Row, RowPlan, fit_lines, row_plans
from ictdesign.planning.floor.rules import RuleError

from .test_planning_floor_pods import GB200, wrong
from .test_planning_floor_pods import SMALL as SMALL_POD
from .test_planning_floor_rows import SIZES, broken, hall
from .test_planning_floor_rows import SMALL as TINY
from .test_planning_floor_rows import small_room as tiny_room


def every_pair_of_rows(room, s):
    """Every way to set rows either side of main corridors, straight from the sizes."""
    wide, columns = s.cabinet_mm[0], [(c[0], c[2]) for c in room.columns]
    doors = [d.span_mm for d in room.doors if not d.at_row_ends]

    def strip(a, b, least):
        """Whether some of ``a`` to ``b``, ``least`` wide, has no column."""
        return any(all(d <= x or c >= x + least for c, d in columns)
                   for x in range(a, b - least + 1))  # fmt: skip

    def walk(rows, end):
        if rows and len(rows) % 2 == 0 and strip(end, room.length_mm, s.wall_mm):
            yield rows
        some = (range(end + s.corridor_mm[0], end + s.corridor_mm[1] + 1) if rows
                else range(s.wall_mm, room.length_mm))  # fmt: skip
        for x in some:
            if strip(end, x, s.corridor_mm[0] if rows else s.wall_mm):
                for k in range(s.row_cabinets[0], s.row_cabinets[1] + 1):
                    to = x + k * wide
                    if to > room.length_mm or any(x < b and to > a for a, b in doors):
                        break
                    yield from walk((*rows, Row(x, k)), to)

    yield from walk((), 0)


def most_dealt(rows, racks, mda_lines=(1, 2)):
    """The most pods on ``rows`` with the MDAs beside any main corridors, however far apart."""
    count, spots = len(rows.lines), {}
    for n, r, _, box in rows.positions():
        spots.setdefault((n, r), []).append(box)
    best = {0: 0}
    for m in range(len(rows.rows) // 2):
        mine = {(n, s): spots.get((n, 2 * m + s), []) for n in range(count) for s in (0, 1)}
        here = {(n, 2 * m + s): v for (n, s), v in mine.items()}

        def dealt(lines, here=here, m=m):
            return len(_deal(racks, here, m, lines))

        def holds(lines, here=here, m=m):
            return sum(len(here[n, 2 * m + s]) for n in lines for s in (0, 1)) >= racks.mda

        plain = dealt(range(count))
        beside = [dealt(range(a)) + dealt(range(a + q, count)) for q in mda_lines
                  for a in range(count - q + 1) if holds(range(a, a + q))]  # fmt: skip
        new = {}
        for k, v in best.items():
            new[k] = max(new.get(k, 0), v + plain)
            if beside:
                new[k + 1] = max(new.get(k + 1, 0), v + max(beside))
        best = new
    return best.get(racks.mdas, 0)


def test_e9_the_limit_is_never_below_what_every_row_can_hold():
    """In small rooms: every row at every place, dealt every way, against the limit."""
    r, tried, met = random.Random(9), 0, 0
    while tried < 60:
        room = tiny_room(r)
        racks = PodRacks(("A", "B")[: r.randint(1, 2)], r.randint(1, 4), (("N", r.randint(1, 3)),),
                         mda=r.randint(1, 4), mdas=r.randint(0, 2))  # fmt: skip
        best = max((most_dealt(RowPlan(room, TINY, lines, rows), racks)
                    for lines in fit_lines(room, TINY)
                    for rows in every_pair_of_rows(room, TINY)), default=0)  # fmt: skip
        found = _candidates(room, TINY, racks, (1, 2))  # its trays are too small to lay
        at_most = found[0][0] if found else 0
        assert at_most >= best, (room, racks)
        tried += best > 0
        met += at_most == best > 0
    assert met > 40  # and it is close


def test_e13_the_test_building_holds_24_pods_and_no_more_than_25():
    fit = fit_pods(hall(), SIZES, GB200)
    assert (len(fit.best.pods), fit.at_most, fit.proven) == (24, 25, False)
    assert wrong(fit.best) == []
    counts = [len(p.pods) for p in fit.plans]
    assert counts == sorted(counts, reverse=True)
    rows = row_plans(hall(), SIZES, pairs=True, worth=GB200.worth)
    assert max(len(p.pods) for r in rows for p in pod_plans(r, GB200)) == 23  # one start


@pytest.mark.parametrize(
    "looser",
    [{"aisle_mm": (1676, 2440)}, {"beside_column_mm": 915}, {"wall_mm": 1000},
     {"row_cabinets": (8, 26)}, {"corridor_mm": (1676, 3050)}],
    ids=lambda x: next(iter(x)),
)  # fmt: skip
def test_e8_a_looser_rule_never_lowers_the_limit(looser):
    more = dataclasses.replace(SIZES, **looser)
    limits = [_candidates(hall(), s, GB200, (1, 2))[0][0] for s in (SIZES, more)]
    assert limits[0] <= limits[1]


def random_room(r):
    size = r.randint(30_000, 60_000), r.randint(14_000, 30_000)
    px, py, w = r.randint(8000, 14_000), r.randint(8000, 13_000), r.choice((300, 400, 600))
    columns = [(x, y, x + w, y + w) for x in range(px, size[0] - 3000, px)
               for y in range(py, size[1] - 3000, py)]  # fmt: skip
    at, along = r.randint(0, size[1] - 1800), r.randint(0, size[0] - 2500)
    doors = (Door("D1", (at, at + 1800), True), Door("D2", (along, along + 2500), False))
    return Room(*size, tuple(columns), doors)


def test_e11_plans_of_random_rooms_keep_the_rules_and_the_limit():
    r, found, proven = random.Random(12), 0, 0
    for _ in range(40):
        room = random_room(r)
        racks = PodRacks(("N", "A", "B", "C", "D"), r.randint(2, 8), (("S", r.randint(1, 6)),),
                         mda=r.randint(2, 12), mdas=r.randint(0, 2))  # fmt: skip
        try:
            fit = fit_pods(room, SIZES, racks)
        except RuleError:
            continue
        for plan in fit.plans[:3]:
            assert wrong(plan) == [], (room, racks)
        assert len(fit.best.pods) <= fit.at_most
        for rows in row_plans(room, SIZES, pairs=True, worth=racks.worth):
            try:
                assert len(pod_plans(rows, racks)[0].pods) <= len(fit.best.pods)
            except RuleError:
                continue
        found += 1
        proven += fit.proven
    assert found > 25
    assert proven > 10


def test_e10_the_same_room_gives_the_same_plans_and_its_mirror_image_as_many():
    r = random.Random(3)
    for _ in range(5):
        room = random_room(r)
        fit = fit_pods(room, SIZES, SMALL_POD)
        assert fit_pods(room, SIZES, SMALL_POD) == fit
        for axis in "xy":
            assert fit_pods(mirror_room(room, axis), SIZES, SMALL_POD).at_most == fit.at_most


def test_rows_along_y_hold_as_many():
    room = random_room(random.Random(3))
    fits = [fit_pods(q, SIZES, SMALL_POD)
            for q in (room, dataclasses.replace(room, turned=True))]  # fmt: skip
    assert fits[0].at_most == fits[1].at_most
    assert len(fits[0].best.pods) == len(fits[1].best.pods)


def test_a_corridor_that_came_out_too_wide_is_closed_up():
    """A door beside the second row pushes it along; the first row follows it."""
    doors = (Door("D", (14_000, 16_000), False),)
    room = Room(25_000, 20_000, (), doors)
    s = dataclasses.replace(SIZES, row_cabinets=(10, 12))
    fit = fit_pods(room, s, dataclasses.replace(SMALL_POD, mdas=0))
    assert broken(fit.best.rows) == []
    one, two = fit.best.rows.rows
    assert one.x_mm > SIZES.wall_mm  # moved off the wall
    assert two.x_mm >= 16_000
    assert two.x_mm - one.x_mm - 600 * one.cabinets <= SIZES.corridor_mm[1]


def test_e14_it_says_why_nothing_fits():
    with pytest.raises(RuleError, match=r"The room can't hold a pod: 12 SUs of 10 cabinets"):
        fit_pods(Room(12_000, 9000), SIZES, GB200)
    s = dataclasses.replace(SIZES, corridor_mm=(1830, 1900), row_cabinets=(20, 20))
    room = Room(40_000, 20_000, (), (Door("D", (14_000, 24_000), False),))
    with pytest.raises(RuleError, match=r"wider than 1900 mm: allow a wider one"):
        fit_pods(room, s, dataclasses.replace(SMALL_POD, mdas=0))
