"""Cables handed from tray to conduit and J-hooks, and conduit that climbs."""

import math
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import components
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox, pull_runs
from ictdesign.pathways.drops import check as check_drops
from ictdesign.pathways.jhooks import check_climbs, check_hooks
from ictdesign.pathways.joints import check_joints
from ictdesign.pathways.moves import go_over, go_under
from ictdesign.pathways.review import Carried, route
from ictdesign.pathways.transitions import (
    REACH_MM,
    TransitionError,
    conduits_for,
    hook_lines,
    hooks_along,
    through_conduits,
    through_sleeves,
    tray_holds,
)
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect

FULL = [CableLine.of("cat6a", 339)]
TRAY = Pathway("T-1", ((500, 3500), (11500, 3500)), 304.8, 2700, product="generic:ladder-12x4")
CLOSED = rect(4000, 0, 4000, 7000)
DUCT = Keepout("Duct", rect(4000, 0, 700, 7000), "duct", 2550, 3000)


def _layout(*ways, keepouts=(), height=7000):
    lay = Layout(Floor("F", rect(0, 0, 18000, height), ceiling_mm=4400, keepouts=list(keepouts)))
    lay.pathways += ways
    return lay


def test_a_full_tray_by_hand():
    """12 x 4 in at 50 %: 24 in2 of cable; a Cat 6A of 0.3 in is 0.0707 in2, so 339 fit."""
    line = CableLine.of("cat6a", 1)
    by_hand = math.floor(12 * 25.4 * 4 * 25.4 / 2 / (math.pi / 4 * line.od_mm**2))
    assert tray_holds("generic:ladder-12x4", "cat6a") == by_hand


def test_conduits_hold_every_cable_within_their_limit():
    from ictdesign.pathways.conduit import calculate

    for size in (53, 78, 103):
        shares = conduits_for(FULL, f"emt-{size}")
        assert sum(ln.count for s in shares for ln in s) == 339
        assert all(calculate("emt", size, s).passes for s in shares)
        most = max(ln.count for s in shares for ln in s)
        one_less = math.ceil(339 / (len(shares) - 1))
        assert not calculate("emt", size, [CableLine.of("cat6a", one_less)]).passes
        assert most < one_less


def test_mixed_cables_are_shared_evenly():
    lines = [CableLine.of("cat6a", 101), CableLine.of("cat6", 52)]
    shares = conduits_for(lines, "emt-78")
    totals = [sum(ln.count for ln in s) for s in shares]
    assert sum(totals) == 153
    assert max(totals) - min(totals) <= 1


def test_what_cant_be_handed_over():
    with pytest.raises(TransitionError, match="at least one cable"):
        conduits_for([], "emt-53")
    with pytest.raises(TransitionError, match="is not a tray"):
        tray_holds("conduit:emt-53", "cat6a")
    with pytest.raises(TransitionError, match="doesn't cross"):
        through_conduits(TRAY, rect(4000, 5000, 1000, 1000), FULL)
    with pytest.raises(TransitionError, match="too short"):
        through_conduits(TRAY, rect(600, 0, 4000, 7000), FULL)
    with pytest.raises(TransitionError, match="end inside"):
        through_conduits(TRAY, rect(0, 0, 4000, 7000), FULL)
    with pytest.raises(TransitionError, match="within 152 mm"):
        through_conduits(TRAY, CLOSED, FULL, gap_mm=200)


def test_a_tray_through_a_closed_ceiling():
    x = through_conduits(TRAY, CLOSED, FULL, "emt-103", rows=2)
    assert len(x.conduits) == 6
    assert x.spare == ["T-1 conduit-B3"]
    assert sum(ln.count for held in x.cables.values() for ln in held) == 339
    assert x.before.points[-1] == (3600, 3500)
    assert x.after.points[0] == (8400, 3500)
    for w in x.conduits:
        (x0, y0), (x1, _) = w.points
        assert (x0, x1) == (3700, 8300)
        assert abs(y0 - 3500) <= TRAY.width_mm
        assert 0 < x0 - x.before.points[-1][0] <= REACH_MM
    assert sum(w.points[0][1] for w in x.conduits) / 6 == pytest.approx(3500, abs=0.1)
    lay = _layout(*x.pathways)
    names = [w.name for w in x.conduits]
    assert route(lay, names).review(Carried(cables=x.cables)) == []


def test_hooks_that_carry_a_trays_cables():
    ways = hooks_along(TRAY, FULL, 4)
    assert len(ways) == hook_lines(FULL, 4) == 4
    assert sum(held[0].count for _, held in ways) == 339
    lay = _layout(*(w for w, _ in ways))
    found = check_hooks(lay, {w.name: held for w, held in ways})
    assert [p for one in found for p in one.problems if p.severity == "error"] == []
    small = hooks_along(TRAY, [CableLine.of("cat6", 5)], 1.3125)
    assert small[0][0].product == "generic:jhook-1-5-16"


def test_conduit_goes_over_a_duct():
    pipe = Pathway("C-1", ((500, 3500), (11500, 3500)), 60, 2700, product="conduit:emt-53")
    lay = _layout(*go_over(pipe, DUCT, climb_deg=45), keepouts=[DUCT])
    kinds = Counter(c.kind for c in components(lay))
    assert kinds["vertical-inside-bend"] == kinds["vertical-outside-bend"] == 2
    ((names, sections),) = pull_runs(lay)
    assert len(names) == 3
    ((a, b, length, bends),) = sections
    assert (a, b, bends) == ("C-1 start", "C-1 after Duct end", 180.0)
    rise = lay.pathways[1].elevation_mm - 2700
    assert length == pytest.approx(11 + 2 * rise / 1000 * (math.sqrt(2) - 1), abs=0.01)
    assert route(lay, list(names)).review() == []
    rows = {r[3]: r[0] for r in map(tuple, bom(lay))}
    assert rows["Elbow 45°, 15 in radius, conduit:emt-53"] == 4
    assert rows["EMT box connector, conduit:emt-53"] == 2


def test_a_tray_over_a_duct_has_no_gap_to_bond():
    """The tray before a narrow duct faces the one after it, but the one over it joins them."""
    lay = _layout(*go_over(TRAY, DUCT, climb_deg=45), keepouts=[DUCT])
    assert [p.kind for p in check_joints(lay)] == []


def test_a_climb_counts_toward_the_pull():
    """Two turns in plan and a riser: 90 x 4 is over the 180° a cable may be pulled round."""
    low = Pathway("C-1", ((500, 500), (3000, 500), (3000, 3000), (6000, 3000)), 60, 2700,
                  product="conduit:emt-53")  # fmt: skip
    high = Pathway("C-2", ((9000, 3000), (6000, 3000)), 60, 5000, product="conduit:emt-53")
    lay = _layout(low, high)
    (issue,) = route(lay, ["C-1", "C-2"]).review()
    assert issue.problem.kind == "pull"
    assert "360° of bends" in issue.problem.message
    assert issue.problem.refs == ("C-1", "C-2")
    lay.pathway_items.append(PullBox("PB-1", 4500, 3000, "C-1"))
    assert [i.problem.kind for i in route(lay, ["C-1", "C-2"]).review()
            if i.problem.kind == "pull"] == []  # fmt: skip


def test_conduits_are_not_joined_to_trays_or_past_a_middle():
    tray = Pathway("T", ((6000, 500), (6000, 6000)), 304.8, 3500, product="generic:ladder-12x4")
    pipe = Pathway("C-1", ((500, 3000), (6000, 3000)), 60, 2700, product="conduit:emt-53")
    over = Pathway("C-2", ((6000, 500), (6000, 6000)), 60, 3500, product="conduit:emt-53")
    for other in (tray, over):
        assert not any(c.vertical for c in components(_layout(pipe, other)))


@pytest.mark.parametrize("climb", [45, 90])
def test_the_model_of_a_climb_closes_up(climb):
    pipe = Pathway("C-1", ((500, 3500), (11500, 3500)), 60, 2700, product="conduit:emt-53")
    lay = _layout(*go_over(pipe, DUCT, climb_deg=climb), keepouts=[DUCT])
    m = ifc_model(lay, detail="fine")
    bends = [e for e in m.elements if "vertical" in e.key and e.geometry and "bend" in e.key]
    for e in [*bends, *(e for e in m.elements if ":riser" in e.key and e.geometry)]:
        for g in e.geometry:
            if g.kind != "mesh":
                continue
            edges = Counter()
            for outer, holes in g.faces:
                for loop in (outer, *holes):
                    edges.update(zip(loop, (*loop[1:], loop[0]), strict=True))
            assert all(edges[b, a] == n == 1 for (a, b), n in edges.items())
    assert pathway_plan(lay)


def test_one_hook_where_two_runs_meet():
    a = Pathway("H-1", ((0, 0), (4800, 0)), 100, 2700, product="generic:jhook-4")
    b = Pathway("H-2", ((4800, 0), (9600, 0)), 100, 2700, product="generic:jhook-4")
    whole = Pathway("H", ((0, 0), (9600, 0)), 100, 2700, product="generic:jhook-4")
    at = [sorted(c.points for c in components(_layout(*w))) for w in ((a, b), (whole,))]
    assert at[0] == at[1]
    lines = [CableLine.of("cat6a", 60)]
    found = check_hooks(_layout(a, b), {"H-1": lines, "H-2": lines})
    (one,) = check_hooks(_layout(whole), {"H": lines})
    assert {f.spacing_m for f in found} == {one.spacing_m}


def test_hooks_step_up_but_dont_carry_a_riser():
    a = Pathway("H-1", ((0, 0), (4800, 0)), 100, 2700, product="generic:jhook-4")
    step = Pathway("H-2", ((4800, 0), (9600, 0)), 100, 3300, product="generic:jhook-4")
    lay = _layout(a, step)
    assert [c.points[0][2] for c in components(lay) if c.points[0][0] == 4800] == [3300]
    assert check_climbs(lay, ["H-1", "H-2"]) == []
    riser = Pathway("H-2", ((4800, 0), (9600, 0)), 100, 5700, product="generic:jhook-4")
    (p,) = check_climbs(_layout(a, riser), ["H-1", "H-2"])
    assert p.kind == "climb"
    issues = route(_layout(a, riser), ["H-1", "H-2"]).review()
    assert [i.problem.at_mm for i in issues] == [(4800, 0, 4200)]


def test_a_support_under_a_beam_hangs_from_it():
    beam = Keepout("Beam", rect(4200, 0, 300, 7000), "beam", 2700, 4400)
    lay = _layout(*go_under(replace(TRAY, points=((400, 3500), (8600, 3500))), beam),
                  keepouts=[beam])  # fmt: skip
    tops = {c.points[0][2] for c in components(lay)
            if c.kind == "support" and c.pathway.endswith("under Beam")}  # fmt: skip
    assert tops == {2700}
    assert route(lay, [w.name for w in lay.pathways]).review() == []


def test_hooks_dip_under_a_beam():
    beam = Keepout("Beam", rect(4200, 0, 300, 7000), "beam", 2700, 4400)
    way = Pathway("H", ((400, 3500), (8600, 3500)), 100, 2700, product="generic:jhook-4")
    hooks = components(_layout(*go_under(way, beam), keepouts=[beam]))
    low = [c for c in hooks if c.points[0][2] < 2700]
    assert len(low) == 2
    assert len({c.points[0][:2] for c in hooks}) == len(hooks)


def test_hooks_through_a_closed_ceiling():
    way = Pathway("H", ((500, 3500), (11500, 3500)), 100, 2700, product="generic:jhook-4")
    x = through_conduits(way, CLOSED, [CableLine.of("cat6a", 60)], "emt-78")
    assert len(x.conduits) == 2
    ends = [c.points[0][0] for c in components(_layout(*x.pathways)) if c.kind == "jhook"]
    assert 3600 in ends
    assert 8400 in ends
    with pytest.raises(TransitionError, match="conduit already"):
        through_conduits(x.conduits[0], CLOSED, FULL)


@pytest.mark.parametrize("boxed", [True, False])
def test_conduits_branch_in_a_box(boxed):
    main = Pathway("C-1", ((500, 3500), (11500, 3500)), 60, 2700, product="conduit:emt-53")
    branch = Pathway("C-2", ((4000, 3500), (4000, 6500)), 60, 2700, product="conduit:emt-53")
    lay = _layout(main, branch)
    if boxed:
        lay.pathway_items.append(PullBox("PB-1", 4000, 3500, "C-1"))
    rows = {r[3]: r[0] for r in map(tuple, bom(lay))}
    boxes = [name for name in rows if "box" in name.lower() and "connector" not in name]
    assert boxes == (
        ["Pull box, 16 x 16 in"] if boxed else ["Junction box for 3 conduits, conduit:emt-53"]
    )
    assert rows["EMT box connector, conduit:emt-53"] == 6  # three free ends and three at the box


def test_a_riser_is_fixed_to_a_wall_as_tall_as_it():
    for top, kind in ((6500, "riser-support"), (4000, "support")):
        wall = Keepout("Wall", rect(4300, 0, 150, 7000), "wall", 0, top)
        lay = _layout(
            Pathway("C-1", ((500, 3500), (4000, 3500)), 60, 2700, product="conduit:emt-53"),
            Pathway("C-2", ((4000, 3500), (7500, 3500)), 60, 6800, product="conduit:emt-53"),
            keepouts=[wall],
        )
        found = [c for c in components(lay) if ":support:" in c.key and "riser" in c.key]
        assert {c.kind for c in found} == {kind}


WALL = rect(6000, 0, 150, 7000)


def test_sleeves_hold_every_cable_and_lie_level_with_the_tray():
    x = through_sleeves(TRAY, WALL, FULL, spare_ways=1)
    assert [s.extra[0].count if s.extra else 0 for s in x.sleeves] == [57, 57, 57, 56, 56, 56]
    assert x.choice.ways - x.choice.spare_ways == 5  # 83 in each, at 40 %
    od = 114.3
    assert {s.elevation_mm for s in x.sleeves} == {round(2700 + od / 2, 1)}
    assert sum(s.y_mm for s in x.sleeves) / 6 == pytest.approx(3500, abs=0.1)
    # 75 mm out of each face, then 100 mm to the tray
    assert x.before.points[-1] == (5825, 3500)
    assert x.after.points[0] == (6325, 3500)


def test_a_stopped_tray_is_a_gap_to_bond_and_a_good_layout():
    x = through_sleeves(TRAY, WALL, FULL, "sti-ez-path-44")
    lay = _layout(*x.pathways)
    lay.pathway_items += x.sleeves
    assert check_drops(lay) == []
    assert [p.kind for p in check_joints(lay)] == ["tray-gap"]
    assert any("ez-path-44" in slug for _, _, slug, *_ in bom(lay))
    assert sum(e.key.startswith("sleeve:") for e in ifc_model(lay).elements) >= 1


@pytest.mark.parametrize("back", [False, True])
def test_the_row_is_the_same_from_either_side(back):
    way = TRAY.reversed() if back else TRAY
    x = through_sleeves(way, WALL, FULL)
    assert {round(s.y_mm) for s in x.sleeves} == {3171, 3336, 3500, 3664, 3829}
    assert x.sleeves[0].facing_deg == (180 if back else 0)


def test_a_tray_keeps_its_own_turns_and_rises_only_once():
    way = replace(TRAY, points=((500, 500), (3000, 500), (3000, 3500), (11500, 3500),
                                (11500, 6000)), foot_mm=200, corner_radii_mm=(300, 450, 600),
                  source_id="A1")  # fmt: skip
    x = through_sleeves(way, WALL, FULL)
    assert (x.before.corner_radii_mm, x.after.corner_radii_mm) == ((300, 450), (600,))
    assert (x.before.foot_mm, x.after.foot_mm) == (200, None)
    assert (x.before.source_id, x.after.source_id) == ("A1", "")


def test_what_cannot_go_through_in_sleeves():
    with pytest.raises(TransitionError, match="square on"):
        through_sleeves(replace(TRAY, points=((500, 500), (11500, 6000))), WALL, FULL)
    with pytest.raises(TransitionError, match="square on"):  # a turn inside the wall
        through_sleeves(replace(TRAY, points=((500, 3500), (6075, 3500), (6075, 7500))), WALL,
                        FULL)  # fmt: skip
    with pytest.raises(TransitionError, match="too short"):
        through_sleeves(replace(TRAY, points=((5900, 3500), (11500, 3500))), WALL, FULL)
    with pytest.raises(TransitionError, match="wall ends before"):
        through_sleeves(TRAY, rect(6000, 3200, 150, 600), FULL)
    with pytest.raises(TransitionError, match="within"):
        through_sleeves(TRAY, WALL, FULL, gap_mm=200)
    with pytest.raises(TransitionError, match="stacked"):
        through_sleeves(replace(TRAY, upper=((300, 100),)), WALL, FULL)
    with pytest.raises(TransitionError, match="is a conduit"):
        through_sleeves(replace(TRAY, product="conduit:emt-103"), WALL, FULL)
