"""Strut brackets, stands, their views and their IFC (``supports.brackets``, ``frames.stand``)."""

from __future__ import annotations

import math
from itertools import pairwise

import pytest

from ictdesign.av.display import Image
from ictdesign.ifc.frames import frame_elements, frame_model
from ictdesign.ifc.model import IfcModelError
from ictdesign.ifc.view import model_view
from ictdesign.parts.assembly import Placement
from ictdesign.planning.floor.hang import Body, Spot, check_drops, display_body, drop
from ictdesign.planning.floor.rules import RuleError
from ictdesign.supports.bars import bars
from ictdesign.supports.brackets import Bracket, analyze_bracket
from ictdesign.supports.checks import Load, analyze
from ictdesign.supports.frame_views import elevation, plan
from ictdesign.supports.frames import Frame, Member, Post, Tier, cut_list, stand, trapeze
from ictdesign.supports.grids import ceiling_grid
from ictdesign.supports.strut import G_N_PER_KG, SupportError, column_load_kg, hole_factor, profile
from ictdesign.units import in_to_mm, kg_to_lb, lb_to_kg

ARM = profile("41x41-12ga")


def by_name(things):
    return {t.name: t for t in things}


def test_an_arm_bends_as_the_textbook_says():
    b = Bracket("B", 600, 2700, hole="solid", braced=True)
    r = analyze_bracket(b, [Load("arm", 50, 600)])
    own_n = ARM.weight_kg_per_m * 0.6 * G_N_PER_KG
    bending, sag = r.checks
    assert bending.value == pytest.approx(50 * G_N_PER_KG * 0.6 + own_n * 0.3, abs=0.1)
    ei = ARM.modulus_mpa * ARM.inertia_mm4
    end = (50 * G_N_PER_KG / 3 + own_n / 8) * 600**3 / ei  # P L^3 / 3 E I, W L^3 / 8 E I
    assert sag.value == pytest.approx(end, abs=0.01)
    assert sag.limit == pytest.approx(2 * 600 / 240)
    top, bottom = r.fixings
    assert top.z_mm - bottom.z_mm == b.plate_mm
    assert top.pull_kg == pytest.approx(bending.value * 1000 / b.plate_mm / G_N_PER_KG, abs=0.2)
    assert bottom.pull_kg == 0
    assert top.down_kg + bottom.down_kg == pytest.approx(50 + own_n / G_N_PER_KG, abs=0.1)


def test_a_spread_load_sags_as_many_small_ones():
    b = Bracket("B", 800, 2700)
    whole = analyze_bracket(b, [Load("arm", 40, 200, 700)])
    bits = analyze_bracket(b, [Load("arm", 0.4, 202.5 + 5 * k) for k in range(100)])
    assert whole.checks[1].value == pytest.approx(bits.checks[1].value, abs=0.01)
    assert whole.checks[0].value == pytest.approx(bits.checks[0].value, abs=0.1)


def test_a_brace_takes_the_bending_and_pushes_the_wall():
    b = Bracket("B", 900, 2700, brace_mm=600, drop_mm=800)
    r = analyze_bracket(b, [Load("arm", 100, 600)])  # right over the brace
    arm, brace = r.fixings
    own = ARM.weight_kg_per_m
    up = 100 + own * 0.9 * 450 / 600
    assert arm.pull_kg == pytest.approx(up * 600 / 800, abs=0.2)
    assert brace.down_kg == pytest.approx(up + own * 1.0, abs=0.2)  # a 600, 800, 1000 triangle
    assert (arm.z_mm, brace.z_mm) == pytest.approx((2700 - 41.3 / 2, 2700 - 41.3 - 800), abs=0.1)
    push = next(c for c in r.checks if c.kind == "post")
    assert push.value == pytest.approx(up * 1.25 + own * 1.0, abs=0.2)
    alone = analyze_bracket(Bracket("B", 900, 2700), [Load("arm", 100, 600)])
    assert alone.checks[0].value > 10 * r.checks[0].value


def test_an_overloaded_bracket_says_what_is_over():
    alone = analyze_bracket(Bracket("B", 900, 2700), [Load("arm", 200, 100, 900)])
    assert {p.kind for p in alone.problems} == {"bending", "sag"}
    braced = analyze_bracket(Bracket("B", 900, 2700, brace_mm=700), [Load("arm", 200, 100, 900)])
    assert not braced.problems
    shallow = Bracket("B", 900, 2700, brace_mm=800, drop_mm=60)
    assert "nut-slip" in {
        p.kind for p in analyze_bracket(shallow, [Load("arm", 200, 800)]).problems
    }


@pytest.mark.parametrize(("arm_in", "load_lb"), [(12, 1660), (18, 1100), (24, 835), (30, 665),
                                                 (36, 550), (42, 465)])  # fmt: skip
def test_a_heavy_arm_is_as_strong_as_a_makers(arm_in, load_lb):
    """Eaton's double strut arm B297 (catalog CA302006EN, p. I-22, safety factor 2.5) and ours, at
    1.67 by the Unistrut catalog, both for an even load along the arm."""
    arm = profile("41x41-12ga-double")
    ours_kg = arm.moment_n_m * 1000 * (1.67 / 2.5) / (in_to_mm(arm_in) / 2) / G_N_PER_KG
    assert kg_to_lb(ours_kg) == pytest.approx(load_lb, rel=0.05)
    assert kg_to_lb(ours_kg) < load_lb


@pytest.mark.parametrize(("arm_in", "load_lb"), [(12, 960), (18, 640), (24, 480)])
def test_a_light_arm_is_never_rated_over_a_makers(arm_in, load_lb):
    """Eaton's single strut arm B409 (catalog CA302006EN, p. H-11, safety factor 2.5) is rated 1.7
    times as high as its channel's own moment gives, so ours is on the safe side."""
    arm = profile("41x41-12ga")
    ours_kg = arm.moment_n_m * 1000 * (1.67 / 2.5) / (in_to_mm(arm_in) / 2) / G_N_PER_KG
    assert load_lb / kg_to_lb(ours_kg) == pytest.approx(1.7, abs=0.02)


def test_a_center_hung_strut_is_as_strong_as_a_makers():
    """Eaton's center hung support 9ZN-5224 (catalog CA302006EN, p. I-21): 700 lb on a
    24 in tray at a safety factor of 3, up to 60 % of it on one side of the rod."""
    one_side_nmm = lb_to_kg(0.6 * 700) * G_N_PER_KG * in_to_mm(24) / 4
    ours_nmm = profile("41x41-12ga").moment_n_m * 1000 * (1.67 / 3) * hole_factor("round-holes")
    assert ours_nmm == pytest.approx(one_side_nmm, rel=0.05)


@pytest.mark.parametrize("bad", [{"arm_mm": 0}, {"brace_mm": 700}, {"on": "ceiling"}, {"nuts": 0},
                                 {"hole": "square"}])  # fmt: skip
def test_a_bracket_that_cannot_be_made_is_refused(bad):
    with pytest.raises(SupportError):
        Bracket(**{"name": "B", "arm_mm": 600, "z_mm": 2700, **bad})


def test_loads_a_bracket_cannot_take_are_refused():
    b = Bracket("B", 600, 2700)
    for load in (Load("arm", 5, 601), Load("tier-1", 5, 100)):
        with pytest.raises(SupportError):
            analyze_bracket(b, [load])
    with pytest.raises(SupportError):
        analyze_bracket(b, [], sag_ratio=0)


def test_an_arm_with_no_lateral_rating_says_so():
    long = Bracket("B", 7000, 2700)
    assert "unbraced" in {p.kind for p in analyze_bracket(long, []).problems}
    far = Bracket("B", 4000, 2700, brace_mm=3000)  # its brace is over 4 m long
    assert "post-height" in {p.kind for p in analyze_bracket(far, []).problems}


def test_a_post_is_rated_by_its_height():
    assert column_load_kg("41x41-12ga", 300) == column_load_kg("41x41-12ga", in_to_mm(24))
    assert kg_to_lb(column_load_kg("41x41-12ga", in_to_mm(96))) == pytest.approx(1670, abs=1)
    assert kg_to_lb(column_load_kg("41x41-12ga", in_to_mm(66))) == pytest.approx(2230, abs=1)
    with pytest.raises(SupportError, match="past 3658 mm"):
        column_load_kg("41x41-12ga", 3700)
    with pytest.raises(SupportError, match="post rating"):
        column_load_kg("41x22-12ga", 1000)


def test_a_stand_puts_everything_on_its_feet():
    s = stand("S", (Tier(2000, 600), Tier(2400, 450)), braced=True)
    assert [m.z_mm for m in s.members] == [2400, 2000]
    r = analyze(s, [Load("tier-1", 100, 127, 727), Load("tier-2", 60, 127, 727)])
    assert r.problems == ()
    steel = ARM.weight_kg_per_m * (2 * 2.4 + 2 * 0.854)
    assert sum(f.load_kg for f in r.feet) == pytest.approx(160 + steel, abs=0.2)
    assert {f.stands_on for f in r.feet} == {"floor"}
    assert r.anchors == ()
    slip = [c for c in r.checks if c.kind == "nut-slip"]
    assert len(slip) == 4
    assert "the floor or cabinet" in r.unchecked[-1]


def test_a_tall_stand_has_to_be_held_at_its_top():
    loads = [Load("tier-1", 100, 127, 727)]
    sways = analyze(stand("S", (Tier(2400, 600),)), loads)
    assert [p.kind for p in sways.problems] == ["post-height"] * 2
    assert "hold the top sideways" in sways.problems[0].message
    assert not analyze(stand("S", (Tier(2400, 600),), braced=True), loads).problems
    assert not analyze(stand("S", (Tier(1200, 600),)), loads).problems


def test_a_frame_on_a_cabinet_has_four_short_posts():
    f = stand("R1", (Tier(2600, 450),), 2200, bars_mm=(-400, 400), stands_on="cabinet")
    assert [p.length_mm for p in f.posts] == [400] * 4
    r = analyze(f, [Load(f"tier-1-{k}", 40, 127, 577) for k in (1, 2)])
    assert not r.problems
    assert {(x.stands_on, x.z_mm) for x in r.feet} == {("cabinet", 2200)}


def test_an_overloaded_post_is_a_problem():
    f = stand("S", (Tier(3000, 600),), braced=True, profile="41x83-12ga-double")
    r = analyze(f, [Load("tier-1", 1300, 127, 727)])
    assert [p.kind for p in r.problems if p.kind == "post"] == ["post", "post"]


def test_a_member_on_top_of_its_posts_needs_no_nuts():
    m = Member("bar", (0, 0), (1000, 0), 1000)
    posts = tuple(Post(f"p{i}", x, 0, 0, m.underside_mm) for i, x in enumerate((100, 900)))
    r = analyze(Frame("F", (m,), posts=posts), [Load("bar", 50, 500)])
    assert not [c for c in r.checks if c.kind == "nut-slip"]


def test_posts_that_hold_nothing_are_refused():
    m = Member("bar", (0, 0), (1000, 0), 1000)
    with pytest.raises(SupportError, match="holds no member"):
        Frame("F", (m,), posts=(Post("p", 0, 500, 0, 1000),))
    for bad in ({"top_mm": 0}, {"nuts": 0}):
        with pytest.raises(SupportError):
            Post(**{"name": "p", "x_mm": 0, "y_mm": 0, "bottom_mm": 0, "top_mm": 900, **bad})
    with pytest.raises(SupportError):
        stand("S", ())


def test_a_stand_and_a_bracket_are_counted():
    s = stand("S", (Tier(2400, 600),))
    counted = {line.part.slug: line.quantity for line in s.parts()}
    assert counted["generic:strut-41x41-12ga-slotted"] == pytest.approx(2 * 2.4 + 0.854)
    assert counted["generic:strut-post-base"] == 2
    assert counted["generic:channel-nut-1-2"] == counted["generic:strut-bolt-1-2"] == 4
    assert [(q, mm) for q, _, mm in cut_list([s])] == [(2, 2400), (1, 854)]
    b = {line.part.slug: line.quantity for line in Bracket("B", 800, 2700, brace_mm=600).parts()}
    assert b["generic:strut-41x41-12ga-slotted"] == pytest.approx(
        0.8 + 0.6 * math.sqrt(2), abs=1e-4
    )
    assert b["generic:strut-angle-fitting"] == 2
    assert "generic:strut-angle-fitting" not in {
        line.part.slug for line in Bracket("B", 800, 2700).parts()
    }


def frames():
    return {
        "stand": stand("S", (Tier(2400, 600), Tier(2000, 450)), braced=True),
        "trapeze": trapeze("T", (Tier(3000, 600),), 4000),
        "double": trapeze("D", (Tier(3000, 600),), 4000, profile="41x41-12ga-double"),
        "grid": ceiling_grid("G", (0, 0, 2400, 2400), z_mm=2600, top_mm=3200),
        "arm": Bracket("A", 600, 2700),
        "braced arm": Bracket("B", 900, 2700, brace_mm=700, drop_mm=500),
    }


@pytest.mark.parametrize("name", frames())
def test_every_piece_is_its_true_size(name):
    what = frames()[name]
    for b in bars(what):
        pts = b.points()
        assert len(pts) == 2 * sum(len(loop) for loop in b.loops)
        if b.kind == "channel" and name != "braced arm":
            zs = [p[2] for p in pts]
            m = what if isinstance(what, Bracket) else what.member(b.name)
            assert min(zs) == pytest.approx(m.underside_mm, abs=0.01)
            assert max(zs) == pytest.approx(m.z_mm, abs=0.01)


def test_a_post_stands_beside_its_members_and_faces_them():
    parts = by_name(bars(frames()["stand"]))
    bar = [p[1] for p in parts["tier-1"].points()]
    post = [p[1] for p in parts["post-1"].points()]
    assert max(post) == pytest.approx(min(bar), abs=0.01) or min(post) == pytest.approx(
        max(bar), abs=0.01
    )


@pytest.mark.parametrize("name", frames())
def test_every_frame_has_a_closed_solid_for_each_piece(name):
    what = frames()[name]
    made = frame_elements(what, Placement(1000, 2000, 50, rotation_deg=30))
    assert made[0].ifc_class == "IfcElementAssembly"
    assert all(e.parent == made[0].key for e in made[1:])
    assert len(made) == len(bars(what)) + 1
    for e in made[1:]:
        for g in e.geometry:
            volume, edges = 0.0, set()
            for face, _ in g.faces:
                p = [g.points[i] for i in face]
                edges |= set(zip(face, face[1:] + face[:1], strict=True))
                for a, b in pairwise(p[1:]):
                    volume += sum(
                        p[0][i] * (a[i - 2] * b[i - 1] - a[i - 1] * b[i - 2]) for i in range(3)
                    )
            assert volume > 0, e.name  # its faces are turned outward
            assert edges == {(b, a) for a, b in edges}  # and every edge has a face each side


def test_a_turned_frame_lands_where_its_placement_says():
    at = Placement(1000, 2000, rotation_deg=90)
    arm = Bracket("A", 600, 2700)
    e = frame_elements(arm, at)[1]
    (ox, oy, _), (ax, ay) = e.origin, e.x_axis
    far = max(e.geometry[0].points, key=lambda p: p[0])[0]
    x, y = at.point(600, 0)
    assert (ox + far * ax, -(oy + far * ay)) == pytest.approx((x, y), abs=0.01)
    with pytest.raises(IfcModelError):
        frame_elements(arm, Placement(0, 0, mirror=True))


def test_frames_are_drawn_from_every_side():
    for what in frames().values():
        for looking in ("x", "y"):
            assert len(elevation(what, looking=looking).items) > 2
        assert len(model_view(frame_model([(what, Placement(0, 0))])).items) > 3
    s = frames()["stand"]
    r = analyze(s, [Load("tier-1", 100, 127, 727)])
    feet = {f"{f.load_kg:.0f} kg" for f in r.feet}
    for d in (plan(s, r), elevation(s, r, carried={"Tray": (-300, 2400, 300, 2500)})):
        assert feet <= {getattr(i, "text", "") for i in d.items}
    b = frames()["braced arm"]
    words = {getattr(i, "text", "") for i in
             elevation(b, analyze_bracket(b, [Load("arm", 50, 400)])).items}  # fmt: skip
    assert any(w.startswith("brace:") and w.endswith("pushed in") for w in words)
    t = frames()["trapeze"]
    hung = elevation(t, analyze(t, [Load("tier-1", 50, 400)]))
    assert sum(getattr(i, "text", "").endswith(" kg") for i in hung.items) == 2


def test_an_ifc_file_of_frames_has_one_assembly_each(tmp_path):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.write import model_to_ifc

    everything = [(f, Placement(3000 * i, 0)) for i, f in enumerate(frames().values())]
    f = model_to_ifc(frame_model(everything), issued="2027-01-01")
    f.write(str(tmp_path / "frames.ifc"))
    back = ifcopenshell.open(str(tmp_path / "frames.ifc"))
    assert len(back.by_type("IfcElementAssembly")) == len(everything)
    assert len(back.by_type("IfcMember")) == sum(len(bars(w)) for w, _ in everything)


def test_a_display_hangs_from_a_strut_as_wide_as_it_is():
    screen = display_body("D1", Image.from_diagonal(diagonal_in=55), 25, along="y")
    assert screen.depth_mm > screen.height_mm > screen.width_mm
    spot = Spot((3000, 2000), 2200, rod_mm=900)
    frame = drop("D1", screen, spot)
    assert frame.members[0].length_mm == pytest.approx(screen.depth_mm + 2 * 127)
    assert check_drops([("D1", screen, spot)]) == []
    heavy = Body("D2", screen.width_mm, screen.depth_mm, screen.height_mm, 400)
    assert check_drops([("D2", heavy, spot)])
    with pytest.raises(RuleError):
        display_body("D1", Image(1200, 700), 25, along="up")
