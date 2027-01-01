"""Underground duct routes on a site (pathways.underground, #670 phase 1)."""

import math

import pytest

from ictdesign.pathways import ductbank, systems
from ictdesign.pathways.structures import Structure
from ictdesign.pathways.underground import (
    DuctRoute,
    UndergroundError,
    bends,
    check,
    end_grade_mm,
    entries,
    formation,
    formations,
    profile_points,
    pull_cables,
    pull_run,
    rule,
    schedule,
    schedule_csv,
)
from ictdesign.spaces.floor import rect
from ictdesign.spaces.site import Site, SiteBuilding


def _site(*routes) -> Site:
    site = Site("Campus")
    site.structures += [
        Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway", grade_mm=1200),
        Structure("MH-2", 80000, 0, "mh-4x6x7-h20", setting="roadway", grade_mm=600),
        Structure(
            "HH-3", 80000, 50000, "handhole-30x48x36-t22", setting="off-roadway", grade_mm=300
        ),
    ]
    site.buildings.append(SiteBuilding("HQ", rect(-30000, -5000, 20000, 10000), grade_mm=800))
    site.pathways += routes
    return site


def test_formation_size_by_hand():
    # 4 ducts of 103 (4 in, OD 4.5 in = 114.3 mm) in 2 rows, 3 in between, 3 in of concrete
    r = DuctRoute("DB", ((0, 0), (1000, 0)), formation="duct-bank", ducts=4, rows=2)
    assert r.width_mm == pytest.approx(2 * 114.3 + 76.2 + 2 * 76.2)
    assert r.depth_mm == pytest.approx(r.width_mm)
    flat = DuctRoute("DR", ((0, 0), (1000, 0)), ducts=3)
    assert flat.width_mm == pytest.approx(3 * 114.3 + 2 * 76.2)
    assert flat.depth_mm == pytest.approx(114.3)
    given = DuctRoute("DR", ((0, 0), (1000, 0)), width_mm=600, depth_mm=300)
    assert (given.width_mm, given.depth_mm) == (600, 300)


def test_inside_diameter_from_the_duct_type():
    r = DuctRoute("DR", ((0, 0), (1000, 0)), conduit="db120", size=103)
    od = ductbank.OUTSIDE_DIAMETERS_MM[103]
    assert r.inside_mm == pytest.approx(od - 2 * od / 29)


def test_profile_runs_grade_straight_between_the_ends():
    r = DuctRoute("DB-1", ((0, 0), (40000, 0), (80000, 0)), a="MH-1", b="MH-2",
                  elevation_mm=-700, grades=((20, 1500),))  # fmt: skip
    pts = profile_points(_site(r), r)
    assert [p.station_m for p in pts] == [0, 20, 40, 80]
    # 1500 at 20 m down to 600 at 80 m: 900 mm over 60 m, so 1200 at 40 m
    assert [p.grade_mm for p in pts] == [1200, 1500, 1200, 600]
    assert [p.cover_mm for p in pts] == [1900, 2200, 1900, 1300]


def test_a_dip_lowers_the_top_and_bends_the_ducts():
    r = DuctRoute("D", ((0, 0), (20000, 0)), elevation_mm=-600, profile=((8, -500), (12, -500)))
    assert r.top_mm(10) == -1100
    assert r.top_mm(4) == pytest.approx(-850)
    angle = math.degrees(math.atan2(500, 8000))
    got = bends(r)
    assert [b[:2] for b in got] == [("profile", 8.0), ("profile", 12.0)]
    assert [b[2] for b in got] == pytest.approx([angle, angle])


def test_shallow_cover_against_the_depth_rule():
    shallow = DuctRoute("DR", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=200)
    [p] = check(_site(shallow))
    assert (p.kind, p.refs) == ("cover", ("DR",))
    assert "station 80 m" in p.message
    road = DuctRoute("DR", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=0,
                     depth_rule="nec-roadway")  # fmt: skip
    assert [p.kind for p in check(_site(road))] == ["cover"]  # 600 mm under MH-2's grade


def test_too_much_bending_between_structures():
    # four right-angle turns: 360 degrees, past TIA-758 180
    zig = DuctRoute("Z", ((0, 0), (20000, 0), (20000, 20000), (60000, 20000), (60000, 0),
                          (80000, 0)), a="MH-1", b="MH-2", elevation_mm=-450,
                    sweep_radius_mm=1524)  # fmt: skip
    found = check(_site(zig))
    assert [p.kind for p in found] == ["bends"]
    assert "bends 360°" in found[0].message
    assert found[0].source == rule().source


def test_sweeps_tighter_than_ten_inside_diameters():
    bent = DuctRoute("B", ((0, 0), (80000, 0), (80000, 50000)), a="MH-1", b="HH-3",
                     elevation_mm=-450, sweep_radius_mm=600)  # fmt: skip
    assert [p.kind for p in check(_site(bent))] == ["sweep"]
    straight = DuctRoute("S", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=-450,
                         sweep_radius_mm=600)  # fmt: skip
    assert check(_site(straight)) == []


def test_ends_must_name_and_reach_what_is_on_the_site():
    lost = DuctRoute("L", ((0, 0), (80000, 0)), a="MH-9", elevation_mm=-700)
    kinds = [(p.kind, p.refs) for p in check(_site(lost))]
    assert kinds == [("end", ("L", "MH-9")), ("end", ("L", ""))]
    short = DuctRoute("S", ((0, 0), (70000, 0)), a="MH-1", b="MH-2", elevation_mm=-450)
    [p] = check(_site(short))
    assert (p.kind, p.severity) == ("end", "warning")
    to_hq = DuctRoute("E", ((-10000, 0), (0, 0)), a="HQ", b="MH-1", elevation_mm=-450)
    assert check(_site(to_hq)) == []
    assert end_grade_mm(_site(), "HQ") == 800


def test_bad_routes_are_refused():
    with pytest.raises(UndergroundError, match="Unknown formation"):
        DuctRoute("X", ((0, 0), (1, 0)), formation="aerial")
    with pytest.raises(UndergroundError, match="two points"):
        DuctRoute("X", ((0, 0),))
    with pytest.raises(UndergroundError, match="duct type"):
        DuctRoute("X", ((0, 0), (1, 0)), conduit="emt")
    with pytest.raises(UndergroundError, match="duct size"):
        DuctRoute("X", ((0, 0), (1, 0)), size=16)
    with pytest.raises(UndergroundError, match="rows"):
        DuctRoute("X", ((0, 0), (1, 0)), ducts=2, rows=3)
    with pytest.raises(UndergroundError, match="depth rule"):
        DuctRoute("X", ((0, 0), (1, 0)), depth_rule="deep")
    with pytest.raises(UndergroundError, match="off the route"):
        DuctRoute("X", ((0, 0), (1000, 0)), profile=((2, -100),))
    assert [f.slug for f in formations()] == ["direct-buried", "duct-bank", "bore", "microtrench"]
    assert formation("duct-bank").encased


def test_duct_systems_join_routes_at_structures():
    site = _site(
        DuctRoute("A", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=-450),
        DuctRoute("B", ((80000, 0), (80000, 50000)), a="MH-2", b="HH-3", elevation_mm=-450),
        DuctRoute("C", ((-10000, 0), (0, 0)), a="HQ", b="MH-1", elevation_mm=-450),
        DuctRoute(
            "P", ((0, 1000), (80000, 1000)), a="MH-1", b="MH-2", elevation_mm=-800, service="power"
        ),
    )
    assert site.links()["A"] == ["B", "C", "P"]
    t = systems.create(site, "Telecom ducts", ["C", "A", "B"], service="telecom")
    assert [s.key for s in t.sections] == ["pathway:C:1", "pathway:A:1", "pathway:B:1"]
    assert round(t.length_mm) == 140000
    assert t.components() == []
    assert site.check() == []
    systems.get(site, "Telecom ducts").add("P")
    assert [(p.kind, p.refs) for p in site.check()] == [("service", ("Telecom ducts", "P"))]


def test_moving_a_structure_end_moves_the_routes_with_it():
    site = _site(
        DuctRoute("A", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=-450),
        DuctRoute("B", ((80000, 0), (80000, 50000)), a="MH-2", b="HH-3", elevation_mm=-450),
    )
    t = systems.create(site, "T", ["A", "B"])
    t[1].move(dx_mm=1000)
    assert site.pathways[1].points == ((81000, 0), (81000, 50000))
    assert site.pathways[0].points == ((0, 0), (81000, 0))


def test_schedule():
    site = _site(DuctRoute("DB-1", ((0, 0), (80000, 0)), a="MH-1", b="MH-2",
                           formation="duct-bank", ducts=4, rows=2, elevation_mm=-750))  # fmt: skip
    assert schedule(site) == [("DB-1", "MH-1", "MH-2", "Concrete-encased duct bank",
                               "4 × 103 PVC Schedule 40", "80.0", "1.35", "0")]  # fmt: skip
    assert schedule_csv(site).splitlines()[1].startswith("pathway:DB-1,DB-1,MH-1,MH-2,")


def test_pull_run_follows_plan_and_profile():
    from ictdesign.pathways.pull import BEND, DOWN, STRAIGHT, UP

    r = DuctRoute("D", ((0, 0), (40000, 0), (40000, 30000)), elevation_mm=-700,
                  profile=((10, -500), (20, -500)), sweep_radius_mm=1219.2)  # fmt: skip
    run = pull_run(r)
    got = [(s.kind, s.length_m or s.angle_deg) for s in run.sections]
    angle = math.degrees(math.atan2(500, 10000))
    # down to 10 m, level to 20 m, then up to the end: the plan bend at 40 m splits the rise
    assert [k for k, _ in got] == [STRAIGHT, DOWN, BEND, STRAIGHT, BEND, STRAIGHT, UP, BEND,
                                   STRAIGHT, UP]  # fmt: skip
    assert got[0][1] == 10 and got[1][1] == 0.5 and got[2][1] == pytest.approx(angle, abs=1e-3)
    assert got[7][1] == 90
    assert all(s.radius_m == pytest.approx(1.2192) for s in run.sections if s.kind == BEND)
    assert run.length_m == pytest.approx(70 + 1.0)  # 70 m of plan, 1 m of level change


def test_pulled_tension_by_hand():
    from ictdesign.cabling.cables import CableLine
    from ictdesign.units import STANDARD_GRAVITY

    # 100 m straight: T = f W L = 0.35 x 0.073 kg/m x g x 100 m
    r = DuctRoute("D", ((0, 0), (100000, 0)), elevation_mm=-700)
    s = pull_cables(r, [("F-1", [CableLine.of("fiber-osp", 1)])])
    assert s.pulls[0].tension_n == pytest.approx(0.35 * 0.073 * STANDARD_GRAVITY * 100, rel=1e-6)
    assert s.passes


def test_a_route_with_too_many_pieces_needs_a_structure():
    pts = tuple((i * 1000, (i % 2) * 1000) for i in range(16))
    r = DuctRoute("Z", pts, elevation_mm=-700)
    with pytest.raises(UndergroundError, match="put a structure part way"):
        pull_run(r)


def test_entries_by_wall():
    site = _site(
        DuctRoute("A", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=-450),
        DuctRoute("B", ((80000, 0), (80000, 50000)), a="MH-2", b="HH-3", elevation_mm=-450),
    )
    got = [(e.structure, e.route, e.wall, round(e.wall_mm)) for e in entries(site)]
    # MH 4 x 6 ft lies east-west: A comes in by its end walls (48 in), B by a side wall (72 in)
    assert got == [("MH-1", "A", "end", 1219), ("MH-2", "A", "end", 1219),
                   ("MH-2", "B", "side", 1829), ("HH-3", "B", "side", 1219)]  # fmt: skip


def test_a_formation_wider_than_its_wall():
    wide = DuctRoute("W", ((80000, 0), (80000, 50000)), a="MH-2", b="HH-3", formation="duct-bank",
                     ducts=14, rows=2, elevation_mm=-450)  # fmt: skip
    kinds = [(p.kind, p.refs) for p in check(_site(wide))]
    assert ("wall", ("W", "HH-3")) in kinds  # 7 x 4.5 in + 6 gaps + cover > its 48 in side
    assert ("wall", ("W", "MH-2")) not in kinds  # its 72 in side wall takes it


def test_formations_that_crowd_one_wall():
    banks = [DuctRoute(f"D{i}", ((0, i * 300), (80000, i * 300)), a="MH-1", b="MH-2",
                       formation="duct-bank", ducts=4, rows=2, elevation_mm=-450)
             for i in range(3)]  # fmt: skip
    found = [(p.kind, p.refs) for p in check(_site(*banks)) if p.kind == "wall"]
    # three 457 mm banks into a 1219 mm end wall
    assert ("wall", ("D0", "D1", "D2", "MH-1")) in found


def test_ducts_must_come_in_between_cover_and_floor():
    high = DuctRoute("H", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=1300,
                     depth_rule="nec-rmc")  # fmt: skip
    deep = DuctRoute("L", ((0, 0), (80000, 0)), a="MH-1", b="MH-2", elevation_mm=-1000)
    assert ("entry", ("H", "MH-1")) in [(p.kind, p.refs) for p in check(_site(high))]
    assert [(p.kind, p.refs) for p in check(_site(deep))] == [("entry", ("L", "MH-1"))]
