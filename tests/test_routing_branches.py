"""Tray branches (#969): the tree of trays from a start rack, flow by flow, and its drawings."""

import dataclasses
import itertools
import math
import random

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw._clear import spot
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.tray import calculate
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.branch_views import (
    FLOW_COLORS,
    _Cards,
    _colors,
    _Plan,
    branch_diagram,
    branch_plan,
    branch_section,
    verdict,
)
from ictdesign.routing.branches import TrayPoint, branches, worst
from ictdesign.routing.catalog import _cab, _room, _tray, hall
from ictdesign.routing.graph import RoutingError
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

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
        assert svg.count("Under the 50% limit and the 25% target") == len(tree.branches)
    assert "branches/sections" not in {
        layer for _, _, layer in branch_plan(lay, tree, sections=False).walk()
    }


@pytest.mark.parametrize("factor", [1.0, 1.5])
def test_a_junction_is_one_fitting_open_as_wide_as_each_tray(factor):
    """A 24 in feed, an 18 in spine and a 12 in row meet in one cross, and the spine and Row A
    in one tee: each opening is its own tray's width, and no two trays overlap in the middle."""
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000), ceiling_mm=3600))
    ways = {"Feed": (((500, 5000), (4000, 5000)), 609.6),
            "Spine": (((4000, 2000), (4000, 8000)), 457.2),
            "Row A": (((1000, 2000), (8000, 2000)), 304.8),
            "Row B": (((4000, 5000), (8000, 5000)), 304.8)}  # fmt: skip
    lay.pathways += [Pathway(n, pts, w) for n, (pts, w) in ways.items()]
    cab = rack_type("generic-cabinet-42u-600x1070")
    for name, x, y in (("S", 1000, 4595.2), ("A", 6500, 1747.6), ("B", 6500, 4747.6)):
        lay.place(Rack(cab, name=name), x, y, facing="north").facility_id = name
    tree = branches(assign(build(lay), lay, [Request(f"C-{k}", "rack:S", f"rack:{k}", CAT6A)
                                             for k in "AB"]), lay, "S")  # fmt: skip
    trays = [it for it, _, layer in branch_plan(lay, tree, width_factor=factor).walk()
             if layer == "branches/trays"]  # fmt: skip
    cross = [t for t in trays if (t.title or "").startswith("Cross")]
    tee = [t for t in trays if (t.title or "").startswith("Tee")]
    assert len(cross) == len(tee) == 1
    reach = 609.6 / 2 + 304.8
    for (ux, uy), width in (((-1, 0), 609.6), ((0, -1), 457.2), ((0, 1), 457.2), ((1, 0), 304.8)):
        mouth = [x * uy + y * ux for x, y in ((x - 4000, y - 5000) for x, y in cross[0].points)
                 if abs(x * ux + y * uy - reach) < 0.2]  # fmt: skip
        assert max(mouth) - min(mouth) == pytest.approx(width * factor, abs=0.2)
    west, east = min(x for x, _ in tee[0].points), max(x for x, _ in tee[0].points)
    assert east - west == pytest.approx(457.2 + 2 * 304.8, abs=0.2)  # both ends of Row A open
    runs = [t for t in trays if not t.title]
    inside = [
        t for t in runs if any(abs(x - 4000) < 300 and abs(y - 5000) < 300 for x, y in t.points)
    ]
    assert not inside  # no run is drawn on through the cross


def test_each_tray_tier_is_on_its_own_layers(plant):
    """Two tiers: the cords' flow and sections can be shown without the copper's, and the
    cables from elsewhere stay with the tier they lie in."""
    lay, a, flat = plant
    tree = branches(a, lay, "R000", tier=lambda q: 2 if q.name.startswith("F-") else 1,
                    tiers={w.name: 2 for w in lay.pathways})  # fmt: skip
    shapes = [(it, layer) for it, _, layer in branch_plan(lay, tree).walk()]
    assert {layer for _, layer in shapes if layer.startswith("branches/flows/")} == {
        "branches/flows/tray tier 1/cat-6a-utp", "branches/flows/tray tier 1/others",
        "branches/flows/tray tier 2/mpo-12-cord"}  # fmt: skip
    for n in (1, 2):
        text = [it.text for it, layer in shapes
                if layer == f"branches/sections/tray tier {n}" and hasattr(it, "text")]  # fmt: skip
        heads = [t for t in text if t.startswith("Tray tier") and t.endswith("cables")]
        assert len(heads) == len(tree.branches)
        assert all(t.startswith(f"Tray tier {n}:") for t in heads)
    svg = to_svg(
        branch_plan(lay, tree)
    )  # and the sections still lie over the flows, over the trays
    at = [svg.index(f'"layer-branches--{x}') for x in ("trays", "flows", "sections")]
    assert at == sorted(at)
    assert not any("tray tier" in layer for _, _, layer in branch_plan(lay, flat).walk())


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
        box = spot(180, 180, (500, 500), taken, (0, 0, 1000, 1000), 20)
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


def test_densities_label_each_stretch_from_rack_to_rack(plant):
    lay, _, tree = plant
    bare = to_svg(branch_plan(lay, tree))
    assert "Band beside a tray" not in bare and "branches/densities" not in bare
    svg = to_svg(branch_plan(lay, tree, densities=True))
    assert "Band beside a tray: its fill from one rack to the next." in svg
    for b in tree.branches:
        for s in b.steps:
            tip = f"{b.pathway}, tray tier 1, {s.start_mm / 1000:.1f} to {s.end_mm / 1000:.1f} m"
            assert f"{tip}: {s.fill_pct:.1f}% fill" in svg


def test_a_verdict_names_the_limit_it_is_over_or_under(plant):
    _, _, tree = plant
    s = tree.branches[0].steps[0]
    v = s.tiers[0]

    def said(fill, status, limit=50.0):
        return verdict(s, dataclasses.replace(v, fill_pct=fill, status=status, limit_pct=limit))

    assert said(20.0, "ok") == "Under the 50% limit and the 25% target"
    assert said(30.0, "dense") == "Under the 50% limit, over the 25% target"
    assert said(51.0, "over") == "OVER the 50% limit"
    assert said(20.0, "over", 16.1) == "OVER the 16.1% limit for a pulling grip"
    assert said(10.0, "ok", 16.1) == "Under the 16.1% limit for a pulling grip"


def _pair(starts, ends, rows=3, cabs=8):
    """Cables from each of ``starts`` to each of ``ends`` in a hall, assigned."""
    lay = hall(rows, cabs)
    reqs = [Request(f"{s}-{e}", f"rack:{s}", f"rack:{e}", CAT6A) for s in starts for e in ends]
    return lay, assign(build(lay), lay, reqs)


def test_racks_on_one_tray_make_one_branch_that_each_joins():
    lay, a = _pair(("R000", "R001", "R002"), ("R005", "R006"))
    tree = branches(a, lay, ["R000", "R001", "R002"])
    (b,) = tree.branches
    assert tree.starts == ("rack:R000", "rack:R001", "rack:R002")
    assert [(j.rack, j.count) for j in b.joins] == [("rack:R001", 48), ("rack:R002", 48)]
    assert b.count == 48 and max(s.count for s in b.steps) == 144
    assert [(x.to, x.count) for x in b.exits] == [("rack:R005", 72), ("rack:R006", 72)]
    assert all(s.others == 0 for s in b.steps)
    one = branches(a, lay, "R000").branches[0]  # the same distances and fills as from the first
    assert (b.start_mm, b.end_mm) == (one.start_mm, one.end_mm)
    assert [s.fill_pct for s in b.steps] == [s.fill_pct for s in one.steps]
    assert all(s.start_mm in {t.start_mm for t in b.steps} for s in one.steps)
    assert b.joins[0].at_mm in {s.start_mm for s in b.steps}


def test_the_order_racks_are_named_in_changes_no_branch():
    lay, a = _pair(("R000", "R001"), ("R005", "R103", "R205"))
    one = branches(a, lay, ["R000", "R001"])
    other = branches(a, lay, ["rack:R001", "R000", "R001"])
    assert one.branches == other.branches
    total = {c.request.name for b in one.branches for c in b._cables}
    assert len(total) == 6


def test_a_cable_between_two_starts_is_followed_once():
    lay, a = _pair(("R000",), ("R003",))
    tree = branches(a, lay, ["R003", "R000"])
    assert [(b.heading, b.count) for b in tree.branches] == [("west", 24)]
    assert [x.to for x in tree.branches[0].exits] == ["rack:R000"]


def test_a_point_on_a_tray_is_followed_both_ways():
    lay, a = _pair(("R000", "R001"), ("R004", "R103"))
    spine = next(w for w in lay.pathways if w.name == "Spine")
    x = spine.points[0][0]
    tree = branches(a, lay, TrayPoint("Spine", x + 100, 3200))
    assert tree.starts == () and tree.datum == "the point"
    first = [b for b in tree.branches if b.parent is None]
    assert sorted((b.heading, b.count, b.start_mm) for b in first) == [
        ("north", 48, 0), ("south", 48, 0)]  # fmt: skip
    whole = next(p.route for p in a.placed if p.request.name == "R000-R103")
    gone = [x.at_mm for b in tree.branches for x in b.exits if x.to in (whole.a, whole.b)]
    runs = [k for k, e in enumerate(whole.edges) if e.kind == "run"]
    between = whole.edges[runs[0] : runs[-1] + 1]  # the two ways are all of it, but the drops
    assert sum(gone) == sum(e.length_mm for e in between)
    svg = to_svg(branch_diagram(tree)) + to_svg(branch_plan(lay, tree))
    assert "48 through Spine at" in svg


def test_starts_that_lead_nowhere_are_refused():
    lay, a = _pair(("R000",), ("R003",))
    for start, says in (
        ([], "at least one"),
        (TrayPoint("Row 9", 0, 0), "no pathway Row 9"),
        (TrayPoint("Row 0", 7000, 1700), "No cable runs along Row 0"),
        (TrayPoint("Spine", 1000, 3200), "No cable runs along Spine"),
    ):
        with pytest.raises(RoutingError, match=says):
            branches(a, lay, start)


def test_branches_that_share_a_tray_lie_side_by_side_on_the_plan():
    """R000's cables go east and R005's west on one tray: no band covers another's."""
    lay, a = _pair(("R000", "R005"), ("R003", "R101"))
    tree = branches(a, lay, ["R000", "R005"])
    lanes = _Plan(tree, 1.0, 1.0)
    seen = {}
    for b in tree.branches:
        for k, (e, here, _) in enumerate(b._edges):
            if e.kind == "run":
                own, _ = lanes.spans[b.number, k]
                flip = 1 if here == e.a else -1
                seen.setdefault(id(e), []).extend(
                    sorted((flip * p, flip * q)) for p, q in own.values()
                )
    shared = 0
    for got in seen.values():
        got.sort()
        shared += len(got) > 1
        assert all(p[1] <= q[0] + 1e-6 for p, q in itertools.pairwise(got))
    assert shared


def test_the_diagram_shows_who_joins_a_tray():
    lay, a = _pair(("R000", "R001", "R002"), ("R005", "R006"))
    svg = to_svg(branch_diagram(branches(a, lay, ["R000", "R001", "R002"])))
    assert "R001 joins · 48" in svg and "from its first rack" in svg
    assert "Cat 6A UTP: 144 from R000, R001, R002" in svg
