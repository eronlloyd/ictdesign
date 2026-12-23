"""Tray branches (#969): the tree of trays from a start rack, flow by flow, and its drawings."""

import math
import random

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.tray import calculate
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.branch_views import (
    FLOW_COLORS,
    _Cards,
    _colors,
    _spot,
    branch_diagram,
    branch_plan,
    branch_section,
)
from ictdesign.routing.branches import branches, worst
from ictdesign.routing.catalog import _cab, _room, _tray, hall
from ictdesign.routing.graph import RoutingError

CAT6A = CableLine.of("cat6a", 24)
CORD = CableLine.custom(3.0, 12, label="MPO-12 cord")
ENDS = ("R001", "R002", "R100", "R101", "R102")


def _requests():
    out = [Request(f"C-{k}", "rack:R000", f"rack:{k}", CAT6A) for k in ENDS]
    out += [Request(f"F-{k}", "rack:R000", f"rack:{k}", CORD) for k in ENDS]
    return [*out, Request("X", "rack:R100", "rack:R102", CAT6A)]


@pytest.fixture(scope="module")
def plant():
    lay = hall(2, 3)
    a = assign(build(lay), lay, _requests())
    assert all(p.route for p in a.placed)
    return lay, a, branches(a, lay, "R000")


def test_every_cable_leaves_each_branch_once_in_its_own_flow(plant):
    _, _, tree = plant
    for b in tree.branches:
        for f in tree.flows:
            on = sum(s.count for s in b.shares if s.flow == f)
            off = sum(s.count for x in b.exits for s in x.shares if s.flow == f)
            assert on == off
        counts = [s.count for s in b.steps]
        assert counts == sorted(counts, reverse=True) and counts[-1] > 0
        assert all(p.end_mm == q.start_mm for p, q in zip(b.steps, b.steps[1:], strict=False))
        for x in b.exits:
            if x.branch is not None:
                assert tree.branch(x.branch).shares[0].count == x.shares[0].count
                assert tree.branch(x.branch).parent == b.number
    drops = [x.to for b in tree.branches for x in b.exits if x.branch is None]
    assert sorted(drops) == [f"rack:{k}" for k in ENDS]


def test_fill_by_hand(plant):
    """Row 1 starts with 3 × 24 Cat 6A and 3 × 12 cords in a 300 × 100 mm tray."""
    _, _, tree = plant
    row = next(b for b in tree.branches if b.pathway == "Row 1")
    copper, cords = row.shares
    assert (copper.count, cords.count) == (72, 36)
    cat = 72 * math.pi * (CAT6A.od_mm / 2) ** 2
    mpo = 36 * math.pi * 1.5**2
    assert copper.fill_pct == pytest.approx(cat / 30000 * 100, abs=0.01)
    assert cords.fill_pct == pytest.approx(mpo / 30000 * 100, abs=0.01)
    s = row.steps[0]
    assert s.fill_pct == pytest.approx(copper.fill_pct + cords.fill_pct + s.other_pct, abs=0.02)
    assert (s.limit_pct, s.target_pct) == (50, 25)


def test_cables_from_elsewhere_fill_the_tray_but_belong_to_no_flow(plant):
    _, _, tree = plant
    row = next(b for b in tree.branches if b.pathway == "Row 1")
    shared = [s for s in row.steps if s.others]
    assert shared and all(s.others == 24 for s in shared)
    s = shared[0]
    lines = [CableLine.of("cat6a", 24 + sum(x.count for x in s.shares if "Cat" in x.flow))]
    lines.append(CableLine.custom(3.0, sum(x.count for x in s.shares if "MPO" in x.flow)))
    assert s.fill_pct == pytest.approx(
        calculate("tia", "ladder", 300, 100, lines).fill_pct, abs=0.01
    )


def test_steps_agree_with_the_assignment(plant):
    """``assign`` counts every cable that touches a section of tray, a step only those on that
    stretch of it, so a step is never fuller, and is as full where no cable leaves between."""
    _, a, tree = plant
    fills = {f.key: f.fill_pct for f in a.fills}
    for b in tree.branches:
        assert b.steps[0].fill_pct <= fills[b._edges[0][0].key] + 0.02
    spine = next(b for b in tree.branches if b.pathway == "Spine")
    assert spine.steps[0].fill_pct == pytest.approx(fills[spine._edges[0][0].key], abs=0.02)


def test_order_and_direction_of_requests_change_nothing(plant):
    lay, _, tree = plant
    turned = [Request(r.name, r.b, r.a, r.cable) for r in _requests()]
    random.Random(4).shuffle(turned)
    again = branches(assign(build(lay), lay, turned), lay, "rack:R000")
    assert again.rows() == tree.rows()
    assert to_svg(branch_diagram(again)) == to_svg(branch_diagram(tree))


def test_flows_can_be_named_otherwise(plant):
    lay, a, tree = plant
    one = branches(a, lay, "R000", flow=lambda r: "all")
    assert one.flows == ("all",)
    assert [b.count for b in one.branches] == [b.count for b in tree.branches]
    assert tree.flows == ("Cat 6A UTP", "MPO-12 cord")  # the largest cross-section first


def test_split_gives_the_parent_before_and_after():
    lay = hall(3, 2)
    reqs = [Request(f"C{k}", "rack:R000", f"rack:{k}", CAT6A) for k in ("R100", "R101", "R200")]
    tree = branches(assign(build(lay), lay, reqs), lay, "R000")
    first = next(b for b in tree.branches if b.pathway == "Row 1")
    before, after = tree.split(first.number)
    assert before == pytest.approx(3 * after, abs=0.02) and after > 0
    last = next(b for b in tree.branches if b.pathway == "Row 2")
    assert tree.split(last.number)[1] == 0
    assert tree.split(1) is None


def test_status_marks_target_and_limit(plant):
    lay, a, tree = plant
    assert {worst(b) for b in tree.branches} == {"ok"}
    tight = branches(a, lay, "R000", fill_limit_pct=5)
    assert "over" in {worst(b) for b in tight.branches}
    big = [Request(f"C{k}", "rack:R000", f"rack:{k}", CableLine.of("cat6a", 90)) for k in ENDS[:2]]
    dense = branches(assign(build(lay), lay, big), lay, "R000")
    assert worst(dense.branch(1)) == "dense"


def test_unknown_start_branch_and_flow(plant):
    lay, a, tree = plant
    with pytest.raises(RoutingError, match="rack:NOPE"):
        branches(a, lay, "NOPE")
    with pytest.raises(RoutingError, match="no branch 99"):
        tree.branch(99)
    with pytest.raises(RoutingError, match="no flow “Coax”"):
        branch_plan(lay, tree, flows="Coax")
    with pytest.raises(RoutingError, match="at least 156 mm"):
        branch_diagram(tree, width_mm=100)


def test_cables_with_no_room_are_named():
    lay = hall(1, 3)
    reqs = [Request(f"C{k}", "rack:R000", "rack:R002", CableLine.of("cat6a", 200)) for k in "ab"]
    tree = branches(assign(build(lay), lay, reqs), lay, "R000")
    assert tree.unplaced == ("Cb",) and tree.branch(1).count == 200


def test_both_drawings_show_every_branch_and_flow_on_its_layer(plant):
    lay, _, tree = plant
    for d in (branch_plan(lay, tree), branch_diagram(tree)):
        layers = {layer for _, _, layer in d.walk()}
        assert {"branches/flows/cat-6a-utp", "branches/flows/mpo-12-cord"} <= layers
        svg = to_svg(d)
        for b in tree.branches:
            assert f"{b.pathway}, {b.heading}" in svg
        assert svg.count("% full of 50%") == len(tree.branches)
    assert "branches/sections" not in {
        layer for _, _, layer in branch_plan(lay, tree, sections=False).walk()
    }


def test_one_flow_in_color_leaves_the_rest_gray(plant):
    lay, _, tree = plant
    svg = to_svg(branch_plan(lay, tree, flows="MPO-12 cord"))
    assert FLOW_COLORS[1] in svg and FLOW_COLORS[0] not in svg


def test_a_section_draws_every_cable_until_there_are_too_many(plant):
    _, _, tree = plant
    n = tree.branch(1).count + tree.branch(1).steps[0].others
    circles = to_svg(branch_section(tree, 1)).count("<circle")
    assert circles == n + 1  # and the numbered bubble
    assert to_svg(branch_section(tree, 1, max_circles=n - 1)).count("<circle") == 1


def test_a_section_keeps_its_cables_inside_the_tray(plant):
    _, _, tree = plant
    cards = _Cards(tree, _colors(tree, None), 3.0, 600)
    for b in tree.branches:
        for _, deep, packs in cards.packs[b.number]:
            assert sum(cols * od for cols, _, od in packs) <= b.width_mm
            assert deep <= b.depth_mm


def test_cards_never_cover_each_other_or_what_is_taken():
    taken = [(400.0, 0.0, 600.0, 1000.0)]
    for _ in range(9):
        box = _spot(180, 180, (500, 500), taken, (0, 0, 1000, 1000), 20)
        assert not any(box[0] < t[2] and t[0] < box[2] and box[1] < t[3] and t[1] < box[3]
                       for t in taken)  # fmt: skip
        taken.append(box)


def test_two_ways_out_of_the_start_on_one_tray_are_two_branches():
    lay = _room(12000, 6000)
    for name, x in (("W", 1000), ("S", 5000), ("E", 9000)):
        _cab(lay, name, x, 2300)
    lay.pathways.append(_tray("Main", ((500, 2835), (11000, 2835)), 2400))
    reqs = [Request(k, "rack:S", f"rack:{k}", CAT6A) for k in "WE"]
    tree = branches(assign(build(lay), lay, reqs), lay, "S")
    assert sorted((b.pathway, b.heading, b.parent) for b in tree.branches) == [
        ("Main", "east", None), ("Main", "west", None)]  # fmt: skip
    assert to_svg(branch_diagram(tree)) and to_svg(branch_plan(lay, tree))
