import doctest
from dataclasses import replace

import pytest

from ictdesign import data
from ictdesign.draw import to_svg
from ictdesign.pathways import components, detail
from ictdesign.pathways.components import MATERIALS, material_of, product
from ictdesign.pathways.detail import add_pathways, counts, pathway_plan
from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect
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
