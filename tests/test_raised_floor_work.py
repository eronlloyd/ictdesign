"""The order of work on a raised floor in a live room: what may be open, and what goes when."""

import doctest
import math
from dataclasses import replace

import pytest

from ictdesign.draw import Text
from ictdesign.pathways.underfloor import cutout, with_cutouts
from ictdesign.planning.floor.equipment import Load
from ictdesign.spaces import raised_floor_work as module
from ictdesign.spaces.floor import Grid, Pathway, rect
from ictdesign.spaces.raised_floor import RaisedFloor, RaisedFloorError
from ictdesign.spaces.raised_floor_access import Way
from ictdesign.spaces.raised_floor_airflow import (
    Airflow,
    AisleAir,
    floor_air_m3_per_h,
    leakage_m3_per_h,
    opening_m3_per_h,
    panel_airflow_m3_per_h,
)
from ictdesign.spaces.raised_floor_bonding import bonding_grid
from ictdesign.spaces.raised_floor_work import LiveAir, floor_work, work_plan

FLOOR = RaisedFloor(rect(0, 0, 7200, 3600), Grid(pitch_mm=600))
CART = Load("Cart", 600, 600, 2000, 500, side_mm=0)


def tray(name="T", y_mm=900, z_mm=-300, x_mm=(0, 7200)):
    return Pathway(name, ((x_mm[0], y_mm), (x_mm[1], y_mm)), 300, z_mm, "underfloor")


def kinds(work):
    return [p.kind for p in work.problems]


def lane(*x_mm):
    """Cabinets along the end of one lane that comes in from the left, each past the ones before."""
    return {f"C{n}": Way(((300, 900), (x, 900)), (x - 300, 600, x + 300, 1200))
            for n, x in enumerate(x_mm, 1)}  # fmt: skip


def test_the_examples_run():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def test_an_open_panel_lets_out_air_by_its_size_and_the_root_of_the_pressure():
    # by hand: v = sqrt(2 x 12.5 / (rho x 2.914)), with air of about 1.2 kg/m³
    by_hand = 0.36 * math.sqrt(2 * 12.5 / (1.2 * 2.914)) * 3600
    assert opening_m3_per_h(0.36) == pytest.approx(by_hand, rel=0.01)
    assert opening_m3_per_h(0.36, 50) == pytest.approx(2 * opening_m3_per_h(0.36), abs=1)


def test_all_the_air_of_a_floor_is_its_panels_and_its_leaks():
    two = replace(FLOOR, changed={"AA01": "perforated-1250", "AB01": "perforated-1250"})
    assert floor_air_m3_per_h(two) == (
        2 * panel_airflow_m3_per_h("perforated-1250") + leakage_m3_per_h(two))  # fmt: skip


def test_the_air_says_how_many_panels_may_be_open():
    each = opening_m3_per_h(0.36)
    air = LiveAir(36_000, keep_share=0.9)
    # 36,000 / 0.9 = 40,000: 4,000 more, one panel's worth and a bit
    assert air.panels(600) == 1 == 4000 // each
    assert air.share(4000) == pytest.approx(0.9)
    more = replace(air, spare_m3_per_h=5000)
    assert more.panels(600) == int((41_000 / 0.9 - 36_000) // each)
    assert more.share(3000) == 1  # the units turn up for it
    for n in (more.panels(600), more.panels(600) + 1):
        assert (more.share(n * each) >= 0.9) == (n == more.panels(600))
    assert LiveAir(36_000).panels(600) == 0


def test_the_air_of_a_floor_comes_from_its_tightest_aisle():
    def aisle(need, air):
        return AisleAir("A", (0, 0, 1, 1), ("R",), 1.0, need, (), air, False, 1)

    found = Airflow(12.5, (aisle(800, 1000), aisle(900, 1000), aisle(0, 50)), 2050, 100)
    assert LiveAir.of(found, spare_m3_per_h=7) == LiveAir(2150, 0.9, 7, 12.5)
    assert LiveAir.of(replace(found, aisles=(aisle(900, 0),))).keep_share == 1  # already short
    with pytest.raises(RaisedFloorError, match="No aisle"):
        LiveAir.of(replace(found, aisles=()))


@pytest.mark.parametrize("wrong", [(0, 1), (100, 0), (100, 1.1), (100, 1, -1), (math.inf, 1)])
def test_air_that_makes_no_sense_is_refused(wrong):
    with pytest.raises(RaisedFloorError):
        LiveAir(*wrong)


def test_the_least_limit_counts_and_is_named():
    def most(**kw):
        got = floor_work(FLOOR, FLOOR, runs=[tray()], **kw)
        assert max(s.together for s in got.steps) == got.most_open
        return got.most_open, got.limit

    assert most() == (6, "the floor")
    assert most(open_most=9) == (6, "the floor")
    assert most(open_most=3) == (3, "the room's operator")
    assert most(open_most=3, air=LiveAir(36_000, keep_share=0.8)) == (2, "the air")


def test_one_panel_may_take_too_much_air():
    work = floor_work(FLOOR, FLOOR, runs=[tray()], air=LiveAir(10_000, keep_share=0.95))
    assert not work.ok and kinds(work) == ["air", "short-opening"]
    assert work.most_open == 1 and work.share == pytest.approx(10_000 / 13_465, abs=1e-3)


def test_a_tray_is_laid_in_sections_that_cover_it_once():
    (a, b) = floor_work(FLOOR, FLOOR, runs=[tray()]).steps
    assert a.tiles == ("AA02", "AB02", "AC02", "AD02", "AE02", "AF02") and a.stringers == 5
    assert b.tiles[0] == "AG02" and len(b.tiles) == 6
    back = floor_work(FLOOR, FLOOR, runs=[replace(tray(), points=((7200, 900), (0, 900)))])
    assert back.steps[0].tiles[0] == "AL02"  # from its own start


def test_a_tray_round_a_corner_goes_on_where_it_turns():
    bent = replace(tray(), points=((300, 900), (3300, 900), (3300, 3300)))
    work = floor_work(FLOOR, FLOOR, runs=[bent], open_most=3)
    tiles = [t for s in work.steps for t in s.tiles]
    assert tiles[:6] == ["AA02", "AB02", "AC02", "AD02", "AE02", "AF02"]
    assert tiles[6:] == ["AF03", "AF04", "AF05", "AF06"]


def test_the_lowest_tray_goes_first_and_tiers_go_together():
    runs = [tray("Top"), tray("Low", 2100, -500), tray("Top 2", z_mm=-200)]
    work = floor_work(FLOOR, FLOOR, open_most=12, runs=runs)
    assert [s.what.partition(",")[0] for s in work.steps] == ["Lay Low"] * 2 + (
        ["Lay Top and Top 2"] * 2)  # fmt: skip


def test_short_openings_are_a_question_for_the_trays_maker():
    assert kinds(floor_work(FLOOR, FLOOR, runs=[tray()], open_most=5)) == ["short-opening"]
    assert not floor_work(FLOOR, FLOOR, runs=[tray()], open_most=5, piece_mm=3000).problems
    assert not floor_work(FLOOR, FLOOR, runs=[tray(x_mm=(0, 1200))], open_most=5).problems


def test_a_panel_under_a_cabinet_that_stays_is_not_lifted():
    work = floor_work(FLOOR, FLOOR, runs=[tray()], standing={"Old": (1200, 600, 1800, 1700)})
    assert "AC02" not in [t for s in work.steps for t in s.tiles]
    (p,) = work.problems
    assert p.kind == "under-cabinet" and p.refs == ("Old", "AC02") and not work.ok


def test_the_grid_is_clamped_first_from_a_panel_that_is_changed_anyway():
    strong = replace(FLOOR, changed={"AD04": "concrete-2500"})
    grid = bonding_grid(FLOOR)
    work = floor_work(FLOOR, strong, runs=[tray()], grid=grid)
    first = work.steps[0]
    assert first.kind == "grid" and first.lay == {"AD04": "concrete-2500"}
    at = {t.name: t.box for t in FLOOR.tiles}
    for p in grid.clamps:  # each can be reached
        assert any(b[0] - 1 <= p.x_mm <= b[2] + 1 and b[1] - 1 <= p.y_mm <= b[3] + 1
                   for b in (at[t] for t in first.tiles))  # fmt: skip
    assert [s.kind for s in work.steps] == ["grid", "runs", "runs"]  # none left to change


def test_the_far_cabinet_goes_first_and_its_panel_is_cut_right_before():
    ways = lane(2100, 3300, 5100)
    after = with_cutouts(FLOOR, [cutout(FLOOR, t) for t in ("AD02", "AF02", "AI02")])
    work = floor_work(FLOOR, after, load=CART, ways=ways)
    assert [(s.what, s.cut) for s in work.steps] == [
        ("Set C3", ("AI02",)), ("Set C2", ("AF02",)), ("Set C1", ("AD02",))]  # fmt: skip
    # each still rolls onto its own cut panel
    assert kinds(work) == ["rolls-over-cut"] and work.ok


def test_no_cabinet_rolls_over_a_panel_cut_before_it():
    ways = lane(3300, 2100, 6300, 5100)
    after = with_cutouts(FLOOR, [cutout(FLOOR, t) for t in ("AD02", "AF02", "AI02", "AK02")])
    work = floor_work(FLOOR, after, load=CART, ways=ways)
    cut: set[str] = set()
    for s in work.steps:
        way = ways[s.what.removeprefix("Set ")]
        own = way.place[0]
        assert not [t for t in cut if FLOOR._by_name[t].box[0] < own]
        cut |= set(s.cut)


def test_cabinets_in_each_others_way_are_named():
    """Two that each have to pass over the other's cut panel, from either side."""
    ways = {"A": Way(((300, 900), (5100, 900)), (4800, 600, 5400, 1200)),
            "B": Way(((6900, 900), (2100, 900)), (1800, 600, 2400, 1200))}  # fmt: skip
    after = with_cutouts(FLOOR, [cutout(FLOOR, t) for t in ("AI02", "AD02")])
    work = floor_work(FLOOR, after, load=CART, ways=ways)
    (p,) = work.problems
    assert p.kind == "rolls-over-cut" and set(p.refs) == {"AD02", "AI02"}


def test_airflow_panels_come_last_over_what_the_cabinets_rolled_on():
    moving = replace(FLOOR, changed=dict.fromkeys(("AA02", "AB02"), "concrete-2500"))
    after = replace(FLOOR, changed={"AA02": "concrete-2500", "AB02": "perforated-1250",
                                    "AC03": "perforated-1250"})  # fmt: skip
    work = floor_work(FLOOR, after, moving=moving, load=CART, ways=lane(3300))
    assert [s.kind for s in work.steps] == ["panels", "cabinet", "finish"]
    assert work.steps[0].tiles == ("AA02", "AB02") and work.steps[2].tiles == ("AB02", "AC03")
    assert dict(work.bring()) == {"Steel panel filled with concrete, 2,500 lb": 2,
                                  "Perforated steel panel, 25% open, 1,250 lb": 2}  # fmt: skip
    assert dict(work.leave()) == {"Steel panel filled with concrete, 1,250 lb": 3,
                                  "Steel panel filled with concrete, 2,500 lb": 1}  # fmt: skip
    # left out, the panels to roll over are those to end with, and airflow panels wait
    plain = floor_work(FLOOR, after)
    assert [(s.kind, s.tiles) for s in plain.steps] == [
        ("panels", ("AA02",)), ("finish", ("AB02", "AC03"))]  # fmt: skip


@pytest.mark.parametrize("spare", [0, 40_000])
def test_the_steps_end_with_the_floor_asked_for(spare):
    changed = {"AB02": "concrete-2500", "AG04": "perforated-1250", "AF02": "concrete-2500"}
    after = with_cutouts(replace(FLOOR, changed=changed), [cutout(FLOOR, "AF02")])
    work = floor_work(FLOOR, after, runs=[tray()], load=CART, ways=lane(3300),
                      air=LiveAir(50_000, 0.999, spare))  # fmt: skip
    now = {t.name: t.panel.slug for t in FLOOR.tiles}
    for s in work.steps:
        now |= s.lay
        assert len(set(s.tiles)) == len(s.tiles) and s.together <= work.most_open
    assert now == {t.name: t.panel.slug for t in after.tiles}
    assert [t for s in work.steps for t in s.cut] == ["AF02"]
    # an airflow panel more takes air from the others, unless the units have it to spare
    assert kinds(work).count("air") == (0 if spare else 2)
    assert (work.after_share == 1) == bool(spare)


def test_the_table_has_a_line_for_each_panel():
    work = floor_work(FLOOR, with_cutouts(FLOOR, [cutout(FLOOR, "AF02")]),
                      load=CART, ways=lane(3300, 5100))  # fmt: skip
    assert work.rows() == [
        (1, "Set C2", "", "its own", ""),
        (2, "Set C1", "AF02", "its own", "cut the opening"),
    ]


def test_what_can_not_be_planned_is_refused():
    other = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600))
    for kw, says in (({"after": other}, "same tiles"), ({"moving": other}, "same tiles"),
                     ({"ways": lane(3300)}, "load"), ({"open_most": 0}, "open_most"),
                     ({"grid": bonding_grid(other)}, "pedestals")):  # fmt: skip
        with pytest.raises(RaisedFloorError, match=says):
            floor_work(FLOOR, kw.pop("after", FLOOR), **kw)


def test_the_plan_numbers_the_panels_of_each_step():
    after = with_cutouts(FLOOR, [cutout(FLOOR, "AF02")])
    work = floor_work(FLOOR, after, runs=[tray()], load=CART, ways=lane(3300))
    d = work_plan(work, {"C1": (3000, 600, 3600, 1200)}, title="Order")
    words = [i.text for i in d.items if isinstance(i, Text)]
    assert "1, 3" in words and words.count("2") == 6 and "C1" in words and "Order" in words
    assert "Lift to lay a tray" in words and "Clamp the bonding grid" not in words
