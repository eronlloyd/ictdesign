"""What a hall's floor is used for, and what a longer room would hold (#980)."""

from dataclasses import replace

import pytest

from ictdesign.planning.floor.floor_use import floor_use, length_steps, most_cabinet_share
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodPlan, PodRacks, PodTrays
from ictdesign.planning.floor.rows import Line, Room, Row, RowPlan, Spacing
from ictdesign.planning.floor.rules import RuleError

SIZES = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
RACKS = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)


def test_the_parts_by_hand():
    """Two lines of two rows of ten cabinets: rows of 6 m by 1.07 m, a 2 m aisle and a 2 m corridor
    in a 20 by 10 m room, with no pod dealt yet."""
    lines, rows = (Line(2000, 1), Line(5070, -1)), (Row(3000, 10), Row(11_000, 10))
    room = Room(20_000, 10_000)
    plan = PodPlan(RowPlan(room, SIZES, lines, rows), RACKS, PodTrays(), (), ())
    use = floor_use(plan)
    assert (use.cabinets_m2, use.open_m2) == (0, pytest.approx(4 * 6 * 1.07))
    assert use.aisles_m2 == pytest.approx(2 * 6 * 2)
    assert use.corridors_m2 == pytest.approx(2 * (2 * 1.07 + 2))
    assert use.edge_m2 == pytest.approx(200 - 14 * (2 * 1.07 + 2))
    assert use.room_m2 == pytest.approx(200)
    assert use.share_pct("aisles") == pytest.approx(12)
    with pytest.raises(RuleError, match="No part 'aisle'"):
        use.share_pct("aisle")

    # a column in the corridor, one in a reserved area by the wall, and one half in an aisle
    there = replace(room, columns=((9500, 2100, 9900, 2500), (17_500, 100, 17_900, 500),
                                   (3000, 3000, 3400, 3400)),
                    areas=((17_000, 0, 19_000, 2000),))  # fmt: skip
    cut = floor_use(replace(plan, rows=replace(plan.rows, room=there)))
    assert cut.columns_m2 == pytest.approx(3 * 0.16)
    assert cut.reserved_m2 == pytest.approx(4 - 0.16)
    assert cut.corridors_m2 == pytest.approx(use.corridors_m2 - 0.16)
    assert cut.edge_m2 == pytest.approx(use.edge_m2 - 4)
    assert cut.open_m2 == pytest.approx(use.open_m2 - 0.4 * 0.07)  # the line ends at 3,070 mm
    assert cut.aisles_m2 == pytest.approx(use.aisles_m2 - 0.4 * 0.33)
    assert cut.room_m2 == pytest.approx(200)


def test_no_plan_passes_the_most_the_sizes_allow():
    most = most_cabinet_share(SIZES)
    assert most == pytest.approx(26 * 0.6 / (26 * 0.6 + 1.83) * 1.07 / (1.07 + 1.829))
    for size in ((48_000, 24_000), (62_000, 56_000), (92_000, 56_000)):
        use = floor_use(fit_pods(Room(*size), SIZES, RACKS).best)
        assert use.room_m2 == pytest.approx(size[0] * size[1] / 1e6)
        assert 0.15 < use.share_pct("cabinets") / 100 < most
    # gaps for posts and wider aisles leave less for cabinets
    assert most_cabinet_share(replace(SIZES, post_gap_mm=120)) < most
    assert most_cabinet_share(replace(SIZES, aisle_mm=(2440, 2440))) < most


def test_the_length_that_holds_more_pods():
    room = Room(30_000, 20_000)

    def pods(length_mm):
        return len(fit_pods(replace(room, length_mm=length_mm), SIZES, RACKS).best.pods)

    s = length_steps(fit_pods(room, SIZES, RACKS).best)
    assert (s.pods, s.more_pods) == (pods(30_000), pods(30_000 + s.more_mm))
    assert pods(30_000 + s.more_mm - 100) == s.pods < s.more_pods
    assert pods(30_000 - s.spare_mm) == s.pods > pods(30_000 - s.spare_mm - 100)


def test_how_far_a_length_is_looked_for():
    plan = fit_pods(Room(30_000, 20_000), SIZES, RACKS).best
    s = length_steps(plan, within_mm=1050)
    assert (s.spare_mm, s.more_mm, s.more_pods) == (1050, 0, 0)
    # the room can't end before a reserved area does
    kept = replace(plan.rows.room, areas=((28_000, 0, 29_500, 1000),))
    fit = fit_pods(kept, SIZES, RACKS).best
    assert length_steps(fit).spare_mm <= 500
