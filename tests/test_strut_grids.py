"""Ceiling grids and beam-to-beam bridges of strut (#1099): where the channels and rods go, what
they carry against hand calculations, and what they run into."""

import doctest
import itertools
from dataclasses import replace

import pytest

from ictdesign.parts.assembly import Occurrence, Placement, bom
from ictdesign.pathways import grids as in_layout
from ictdesign.pathways.grids import grid_in, in_the_way
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
from ictdesign.supports import frame_views, grids
from ictdesign.supports.checks import Load, analyze
from ictdesign.supports.frames import Tier
from ictdesign.supports.grids import beam_bridge, ceiling_grid, grid_loads
from ictdesign.supports.strut import SupportError

BOX = (0, 0, 4800, 3600)


def grid(box=BOX, **kw):
    return ceiling_grid("G", box, **{"z_mm": 3000, "top_mm": 4200, **kw})


def lines(frame, what, axis):
    return [m.start[axis] for m in frame.members if m.name.startswith(what)]


@pytest.mark.parametrize("m", [grids, in_layout, frame_views])
def test_the_examples_run(m):
    r = doctest.testmod(m)
    assert r.attempted and not r.failed


def test_the_spacings_are_the_most():
    g = grid(main_mm=1000, cross_mm=900, rod_mm=1100)
    for what, axis, most in (("main", 1, 1000), ("cross", 0, 900 + 2 * 75)):
        at = lines(g, what, axis)
        assert max(b - a for a, b in itertools.pairwise(at)) <= most
    for m in g.members:
        if m.name.startswith("main"):
            at = [v for v, _ in g.hung_on(m.name)]
            assert at[0] == 100 and at[-1] == 4700
            assert max(b - a for a, b in itertools.pairwise(at)) <= 1100


def test_every_rod_holds_one_main_and_misses_the_cross_channels():
    g = grid()
    for h in g.hangers:
        on = [m.name for m in g.members if any(x is h for _, x in g.hung_on(m.name))]
        assert len(on) == 1 and on[0].startswith("main")
        assert min(abs(h.x_mm - x) for x in lines(g, "cross", 0)) >= 75


def test_the_anchors_hold_all_of_it():
    g = grid()
    r = analyze(g, grid_loads(g, (1000, 600, 2200, 1200), 60, "Tray"))
    channel = sum(m.length_mm * m.section.weight_kg_per_m for m in g.members) / 1000
    rods = sum(h.length_mm for h in g.hangers) / 1000 * 0.431  # 0.29 lb/ft
    assert sum(a.load_kg for a in r.anchors) == pytest.approx(60 + channel + rods, rel=0.01)


def test_a_point_is_shared_by_how_near_it_is():
    g = grid()
    a, b = lines(g, "cross", 0)[:2]
    x = a + (b - a) / 4
    got = grid_loads(g, (x, 1000, x, 1000), 40, "Light")
    assert [(p.member, round(p.kg, 3)) for p in got] == [("cross-1", 30), ("cross-2", 10)]
    assert {(p.start_mm, p.end_mm) for p in got} == {(1000, None)}
    # right on a channel it is all that channel's, the last one too
    for i, at in enumerate(lines(g, "cross", 0), 1):
        [one] = grid_loads(g, (at, 1000, at, 1000), 40)
        assert (one.member, one.kg) == (f"cross-{i}", pytest.approx(40))


def test_a_wide_load_keeps_its_weight_and_its_middle():
    g = grid()
    where = dict(zip([m.name for m in g.members if m.name[0] == "c"], lines(g, "cross", 0),
                     strict=True))  # fmt: skip
    for x0, x1 in ((900, 1100), (300, 4000), (21, 4779)):
        got = grid_loads(g, (x0, 500, x1, 900), 100)
        assert sum(a.kg for a in got) == pytest.approx(100)
        middle = sum(a.kg * where[a.member] for a in got) / 100
        assert middle == pytest.approx((x0 + x1) / 2)
    with pytest.raises(SupportError, match="Duct is not all under"):
        grid_loads(g, (-100, 500, 900, 900), 100, "Duct")


def test_a_support_that_would_push_down_goes_slack():
    g = grid()
    r = analyze(g, grid_loads(g, (2300, 100, 2500, 300), 60))
    assert not r.problems  # the cross channel would lift a main further along
    r = analyze(g, grid_loads(g, (900, 300, 3900, 700), 300))
    assert not r.problems and min(a.load_kg for a in r.anchors) >= 0
    channel = sum(m.length_mm * m.section.weight_kg_per_m for m in g.members) / 1000
    rods = sum(h.length_mm for h in g.hangers) / 1000 * 0.431
    assert sum(a.load_kg for a in r.anchors) == pytest.approx(300 + channel + rods, rel=0.01)
    b = beam_bridge("B", 3000, [Tier(3200, 600)], z_mm=4000, bearing_mm=600)
    r = analyze(b, [Load("bridge", 200, 0)])
    assert "uplift" in {p.kind for p in r.problems}


def test_too_much_on_it_is_said():
    g = grid()
    r = analyze(g, grid_loads(g, (1000, 600, 2200, 1200), 2000))
    assert {p.kind for p in r.problems} >= {"bending", "anchor-load"}


@pytest.mark.parametrize("along", ["x", "y"])
def test_channels_and_rods_move_beside_a_column(along):
    column = (1100, 1100, 1500, 1500)
    g = grid(along=along, columns=[column])
    assert not in_the_way(room(Keepout("C", rect(1100, 1100, 400, 400), "column")), g)
    assert in_the_way(room(Keepout("C", rect(1100, 1100, 400, 400), "column")), grid(along=along))
    assert len(g.members) == len(grid(along=along).members)
    assert not analyze(g, []).problems


def test_a_turned_grid_is_the_same_grid():
    a = grid(along="x")
    b = grid((0, 0, 3600, 4800), along="y")
    assert [m.length_mm for m in a.members] == [m.length_mm for m in b.members]
    assert [(h.x_mm, h.y_mm) for h in a.hangers] == [(h.y_mm, h.x_mm) for h in b.hangers]


def test_rods_only_under_the_beams():
    beams = [(x - 100, -500, x + 100, 5000) for x in (300, 1300, 2300, 3300, 4500)]
    g = grid(beams=beams, rod_mm=2100)
    assert sorted({h.x_mm for h in g.hangers}) == [300, 2300, 3300, 4500]
    with pytest.raises(SupportError, match="passes under 1 of the beams"):
        grid(beams=beams[:1])


def test_a_grid_that_makes_no_sense():
    for kw in ({"top_mm": 3050}, {"rod_mm": 0}, {"box": (0, 0, 100, 100)},
               {"columns": [(-10, -10, 5000, 5000)]}):  # fmt: skip
        with pytest.raises(SupportError):
            grid(**kw)


def test_a_bridge_by_hand():
    # 100 kg under the middle of a 3 m bridge: half on each beam, with half the bridge's weight.
    b = beam_bridge("B", 3000, [Tier(3200, 600)], z_mm=4000, bridge="41x83-12ga-double")
    r = analyze(b, [Load("tier-1", 100, 127, 727)])
    assert not r.problems
    left, right = r.anchors
    assert left.load_kg == right.load_kg
    own = sum(m.length_mm * m.section.weight_kg_per_m for m in b.members) / 1000
    rods = sum(h.length_mm for h in b.hangers) / 1000 * 0.431
    assert left.load_kg + right.load_kg == pytest.approx(100 + own + rods, abs=0.5)
    # two rods 794 mm apart: M = R x the way from a beam to its rod, and the bridge's own weight
    [bend] = [c for c in r.checks if (c.part, c.kind) == ("bridge", "bending")]
    arm = (3000 - 794) / 2 / 1000
    each = (100 + b.members[1].length_mm / 1000 * 2.813 + rods) / 2 * 9.80665
    w = b.members[0].section.weight_kg_per_m * 9.80665
    assert bend.value == pytest.approx(each * arm + w * 3**2 / 8 - w * 0.075**2 / 2, rel=0.01)


def test_a_bridge_near_one_beam_loads_it_more():
    b = beam_bridge("B", 3000, [Tier(3200, 600)], z_mm=4000, at_mm=800)
    left, right = analyze(b, [Load("tier-1", 50, 75, 675)]).anchors
    assert left.load_kg > 2 * right.load_kg
    counted = {name for *_, name, _ in bom([Occurrence("B", b)])}
    assert "Window beam clamps, a pair, 1/2 in rod" in counted
    for kw in ({"at_mm": 200}, {"z_mm": 3250}):
        with pytest.raises(SupportError):
            beam_bridge("B", 3000, [Tier(3200, 600)], **{"z_mm": 4000, **kw})


def room(*things):
    lay = Layout(Floor("ER", rect(-1000, -1000, 8000, 7000), ceiling_mm=4200))
    lay.floor.keepouts += things
    return lay


def test_a_grid_takes_the_building_from_the_layout():
    beams = [Keepout(f"B{i}", rect(x, -1000, 200, 7000), "beam", 4000, 4200)
             for i, x in enumerate((200, 1700, 3200, 4500))]  # fmt: skip
    lay = room(Keepout("C", rect(2300, 1500, 400, 400), "column"), *beams)
    g = grid_in(lay, "G", BOX, z_mm=3000, hang_from="beams", rod_mm=1600)
    assert {h.top_mm for h in g.hangers} == {4000}
    assert {h.x_mm for h in g.hangers} == {300, 1800, 3300, 4600}
    assert not in_the_way(lay, g)
    assert {h.anchor for h in g.hangers} == {"beam-clamp"}
    lay.floor.structure = replace(lay.floor.structure, above="concrete")  # concrete beams
    cast = grid_in(lay, "G", BOX, z_mm=3000, hang_from="beams", rod_mm=1600)
    assert {h.anchor for h in cast.hangers} == {"spot-insert"}
    slab = grid_in(room(), "G", BOX, z_mm=3000)
    assert {h.anchor for h in slab.hangers} == {"spot-insert"}
    assert {h.top_mm for h in slab.hangers} == {4200}
    with pytest.raises(SupportError, match="no beams"):
        grid_in(room(), "G", BOX, z_mm=3000, hang_from="beams")
    with pytest.raises(SupportError, match="a beam clamp holds to steel, and it hangs from conc"):
        grid_in(room(), "G", BOX, z_mm=3000, anchor="beam-clamp")
    with pytest.raises(SupportError, match="slab or from"):
        grid_in(room(), "G", BOX, z_mm=3000, hang_from="sky")


def test_what_it_runs_into():
    lay = room(Keepout("Light", rect(1000, 1000, 1200, 300), "lighting", 2900, 3020))
    lay.pathways += [
        Pathway("Tray", ((0, 1200), (4000, 1200)), 300, elevation_mm=3300),
        Pathway("Under it", ((0, 1200), (4000, 1200)), 300, elevation_mm=2500),
    ]
    g = grid()
    assert [p.refs[2] for p in in_the_way(lay, g)] == ["Light", "Tray"]
    assert not in_the_way(lay, g, Placement(0, 0, z_mm=700))


def test_the_plan_shows_every_anchor():
    g = grid(columns=[(1100, 1100, 1500, 1500)])
    tray = (1700, 600, 2900, 1200)
    d = frame_views.plan(g, analyze(g, grid_loads(g, tray, 60)), carried={"Tray": tray},
                         columns=[(1100, 1100, 1500, 1500)])  # fmt: skip
    text = [getattr(i, "text", "") for i in d.items]
    assert "Tray" in text and sum(str(t).endswith(" kg") for t in text) == len(g.hangers)
