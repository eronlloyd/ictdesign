"""spaces.rack_equipment and spaces.fitted_racks: the parts, their drawings, and racks of them."""

import json
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.data import rows
from ictdesign.draw import Rect, to_svg
from ictdesign.draw.parts import leaf_shapes
from ictdesign.spaces.fitted_racks import (
    RACK_VIEWS,
    FittedRack,
    Placed,
    fitted_elevation,
    fitted_isometric,
    fitted_rack,
    fitted_racks,
    fitted_solids,
    fitted_to_netbox,
    fitted_view,
    fitted_views,
)
from ictdesign.spaces.rack_equipment import (
    VIEWS,
    equipment,
    equipment_items,
    equipment_view,
    equipment_views,
)
from ictdesign.spaces.rack_products import rack_product
from ictdesign.spaces.racks import RackError
from ictdesign.spaces.solids import corners

SIZED = [s for s, e in equipment_items().items() if "width_mm" not in e.missing()]


def _kinds(problems):
    return [(p.kind, p.severity) for p in problems]


def test_rows_refer_to_each_other():
    items = {r["slug"] for r in rows("rack_equipment", "item")}
    for h in rows("rack_equipment", "holds"):
        assert {h["item"], h["module"]} <= items
    assert all(c["item"] in items for c in rows("rack_equipment", "connection"))
    racks = {r["slug"] for r in rows("fitted_racks", "rack")}
    assert all(p["rack"] in racks and p["item"] in items for p in rows("fitted_racks", "place"))
    assert all(o["rack"] in racks for o in rows("fitted_racks", "option"))


@pytest.mark.parametrize("slug", [s for s, e in equipment_items().items() if e.holds])
def test_modules_fit_in_what_holds_them(slug):
    e = equipment(slug)
    width, height, depth = e.size_mm()
    assert sum(m.size_mm()[0] * n for m, n in e.holds) <= width
    for m, _ in e.holds:
        assert m.size_mm()[1] <= height and m.size_mm()[2] <= depth


@pytest.mark.parametrize("slug", SIZED)
def test_every_part_with_a_size_draws(slug):
    e = equipment(slug)
    svg = to_svg(equipment_views(e))
    assert f">{e.width_mm:g}<" in svg and f">{e.depth_mm:g}<" in svg


def test_a_part_with_no_size_says_so():
    with pytest.raises(RackError, match="no published size"):
        equipment_views(equipment("uqd-04"))
    assert "width_mm" in equipment("uqd-04").missing()


def test_unknown_names_are_refused():
    with pytest.raises(RackError, match="No rack equipment"):
        equipment("toaster")
    with pytest.raises(RackError, match="of kind"):
        equipment_items("toaster")
    with pytest.raises(RackError, match="No fitted rack"):
        fitted_rack("toaster")


def test_published_example_adds_up():
    # OCP MGX 1.2, table 5: 490.72 kW; 5,007 A below and above the trays, 0 A at the balance
    # point, and 99 A at RU 26.
    rack = fitted_rack("mgx-1.2-example")
    assert rack.load_w() == 18 * 25000 + 9 * 4500 + 2 * 110 == 490720
    amps = rack.busbar_current_a()
    # At RU 37 the document's 5,007 A leaves out the 4 A that goes up to the two switches.
    assert [round(amps[u - 1]) for u in (8, 9, 37)] == [5007, 5007, 5003]
    assert round(amps[25]) == 99
    assert amps[-1] == 0
    assert _kinds(rack.check()) == [("busbar", "error"), ("power", "warning"),
                                    ("weight", "warning"), ("weight", "warning")]  # fmt: skip


def test_bill_of_materials_counts_modules_and_racks():
    rack = FittedRack(rack_product("orv3"), (Placed(3, equipment("power-shelf-72kw")),
                                             Placed(4, equipment("power-shelf-72kw"))))  # fmt: skip
    counts = {slug: q for q, _, slug, _, _ in rack.bom(racks=10)}
    assert counts["generic:power-shelf-72kw"] == 20
    assert counts["generic:psu-12kw"] == 120
    assert counts["generic:orv3-caster"] == 40
    assert rack.connections() == {"ac-power": 4, "busbar": 2}


def test_checks_find_what_does_not_fit():
    orv3, shelf = rack_product("orv3"), equipment("power-shelf-72kw")
    chassis = equipment("chassis-2ou")

    def check(*placed, product=orv3, **kw):
        return _kinds(FittedRack(product, placed, **kw).check())

    ok = Placed(1, chassis, load_w=1000, weight_kg=50)
    assert check(ok) == []
    assert ("overlap", "error") in check(ok, Placed(2, chassis, 1000, 50))
    assert ("position", "error") in check(Placed(44, chassis, 1000, 50))
    assert ("position", "error") in check(Placed(1, equipment("cdu-2mw")))
    assert ("width", "error") in check(ok, product=rack_product("mgx"))
    # A two-post rack is open at the rear, so depth is no limit there.
    assert "depth" not in {k for k, _ in check(ok, product=rack_product("two-post-45u"))}
    long = Placed(1, replace(chassis, depth_mm=2000), 1000, 50)
    assert ("depth", "error") in check(long)
    heavy_load = Placed(1, chassis, load_w=61000, weight_kg=50)
    assert ("power", "error") in check(heavy_load, Placed(3, shelf, weight_kg=40))
    assert ("power", "warning") in check(Placed(1, chassis, weight_kg=50))


def test_a_one_ou_shelf_takes_two_rack_units():
    shelf = Placed(1, equipment("power-shelf-72kw"))
    in_ou, in_ru = (FittedRack(rack_product("orv3"), (shelf,), unit=u) for u in ("OU", "RU"))
    assert (len(in_ou.units(shelf)), len(in_ru.units(shelf))) == (1, 2)


def test_bad_racks_are_refused():
    with pytest.raises(RackError, match="whole unit"):
        FittedRack(rack_product("orv3"), (Placed(1.5, equipment("chassis-1ou")),))
    with pytest.raises(RackError, match="voltage"):
        FittedRack(rack_product("orv3"), busbar_v=0)


@pytest.mark.parametrize("slug", list(fitted_racks()))
def test_drawings_hold_every_piece(slug):
    rack = fitted_rack(slug)
    front = fitted_elevation(rack)
    names = [i.title for i, _ in leaf_shapes(front.items) if isinstance(i, Rect)]
    assert sum(names.count(n) for n in {p.item.name for p in rack.placed}) == len(rack.placed)
    assert "isometric" in to_svg(fitted_isometric(rack))


def test_solids_stay_inside_the_frame_and_apart():
    rack = fitted_rack("mgx-1.2-example")
    frame, *gear = fitted_solids(rack)
    low, high = min(corners(frame)), max(corners(frame))
    for g in gear:
        assert all(a <= v <= b for c in corners(g) for v, a, b in zip(c, low, high, strict=True))
    tops = [(g.origin[2], g.origin[2] + g.size[2]) for g in gear]
    assert all(a[1] <= b[0] + 1e-6 for a, b in pairwise(tops))
    assert len({s.key for s in (frame, *gear)}) == len(rack.placed) + 1
    json.dumps([s.size for s in gear])


@pytest.mark.parametrize("view", VIEWS)
def test_each_view_of_a_part_draws(view):
    for slug in ("power-shelf-72kw", "mgx-compute-tray", "cdu-2mw"):
        assert to_svg(equipment_view(equipment(slug), view)).startswith("<svg")


@pytest.mark.parametrize("view", RACK_VIEWS)
def test_each_view_of_a_rack_draws(view):
    assert to_svg(fitted_view(fitted_rack("mgx-1.2-example"), view)).startswith("<svg")


def test_the_sheet_of_views_names_them_all():
    svg = to_svg(fitted_views(fitted_rack("mgx-1.2-example")))
    for name in ("PLAN", "FRONT", "REAR", "LEFT SIDE", "RIGHT SIDE"):
        assert f">{name}<" in svg


def test_unknown_views_are_refused():
    with pytest.raises(RackError):
        equipment_view(equipment("cdu-2mw"), "inside")
    with pytest.raises(RackError):
        fitted_view(fitted_rack("mgx-1.2-example"), "inside")


def test_netbox_objects_refer_to_each_other():
    rack = FittedRack(
        rack_product("orv3"),
        (Placed(1, equipment("chassis-2ou"), 4500, 60), Placed(3, equipment("power-shelf-72kw"))),
    )
    data = fitted_to_netbox(rack, "R1", "hq")
    types = {t["slug"]: t for t in data["device_types"]}
    bays = {(b["device_type"], b["name"]) for b in data["module_bay_templates"]}
    of = {d["name"]: d["device_type"] for d in data["devices"]}
    models = {m["model"] for m in data["module_types"]}
    assert data["racks"][0]["rack_type"] == data["rack_types"][0]["slug"]
    assert data["rack_types"][0]["u_height"] == 44
    assert data["rack_types"][0]["custom_fields"] == {"unit_mm": 48}
    assert {d["device_type"] for d in data["devices"]} == set(types)
    assert {d["role"] for d in data["devices"]} == {r["slug"] for r in data["device_roles"]}
    assert len(data["modules"]) == 7
    for m in data["modules"]:
        assert (of[m["device"]], m["module_bay"]) in bays
        assert m["module_type"] in models
    # A 2 OU chassis is two of the rack's own units, and draws its load from the busbar.
    assert types["chassis-2ou-ou"]["u_height"] == 2
    draws = [p["maximum_draw"] for p in data["power_port_templates"] if "maximum_draw" in p]
    assert draws == [4500]
    json.dumps(data)
