"""Cable bridges, by the rows B1 to B10 of the test catalog of #994, approved on 2026-12-26."""

import dataclasses
import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Circle, Polygon, Polyline, Text
from ictdesign.pathways.bridge_views import drawing
from ictdesign.pathways.bridges import Bridge, BridgeError, Cross, Flow, Spool, propose

CROSS = Cross("Row 3", 762, 762, 152.4, 304.8)
CORNERS = {(-1, 1): ("west", "south"), (1, 1): ("east", "south"),
           (1, -1): ("north", "east"), (-1, -1): ("west", "north")}  # fmt: skip


def cable(od_mm=3.0, count=1000, bend=30.0):
    return CableLine.custom(od_mm, count, label="Cord", min_bend_radius_mm=bend)


def row(side="over", **kw):
    return Flow("Row", cable(**kw), "west", "east", side)


def backbone(side="under", **kw):
    return Flow("Backbone", cable(**kw), "north", "south", side)


def turn(a="west", b="south", side="over", name="Turn", **kw):
    return Flow(name, cable(**kw), a, b, side)


def kinds(bridge):
    return [p.kind for p in bridge.check()]


# --- the plate and its two sides ---


def test_b1_a_plate_midway_leaves_the_same_above_and_below():
    b = Bridge(CROSS, [], thickness_mm=3)
    assert (b.under_mm, b.over_mm) == pytest.approx((74.7, 74.7))  # (152.4 - 3) / 2
    for side in ("over", "under"):
        assert b.area_mm2(side, "west") == pytest.approx(56_921.4)  # 762 x 74.7


def test_b2_each_side_has_its_own_fill():
    b = Bridge(CROSS, [row(count=1500), backbone(count=3000)])
    by = {(f.side, f.place): f for f in b.fills()}
    assert set(by) == {("over", "west"), ("over", "east"), ("under", "north"), ("under", "south")}
    each = math.pi / 4 * 9 / 56_921.4 * 100  # one 3 mm cord on one side
    assert by["over", "west"].fill_pct == pytest.approx(1500 * each, abs=0.01)
    assert by["under", "north"].fill_pct == pytest.approx(3000 * each, abs=0.01)
    more = Bridge(CROSS, [row(count=1500), backbone(count=4000)])
    assert {f.place: f for f in more.fills()}["west"] == by["over", "west"]


def test_b2_without_a_bridge_flows_that_cross_add_up():
    arm = 1500 * math.pi / 4 * 9 / (762 * 152.4) * 100
    fills = {f.place: f.fill_pct for f in CROSS.fills([row(count=1500), backbone(count=1500)])}
    assert fills["west"] == fills["north"] == pytest.approx(arm, abs=0.01)
    assert fills["middle"] == pytest.approx(2 * arm, abs=0.01)
    # and the same where a plate has them both on one side
    both = Bridge(CROSS, [row(count=1500), backbone("over", count=1500)]).fills()
    assert both[-1].place == "middle"
    # flows that turn keep to their corners: nothing crosses
    turns = [turn(*arms) for arms in CORNERS.values()]
    assert "middle" not in {f.place for f in CROSS.fills(turns)}


@pytest.mark.parametrize("side", ["over", "under"])
def test_b3_a_side_at_its_limit_passes_and_one_more_cable_fails(side):
    # 20 cables of 1/40 of a side's room each fill exactly half of it, the limit
    od = math.sqrt(762 * 74.7 / 40 * 4 / math.pi)
    b = Bridge(CROSS, [row(side, od_mm=od, count=20)], edge_radius_mm=300)
    assert b.fills()[0].fill_pct == 50.0
    assert kinds(b) == []
    b = Bridge(CROSS, [row(side, od_mm=od, count=21)], edge_radius_mm=300)
    assert kinds(b) == ["fill", "fill"]  # both arms
    assert f"{side} the plate, at the west arm" in b.check()[0].message


def test_b4_what_is_too_tall_for_its_side_fails():
    low = Bridge(CROSS, [backbone(od_mm=40, count=1)], under_mm=40)
    assert kinds(low) == []
    low = Bridge(CROSS, [backbone(od_mm=40, count=1)], under_mm=39)
    assert [str(p) for p in low.check() if p.kind == "headroom"] == [
        "error (headroom): Backbone: its cable is 40.0 mm tall and there are 39.0 mm under the "
        "plate."]  # fmt: skip
    head = dataclasses.replace(backbone(od_mm=10, count=1), head_od_mm=80)
    says = [p.message for p in Bridge(CROSS, [head]).check() if p.kind == "headroom"]
    assert says == ["Backbone: its pulling head is 80.0 mm tall and there are 74.7 mm under the "
                    "plate."]  # fmt: skip


def test_b4_a_head_that_only_just_passes_leaves_room_for_fewer_cables():
    head = dataclasses.replace(backbone(count=1), head_od_mm=45)
    limit = Bridge(CROSS, [head]).fills()[0].limit_pct
    assert limit == pytest.approx(50 * (74.7 - 45 * 4 / 3) / 74.7, abs=0.01)  # grips.pulled_fill


# --- spools and turning cables ---


def test_b5_a_spool_at_the_least_bend_radius_passes_and_1_mm_less_fails():
    b = Bridge(CROSS, [turn(bend=30)])
    assert ["no spool" in p.message for p in b.check()] == [True]
    assert kinds(dataclasses.replace(b, spools=[Spool.at_corner(CROSS, (-1, 1), 30)])) == []
    small = dataclasses.replace(b, spools=[Spool.at_corner(CROSS, (-1, 1), 29)])
    assert [p.message for p in small.check()] == [
        "Turn turns from west to south round a spool of 29.0 mm radius: it needs at least 30.0 mm."
    ]
    # one at another corner is no help
    other = dataclasses.replace(b, spools=[Spool.at_corner(CROSS, (1, 1), 30)])
    assert kinds(other) == ["bend"]


def test_b5_the_plates_edge_and_the_fittings_rail_are_bends_too():
    ok = Bridge(CROSS, [row(bend=50)], edge_radius_mm=50)
    assert kinds(ok) == []
    assert "plate edge of 49.0 mm" in dataclasses.replace(ok, edge_radius_mm=49).check()[0].message
    rail = Bridge(CROSS, [turn(side="under", bend=304.8)])
    assert kinds(rail) == []
    assert kinds(Bridge(CROSS, [turn(side="under", bend=305.8)])) == ["bend"]


def test_b5_an_unknown_bend_radius_is_said_once():
    f = turn(bend=None)
    got = Bridge(CROSS, [f, dataclasses.replace(f, a="east")]).check()
    assert [(p.kind, p.severity) for p in got] == [("bend", "warning")]


def test_b6_the_largest_bend_radius_sets_the_spool():
    flows = [turn(name="Cord", bend=30), turn("south", "west", name="Trunk", od_mm=5, bend=50),
             turn("north", "east", name="Elsewhere", bend=70),
             turn(name="Below", side="under", bend=90)]  # fmt: skip
    b = Bridge(CROSS, flows).with_spools()
    assert b.spool_radius_mm((-1, 1)) == 50
    assert [(s.corner, s.radius_mm) for s in b.spools] == [((-1, 1), 50), ((1, -1), 70)]
    assert kinds(b) == []


def test_b7_a_spool_has_to_fit_inside_the_fitting():
    b = Bridge(CROSS, [turn()])
    # the corner's rail is an arc of 304.8 mm radius round (-685.8, 685.8)
    far = (304.8 + 30) / math.sqrt(2)
    touching = Spool(-685.8 + far, 685.8 - far, 30)
    assert kinds(dataclasses.replace(b, spools=[touching])) == []
    past = Spool(-685.8 + far - 1, 685.8 - far + 1, 30)
    assert kinds(dataclasses.replace(b, spools=[past])) == ["spool"]
    off_the_end = Spool(-670, 100, 30)
    assert kinds(dataclasses.replace(b, spools=[off_the_end])) == ["spool"]


@pytest.mark.parametrize("corner", CORNERS)
def test_b7_a_spool_at_a_corner_fits_and_its_cables_run_on_in_the_trays(corner):
    for radius in (10, 30, 52, 60, 150):
        s = Spool.at_corner(CROSS, corner, radius)
        assert s.corner == corner
        assert CROSS.holds(s.x_mm, s.y_mm, s.radius_mm)
        assert abs(s.x_mm) - radius <= 381 + 1e-6
        assert abs(s.y_mm) - radius <= 381 + 1e-6


def test_b7_spools_that_leave_too_little_width_block_the_straight_cables():
    # 6,000 cords fill 74.5% of half a side: they need three quarters of its width
    flows = [row(count=3000), turn(count=1)]
    b = Bridge(CROSS, flows)
    need = 762 * b.fills()[0].limit_share
    at = need - 381 + 30  # the spool's near side leaves just that much
    fits = dataclasses.replace(b, spools=[Spool(-350, at + 0.5, 30)])
    assert kinds(fits) == []
    blocks = dataclasses.replace(b, spools=[Spool(-350, at - 0.5, 30)])
    assert kinds(blocks) == ["blocked"]
    assert "from west to east" in blocks.check()[0].message


# --- where a bridge is worth it ---


def test_b8_no_bridge_where_nothing_crosses_or_there_is_room():
    assert propose(CROSS, []) is None
    assert propose(CROSS, [row(count=5000)]) is None  # busy, and nothing crosses it
    assert propose(CROSS, [turn(*arms, count=2000) for arms in CORNERS.values()]) is None
    assert propose(CROSS, [row(count=500), backbone(count=500)]) is None  # 6% of the middle
    # the two add up to 25%: 25% of 762 x 152.4 mm holds 4,107 cords
    assert propose(CROSS, [row(count=2053), backbone(count=2053)]) is None
    assert propose(CROSS, [row(count=2054), backbone(count=2054)])


def test_b9_a_bridge_where_two_busy_flows_cross():
    flows = [row("under", count=2400), backbone(count=3600), turn(count=300, side="under")]
    got = propose(CROSS, flows)
    assert got.works
    assert got.before[-1].place == "middle"
    assert got.before[-1].fill_pct == pytest.approx(36.52, abs=0.01)  # 6,000 cords
    b = got.bridge
    assert b.under_mm + b.thickness_mm + b.over_mm == CROSS.depth_mm  # the same tray, no taller
    assert {f.side for f in b.flows if f.straight} == {"over", "under"}
    assert [f.side for f in b.flows if not f.straight] == ["over"]
    assert "middle" not in {f.place for f in got.after}  # they no longer cross
    assert [s.radius_mm for s in b.spools] == [30]
    # no other height or way round leaves the fuller side any emptier
    worst = max(f.limit_share for f in got.after)
    for under in range(5, 140):
        for flip in (False, True):
            sides = {"west": ("over", "under")[flip], "north": ("under", "over")[flip]}
            other = Bridge(CROSS, [dataclasses.replace(f, side=sides[f.a] if f.straight else "over")
                                   for f in b.flows], under)  # fmt: skip
            assert max(f.limit_share for f in other.fills()) >= worst - 1e-9


def test_b9_a_cross_too_full_for_any_plate_says_so():
    got = propose(CROSS, [row(count=6000), backbone(count=6000)])
    assert got.before[-1].over
    assert not got.works
    assert {p.kind for p in got.problems} == {"fill"}
    # room above the rails is the only way a plate adds any
    assert propose(CROSS, [row(count=6000), backbone(count=6000)], over_mm=120).works


def test_b9_the_plate_goes_up_for_a_head_and_curves_wider_for_a_stiff_cable():
    head = dataclasses.replace(backbone(count=1500), head_od_mm=60)
    got = propose(CROSS, [row(count=1500), head], busy_pct=10)
    assert got.works
    assert got.bridge.under_mm > 100  # the fills alone would have it near the middle
    stiff = propose(CROSS, [row(count=3000, bend=90), backbone(count=1500, bend=90)])
    assert stiff.works
    assert stiff.bridge.edge_radius_mm == 90
    soft = propose(CROSS, [row(count=3000), backbone(count=1500)])
    assert stiff.bridge.under_mm == soft.bridge.under_mm < 90


# --- the drawing ---


def test_b10_the_drawing_has_the_checked_sizes():
    flows = [row(count=40, od_mm=7.5), backbone(count=20, od_mm=16, bend=120), turn(count=12)]
    b = Bridge(CROSS, flows, under_mm=80).with_spools()
    d = drawing(b)
    titled = [(getattr(i, "title", ""), i) for i in d.items]

    def of(kind, start):
        return [i for t, i in titled if isinstance(i, kind) and t.startswith(start)]

    # the plan
    plate = of(Polygon, "Plate")[0]
    assert max(x for x, _ in plate.points) == pytest.approx(685.8)
    assert len(of(Polyline, "Curved edge")) == 4
    spool = of(Circle, "Spool")[0]
    assert (spool.cx, spool.cy, spool.r) == (b.spools[0].x_mm, b.spools[0].y_mm, 30)
    round_it = next(p for p in of(Polyline, "Turn") if len(p.points) > 2)
    apart = [math.dist(p, (spool.cx, spool.cy)) for p in round_it.points[1:-1]]
    assert apart == pytest.approx([31.5] * len(apart))  # the spool and half a cable
    assert {bool(p.dash) for p in of(Polyline, "Backbone")} == {True, False}
    assert not any(p.dash for p in of(Polyline, "Row"))
    # both sections: the plate as high as was checked, and every cable cut
    sections = of(Polyline, "Plate")
    assert len(sections) == 2
    for s in sections:
        zs = [y for _, y in s.points]
        assert max(zs) - min(zs) == pytest.approx(80 + 1.5)  # to the middle of the plate
    assert len(of(Circle, "Row")) == 40
    assert len(of(Circle, "Backbone")) == 20
    foot = max(y for _, y in sections[0].points)
    assert all(c.cy + c.r <= foot and foot - c.cy + c.r <= 80 for c in of(Circle, "Backbone"))
    assert all(foot - c.cy - c.r >= 83 - 1e-6 for c in of(Circle, "Row"))
    says = " ".join(i.text for i in d.items if isinstance(i, Text))
    for words in ("80.0 under", "69.4 over", "A-A", "B-B", "spool 1, R30", "Row: 40 of 7.5 mm"):
        assert words in says


def test_b10_the_cables_take_their_height_in_section():
    d = drawing(Bridge(CROSS, [row(count=2000), backbone(count=2000)]))
    blocks = [i for i in d.items if getattr(i, "title", "").startswith(("Row", "Backbone"))
              and hasattr(i, "h")]  # fmt: skip
    assert [(b.w, b.h) for b in blocks] == [(762, 24)] * 2  # 254 a layer: 8 layers of 3 mm


# --- what can't be built ---


@pytest.mark.parametrize(("make", "says"), [
    (lambda: Flow("X", cable(), "west", "west"), "joins two of the arms"),
    (lambda: Flow("X", cable(), "west", "up"), "joins two of the arms"),
    (lambda: Flow("X", cable(), "west", "east", "above"), "over or under the plate"),
    (lambda: Cross("X", 0, 762, 152.4, 300), "a cross has widths"),
    (lambda: Bridge(CROSS, [], under_mm=149.4), "leaves 0 mm over it"),
    (lambda: Bridge(CROSS, [], under_mm=0), "0 mm under it"),
])  # fmt: skip
def test_what_makes_no_sense_is_refused(make, says):
    with pytest.raises(BridgeError, match=says):
        make()
