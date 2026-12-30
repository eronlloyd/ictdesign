"""Racking for a whole hall (#1111): the gaps its posts stand in, where the steel goes, what it
carries and which choice comes first."""

import doctest
import itertools
from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.geometry.plan import bounding_box, boxes_overlap
from ictdesign.pathways.racking import check_racking, in_the_way
from ictdesign.planning.floor import racking as module
from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks, pod_plans
from ictdesign.planning.floor.racking import HallRacking, best_racking, fit_racking, rackings
from ictdesign.planning.floor.rows import Room, Spacing, row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.supports.racking import tube

SIZES = Spacing((1829, 2440), (1830, 3050), (6, 10), post_gap_mm=120, bay_cabinets=4)
CABINET = Rack(rack_type("generic-cabinet-42u-600x1070"))
POD = PodRacks(("A", "B"), sus=8, mda=4, mdas=1)


def hall(*columns, width_mm=14000):
    room = Layout(Floor("Hall", rect(0, 0, 20000, width_mm), ceiling_mm=4000))
    room.floor.keepouts += [Keepout(f"Column {i}", rect(*c), "column")
                            for i, c in enumerate(columns, 1)]  # fmt: skip
    return room


def one(room, sizes=SIZES):
    plan = pod_plans(row_plans(Room.of(room), sizes, pairs=True)[0], POD, mda_lines=(1,))[0]
    return plan, close_aisles(plan.place(room, CABINET), "cold")


@pytest.fixture(scope="module")
def big():
    """The example hall of ``ictutils hall-plan``, its rows with gaps for posts."""
    r = example().request()
    sizes = replace(Spacing.of(r["rules"]), post_gap_mm=120, bay_cabinets=6)
    plan = fit_pods(Room.of(r["room"]), sizes, r["racks"], r["trays"]).plans[0]
    return plan, close_aisles(plan.place(r["room"], r["rack"]), "cold")


def test_the_examples_run():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


@pytest.mark.parametrize("bay", range(1, 8))
def test_a_row_and_its_mirror_have_the_same_bays(bay):
    s = replace(SIZES, bay_cabinets=bay)
    for k in range(1, 40):
        bays = s.bays(k)
        assert sum(bays) == k and max(bays) <= bay and list(bays) == list(bays)[::-1]
        gaps, places = s.gaps_mm(k), s.places_mm(k)
        assert len(gaps) == len(bays) + 1 and gaps[0] == 0
        assert s.long_mm(k) == 600 * k + 120 * len(gaps)
        # no cabinet stands in a gap, or in another
        spans = sorted([(g, g + 120) for g in gaps] + [(p, p + 600) for p in places])
        assert all(a[1] == b[0] for a, b in itertools.pairwise(spans))


def test_no_gaps_leaves_rows_as_they_were():
    s = replace(SIZES, post_gap_mm=0)
    assert list(s.places_mm(5)) == [0, 600, 1200, 1800, 2400] and s.long_mm(5) == 3000


def test_a_small_hall():
    plan, lay = one(hall())
    fit = fit_racking(plan, lay)
    assert fit.works and not fit.hung
    [r] = fit.layout.racking
    assert r.name == "Corridor 1 racking"
    # two rows of ten in bays of 3, 4 and 3: four gaps each, and two posts a line of cabinets
    assert (len(r.xs_mm), len(r.ys_mm), len(fit.posts)) == (8, 8, 64)
    assert r.levels_mm == (plan.trays.elevation_mm,)
    assert serialize.from_dict(serialize.to_dict(fit.layout)) == fit.layout


def test_the_trays_own_rating_can_be_given():
    plan, lay = one(hall())
    typical = fit_racking(plan, lay)
    given = fit_racking(plan, lay, HallRacking(tray_rating_kg_per_m=148.8))
    assert {(r.kg_per_m, r.given) for x in given.results for r in x.ratings} == {(148.8, True)}
    assert not any(r.given for x in typical.results for r in x.ratings)
    assert given.works and given.heaviest_kg > typical.heaviest_kg


def test_a_load_nobody_knows_is_not_a_pass():
    """A wireway has no typical rating, so the racking is never said to work until one is given."""
    plan, lay = one(hall())
    lay.pathways[:] = [replace(w, product="generic:wireway-8x8", carrier="wireway",
                               width_mm=203.2, depth_mm=203.2)
                       for w in lay.pathways]  # fmt: skip
    fit = fit_racking(plan, lay)
    assert not fit.works and {p.kind for p in fit.stops} == {"load-unknown"}
    with pytest.raises(RuleError, match="no rated load"):
        best_racking([plan], lambda _: lay)
    assert fit_racking(plan, lay, HallRacking(tray_rating_kg_per_m=60)).works


def test_what_it_leaves_out_is_listed():
    fit = fit_racking(*one(hall()))
    assert fit.works and any("earthquakes" in u for u in fit.unchecked)
    assert "face to face" in fit.notes[0]


def test_the_base_plates_go_in_the_gaps():
    fit = fit_racking(*one(hall()))
    [r] = fit.layout.racking
    assert r.plate_mm == (100, 250) or r.plate_mm == (tube(r.post).side_mm, 250)
    assert not [p for p in fit.problems if p.kind == "racking-plate"]
    wide = fit_racking(*one(hall()), HallRacking(plate_mm=(200, 200)))
    assert not wide.works and wide.stops[0].kind == "racking-plate"
    turned = Layout(Floor("Hall", rect(0, 0, 14000, 20000), ceiling_mm=4000))
    plan = pod_plans(row_plans(Room.of(turned, "y"), SIZES, pairs=True)[0], POD, mda_lines=(1,))[0]
    [t] = fit_racking(plan, close_aisles(plan.place(turned, CABINET), "cold")).layout.racking
    assert t.plate_mm == r.plate_mm[::-1]


def test_no_post_stands_in_a_reserved_area():
    room = hall()
    [r] = fit_racking(*one(room)).layout.racking
    x, y = r.xs_mm[1], r.ys_mm[0]  # between two bays of the first line
    area = Keepout("Staging", rect(x - 300, y - 300, 600, 600), "reserved")
    room.floor.keepouts.append(area)
    fit = fit_racking(*one(room))
    assert fit.works
    assert len(fit.posts) == 63 and (x, y) not in {(p.x_mm, p.y_mm) for p in fit.posts}
    # a beam still runs over it, and a post in it would be in the way
    assert any(a[1] == b[1] == y and a[0] < x < b[0] for a, b, _ in fit.layout.racking[0].beams)
    assert "Staging (reserved)" in " ".join(p.message for p in in_the_way(room, r))


def test_the_steel_is_clear(big):
    plan, lay = big
    fit = fit_racking(plan, lay)
    assert fit.works and fit.hung == 2  # each cross tray, between the two corridors
    posts = [bounding_box(k.outline) for k in fit.layout.floor.keepouts if k.kind == "racking-post"]
    assert len(posts) == len(fit.posts)
    solid = [r.box_mm for r in lay.racks]
    solid += [bounding_box(k.outline) for k in lay.floor.keepouts]
    solid += [box for *_, box in lay.aisles()]
    assert not [1 for p in posts for s in solid if boxes_overlap(p, s)]
    # every closed aisle has its roof held and its doors hung
    checked = check_racking(fit.layout)
    assert not [p for _, q in checked for p in q.problems]
    assert not [p for r in fit.layout.racking for p in in_the_way(lay, r)]


def test_lighter_steel_would_fail(big):
    plan, lay = big
    want = HallRacking()
    pairs = want.pairs()
    fit = fit_racking(plan, lay, want)
    used = (fit.layout.racking[0].post, fit.layout.racking[0].beam)
    post, beam = pairs[pairs.index(used) - 1]
    lighter = fit_racking(plan, lay, HallRacking(posts=(post,), beams=(beam,)))
    assert not lighter.works


def test_the_best_comes_first(big):
    plan, lay = big
    fits = best_racking([plan], lambda _: lay)
    assert [f.frame for f in fits] == ["corridor", "pod"]
    assert [f.order() for f in fits] == sorted(f.order() for f in fits)
    assert fits[1].hung > fits[0].hung
    weak = HallRacking(frames=("corridor",), posts=("hss-3x3x3/16",), beams=("hss-3x3x3/16",))
    with pytest.raises(RuleError, match="No racking works"):
        best_racking([plan], lambda _: lay, weak)


def test_a_turned_hall_has_the_same_racking():
    room = Layout(Floor("Hall", rect(0, 0, 14000, 20000), ceiling_mm=4000))
    plan = pod_plans(row_plans(Room.of(room, "y"), SIZES, pairs=True)[0], POD, mda_lines=(1,))[0]
    turned = fit_racking(plan, close_aisles(plan.place(room, CABINET), "cold"))
    straight = fit_racking(*one(hall()))
    assert turned.works and len(turned.posts) == len(straight.posts)
    assert turned.steel_kg == pytest.approx(straight.steel_kg, rel=0.02)
    assert turned.layout.racking[0].ys_mm == straight.layout.racking[0].xs_mm


@pytest.mark.parametrize("x", [2000, 4000, 6000])
def test_columns_in_the_way(x):
    # One column in an aisle and one in a row: at a post, between two, and at a closed aisle's end.
    columns = [(x, 4500, 400, 400), (x, 7000, 400, 400)]
    plan, lay = one(hall(*columns, width_mm=12200))
    assert any(line.touched for line in plan.rows.lines)
    fit = fit_racking(plan, lay)
    assert fit.works and not fit.hung, fit.problems
    r = fit.layout.racking[0]
    assert r.broken
    for (ax, ay), (bx, by), _ in r.pieces:
        for cx, cy, wide, deep in columns:
            steel = (ax - 38, ay - 38, bx + 38, by + 38)
            assert not boxes_overlap(steel, (cx, cy, cx + wide, cy + deep))


@pytest.mark.parametrize("bad", [
    {"plate_mm": (0, 250)}, {"plate_mm": (100,)}, {"tray_rating_kg_per_m": 0}])  # fmt: skip
def test_plates_and_ratings_that_make_no_sense(bad):
    with pytest.raises(RuleError):
        HallRacking(**bad)


def test_what_makes_no_sense():
    plan, lay = one(hall(), replace(SIZES, post_gap_mm=0))
    with pytest.raises(RuleError, match="post_gap_mm"):
        rackings(plan, lay)
    for kw in ({"bay_cabinets": ()}, {"gap_mm": 20}, {"frames": ("row",)}, {"posts": ("hss-9x9",)}):
        with pytest.raises(RuleError):
            HallRacking(**kw)
