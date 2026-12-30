"""Floor-supported racking (#1110): its section data, its frame against closed forms, what it
carries in a layout, what it is in the way of, and its drawings, bill of materials and IFC."""

import doctest
import math
from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.pathways import racking as in_layout
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import ComponentError, check_supports, components
from ictdesign.pathways.racking import (
    check_racking,
    in_the_way,
    loads_on,
    put_up,
    take_down,
)
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import (
    Floor,
    Keepout,
    Layout,
    Pathway,
    PlacedRack,
    RackGroup,
    Structure,
    rect,
)
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.supports import racking as module
from ictdesign.supports import racking_views
from ictdesign.supports.checks import most_mm
from ictdesign.supports.racking import (
    Carried,
    Joist,
    Racking,
    Resting,
    _frame,
    _modulus_mpa,
    allowable_compression_kg,
    allowable_joint_n_m,
    analyze_racking,
    joint_notes,
    lightest,
    tube,
    tubes,
)
from ictdesign.supports.strut import G_N_PER_KG, SupportError

LADDER = "generic:ladder-24x4"
POST, BEAM = tube("hss-4x4x1/4"), tube("hss-3x3x3/16")


@pytest.mark.parametrize("m", [module, racking_views, in_layout])
def test_the_examples_run(m):
    r = doctest.testmod(m)
    assert r.attempted and not r.failed


# --- the steel -----------------------------------------------------------------------------------


@pytest.mark.parametrize("t", tubes().values(), ids=lambda t: t.slug)
def test_each_tube_is_a_square_section_of_its_size(t):
    """The published properties agree with the plain geometry of a square tube, corners aside."""
    inner = t.side_mm - 2 * t.wall_mm
    area = t.side_mm**2 - inner**2
    inertia = (t.side_mm**4 - inner**4) / 12
    assert t.area_mm2 == pytest.approx(area, rel=0.08)
    assert t.inertia_mm4 == pytest.approx(inertia, rel=0.12)
    assert t.gyration_mm == pytest.approx(math.sqrt(t.inertia_mm4 / t.area_mm2), rel=0.01)


def test_a_posts_allowable_load_by_hand():
    # 4x4x1/4, 46 ksi, 118.11 in: KL/r = 77.7, Fe = 47.4 ksi, Fcr = 0.658^(0.970) x 46 = 30.6 ksi,
    # 30.6 x 3.37 / 1.67 = 61.8 kip = 28,050 kg
    fe = math.pi**2 * 29000 / (3000 / 25.4 / 1.52) ** 2
    kip = 0.658 ** (46 / fe) * 46 * 3.37 / 1.67
    assert allowable_compression_kg("hss-4x4x1/4", 3000) == pytest.approx(kip * 453.592, rel=0.001)
    # past KL/r = 118 it buckles elastically: 0.877 Fe
    fe = math.pi**2 * 29000 / (6000 / 25.4 / 1.52) ** 2
    kip = 0.877 * fe * 3.37 / 1.67
    assert allowable_compression_kg("hss-4x4x1/4", 6000) == pytest.approx(kip * 453.592, rel=0.001)
    assert allowable_compression_kg("hss-4x4x1/4", 8000) == 0  # KL/r over 200


# --- the frame against closed forms for a portal on pinned feet ----------------


def test_a_portal_under_a_spread_load():
    h, span, w = 2700.0, 2400.0, 1.0
    s = _frame([0, span], [h], [[(0, span, w)]], [0], POST, BEAM)
    k = BEAM.inertia_mm4 * h / (POST.inertia_mm4 * span)
    thrust = w * span**2 / (4 * h * (2 * k + 3))
    assert s.shear_n == pytest.approx([thrust, -thrust], rel=0.001)
    assert [t[0] for t in s.thrust_n] == pytest.approx([w * span / 2] * 2)
    assert s.joint_nmm == pytest.approx(thrust * h, rel=0.001)


def test_a_portal_pushed_sideways():
    h, span, push = 2700.0, 2400.0, 1000.0
    s = _frame([0, span], [h], [[]], [push], POST, BEAM)
    assert [abs(v) for v in s.shear_n] == pytest.approx([push / 2] * 2)
    assert s.moment_nmm[0][0] == pytest.approx(push * h / 2)
    assert [t[0] for t in s.thrust_n] == pytest.approx([-push * h / span, push * h / span])
    ei = _modulus_mpa() * POST.inertia_mm4
    drift = push * h**3 / (12 * ei) * (2 + span * POST.inertia_mm4 / (h * BEAM.inertia_mm4))
    assert s.sway_mm == pytest.approx(drift, rel=0.005)


def falls_at_n(posts, monkeypatch, beam=BEAM, h=2700.0):
    """The load on each post at which a one-story frame falls sideways, its stiffness uncut."""
    real = module.rule
    monkeypatch.setattr(module, "rule", lambda s: 1.0 if s in ("stiffness-left", "load-factor")
                        else real(s))  # fmt: skip
    lo, hi = 1e3, 1e6
    for _ in range(40):
        load = (lo + hi) / 2
        s = _frame(posts, [h], [[]], [0], POST, beam, [[load]] * len(posts))
        lo, hi = (load, hi) if s.steady else (lo, load)
    return lo


def test_a_frame_falls_sideways_at_the_load_the_closed_form_gives(monkeypatch):
    # A portal on pinned feet falls where x tan(x) = 6 (Ib / L) / (Ic / h), x = h sqrt(P / EI).
    h, span = 2700.0, 2400.0
    ratio = 6 * (BEAM.inertia_mm4 / span) / (POST.inertia_mm4 / h)
    lo, hi = 0.0, math.pi / 2
    for _ in range(60):
        x = (lo + hi) / 2
        lo, hi = (x, hi) if x * math.tan(x) < ratio else (lo, x)
    assert math.pi / x == pytest.approx(2.87, abs=0.01)  # its effective length factor
    by_hand = x**2 * _modulus_mpa() * POST.inertia_mm4 / h**2
    assert falls_at_n([0, span], monkeypatch) == pytest.approx(by_hand, rel=0.01)


def test_beams_that_cannot_bend_make_a_post_twice_as_long(monkeypatch):
    stiff = replace(BEAM, inertia_mm4=1e12)
    euler = math.pi**2 * _modulus_mpa() * POST.inertia_mm4 / (2 * 2700.0) ** 2
    assert falls_at_n([0, 2400], monkeypatch, stiff) == pytest.approx(euler, rel=0.01)


def test_leaning_adds_bending_as_the_load_grows():
    push, h, span = 1000.0, 2700.0, 2400.0
    upright = _frame([0, span], [h], [[]], [push], POST, BEAM)
    light, heavy = (_frame([0, span], [h], [[]], [push], POST, BEAM, [[n]] * 2)
                    for n in (1.0, 20000.0))  # fmt: skip
    assert light.moment_nmm[0][0] == pytest.approx(upright.moment_nmm[0][0], rel=0.001)
    assert heavy.moment_nmm[0][0] > 1.2 * upright.moment_nmm[0][0]


def test_a_racking_that_would_fall_sideways_is_told():
    # 3 in posts 5 m tall under beams as slight: each could carry its load if its top were held.
    r = Racking("R", (0, 3600), (0, 3600), (5000,), post="hss-3x3x3/16")
    q = analyze_racking(r, [Resting("T", (x, 1800), 1, 5000, 610, 9000) for x in (0, 3600)])
    assert any("fall sideways" in p.message for p in q.problems)


# --- the three checks beside the posts' (#1267) ---------------------------------------------------


def test_a_narrow_beam_bends_the_posts_wall():
    """The yield lines of a plate held at its two long edges, worked out here from the start: a
    rigid patch as wide and as deep as the beam turns in the middle of the post's face."""
    post, beam = tube("hss-4x4x3/16"), tube("hss-3x3x3/16")
    b, h, gap = beam.side_mm, beam.side_mm, (post.side_mm - beam.side_mm) / 2
    line = 46000 * 0.00689476 * post.wall_mm**2 / 4  # the moment a millimeter of a yield line takes
    # For a turn of 1: along each half side the wall bends at the edge, and at the diagonal from
    # there to the patch's corner; across each end the patch parts from the wall; past each end, a
    # fan of the least work, which moves h / 2 out.
    sides = 4 * line * (h**2 / (4 * gap) + (h**2 / 4 + gap**2) / gap)
    ends = 2 * line * b
    past = min(2 * (h / 2) * line * ((2 * b + 2 * gap) / x + 2 * x / gap + 2 * (x / gap + gap / x))
               for x in range(5, 200))  # fmt: skip
    assert allowable_joint_n_m(post, beam) == pytest.approx((sides + ends + past) / 1.5e3, rel=0.01)
    assert allowable_joint_n_m(post, beam) < 0.4 * beam.moment_n_m


def test_a_joint_by_what_gives_way():
    # As wide as the post: its side walls, 0.5 x 0.8 Fy t (h + 5t)^2 / 1.5, or the beam's flange,
    # of which 10 / (B / t) works.
    fy, t, h = 46000 * 0.00689476, BEAM.wall_mm, BEAM.side_mm
    walls = 0.4 * fy * t * (h + 5 * t) ** 2 / 1.5
    flange = fy * (BEAM.plastic_mm3 - (1 - 10 * t / h) * h * h * t) / 1.58
    assert allowable_joint_n_m(BEAM, BEAM) == pytest.approx(min(walls, flange) / 1000, rel=0.001)
    assert allowable_joint_n_m("hss-4x4x3/8", BEAM) == round(BEAM.moment_n_m, 1)  # a thick wall
    assert allowable_joint_n_m(POST, BEAM, 0.5) == allowable_joint_n_m(POST, BEAM)
    assert allowable_joint_n_m(POST, BEAM, 0.75) == pytest.approx(
        0.9 * allowable_joint_n_m(POST, BEAM), rel=0.001)  # fmt: skip
    with pytest.raises(SupportError, match="wider"):
        allowable_joint_n_m(BEAM, POST)


def test_a_joint_past_the_posts_wall_is_told():
    r = grid(ys_mm=(0, 2400), post="hss-4x4x3/16")
    q = analyze_racking(r, [Carried("T", (0, 1200), (4800, 1200), 2700, 600, 610)])
    [joint] = [c for c in q.checks if c.kind == "joint"]
    assert joint.limit < joint.value < BEAM.moment_n_m  # the beam's own strength would pass it
    assert "racking-joint" in {p.kind for p in q.problems}


def lines(n=6, kg=1500):
    r = Racking("R", (0, 2400, 4800), tuple(1200 * i for i in range(n)), (2700,),
                beam="hss-4x4x1/4")  # fmt: skip
    return analyze_racking(r, [Resting("T", (x, 0), 0, 2700, 2000, kg) for x in (1200, 3600)])


def test_each_line_of_posts_is_pushed_by_its_own_load():
    """One loaded line of six holds 2 % of its own load, not a sixth of 2 % of everything."""
    q = lines()
    near = [p for p in q.posts if p.y_mm == 0]
    far = [p for p in q.posts if p.y_mm == 6000]
    # the feet of the loaded line push back 2 % of what is on it, over what the load itself spreads
    push = abs(_frame([0, 2400, 4800], [2700], [[]], [0.02 * 3000 * G_N_PER_KG], POST,
                      tube("hss-4x4x1/4")).sway_mm)  # fmt: skip
    sway = next(c.value for c in q.checks if c.kind == "sway")
    assert push < sway < 1.4 * push
    assert min(p.sideways_kg for p in near) > 5 * min(p.sideways_kg for p in far)


def test_sway_has_the_frames_own_lean_in_it():
    r = Racking("R", (0, 3000), (0, 3000), (3000,), post="hss-3x3x3/16")
    load = [Resting("T", (0 if x else 3000, y), 1, 3000, 100, 700)
            for x in (0, 1) for y in (100, 2900)]  # fmt: skip
    q = analyze_racking(r, load)
    kg = sum(p.down_kg for p in q.posts) / 4
    n, push = kg * G_N_PER_KG, 0.02 * (2800 + 4 * 3 * BEAM.weight_kg_per_m) / 2 * G_N_PER_KG
    upright = _frame([0, 3000], [3000], [[]], [push], BEAM, BEAM).sway_mm
    leaning = upright / (1 - 2 * n * upright / (push * 3000))  # the usual amplifier for sway
    sway = next(c.value for c in q.checks if c.kind == "sway")
    assert leaning > 1.1 * upright and sway == pytest.approx(leaning, rel=0.03)


def test_it_says_what_was_not_checked():
    q = analyze_racking(grid(), [])
    assert not q.problems and any("earthquake" in u for u in q.unchecked)
    assert any("rigid" in u for u in q.unchecked) and any("anchors" in u for u in q.unchecked)


# --- a racking under load ------------------------------------------------------------------------


def grid(**kw):
    return Racking("R", **{"xs_mm": (0, 2400, 4800), "ys_mm": (0, 1200), "levels_mm": (2700, 3100),
                           **kw})  # fmt: skip


def test_the_floor_carries_all_of_it():
    r = grid()
    q = analyze_racking(r, [Carried("T", (0, 600), (4800, 600), 2700, 100, 610)])
    long_m = sum(math.dist(a, b) for a, b, _ in r.beams) / 1000
    steel = 6 * 3.1 * POST.weight_kg_per_m + long_m * BEAM.weight_kg_per_m
    # Over three beams the middle one takes 1.25 times its halfway share, 300 kg and not 240, and
    # each end is still checked for its 120.
    assert sum(p.down_kg for p in q.posts) == pytest.approx(540 + steel, abs=0.5)
    level = [p.down_kg for p in q.posts if p.x_mm == 2400]
    assert level[0] == pytest.approx(level[1])
    assert level[0] > max(p.down_kg for p in q.posts if p.x_mm != 2400)
    # the push is 2 % of the load on the beams, and the feet hold it
    beams = steel - 6 * 3.1 * POST.weight_kg_per_m
    assert sum(p.sideways_kg for p in q.posts) >= 0.02 * (540 + beams)


def test_a_beam_by_hand():
    # 1,200 kg over the middle 610 mm of a 1,200 mm beam: M = W/2 (L/2 - w/4), plus its own weight
    r = grid(xs_mm=(0, 2400), levels_mm=(2700,))
    q = analyze_racking(r, [Resting("T", (0, 600), 1, 2700, 610, 1200)])
    w = 1200 * G_N_PER_KG
    own = BEAM.weight_kg_per_m * G_N_PER_KG * 1.2**2 / 8
    [bend] = [c for c in q.checks if c.kind == "bending"]
    assert bend.value == pytest.approx(w / 2 * (0.6 - 0.61 / 4) + own, rel=0.001)
    assert bend.limit == pytest.approx(
        46000 * 0.00689476 * BEAM.plastic_mm3 / 1.67 / 1000, rel=0.001
    )


def test_what_is_too_much_is_said():
    q = analyze_racking(grid(), [Carried("T", (0, 600), (4800, 600), 2700, 9000, 610)])
    kinds = {p.kind for p in q.problems}
    assert "racking-beam" in kinds and "racking-post" in kinds
    slim = analyze_racking(grid(post="hss-3x3x3/16", levels_mm=(6500,)), [])
    assert [p.kind for p in slim.problems] == ["racking-post"]
    assert "too slender" in slim.problems[0].message


@pytest.mark.parametrize(("c", "says"), [
    (Carried("T", (0, 600), (4800, 600), 3300, 100, 610), "above the top level"),
    (Carried("T", (0, 600), (2000, 600), 2700, 100, 610), "crosses 1 of the beams"),
    (Carried("T", (0, 1100), (4800, 1100), 2700, 100, 610), "crosses 0 of the beams"),
    (Carried("T", (0, 600), (7000, 600), 2700, 100, 610), "past the last beam"),
    (Resting("T", (100, 600), 1, 2700, 610, 100), "no beam"),
])  # fmt: skip
def test_what_it_does_not_reach_is_not_carried(c, says):
    [p] = analyze_racking(grid(), [c]).problems
    assert p.kind == "not-carried" and says in p.message


def test_a_tray_that_spans_too_far():
    long = Carried("T", (0, 600), (4800, 600), 2700, 100, 610, span_mm=2000)
    assert [p.kind for p in analyze_racking(grid(), [long]).problems] == ["tray-span"]


def test_the_lightest_that_holds():
    load = [Carried("T", (0, 600), (4800, 600), 2700, 2500, 610)]
    r, q = lightest(grid(), load)
    assert not q.problems
    lighter = [replace(r, post=p, beam=b) for p in tubes() for b in tubes()
               if tube(b).side_mm <= tube(p).side_mm]  # fmt: skip
    assert all(analyze_racking(o, load).problems for o in lighter if o.weight_kg < r.weight_kg)
    assert lightest(grid(), [replace(load[0], kg_per_m=90000)]) is None


def test_a_post_left_out_makes_longer_beams():
    r = grid(ys_mm=(0, 1200, 2400), without=((2400, 0),))
    assert len(r.posts) == 8
    assert ((0, 0), (4800, 0), 2700) in r.beams
    cuts = r.cut_list()
    assert cuts[0] == (8, "Square steel tube, 4 x 4 x 1/4 in, post", 3100)
    assert sum(n for n, _, _ in cuts[1:]) == len(r.beams)


@pytest.mark.parametrize("kw", [
    {"xs_mm": (0,)}, {"ys_mm": (1200, 0)}, {"levels_mm": ()}, {"levels_mm": (3100, 2700)},
    {"post": "hss-9x9"}, {"without": ((1, 1),)}, {"without": ((0, 0),)},
    {"broken": (((0, 0), (4800, 0)),)}, {"joists": (Joist((1200, 0), (1200, 900)),)},
    {"broken": (((0, 0), (2400, 0)),), "joists": (Joist((1200, 0), (1200, 1200)),)},
])  # fmt: skip
def test_a_racking_that_makes_no_sense(kw):
    with pytest.raises(SupportError):
        grid(**kw)


def test_a_joist_by_hand():
    # A joist across the middle of a 2,400 mm bay holds 600 kg and puts half on each long beam.
    j = Joist((1200, 0), (1200, 1200))
    r = grid(xs_mm=(0, 2400), levels_mm=(2700,), joists=(j,))
    q = analyze_racking(r, [Resting("T", (1200, 600), 1, 2700, 610, 600)])
    assert not q.problems
    w, own = 600 * G_N_PER_KG, BEAM.weight_kg_per_m * G_N_PER_KG
    end = w / 2 + own * 1.2 / 2
    by_hand = {"the joist": w / 2 * (0.6 - 0.61 / 4) + own * 1.2**2 / 8,
               "the beam": end * 2.4 / 4 + own * 2.4**2 / 8}  # fmt: skip
    bend = max(c.value for c in q.checks if c.kind == "bending")
    assert bend == pytest.approx(max(by_hand.values()), rel=0.03)
    steel = 4 * 2.7 * POST.weight_kg_per_m + (2 * 2.4 + 3 * 1.2) * BEAM.weight_kg_per_m
    assert sum(p.down_kg for p in q.posts) == pytest.approx(600 + steel, abs=0.5)
    assert {round(p.down_kg, 3) for p in q.posts} == {round(q.posts[0].down_kg, 3)}
    assert r.crossed((0, 600), (2400, 600), 610) == [0, 1200, 2400]
    assert sum(n for n, *_ in r.cut_list()) == 4 + 4 + 1
    assert r.pieces[-1] == ((1200, 0), (1200, 1200), 2700)


def test_a_beam_left_out():
    gone = ((0, 0), (2400, 0))
    r = grid(broken=(gone,))
    assert len(r.beams) == len(grid().beams) - 2
    assert not any((a, b) == gone for a, b, _ in r.beams)
    assert r.crossed((1200, -100), (1200, 1300), 610) == [1200]
    q = analyze_racking(r, [Carried("T", (0, 600), (4800, 600), 2700, 100, 610)])
    assert not q.problems
    steel = 6 * 3.1 * POST.weight_kg_per_m
    steel += sum(math.dist(a, b) for a, b, _ in r.beams) / 1000 * BEAM.weight_kg_per_m
    assert sum(p.down_kg for p in q.posts) == pytest.approx(540 + steel, abs=0.5)


# --- in a layout ---------------------------------------------------------------------------------


def pod(*, contain=True, gap=120):
    """Two rows of eight cabinets, facing, with a gap for a post in the middle of each."""
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"))
    racks = []
    for name, y, facing in (("Row 1", 2000, "south"), ("Row 2", 4270, "north")):
        group = RackGroup(name.lower().replace(" ", "-"), name)
        racks += [PlacedRack(rack, 2000 + 600 * i + gap * (i > 3), y, facing, group)
                  for i in range(8)]  # fmt: skip
    room = Layout(Floor("Room", rect(0, 0, 9000, 7500), ceiling_mm=4000), racks=racks)
    if contain:
        room = close_aisles(room, "cold")
    for name, y in (("Row 1 tray", 2535), ("Row 2 tray", 4805)):
        room.pathways.append(Pathway(name, ((1800, y), (7050, y)), product=LADDER,
                                     elevation_mm=2600))  # fmt: skip
    return room


STEEL = Racking(
    "Pod 1",
    (1940, 4460, 6980),
    (2050.8, 3019.2, 4320.8, 5289.2),
    (2600, 3000),
    plate_mm=(101.6, 250),
)


def test_a_pod_on_its_racking():
    room = put_up(pod(), STEEL)
    [(r, q)] = check_racking(room)
    assert r is room.racking[0] and not q.problems
    assert not [p for p in room.check() if p.severity == "error"]
    held = [c for c in components(room) if c.kind == "support"]
    assert {c.mount for c in held} == {"racking:Pod 1"} and len(held) == 6
    assert {p.kind for p in check_supports(room)} <= {"support-splice"}


def test_every_tray_counts_at_its_full_rating():
    room = put_up(pod(contain=False), STEEL)
    loads, problems = loads_on(room, STEEL)
    assert not problems
    from ictdesign.pathways.trapezes import rated_kg_per_m

    c = next(c for c in components(room) if c.kind == "support")
    # each tray is 5.25 m long, on three beams that hold a little more than that between them
    long = sum(most_mm([140, 2660, 5180], 0, 5250)) / 1000
    want = (rated_kg_per_m(c) + 25 * c.width_mm / 1000) * long
    assert sum(load.kg for load in loads) == pytest.approx(2 * want, rel=0.001)
    light, _ = loads_on(room, STEEL, kg_per_m={"Row 1 tray": 0, "Row 2 tray": 0})
    assert sum(load.kg for load in light) == pytest.approx(2 * rated_kg_per_m(c) * long, rel=0.001)
    with pytest.raises(ComponentError):
        loads_on(room, STEEL, kg_per_m={"Row 9 tray": 1})


def test_it_frames_the_containment():
    loads, problems = loads_on(put_up(pod(), STEEL), STEEL)
    assert not problems
    [roof] = [c for c in loads if isinstance(c, Carried)]
    assert roof.width_mm == 1200 and roof.kg_per_m == pytest.approx(15 * 1.2)
    assert [c.at[0] for c in loads if c.name == "Cold aisle 1 doors"] == [1940, 6980]
    short = replace(STEEL, xs_mm=(2600 + 1860, 6980))
    _, problems = loads_on(put_up(pod(), short), short)
    assert [p.kind for p in problems] == ["containment-door"]


def test_a_conduit_has_no_rated_load():
    room = pod(contain=False)
    room.pathways.append(Pathway("EMT", ((1800, 2300), (7050, 2300)), product="conduit:emt-103",
                                 elevation_mm=2600))  # fmt: skip
    room = put_up(room, STEEL)
    assert "load-unknown" in {p.kind for p in loads_on(room, STEEL)[1]}
    assert not loads_on(room, STEEL, kg_per_m={"EMT": 30})[1]


def test_what_a_tray_may_hold_can_be_given():
    room = put_up(pod(contain=False), STEEL)
    [(_, typical)] = check_racking(room)
    assert {(r.kg_per_m, r.given) for r in typical.ratings} == {(74.4, False)}
    [(_, given)] = check_racking(room, rated_kg_per_m={"Row 1 tray": 148.8})
    assert [(r.pathway, r.kg_per_m, r.given) for r in given.ratings] == [
        ("Row 1 tray", 148.8, True), ("Row 2 tray", 74.4, False)]  # fmt: skip
    more = sum(p.down_kg for p in given.posts) - sum(p.down_kg for p in typical.posts)
    assert more == pytest.approx(
        (148.8 - 74.4) * sum(most_mm([140, 2660, 5180], 0, 5250)) / 1000, rel=0.001
    )
    with pytest.raises(ComponentError):
        check_racking(room, rated_kg_per_m={"Row 9 tray": 100})


def test_a_tray_over_the_top_is_said_to_hang_from_the_building():
    room = pod()
    for name, z in (("High tray", 3400), ("Odd tray", 2800)):
        room.pathways.append(Pathway(name, ((1800, 2535), (7050, 2535)), product=LADDER,
                                     elevation_mm=z))  # fmt: skip
    [(_, q)] = check_racking(put_up(room, STEEL))
    said = [p.message for p in q.problems if p.kind == "racking-missed"]
    assert said == ["High tray is over Pod 1's top level, at 3400 mm: it hangs from the building "
                    "at 3 places.",
                    "Odd tray is at none of Pod 1's levels, at 2800 mm: it hangs from the building "
                    "at 3 places."]  # fmt: skip


def test_base_plates_have_to_fit_beside_the_cabinets():
    room = pod()
    [p] = in_the_way(room, replace(STEEL, plate_mm=None))
    assert p.severity == "warning" and "at 12 of its 12 posts" in p.message
    wide = in_the_way(room, replace(STEEL, plate_mm=(150, 250)))
    assert {(p.kind, p.severity) for p in wide} >= {("racking-plate", "error")}
    snug = in_the_way(room, replace(STEEL, plate_mm=(115, 250)))
    assert [(p.kind, p.severity) for p in snug] == [("racking-plate", "warning")]
    assert "drill" in snug[0].message
    # through a raised floor the plates are down on the slab, under the cabinets
    room.floor = replace(room.floor, structure=Structure(raised_floor_mm=600))
    assert not in_the_way(room, replace(STEEL, plate_mm=(150, 250)))
    with pytest.raises(SupportError, match="smaller than its post"):
        replace(STEEL, plate_mm=(80, 250))


def test_what_is_left_to_whoever_draws_its_joints():
    found = joint_notes([STEEL])
    assert len(found) == 2 and "face to face" in found[0]
    assert "2 of 12 posts" in found[1]  # four beams meet at the two in the middle
    odd = replace(STEEL, beam="hss-4x4x1/4", joists=(Joist((3200, 3019.2), (3200, 4320.8)),))
    said = " ".join(joint_notes([odd]))
    assert "as wide as the posts" in said and "hung seat" in said


@pytest.mark.parametrize("raised_mm", [None, 600])
def test_the_parts_the_cuts_the_weight_and_the_model_agree(raised_mm):
    """Over a raised floor every post is longer by the floor's height, in all of them (#1268)."""
    from ictdesign.ifc import ifc_model

    room = pod()
    if raised_mm:
        room.floor = replace(room.floor, structure=Structure(raised_floor_mm=raised_mm))
    room = put_up(room, STEEL)
    length = 3000 + (raised_mm or 0)
    cuts = in_layout.cut_list(room)
    assert cuts[0] == (12, "Square steel tube, 4 x 4 x 1/4 in, post", length)
    counted = {part: n for n, _, part, *_ in bom(room)}
    assert counted["generic:hss-4x4x1-4-post"] == pytest.approx(12 * length / 1000)
    kg = sum(n * mm / 1000 * (POST if "post" in what else BEAM).weight_kg_per_m
             for n, what, mm in cuts)  # fmt: skip
    assert in_layout.from_slab(room, STEEL)[0].weight_kg == pytest.approx(kg, rel=0.001)
    solids = [e.geometry[0].box[5] for e in ifc_model(room).elements if e.ifc_class == "IfcColumn"]
    assert solids == [pytest.approx(length)] * 12


def test_what_it_is_in_the_way_of():
    room = pod()
    assert not in_the_way(room, STEEL)
    room.floor.keepouts += [Keepout("Column A", rect(6900, 1950, 300, 300), "column"),
                            Keepout("Light 1", rect(3000, 3000, 1200, 200), "lighting", 2900,
                                    3100)]  # fmt: skip
    room.pathways.append(Pathway("Low tray", ((4460, 1000), (4460, 6000)), 300,
                                 elevation_mm=2550))  # fmt: skip
    said = {(p.kind, p.refs[-1]) for p in in_the_way(room, STEEL)}
    assert said == {("racking-clash", n) for n in ("Column A", "Light 1", "Low tray")}
    moved = replace(STEEL, xs_mm=(1940, 4000, 6980), ys_mm=(2050.8, 3500, 4320.8, 5289.2),
                    levels_mm=(1990, 4100))  # fmt: skip
    assert {p.kind for p in in_the_way(pod(), moved)} == {
        "racking-cabinet", "racking-aisle", "racking-low", "racking-ceiling"}  # fmt: skip


def test_up_and_down():
    room = pod()
    up = put_up(room, STEEL)
    assert not room.racking and len(up.floor.keepouts) == 12
    assert take_down(up, "Pod 1") == room
    with pytest.raises(SupportError):
        put_up(up, STEEL)
    with pytest.raises(SupportError):
        take_down(room, "Pod 1")


def test_its_parts_and_its_record():
    room = put_up(pod(), STEEL)
    lines = {name: n for n, _, name, *_ in bom(room)}
    assert lines["generic:racking-base-plate"] == 12
    assert lines["generic:hss-4x4x1-4-post"] == pytest.approx(36)
    assert lines["generic:racking-beam-joint"] == 2 * len(STEEL.beams)
    assert not any("rod" in name for name in lines)  # nothing hangs
    assert serialize.from_dict(serialize.to_dict(room)) == room


def test_ifc_there_and_back(tmp_path):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc import layout_from_ifc, to_ifc

    room = put_up(pod(), replace(STEEL, without=((4460, 2050.8),),
                                joists=(Joist((3200, 3019.2), (3200, 4320.8)),),
                                broken=(((1940, 2050.8), (1940, 3019.2)),),
                                footing="panels"))  # fmt: skip
    assert serialize.from_dict(serialize.to_dict(room)) == room
    f = to_ifc(room)
    assert len(f.by_type("IfcColumn")) == 11
    assert len(f.by_type("IfcBeam")) == len(room.racking[0].pieces)
    f.write(str(tmp_path / "pod.ifc"))
    back = layout_from_ifc(str(tmp_path / "pod.ifc"))
    back = back[0] if isinstance(back, tuple) else back
    assert back.racking == room.racking
    assert back.floor.keepouts == room.floor.keepouts


def test_the_lightest_posts_fit_the_plates_given():
    loads = [Carried("Tray", (1000, 0), (1000, 2000), 2600, 100, 300)]
    frame = Racking("Pod", (0, 2000), (0, 2000), (2600,), post="hss-3x3x3/16",
                    plate_mm=(76.2, 250))  # fmt: skip
    found = lightest(frame, loads)
    assert found is not None and tube(found[0].post).side_mm <= 76.3
