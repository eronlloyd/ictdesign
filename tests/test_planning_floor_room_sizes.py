"""Room sizes that suit a pod (#1315)."""

from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.planning.floor.floor_use import floor_use, most_cabinet_share
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.room_sizes import (
    RoomStudy,
    StudiedRoom,
    best_lengths,
    snug_rooms,
    study_rooms,
)
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError

SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
POD = PodRacks(su=("NET", "R1", "R2", "R3", "R4"), sus=8, network=(("SPINE", 4),), mda=8)
SMALL = PodRacks(su=("NET", "R1", "R2"), sus=8, network=(("SPINE", 4),), mda=8)


def pods_in(length_mm, width_mm, racks=POD):
    try:
        return len(fit_pods(Room(length_mm, width_mm), SIZES, racks).best.pods)
    except RuleError:
        return 0


def test_the_best_length_by_hand():
    """Four rows with three corridors between them, 88 cabinets in all: two pods of 44 a line."""
    best = {b.length_mm: b for b in best_lengths(SIZES, POD)}
    by_hand = 2 * 1200 + 3 * 1830 + 88 * 600
    assert by_hand == 60_690
    assert best[by_hand].rows == (18, 26, 18, 26)
    assert all(0 < b.used_share < 1 for b in best.values())
    assert max(best) <= 100_000


@pytest.mark.parametrize("racks", [POD, SMALL])
def test_a_pair_of_rows_holds_a_whole_pod_or_half(racks):
    for b in best_lengths(SIZES, racks):
        for one, two in zip(b.rows[::2], b.rows[1::2], strict=True):
            assert (one + two) * 2 % racks.racks == 0


def test_a_best_length_is_better_than_its_neighbors():
    lengths = [b.length_mm for b in best_lengths(SIZES, POD, apart_mm=8000)]
    assert all(b - a > 8000 for a, b in pairwise(lengths))
    assert pods_in(60_690, 35_359) == 22 > pods_in(60_689, 35_359)


def test_snug_rooms_are_the_smallest_that_hold_their_pods():
    rooms = snug_rooms(SIZES, POD, most_length_mm=65_000, most_width_mm=36_000)
    assert [r.pods for r in rooms] == sorted({r.pods for r in rooms})
    assert all(a.area_m2 < b.area_m2 for a, b in pairwise(rooms))
    for r in rooms:
        assert r.ratio == pytest.approx(r.length_mm / r.width_mm)
        assert r.area_m2 == pytest.approx(floor_use(r.plan).room_m2)
        assert pods_in(r.length_mm, r.width_mm) == r.pods
        assert pods_in(r.length_mm - 1, r.width_mm) < r.pods
        assert pods_in(r.length_mm, r.width_mm - 1) < r.pods


def test_the_study_counts_what_the_planner_fits():
    study = study_rooms(SIZES, POD, length_mm=(30_000, 64_000), width_mm=(20_000, 32_000),
                        step_mm=4000)  # fmt: skip
    most = most_cabinet_share(SIZES)
    for r in study.rooms:
        plan = fit_pods(Room(r.length_mm, r.width_mm), SIZES, POD).best
        assert len(plan.pods) == r.pods
        cabinets = r.pods * POD.racks + POD.mdas * POD.mda
        share = cabinets * 0.6 * 1.07 / (r.length_mm * r.width_mm / 1e6)
        assert r.used_share == pytest.approx(share / most)
        assert 800 <= r.length_mm * r.width_mm / 1e6 <= 3000


def test_the_shape_matters_least():
    study = study_rooms(SIZES, POD, step_mm=1000)
    shape, width, length = (study.explained_pct(p) for p in ("ratio", "width", "length"))
    assert shape < width < length < 100


def test_what_explains_the_difference_by_hand():
    """Rooms that differ only by length: length explains all of it and width none."""
    shares = {40_000: 0.4, 50_000: 0.6}
    rooms = [StudiedRoom(a, b, 1, share) for a, share in shares.items() for b in (20_000, 30_000)]
    study = RoomStudy(tuple(rooms))
    assert study.explained_pct("length") == pytest.approx(100)
    assert study.explained_pct("width") == pytest.approx(0)
    assert study.means("length") == [(40, pytest.approx(0.4)), (50, pytest.approx(0.6))]
    assert RoomStudy(tuple(rooms[:2])).explained_pct("length") == 0  # nothing differs
    with pytest.raises(RuleError, match="No part 'height'"):
        study.means("height")


def test_the_chart_shows_all_three():
    study = study_rooms(SIZES, POD, step_mm=2000)
    texts = {getattr(item, "text", "") for item, *_ in study.chart().walk()}
    assert {"Length along the rows (m)", "Width across the rows (m)", "Length over width"} <= texts


def test_sizes_that_hold_nothing():
    with pytest.raises(RuleError, match="No room up to 20000 by 10000 mm holds a pod"):
        best_lengths(SIZES, POD, most_length_mm=15_000, most_width_mm=10_000)
    with pytest.raises(RuleError, match="No room of these sizes"):
        study_rooms(SIZES, POD, length_mm=(30_000, 62_000), width_mm=(5000, 40_000),
                    area_m2=(200, 210))  # fmt: skip
    # the rows fit, and a 30 in cross tray doesn't fit in the aisle
    narrow = replace(SIZES, aisle_mm=(1220, 1630))
    with pytest.raises(RuleError, match="cross tray"):
        snug_rooms(narrow, POD, most_length_mm=40_000, most_width_mm=30_000)
