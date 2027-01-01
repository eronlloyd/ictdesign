import doctest
import math
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign import data
from ictdesign.draw import to_svg
from ictdesign.pathways import components, detail
from ictdesign.pathways.components import MATERIALS, material_of, product
from ictdesign.pathways.detail import add_pathways, counts, pathway_plan
from ictdesign.precision import fmt
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type


def room(carrier="", product_="generic:ladder-12x4", width=304.8, raised=False):
    lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1"), 2000, 300)
    lay.pathways.append(Pathway("Tray", ((500, 835), (5500, 835), (5500, 3500)), width,
                                elevation_mm=-300 if raised else 2400,
                                kind="underfloor" if raised else "overhead",
                                carrier=carrier, product=product_))  # fmt: skip
    if raised:
        lay.floor.structure = replace(lay.floor.structure, raised_floor_mm=600)
    return lay


def test_doctests():
    assert doctest.testmod(detail).failed == 0


def test_materials():
    assert material_of(product("generic:ladder-12x4")) == MATERIALS["aluminum"]
    assert material_of(product("generic:basket-12x4")) == MATERIALS["black-steel"]
    assert material_of(
        replace(product("generic:ladder-12x4"), material="pregalvanized-steel")
    ).label == ("Pre-galvanized steel")
    assert all(m.color.startswith("#") for m in MATERIALS.values())


def test_unknown_material_is_a_data_error(monkeypatch):
    rows = {"generic": {"products": [{"slug": "x", "carrier": "ladder", "width_in": 6,
                                      "depth_in": 4, "span_ft": 12, "source": "s",
                                      "material": "gold"}]}}  # fmt: skip
    monkeypatch.setattr(data, "load", lambda name: rows)
    components.products.cache_clear()
    try:
        with pytest.raises(data.DataError, match="unknown material"):
            components.products()
    finally:
        monkeypatch.undo()
        components.products.cache_clear()


def test_ladder_rungs_rails_supports_waterfall():
    lay = room()
    d = pathway_plan(lay)
    found = counts(d)
    parts = components.components(lay)
    segs = [c for c in parts if c.kind == "segment"]
    pitch = detail.RUNG_PITCH_MM["ladder"]
    bend = next(c for c in parts if c.kind == "bend")
    swept = int((bend.radius_mm + bend.width_mm / 2) * math.pi / 2 // pitch)  # radial rungs
    assert found["rung"] == sum(max(1, int(c.length_mm // pitch)) for c in segs) + swept
    assert found["support"] == sum(c.kind == "support" for c in parts)
    assert found["waterfall"] == 1 and found["bend"] == 1
    svg = to_svg(d)
    assert "Aluminum" in svg and "Trapeze and hanger rods" in svg
    assert d.title == "TR: pathways"
    rods = [it for it, _, _ in d.walk() if getattr(it, "style", "") == "rod"]
    assert len(rods) == 2 * found["support"]


def test_basket_mesh_and_options():
    lay = room(product_="generic:basket-12x4")
    d = pathway_plan(lay, supports=False, waterfalls=False, title="Basket")
    found = counts(d)
    assert found["support"] == 0 and found["waterfall"] == 0
    assert found["rung"] > 0  # the mesh's cross wires
    assert "Black powder-coated steel" in to_svg(d)


def test_stands_under_a_raised_floor():
    d = pathway_plan(room(raised=True))
    stands = [it for it, _, _ in d.walk() if getattr(it, "style", "") == "stand"]
    assert stands and counts(d)["waterfall"] == 0  # no waterfalls under the floor


@pytest.mark.parametrize("carrier", ["solid", "wireway", "conduit", "jhook", "runway"])
def test_other_carriers_draw(carrier):
    d = pathway_plan(room(carrier=carrier, product_=""))
    assert d.bounds() is not None


def test_add_to_own_drawing_without_legend():
    lay = room()
    d = add_pathways(floor_plan(lay), lay, legend=False)
    assert "Pathway materials" not in to_svg(d)


def test_bend_radius_drawn_and_kits():
    lay = room()
    d = pathway_plan(lay)
    [bend] = [
        it for it, _, _ in d.walk() if getattr(getattr(it, "meta", None), "kind", "") == "bend"
    ]
    assert "305 mm inside radius" in bend.title
    xs = [x for x, _ in bend.points]
    assert max(xs) - min(xs) == pytest.approx(457.2 + 152.4, abs=1)  # reach, then the outer sweep
    square = pathway_plan(room(product_="generic:runway-12"))
    assert counts(square)["radius"] == 0  # a square junction until a kit is fitted
    kitted = pathway_plan(room(product_="generic:runway-12"), radius_kits={"Tray": 300})
    assert counts(kitted)["radius"] == 1 and "Bend radius kit" in to_svg(kitted)


def test_fitting_radius():
    from ictdesign.pathways.components import fitting_radius

    assert fitting_radius("ladder")[0] == pytest.approx(304.8)
    assert fitting_radius("runway")[0] == 0.0
    assert fitting_radius("basket") == (None, "")
    assert fitting_radius("waterfall")[0] == pytest.approx(101.6)
    own = replace(product("generic:ladder-12x4"), radius_mm=609.6)
    assert fitting_radius("ladder", own) == (609.6, "the product generic:ladder-12x4")


def test_inside():
    from ictdesign.geometry.plan import inside

    sq = rect(0, 0, 100, 100)
    assert inside((50, 50), sq)
    assert not inside((150, 50), sq)
    assert not inside((50, -1), sq)


def test_rods_straddle_the_tray():
    lay = room()
    sup = next(c for c in components.components(lay) if c.kind == "support")
    (x1, y1), (x2, y2) = components.rods(sup)
    half = 304.8 / 2 + components.TRAPEZE_OVERHANG_MM - components.ROD_INSET_MM
    assert x1 == x2 == sup.points[0][0]
    assert sorted((y1, y2)) == pytest.approx([835 - half, 835 + half], abs=0.1)


def test_support_clash_with_an_overhead_keepout():
    lay = room()
    assert components.check_supports(lay) == []  # a support within 2 ft of the bend each side
    lay.floor.keepouts.append(Keepout("Light", rect(2700, 500, 150, 150), "lighting", 2700, 2800))
    clash = [p for p in components.check_supports(lay) if p.kind == "support-clash"]
    assert len(clash) == 1
    assert clash[0].refs == ("pathway:Tray:1:support:2", "Light")
    assert "Light (lighting)" in clash[0].message
    # Only the rod in the light is ringed (and the legend swatch).
    rings = [
        it for it, _, _ in pathway_plan(lay).walk() if getattr(it, "style", "") == "support-problem"
    ]
    assert len(rings) == 2
    rings = [r for r in rings if getattr(r, "meta", None) and r.meta.kind == "problem"]
    assert len(rings) == 1
    assert (round(rings[0].cx), round(rings[0].cy)) == (2771, 586)
    # Below the tray, or on the floor, it is no clash.
    lay.floor.keepouts[-1] = Keepout("Light", rect(2700, 500, 150, 150), "lighting", 1000, 2000)
    assert not [p for p in components.check_supports(lay) if p.kind == "support-clash"]


def test_support_clash_with_a_tray_above():
    lay = room()
    lay.pathways.append(Pathway("Upper", ((2600, 640), (3000, 640)), 152.4, elevation_mm=2700))
    clash = [p for p in components.check_supports(lay) if p.kind == "support-clash"]
    assert [p.refs for p in clash] == [("pathway:Tray:1:support:2", "Upper")]
    assert "multi-tier trapeze" in clash[0].message
    # Lower it below Tray and the clash turns over: Tray's rods are clear, Upper's run through.
    lay.pathways[-1] = replace(lay.pathways[-1], elevation_mm=2000)
    clash = [p for p in components.check_supports(lay) if p.kind == "support-clash"]
    assert [p.refs[1] for p in clash] == ["Tray"]
    assert all(p.refs[0].startswith("pathway:Upper:") for p in clash)


def test_problems_off_draws_no_rings():
    d = pathway_plan(room(), problems=False)
    assert "problem" not in dict(counts(d))
    assert "support-problem" not in to_svg(d)


def test_sweep_radius_order():
    w = Pathway("A", ((0, 0), (1000, 0)), 304.8)
    assert components.sweep_radius(w) == (304.8, components.fitting_radius("ladder")[1])
    assert components.sweep_radius(replace(w, product="generic:ladder-12x4"))[0] == 304.8
    assert components.sweep_radius(replace(w, carrier="runway"))[0] == 0.0  # square
    assert components.sweep_radius(replace(w, carrier="basket")) == (
        152.4,
        components.BEND_MULTIPLIER_SOURCE,
    )
    assert components.sweep_radius(replace(w, carrier="conduit"))[0] == 0.0
    assert components.sweep_radius(replace(w, bend_radius_mm=450.0))[0] == 450.0


def test_sections_and_runs():
    lay = room()
    lay.pathways[0] = replace(lay.pathways[0], section_mm=1000.0)
    parts = components.components(lay)
    segs = [c for c in parts if c.kind == "segment" and c.pathway == "Tray"]
    first = [c for c in segs if c.key.startswith("pathway:Tray:1:")]
    assert [c.key for c in first][:2] == ["pathway:Tray:1:s1", "pathway:Tray:1:s2"]
    assert all(c.length_mm == pytest.approx(1000) for c in first[:-1])
    assert first[-1].length_mm < 1000
    assert sum(c.length_mm for c in first) == pytest.approx(5500 - 457.2 - 500)
    # Supports follow the whole run, keyed by it, not by section.
    assert {c.key.rsplit(":support:", 1)[0] for c in parts if c.kind == "support"} == {
        "pathway:Tray:1",
        "pathway:Tray:2",
    }
    joined = [c for c in components.runs(parts) if c.kind == "segment"]
    assert [c.key for c in joined] == ["pathway:Tray:1", "pathway:Tray:2"]
    assert joined[0].length_mm == pytest.approx(5500 - 457.2 - 500)
    assert counts(pathway_plan(lay))["splice"] == len(segs) - 2
    no_cut = replace(lay.pathways[0], carrier="conduit", product="conduit:emt-27")
    assert components.section_length(no_cut)[0] == 1000  # the pathway's own, as for the tray
    plain = replace(no_cut, product="", section_mm=None)
    assert components.section_length(plain) == (None, "")


def test_tee_and_cross_sweep_their_inside_corners():
    lay = Layout(Floor("TR", rect(0, 0, 8000, 6000), ceiling_mm=3000))
    lay.pathways.append(Pathway("Main", ((500, 1000), (7500, 1000)), 609.6, 2400))
    lay.pathways.append(Pathway("Branch", ((3000, 1000), (3000, 5000)), 304.8, 2400))
    lay.pathways.append(Pathway("Cross", ((6000, 200), (6000, 3000)), 304.8, 2400))
    parts = components.components(lay)
    tee = next(c for c in parts if c.kind == "tee")
    cross = next(c for c in parts if c.kind == "cross")
    assert tee.reach_mm == pytest.approx(304.8 + 304.8)
    assert sorted(tee.arm_widths_mm) == [304.8, 609.6, 609.6]
    _, edges = components.fitting_outline(tee)
    assert len(edges) == 3  # two swept corners and the straight far side
    assert sum(len(e) == 2 for e in edges) == 1
    assert len(components.fitting_outline(cross)[1]) == 4
    # The branch's mouth is the branch's own width.
    south = next(e for e in edges if len(e) > 2 and max(y for _, y in e) > 1500)
    assert min(abs(x - 3000) for x, _ in south) == pytest.approx(152.4, abs=0.1)


def test_check_fittings_finds_runs_too_short():
    lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    lay.pathways.append(Pathway("Z", ((500, 500), (3000, 500), (3000, 1000), (5000, 1000)),
                                304.8, 2400))  # fmt: skip
    [p] = components.check_fittings(lay)
    assert p.kind == "fitting-overlap" and p.refs == ("pathway:Z:2", "Z")
    assert "500 mm long but its fittings take 914.4 mm" in p.message
    lay.pathways[0] = replace(lay.pathways[0], bend_radius_mm=50.0)
    assert components.check_fittings(lay) == []


def test_revit_look():
    lay = room()
    d = pathway_plan(lay, look="revit")
    svg = to_svg(d)
    assert "Cable tray types" in svg and "Ladder" in svg and "Pathway materials" not in svg
    assert d.styles["rail-aluminum"].stroke == detail.REVIT_LINE
    with pytest.raises(components.ComponentError, match="look must be one of"):
        pathway_plan(lay, look="cad")


def test_fit_bends_raises_only_where_cables_need_it():
    from ictdesign.cabling.cables import CableLine
    from ictdesign.pathways.routing import Cable, fit_bends

    lay = room()
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R2"), 5000, 2600,
              facing="west")  # fmt: skip
    thin = CableLine.of("cat6a", 24)
    assert fit_bends(lay, [Cable("C", "R1", "R2", thin)]).pathways == lay.pathways
    fat = CableLine("Feeder", 50.0, 1, 2.0, 2700, "fiber-osp")
    fitted = fit_bends(lay, [Cable("F", "R1", "R2", fat)])
    assert fitted.pathways[0].bend_radius_mm == pytest.approx(500)
    bend = next(c for c in components.components(fitted) if c.kind == "bend")
    assert bend.radius_mm == pytest.approx(500)


def _levels(carrier="ladder", lower_mm=2000.0):
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    lay = Layout(Floor("TR", rect(0, 0, 6000, 3000), ceiling_mm=3500))
    lay.pathways += [
        Pathway("Upper", ((500, 1000), (3000, 1000)), 304.8, 3000, carrier=carrier),
        Pathway("Lower", ((3000, 1000), (5500, 1000)), 304.8, lower_mm, carrier=carrier),
    ]
    return lay


def test_a_change_of_level_gets_vertical_bends_and_a_riser():
    from ictdesign.pathways.components import components, fitting_kinds

    parts = {c.key: c for c in components(_levels())}
    top = parts["fitting:Lower:v0+Upper:v1:top"]
    bottom = parts["fitting:Lower:v0+Upper:v1:bottom"]
    riser = parts["riser:Lower:v0+Upper:v1"]
    assert (top.kind, top.vertical, bottom.kind, bottom.vertical) == (
        "vertical-outside-bend", "down", "vertical-inside-bend", "up")  # fmt: skip
    assert top.arms == ((-1.0, 0.0),) and bottom.arms == ((1.0, 0.0),)
    reach = top.radius_mm + top.depth_mm / 2
    assert top.reach_mm == pytest.approx(reach)
    # the level runs stop where the sweeps begin, and the riser fills the height between
    assert parts["pathway:Upper:1"].points[1][0] == pytest.approx(3000 - reach)
    assert parts["pathway:Lower:1"].points[0][0] == pytest.approx(3000 + reach)
    assert riser.length_mm == pytest.approx(1000 - 2 * reach)
    assert {c.kind for c in parts.values()} - {"segment", "support"} <= set(fitting_kinds())


def test_a_drop_onto_a_run_is_a_vertical_tee():
    from ictdesign.pathways.components import components
    from ictdesign.spaces.floor import Pathway

    lay = _levels()
    lay.pathways.append(Pathway("Branch", ((1500, 2500), (1500, 1000)), 304.8, 1500))
    parts = {c.key: c for c in components(lay)}
    tee = parts["fitting:Branch:v1+Upper:r1:top"]
    assert tee.kind == "vertical-tee" and tee.vertical == "down" and len(tee.arms) == 2
    assert "pathway:Upper:1:1" in parts and "pathway:Upper:1:2" in parts


def test_levels_too_close_for_the_bends_are_flagged():
    from ictdesign.pathways.components import check_fittings, components

    lay = _levels(lower_mm=2950)
    assert not any(c.kind == "riser" for c in components(lay))
    probs = check_fittings(lay)
    assert [p.refs[0] for p in probs] == ["riser:Lower:v0+Upper:v1"]


@pytest.mark.parametrize(("lower", "angle"), [(2500, 60), (2700, 45), (2850, 30)])
def test_levels_too_close_for_square_bends_get_an_offset(lower, angle):
    from ictdesign.pathways.components import check_fittings, components

    lay = _levels(lower_mm=lower)
    assert check_fittings(lay) == []
    parts = {c.key: c for c in components(lay)}
    top = parts["fitting:Lower:v0+Upper:v1:top"]
    bottom = parts["fitting:Lower:v0+Upper:v1:bottom"]
    riser = parts["riser:Lower:v0+Upper:v1"]
    assert top.angle_deg == bottom.angle_deg == riser.angle_deg == angle
    # the riser slopes at that angle, down from the upper bend and away from its run
    (x0, _, z0), (x1, _, z1) = riser.points
    assert x0 > 3000 > x1 and z0 < z1
    assert math.degrees(math.atan2(z1 - z0, x0 - x1)) == pytest.approx(angle, abs=0.05)
    # each level run stops where its bend begins, and the whole change is centered
    assert parts["pathway:Upper:1"].points[1][0] == pytest.approx(
        top.points[0][0] - top.reach_mm, abs=0.2)  # fmt: skip
    assert top.points[0][0] + bottom.points[0][0] == pytest.approx(6000)


def test_an_offset_by_hand():
    from ictdesign.pathways.components import components, vertical_outline

    # 12 in inside radius on a 100 mm deep tray: 354.8 mm to the centerline. At 45 degrees each
    # bend reaches 354.8 x tan(22.5) = 147.0 mm and the two take 2 x 354.8 x (1 - cos 45) =
    # 207.8 mm of the 300 mm, leaving (300 - 207.8) / sin 45 = 130.3 mm of straight slope.
    parts = {c.key: c for c in components(_levels(lower_mm=2700))}
    top = parts["fitting:Lower:v0+Upper:v1:top"]
    assert top.reach_mm == pytest.approx(147.0, abs=0.1)
    assert parts["riser:Lower:v0+Upper:v1"].length_mm == pytest.approx(130.3, abs=0.2)
    for key in ("top", "bottom"):  # the side view ends square to the slope, at the mouth
        c = parts[f"fitting:Lower:v0+Upper:v1:{key}"]
        ring = vertical_outline(c)[0]
        n = len(ring) // 2
        mid = [(a + b) / 2 for a, b in zip(ring[n - 1], ring[n], strict=True)]
        (x, _, z), (mx, _, mz) = c.points[0], c.mouth
        assert mid == pytest.approx([(mx - x) * c.arms[0][0], mz - z], abs=0.2)


def test_a_tall_riser_is_supported_along_its_height():
    from ictdesign.pathways.components import check_supports, components
    from ictdesign.spaces.floor import Floor, Layout, rect

    assert not [c for c in components(_levels()) if ":support:" in c.key and "riser" in c.key]
    lay = Layout(Floor("Atrium", rect(0, 0, 6000, 3000), ceiling_mm=11000))
    lay.pathways += [replace(w, elevation_mm=z) for w, z in
                     zip(_levels().pathways, (10000, 2000), strict=True)]  # fmt: skip
    parts = components(lay)
    riser = next(c for c in parts if c.kind == "riser")
    held = [c for c in parts if c.key.startswith("riser:") and c.kind == "support"]
    span = riser.product.span_m * 1000
    assert len(held) == math.ceil(riser.length_mm / span) - 1 > 0
    heights = [riser.points[0][2], *(c.points[1][2] for c in held), riser.points[1][2]]
    assert max(b - a for a, b in pairwise(heights)) <= span
    assert {c.points[0][2] for c in held} == {11000}
    assert not [p for p in check_supports(lay) if "riser" in p.message]


def test_only_runs_in_line_get_an_offset():
    from ictdesign.pathways.components import check_fittings, components
    from ictdesign.spaces.floor import Pathway

    lay = _levels(lower_mm=2700)
    lay.pathways[1] = Pathway("Lower", ((3000, 1000), (3000, 2800)), 304.8, 2700)
    assert {c.angle_deg for c in components(lay) if c.vertical} == {90.0}
    assert [p.kind for p in check_fittings(lay)] == ["fitting-overlap"]


def test_an_offset_is_routed_drawn_and_written():
    from ictdesign.cabling.cables import CableLine
    from ictdesign.ifc.model import ifc_model
    from ictdesign.pathways.assemblies import bom
    from ictdesign.pathways.detail import counts, pathway_plan
    from ictdesign.pathways.routing import Cable, route_cables
    from ictdesign.routing import build
    from ictdesign.spaces.racks import Rack, rack_type

    lay = _levels(lower_mm=2700)
    c = counts(pathway_plan(lay))
    assert (c["riser"], c["vertical-outside-bend"], c["vertical-inside-bend"]) == (1, 1, 1)
    pieces = {r[2] for r in bom(lay)}
    assert {"pathway:Upper-vertical-outside-bend-45",
            "pathway:Lower-vertical-inside-bend-45"} <= pieces  # fmt: skip
    base = "fitting:Lower:v0+Upper:v1"
    m = ifc_model(lay)
    joined = {frozenset(k.rsplit(":port:", 1)[0] for k in pair) for pair in m.connections}
    riser = "riser:Lower:v0+Upper:v1"
    for end in (f"{base}:top", f"{base}:bottom"):
        assert frozenset({end, riser}) in joined
    turns = {e.key: e.turn_deg for e in build(lay).edges if e.plane == "vertical"}
    assert turns == {f"{base}:top": 45, f"{base}:bottom": 45}
    cab = rack_type("generic-cabinet-42u-600x1070")
    lay.place(Rack(cab, name="A"), 1000, 465)
    lay.place(Rack(cab, name="B"), 4500, 465)
    osp = CableLine("Feeder", 40.0, 1, 1.5, 2700, "fiber-osp")
    assert route_cables(lay, [Cable("Feed", "A", "B", osp)]).cables[0].bends == (
        f"{base}:top", f"{base}:bottom")  # fmt: skip


def test_vertical_pieces_in_plan_and_routes():
    from ictdesign.cabling.cables import CableLine
    from ictdesign.pathways.detail import counts, pathway_plan
    from ictdesign.pathways.routing import Cable, route_cables
    from ictdesign.spaces.racks import Rack, rack_type

    lay = _levels()
    c = counts(pathway_plan(lay))
    assert (c["riser"], c["vertical-outside-bend"], c["vertical-inside-bend"]) == (1, 1, 1)
    cab = rack_type("generic-cabinet-42u-600x1070")
    lay.place(Rack(cab, name="A"), 1000, 465)
    lay.place(Rack(cab, name="B"), 4500, 465)
    osp = CableLine("Feeder", 40.0, 1, 1.5, 2700, "fiber-osp")
    rc = route_cables(lay, [Cable("Feed", "A", "B", osp)]).cables[0]
    assert rc.bends == ("fitting:Lower:v0+Upper:v1:top", "fitting:Lower:v0+Upper:v1:bottom")


def test_vertical_pieces_in_ifc():
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.model import ifc_model

    m = ifc_model(_levels("solid"))
    by_key = {e.key: e for e in m.elements}
    top = by_key["fitting:Lower:v0+Upper:v1:top"]
    riser = by_key["riser:Lower:v0+Upper:v1"]
    assert (top.predefined, top.object_type) == ("BEND", "VERTICALOUTSIDE")
    assert riser.ifc_class == "IfcCableCarrierSegment" and len(top.ports) == 2
    joined = {frozenset(k.rsplit(":port:", 1)[0] for k in pair) for pair in m.connections}
    assert frozenset({top.key, riser.key}) in joined


def test_supports_at_both_ends_and_near_every_splice():
    from ictdesign.pathways.components import along, components, support_rules

    lay = room()
    parts = components(lay)
    run = next(c for c in parts if c.key == "pathway:Tray:1:s1")
    a = (500, 835)
    at = sorted(along(a, (5500, 835), c.points[0][:2]) for c in parts
                if c.key.startswith("pathway:Tray:1:support"))  # fmt: skip
    assert at[0] <= 609.6  # the free end at the start: within 2 ft
    span = run.product.span_m * 1000
    assert all(q - p <= span for p, q in pairwise(at))
    quarter = span * support_rules()["splice"]["fraction_of_span"]
    splice = run.points[1][0] - a[0]
    assert min(abs(splice - t) for t in at) <= quarter
    assert components.__module__  # the rules come from data, each with its source
    assert all(r["source"] for r in support_rules().values())


def test_check_supports_finds_gaps_free_ends_and_splices():
    lay = room()
    parts = components.components(lay)
    assert components.check_supports(lay, parts) == []
    kept = [c for c in parts if c.key != "pathway:Tray:1:support:1"]  # the free end's
    kinds = {p.kind for p in components.check_supports(lay, kept)}
    assert "support-end" in kinds
    gap = [c for c in parts if c.key != "pathway:Tray:1:support:2"]  # 3.9 m apart
    assert "support-span" in {p.kind for p in components.check_supports(lay, gap)}
    long = Layout(Floor("Hall", rect(0, 0, 12000, 4000), ceiling_mm=3000))
    long.pathways.append(Pathway("Run", ((500, 800), (11500, 800)), 304.8, elevation_mm=2400,
                                 product="generic:ladder-12x4"))  # fmt: skip
    parts = components.components(long)
    assert components.check_supports(long, parts) == []
    splice = next(c.points[0][0] for c in parts if c.key == "pathway:Run:1:s2")
    near = min((c for c in parts if c.kind == "support"),
               key=lambda c: abs(c.points[0][0] - splice))  # fmt: skip
    moved = [replace(c, points=tuple((splice + 1200, y, z) for _, y, z in c.points))
             if c is near else c for c in parts]  # fmt: skip
    kinds = {p.kind for p in components.check_supports(long, moved)}
    assert "support-splice" in kinds


def test_waterfalls_drop_at_the_cabinet_front():
    lay = room()  # R1 faces south, its face at y = 1370; the tray runs over its middle
    half, lip = product("generic:ladder-12x4").outer_mm / 2, components.WATERFALL_LIP_MM
    (problem,) = components.check_waterfalls(lay)
    assert problem.kind == "waterfall-front"
    assert f"lip is {fmt(535 - half - lip, 'mm')} behind the front of R1" in problem.message
    assert "forward" in problem.message
    for y, ok in ((1370 - half - lip, True), (1370 - half, False)):  # lip on the face, or past
        lay = room()
        lay.pathways[0] = replace(lay.pathways[0], points=((500, y), (5500, y), (5500, 3500)))
        parts = components.components(lay)
        found = components.check_waterfalls(lay, parts)
        assert (found == []) is ok
        assert [c.arms for c in parts if c.kind == "waterfall"] == [((0.0, 1.0),)]  # its front
        if not ok:
            assert f"{lip:.0f} mm in front of" in found[0].message and "back" in found[0].message


def test_supports_step_off_waterfalls():
    lay = room()
    lay.racks.clear()
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1"), 2471, 300)
    parts = components.components(lay)
    (fall,) = [c for c in parts if c.kind == "waterfall"]
    x = fall.points[0][0]  # 2771, where the second support would hang
    sup = next(c for c in parts if c.key == "pathway:Tray:1:support:2")
    clear = fall.width_mm / 2 + components.ROD_CLEARANCE_MM
    assert abs(abs(sup.points[0][0] - x) - clear) < 1
    assert components.check_supports(lay, parts) == []
    back = [replace(c, points=tuple((x, y, z) for _, y, z in c.points)) if c is sup else c
            for c in parts]  # fmt: skip
    (clash,) = components.check_supports(lay, back)
    assert clash.kind == "support-clash" and fall.key in clash.refs


def test_a_tray_that_ends_at_a_cabinet_drops_off_its_end():
    lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    lip = components.WATERFALL_LIP_MM
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="MDA"), 4000, 1700,
              facing="west")  # front at x = 4000, centered on y = 2000  # fmt: skip
    lay.pathways.append(Pathway("Feed", ((500, 2000), (4000 - lip, 2000)), 304.8,
                                elevation_mm=2400, product="generic:ladder-12x4"))  # fmt: skip
    parts = components.components(lay)
    (fall,) = [c for c in parts if c.kind == "waterfall"]
    assert fall.arms == ((1.0, 0.0),) and fall.points[0][:2] == (4000 - lip, 2000)
    assert fall.width_mm == product("generic:ladder-12x4").outer_mm  # across the whole end
    assert components.check_waterfalls(lay, parts) == []
    lay.pathways[0] = replace(lay.pathways[0], points=((500, 2100), (3800, 2100)))
    found = [p.message for p in components.check_waterfalls(lay)]
    assert any("extend the tray 100 mm" in m for m in found)
    assert any("100 mm off the tray's centerline" in m for m in found)


def test_a_reducer_no_one_asked_for_is_a_warning():
    from ictdesign.conventions import Override, apply
    from ictdesign.pathways.components import check_widths
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    def hall(*trays):
        lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
        lay.pathways += [Pathway(n, pts, w) for n, pts, w in trays]
        return lay

    main = ("Main", ((1000, 1000), (1000, 8000)), 600)
    turn = hall(main, ("Row", ((1000, 1000), (8000, 1000)), 300))
    (p,) = check_widths(turn)
    assert (p.kind, p.warning, p.refs[1:]) == ("tray-reducer", True, ("Main", "Row"))
    assert "from 600 to 300 mm" in p.message
    in_line = hall(("Main", ((1000, 1000), (4000, 1000)), 600),
                   ("Row", ((4000, 1000), (8000, 1000)), 300))  # fmt: skip
    assert len(check_widths(in_line)) == 1
    assert not check_widths(hall(main, ("Row", ((1000, 4000), (8000, 4000)), 300)))  # a tee
    assert not check_widths(hall(main, ("Row", ((1000, 1000), (8000, 1000)), 600)))
    asked = Override("one-tray-width", "The owner's standard row tray is 12 in")
    assert not apply([p], overrides=[asked]).problems


def _ends(*trays, **over):
    from ictdesign.pathways.components import check_ends
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
    lay.pathways += [Pathway(n, pts, w, **over.get(n, {})) for n, pts, w in trays]
    return check_ends(lay)


_MAIN = ("Main", ((1000, 1000), (1000, 8000)), 600)


def test_a_tray_drawn_to_anothers_side_does_not_join_it():
    (p,) = _ends(_MAIN, ("Row", ((1300, 4000), (8000, 4000)), 300))
    assert (p.kind, p.warning, p.refs) == ("tray-near-miss", True, ("Row:v0", "Row", "Main"))
    assert "300 mm short of Main's centerline" in p.message
    assert "bring Row to (1000, 4000)" in p.message
    assert p.at_mm[:2] == (1300, 4000)
    assert not _ends(_MAIN, ("Row", ((1000, 4000), (8000, 4000)), 300))  # it joins
    assert len(_ends(_MAIN, ("Row", ((1450, 4000), (8000, 4000)), 300))) == 1  # a width away
    assert not _ends(_MAIN, ("Row", ((1500, 4000), (8000, 4000)), 300))  # clear of it


def test_a_gap_at_a_corner_or_in_line_is_one_near_miss():
    (p,) = _ends(_MAIN, ("Row", ((1300, 900), (8000, 900)), 300))
    assert "bring Main and Row to (1000, 900)" in p.message
    (p,) = _ends(("A", ((1000, 1000), (4000, 1000)), 300), ("B", ((4100, 1000), (8000, 1000)), 300))
    assert "A stops 100 mm short of B's end" in p.message
    beside = ("B", ((1000, 1320), (4000, 1320)), 300)
    assert not _ends(("A", ((1000, 1000), (4000, 1000)), 300), beside)


def test_other_levels_services_and_carriers_are_not_near_misses():
    row = ("Row", ((1300, 4000), (8000, 4000)), 300)
    assert not _ends(_MAIN, row, Row={"elevation_mm": 3200})
    assert not _ends(_MAIN, row, Row={"service": "power"})
    assert not _ends(_MAIN, row, Row={"carrier": "conduit"})
    assert len(_ends(_MAIN, row, Row={"service": "shared"})) == 1
