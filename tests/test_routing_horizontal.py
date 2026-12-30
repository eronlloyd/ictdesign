"""Horizontal routing (routing.horizontal, #534 phase 3h): catalog fixtures H1 to H13."""

import itertools
import math

import pytest

from ictdesign.cabling.horizontal import Jack, Outlet
from ictdesign.pathways.drops import Sleeve
from ictdesign.pathways.firestop import RatedBarrier, _through
from ictdesign.routing.catalog import _h8, fixture
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.horizontal import CeilingZone, HookRun, assumption_rows, route
from ictdesign.spaces.floor import rect


def test_h1_tray_hooks_and_a_drop_add_up_by_hand():
    h = fixture("H1").horizontal()
    run = h.run("JH-1")
    assert run.points == ((1500, 6000), (20000, 6000))
    # 4 ft hooks inside the 1.5 m support limit: 18.5 m in 16 spans of at most 1219 mm.
    gaps = [math.dist((a.x_mm, a.y_mm), (b.x_mm, b.y_mm)) for a, b in itertools.pairwise(run.hooks)]
    assert len(run.hooks) == 17 and max(gaps) <= 1219.2
    branch = h.run("branch:201-A")
    assert branch.generated and branch.points == ((20000, 6000), (20000, 11900))
    assert branch.hooks[0].why == "end"
    lk = h.link("201-A")
    assert lk.via == ("Tray", "JH-1")
    # Across: 4.5 m tray + 18.5 m hooks + 5.9 m branch. Up and down: 0.1 m from the room's
    # ceiling to the tray, 0.081 m to hook height (2743 + 76), 2.362 m to the wall outlet
    # (457). Sag 1 % of 24.4 m on hooks. Slack 3 + 0.3 m.
    assert (lk.horizontal_mm, lk.vertical_mm, lk.sag_mm, lk.slack_mm) == (28900, 2543, 244, 3300)
    assert lk.length_m == 34.987 and lk.assumed
    assert not h.problems


def test_h1_every_turn_has_a_hook():
    h = fixture("H2").horizontal()
    run = h.run("JH-1")
    at = {(hk.x_mm, hk.y_mm) for hk in run.hooks}
    assert set(run.points) <= at
    assert [hk.why for hk in run.hooks].count("turn") == len(run.points) - 2


def test_h2_goes_round_the_duct_and_states_the_detour():
    plain = fixture("H1").horizontal().run("JH-1")
    run = fixture("H2").horizontal().run("JH-1")
    assert run.detour_mm == run.length_mm - plain.length_mm > 0
    assert len(run.hooks) > len(plain.hooks)
    # Clear of the duct, rect(9000, 4500, 1500, 3000), on the grid.
    for (xa, ya), (xb, yb) in itertools.pairwise(run.points):
        assert xa == xb or ya == yb
        if ya == yb and min(xa, xb) < 10500 and max(xa, xb) > 9000:
            assert not 4500 <= ya <= 7500


def test_h3_hard_lid_with_no_other_way_is_refused_and_named():
    f = fixture("H3")
    h = f.horizontal()
    [p] = h.problems
    assert p.kind == "no-route" and "Lobby" in p.refs
    assert "Ceiling access hard-lid (given)" in p.message


def test_h3_hard_lid_with_a_way_round_is_routed_round():
    f = fixture("H3")
    lobby = CeilingZone("Lobby", rect(10000, 0, 2000, 9000), {"access": "hard-lid"})
    gap = CeilingZone("Gap", rect(10000, 9000, 2000, 3000))
    zones = (f.zones[0], lobby, gap, f.zones[2])
    h = f.horizontal(zones=zones)
    assert not h.problems
    pts = h.link("201-A").points
    for a, b in itertools.pairwise(pts):
        if a[1] == b[1] and min(a[0], b[0]) < 12000 and max(a[0], b[0]) > 10000:
            assert a[1] >= 9000


def test_h4_link_over_the_limit_names_the_nearest_room():
    h = fixture("H4").horizontal()
    lk = h.link("201-A")
    assert lk.served_from == "TR-2" and 94.9 < lk.length_m < 95.0
    [p] = h.problems
    assert p.kind == "link-length" and "4.98 m over the 90 m" in p.message
    assert p.message.endswith("the nearest room by route is TR-3.")


def test_h5_each_outlet_takes_the_room_with_the_shorter_link():
    h = fixture("H5").horizontal()
    assert len(h.links) == 48
    for lk in h.links:
        alt = lk.alternatives
        assert lk.served_from == min(alt, key=lambda n: (alt[n], n))
    west = {lk.outlet for lk in h.links if lk.served_from == "TR-W"}
    assert west == {f"2-{c}{r}" for c in range(4) for r in range(6)}


def test_h7_too_many_cables_for_the_hooks_is_a_problem():
    h = fixture("H7").horizontal()
    run = h.run("JH-1")
    assert run.cables == 32 and 0 < run.capacity < 32
    [p] = h.problems
    assert p.kind == "hook-capacity" and "32 cables" in p.message
    assert f"about {run.capacity}" in p.message
    # Generated branches take the smallest hook that holds their cables.
    assert all(r.cables <= r.capacity for r in h.runs if r.generated)


def test_h8_run_moves_to_keep_the_lighting_clearance():
    h = fixture("H8").horizontal()
    run = h.run("JH-1")
    assert run.detour_mm > 0 and not h.problems
    for (xa, ya), (xb, yb) in itertools.pairwise(run.points):
        if ya == yb and min(xa, xb) < 10200 + 127 and max(xa, xb) > 9000 - 127:
            assert not 5700 - 127 < ya < 6300 + 127


def test_h8_with_no_clear_way_reports_a_row():
    h = _h8(True).horizontal()
    [p] = h.problems
    assert p.kind == "lighting-clearance" and p.severity == "warning"


def test_h11_assumptions_listed_and_stamped():
    f = fixture("H11")
    h = f.horizontal()
    assert {a.slug for a in h.assumptions} == set(assumption_rows())
    assert all(a.status == "assumed" for a in h.assumptions)
    assert "Assumes Office ceiling: Space above the ceiling is a plenum yes (assumed)." in h.text()
    given = CeilingZone(f.zones[0].name, f.zones[0].outline, {"ceiling-height": 3048})
    h2 = f.horizontal(zones=(given,))
    assert h2.stamp != h.stamp
    assert next(a for a in h2.assumptions if a.slug == "ceiling-height").status == "given"


def test_h13_shuffled_input_gives_the_same_result():
    a = fixture("H5").horizontal()
    b = fixture("H13").horizontal()
    assert a == b and a.stamp == b.stamp


def test_a_zone_refuses_unknown_assumptions():
    with pytest.raises(RoutingError, match="not an assumption"):
        CeilingZone("Z", rect(0, 0, 10, 10), {"ceiling": 1})
    with pytest.raises(RoutingError, match="access must be one of"):
        CeilingZone("Z", rect(0, 0, 10, 10), {"access": "drop"})


def test_horizontal_drawing_shows_runs_hooks_and_problems():
    from ictdesign.routing.views import horizontal_plan

    f = fixture("H7")
    h = f.horizontal()
    d = horizontal_plan(f.layout, h)
    styles = [getattr(it, "style", "") for it in d.items]
    assert styles.count("hook") == sum(len(r.hooks) for r in h.runs)
    assert "hook-run" in styles and "hook-branch" in styles and "problem-label" in styles


def test_no_square_corners_cables_sweep_round_their_bend_radius():
    from ictdesign.draw import Polyline
    from ictdesign.routing.views import horizontal_plan

    f = fixture("H2")
    h = f.horizontal()
    # Category 6A: four times its diameter (data/bend_radius.toml), rounded up.
    assert {r.radius_mm for r in h.runs} == {h.link("201-A").radius_mm} == {31}
    d = horizontal_plan(f.layout, h)
    lines = [
        it
        for it in d.items
        if isinstance(it, Polyline)
        and getattr(it, "style", "") in ("hook-run", "hook-branch", "hook-sweep")
    ]
    assert any(it.style == "hook-sweep" for it in lines)  # off JH-1 onto the branch
    for it in lines:
        for (a, b), (_, c) in itertools.pairwise(itertools.pairwise(it.points)):
            ux, uy = b[0] - a[0], b[1] - a[1]
            vx, vy = c[0] - b[0], c[1] - b[1]
            turn = math.degrees(math.atan2(ux * vy - uy * vx, ux * vx + uy * vy))
            assert abs(turn) < 60, (it.style, a, b, c)  # swept in small steps, never square


def _texts(d) -> list[str]:
    from ictdesign.draw import Text

    return [it.text for it in d.items if isinstance(it, Text)]


def test_case_drawing_names_keepouts_dimensions_legs_and_states_angles():
    from ictdesign.draw import Dim
    from ictdesign.routing.views import horizontal_plan

    f = fixture("H8")
    h = f.horizontal()
    d = horizontal_plan(f.layout, h)
    texts = _texts(d)
    assert "Light L-1 (lighting), 2.60 to 2.74 m up" in texts
    assert texts.count("90° turn") >= 2
    assert any(t.endswith("m longer than the straight way") for t in texts)
    assert any("mm in plan, 127 mm asked" in t for t in texts)  # the gap to the light
    run = h.runs[0]
    legs = [math.dist(p, q) for p, q in itertools.pairwise(run.points)]
    dims = [it.text for it in d.items if isinstance(it, Dim)]
    for leg in legs:
        if leg >= 1200:
            assert f"{leg / 1000:.2f} m" in dims
    plain = horizontal_plan(f.layout, h, annotate=False)
    assert "Light L-1 (lighting), 2.60 to 2.74 m up" not in _texts(plain)


def test_case_drawing_numbers_each_problem_on_what_it_concerns():
    from ictdesign.routing.views import horizontal_plan

    f = _h8(wall=True)
    h = f.horizontal()
    d = horizontal_plan(f.layout, h)
    texts = _texts(d)
    assert h.problems and texts.count("1") >= 1
    assert any(t.startswith("1. ") for t in texts)  # the numbered problem line
    assert any("passes" in t and "127 mm asked" in t for t in texts)  # noted with the light


def test_frames_draw_each_cable_out_and_end_on_the_annotated_plan():
    from ictdesign.draw.svg import svg_frames
    from ictdesign.routing.views import horizontal_frames

    f = fixture("H7")
    h = f.horizontal()
    frames = horizontal_frames(f.layout, h, steps=3)
    assert len(frames) == 1 + 3 * len(h.links) + 1
    assert len({d.view for d in frames}) == 1  # one size, so the frames line up
    assert "The J-hook runs laid out: JH-1, and 8 branches the engine added." in _texts(frames[0])
    assert "Cable 1 of 8: TR-2 to 2-00 via Tray, JH-1, 24.0 of 24.0 m in plan" in _texts(frames[3])
    assert any(t.startswith("1. ") for t in _texts(frames[-1]))  # the annotated plan, problems
    assert not any(t == "No problems." for d in frames[:-1] for t in _texts(d))
    assert svg_frames(frames).count(b'class="ictdraw-frame ictdraw-frame-') == len(frames)


def _walled(*walls, sleeves=(), at=((20000, 11900),)):
    """The floor of H1 with rated walls, its hook run along y = 6000, and outlets."""
    lay = fixture("H1").layout
    lay.barriers = [RatedBarrier(f"Wall {n}", w) for n, w in enumerate(walls, 1)]
    lay.pathway_items = list(sleeves)
    lay.outlets = [
        Outlet(f"O{n}", x, y, served_from="TR-2", jacks=(Jack(link=f"2TR.A01-35:{n:02d}"),))
        for n, (x, y) in enumerate(at, 1)
    ]
    zone = CeilingZone("Ceiling", rect(0, 0, 30000, 12000))
    return route(lay, [zone], [HookRun("JH-1", (1500, 6000), (20000, 6000))])


def rated(h):
    return [p for p in h.problems if p.kind == "rated-wall"]


def test_cables_through_a_rated_wall_with_no_sleeve_are_a_problem():
    h = _walled(((10000, 0), (10000, 12000)), at=((20000, 11900), (19000, 11900)))
    [p] = rated(h)
    assert p.message == (
        "The cables of outlets O1 and O2 go through the 1 h Wall 1 at (10000, 6000) with no "
        "sleeve or opening there."
    )
    assert p.refs == ("Wall 1", "O1", "O2") and p.severity == "error"


def test_a_sleeve_near_the_place_answers_it():
    wall = ((10000, 0), (10000, 12000))
    assert not rated(_walled(wall, sleeves=[Sleeve("S-1", 10000, 6200, rated=True)]))
    assert rated(_walled(wall, sleeves=[Sleeve("S-1", 10000, 7000, rated=True)]))
    # One through the floor is no way through a wall.
    floor = Sleeve("S-1", 10000, 6000, barrier="floor", rated=True)
    assert rated(_walled(wall, sleeves=[floor]))


def test_the_way_and_the_lengths_are_the_same_with_the_wall():
    with_wall, without = _walled(((10000, 0), (10000, 12000))), _walled()
    assert with_wall.links == without.links and with_wall.runs == without.runs


@pytest.mark.parametrize(
    ("wall", "path", "crossed"),
    [
        (((5000, 0), (5000, 4000)), [(0, 2000), (9000, 2000)], [(5000, 2000)]),
        # A corner of the path on the wall, and out the other side
        (((5000, 0), (5000, 4000)), [(0, 2000), (5000, 2000), (9000, 2000)], [(5000, 2000)]),
        (((5000, 0), (5000, 4000)), [(0, 1000), (5000, 1000), (5000, 3000), (9000, 3000)],
         [(5000, 3000)]),
        # There and back again, or ending on it
        (((5000, 0), (5000, 4000)), [(0, 1000), (5000, 1000), (5000, 3000), (0, 3000)], []),
        (((5000, 0), (5000, 4000)), [(0, 2000), (5000, 2000)], []),
        # Past its end, and along its line
        (((5000, 0), (5000, 4000)), [(0, 4000), (9000, 4000)], []),
        (((5000, 0), (5000, 4000)), [(5000, 0), (5000, 9000)], []),
        # Twice through a wall with a bend, and once through the bend itself
        (((5000, 0), (5000, 4000), (9000, 4000)), [(0, 2000), (7000, 2000), (7000, 6000)],
         [(5000, 2000), (7000, 4000)]),
        (((5000, 0), (5000, 4000), (9000, 4000)), [(3000, 6000), (7000, 2000)], [(5000, 4000)]),
        # A path of one point repeated, as a drop is on the plan
        (((5000, 0), (5000, 4000)), [(0, 2000), (0, 2000), (9000, 2000)], [(5000, 2000)]),
    ],
)  # fmt: skip
def test_where_a_path_goes_through_a_wall(wall, path, crossed):
    assert _through(path, wall) == crossed
