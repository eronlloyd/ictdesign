import doctest
from dataclasses import replace

import pytest

from ictdesign import data
from ictdesign.draw import to_svg
from ictdesign.pathways import components, detail
from ictdesign.pathways.components import MATERIALS, material_of, product
from ictdesign.pathways.detail import add_pathways, counts, pathway_plan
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
    assert material_of(product("generic:ladder-12x4")) == MATERIALS["pregalvanized-steel"]
    assert material_of(product("generic:basket-12x4")).label == "Electro-zinc plated steel wire"
    assert material_of(replace(product("generic:ladder-12x4"), material="aluminum")).label == (
        "Aluminum"
    )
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
    assert found["rung"] == sum(max(1, int(c.length_mm // pitch)) for c in segs)
    assert found["support"] == sum(c.kind == "support" for c in parts)
    assert found["waterfall"] == 1 and found["bend"] == 1
    svg = to_svg(d)
    assert "Pre-galvanized steel" in svg and "Trapeze and hanger rods" in svg
    assert d.title == "TR: pathways"
    rods = [it for it, _, _ in d.walk() if getattr(it, "style", "") == "rod"]
    assert len(rods) == 2 * found["support"]


def test_basket_mesh_and_options():
    lay = room(product_="generic:basket-12x4")
    d = pathway_plan(lay, supports=False, waterfalls=False, title="Basket")
    found = counts(d)
    assert found["support"] == 0 and found["waterfall"] == 0
    assert found["rung"] > 0  # the mesh's cross wires
    assert "Electro-zinc plated steel wire" in to_svg(d)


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
    [arc] = [
        it for it, _, _ in d.walk() if getattr(getattr(it, "meta", None), "kind", "") == "radius"
    ]
    assert arc.r == pytest.approx(304.8) and arc.sweep == pytest.approx(90)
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
    assert [p.kind for p in components.check_supports(lay)] == ["support-fitting"]
    lay.floor.keepouts.append(Keepout("Light", rect(1600, 550, 250, 150), "lighting", 2700, 2800))
    clash = [p for p in components.check_supports(lay) if p.kind == "support-clash"]
    assert len(clash) == 1
    assert clash[0].refs == ("pathway:Tray:1:support:1", "Light")
    assert "Light (lighting)" in clash[0].message
    # Only the rod in the light is ringed, plus the bend with a bare run (and the legend swatch).
    rings = [
        it for it, _, _ in pathway_plan(lay).walk() if getattr(it, "style", "") == "support-problem"
    ]
    assert len(rings) == 3
    rings = [r for r in rings if getattr(r, "meta", None) and r.meta.kind == "problem"]
    assert len(rings) == 2
    assert (round(rings[0].cx), round(rings[0].cy)) == (1712, 638)
    # Below the tray, or on the floor, it is no clash.
    lay.floor.keepouts[-1] = Keepout("Light", rect(1600, 550, 250, 150), "lighting", 1000, 2000)
    assert not [p for p in components.check_supports(lay) if p.kind == "support-clash"]


def test_support_clash_with_a_tray_above():
    lay = room()
    lay.pathways.append(Pathway("Upper", ((1500, 640), (2000, 640)), 152.4, elevation_mm=2700))
    clash = [p for p in components.check_supports(lay) if p.kind == "support-clash"]
    assert [p.refs for p in clash] == [("pathway:Tray:1:support:1", "Upper")]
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
