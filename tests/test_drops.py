"""Drops, sleeves, surface raceway and pull boxes (pathways.drops, #571 step 6)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.cabling.horizontal import Jack, Outlet
from ictdesign.draw import to_svg
from ictdesign.pathways.drops import (
    Drop,
    DropError,
    PullBox,
    Sleeve,
    SurfaceRaceway,
    cables_of,
    check,
    pull_sections,
    rules,
    schedule,
    schedule_csv,
    schedule_table,
)
from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, floor_plan, rect


def _port():
    n = 0
    while True:
        n += 1
        yield f"2TR.A01-35:{n:02d}"


def _layout(jacks: int = 2) -> Layout:
    ports = _port()
    lay = Layout(Floor("Level 2", rect(0, 0, 40000, 10000)))
    lay.outlets += [
        Outlet("2-001", 2000, 100, faceplate="6-port-wall",
               jacks=tuple(Jack(link=next(ports)) for _ in range(jacks))),
        Outlet("2-002", 6000, 100, jacks=(Jack(link=next(ports)), Jack("os2", next(ports)))),
    ]  # fmt: skip
    return lay


def test_rules_come_from_the_data():
    r = rules()
    assert (r.max_support_m, r.sleeve_fill_pct, r.raceway_fill_pct) == (1.5, 40.0, 40.0)
    with pytest.raises(DropError, match="No pathway rules"):
        rules("nope")


def test_cables_follow_the_outlets_cabled_jacks():
    lay = _layout()
    lay.outlets.append(Outlet("2-003", 9000, 100, jacks=(Jack(), Jack())))  # not cabled
    lines = {ln.label: ln.count for ln in cables_of(lay, ("2-001", "2-002", "2-003", "nope"))}
    assert sum(lines.values()) == 4 and "fiber cable" in lines


def test_drop_length_runs_from_the_ceiling_to_the_lowest_outlet():
    lay = _layout()
    assert Drop("D", 0, 0, outlets=("2-001",)).length_m(lay) == 2.543
    assert Drop("D", 0, 0, outlets=("2-001",), top_mm=2700).length_m(lay) == 2.243
    lay.spaces.append(Space("work-area", "Hall", rect(0, 0, 10000, 10000), ceiling_mm=4000))
    assert Drop("D", 500, 500, outlets=("2-001",)).length_m(lay) == 3.543
    assert Drop("D", 20000, 5000).length_m(lay) == 3.0


def test_elements_refuse_bad_inputs():
    with pytest.raises(DropError, match="unknown drop"):
        Drop("D", 0, 0, kind="chute")
    with pytest.raises(DropError, match="size"):
        Drop("D", 0, 0, kind="conduit")
    with pytest.raises(DropError, match="tuple"):
        Drop("D", 0, 0, outlets="2-001")
    with pytest.raises(DropError, match="through the floor"):
        Sleeve("S", 0, 0, kind="poke-through")
    with pytest.raises(DropError, match="slot gives"):
        Sleeve("S", 0, 0, kind="slot")
    with pytest.raises(DropError, match="two points"):
        SurfaceRaceway("R", ((0, 0),))
    with pytest.raises(DropError, match="pathway"):
        PullBox("PB", 0, 0, "")


def test_sleeve_and_raceway_fill_is_checked():
    lay = _layout(jacks=6)
    lay.pathway_items += [
        Sleeve("S-1", 5000, 5000, diameter_mm=27, outlets=("2-001",)),
        Sleeve("S-2", 5000, 6000, kind="slot", width_mm=100, depth_mm=50, outlets=("2-001",),
               extra=(CableLine.of("cat6a", 4),)),
        SurfaceRaceway("R-1", ((2000, 100), (6000, 100)), width_mm=16, depth_mm=10,
                       outlets=("2-001",)),
    ]  # fmt: skip
    problems = check(lay)
    assert [(p.kind, p.refs) for p in problems] == [("fill", ("S-1",)), ("fill", ("R-1",))]
    assert "the most is 40 %" in problems[0].message and problems[0].source
    assert lay.pathway_items[2].length_m == 4.0


def test_conduit_drop_fill_uses_the_nec_limits():
    lay = _layout(jacks=6)
    lay.pathway_items.append(Drop("D-1", 2000, 100, outlets=("2-001",), kind="conduit", size=16))
    [p] = check(lay)
    assert p.kind == "fill" and "EMT 16" in p.message
    lay.pathway_items[0] = Drop("D-1", 2000, 100, outlets=("2-001",), kind="conduit", size=35)
    assert check(lay) == []


def test_jhook_spacing_and_conduit_pull_points_are_checked():
    lay = _layout()
    lay.pathways += [
        Pathway("JH-1", ((0, 5000), (20000, 5000)), width_mm=50, carrier="jhook",
                product="generic:jhook-2"),
        Pathway("C-1", ((0, 8000), (35000, 8000), (35000, 2000), (39000, 2000)), width_mm=27,
                carrier="conduit", product="conduit:emt-27"),
    ]  # fmt: skip
    problems = check(lay)
    assert [p.kind for p in problems] == ["pull"]
    assert pull_sections(lay, "C-1") == [("C-1 start", "C-1 end", 45.0, 180.0)]
    lay.pathway_items.append(PullBox("PB-1", 20000, 8000, "C-1"))
    assert pull_sections(lay, "C-1") == [("C-1 start", "PB-1", 20.0, 0.0),
                                         ("PB-1", "C-1 end", 25.0, 180.0)]  # fmt: skip
    assert check(lay) == []
    lay.pathway_items.append(PullBox("PB-2", 20000, 9000, "C-1"))
    assert [p.kind for p in check(lay)] == ["pull-box"]
    with pytest.raises(DropError, match="no pathway"):
        pull_sections(lay, "nope")


@pytest.mark.parametrize(("bends", "found"), [(4, []), (5, ["pull"])])
def test_a_power_conduit_may_turn_360_degrees_between_pull_points(bends, found):
    points = [(1000, 1000)]
    for n in range(bends + 1):  # a staircase: a quarter turn at each step
        x, y = points[-1]
        points.append((x + 3000, y) if n % 2 == 0 else (x, y + 1500))
    lay = _layout()
    lay.pathways.append(Pathway("P-1", tuple(points), width_mm=27, carrier="conduit",
                                product="conduit:emt-27", service="power"))  # fmt: skip
    assert pull_sections(lay, "P-1")[0][3] == 90.0 * bends
    assert [p.kind for p in check(lay)] == found


def test_unknown_outlets_and_duplicate_tags_are_found():
    lay = _layout()
    lay.pathway_items += [Drop("D-1", 0, 0, outlets=("2-009",)), Drop("D-1", 0, 0)]
    assert [p.kind for p in check(lay)] == ["duplicate", "outlet"]


def test_schedule_lists_every_element():
    lay = _layout()
    lay.pathways.append(Pathway("C-1", ((0, 8000), (10000, 8000)), carrier="conduit",
                                product="conduit:emt-27"))  # fmt: skip
    lay.pathway_items += [
        Drop("D-1", 2000, 100, outlets=("2-001",)),
        Sleeve("S-1", 5000, 5000, outlets=("2-001", "2-002"), rated=True),
        Sleeve("S-2", 5000, 5000, kind="poke-through", barrier="floor", diameter_mm=76),
        SurfaceRaceway("R-1", ((2000, 100), (6000, 100)), outlets=("2-002",)),
        PullBox("PB-1", 5000, 8000, "C-1"),
    ]
    rows = schedule(lay)
    assert [r[:2] for r in rows] == [("D-1", "in-wall drop"), ("PB-1", "pull box on C-1"),
                                     ("R-1", "surface raceway"), ("S-1", "sleeve"),
                                     ("S-2", "poke-through")]  # fmt: skip
    assert rows[3][5] == 4 and rows[3][8] == "yes"
    assert schedule_csv(lay).startswith("Id,Tag,Element,Barrier")
    assert len(schedule_table(lay).rows) == 5


def test_floor_plan_draws_the_elements_and_flags_problems():
    lay = _layout(jacks=6)
    lay.pathway_items += [
        Drop("D-1", 2000, 600, outlets=("2-001",)),
        Sleeve("S-1", 5000, 5000, diameter_mm=27, outlets=("2-001",)),
        Sleeve("S-2", 7000, 5000, kind="poke-through", barrier="floor", diameter_mm=76),
        Sleeve("S-3", 9000, 5000, kind="slot", width_mm=100, depth_mm=50),
        SurfaceRaceway("R-1", ((2000, 100), (6000, 100)), outlets=("2-002",)),
    ]
    svg = to_svg(floor_plan(lay))
    assert "D-1 · in-wall drop" in svg and "S-2 · poke-through through the floor" in svg
    assert "R-1 · surface raceway" in svg and 'stroke="#d03b3b"' in svg
    assert "D-1 · " not in to_svg(floor_plan(lay, pathway_items=False))
