"""Tests for ictdesign.spaces.module_bays, and what is made from a bay's one record."""

from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.cabling.rack_catalog import part_sheet
from ictdesign.data import rows
from ictdesign.draw import Circle, Line, Polygon, Text, to_svg
from ictdesign.draw.parts import leaf_shapes
from ictdesign.draw.text import text_width
from ictdesign.ifc.racks import equipment_model
from ictdesign.spaces.device_faces import face_callouts, face_layout
from ictdesign.spaces.fitted_racks import FittedRack, Placed, fitted_to_netbox
from ictdesign.spaces.module_bays import (
    Bay,
    Chassis,
    bay_type,
    bay_types,
    chassis_type,
    chassis_types,
    fit,
    module_standard,
    module_standards,
    seated_modules,
)
from ictdesign.spaces.rack_equipment import equipment, module_faces
from ictdesign.spaces.rack_products import rack_product
from ictdesign.spaces.racks import RackError


def _kinds(*bays, **size):
    return [p.kind for p in Chassis("c", bays, **size).check()]


def test_every_row_has_a_source_and_a_known_kind():
    for table in ("module", "bay", "chassis", "chassis_bay"):
        assert all(r["source"] for r in rows("module_bays", table))
    kinds = {k for b in bay_types().values() for k in b.takes}
    assert {m.kind for m in module_standards().values()} <= kinds


def test_the_wide_bays_are_the_narrow_ones_and_the_divider():
    a, b, c, d, e = (bay_type(f"mgx-{t}").width_mm for t in "abcde")
    assert d - 2 * b == pytest.approx(4.2)
    assert a + b + 4.2 == pytest.approx(c)
    assert b + c + 4.2 == pytest.approx(e)


def test_fit_by_hand():
    # (129.5 + 2) / (15 + 2) = 7.7 upright; 33.75 high fits once in 40.4.
    how = fit(module_standard("e1s-15mm"), 129.5, 40.4, 132.8)
    assert (how.across, how.down, how.upright) == (7, 1, True)
    # Two 73.5 mm supplies and 2 mm between are 149 mm: a type C bay is sized for two.
    assert fit(module_standard("crps-185-73"), 163.5, 40.4, 185).count == 2
    assert "wide" not in fit(module_standard("e3s"), 29.8, 40.4, 318).why
    assert "by 7.5 mm" in fit(module_standard("e3s"), 29.8, 40.4, 318).why
    drawn_only = replace(module_standard("ocp-nic-sff"), height_mm=None)
    assert "No thickness" in fit(drawn_only, 129.5, 40.4, 318).why


def test_network_cards_keep_their_standard_s_pitch():
    sff, tsff = module_standard("ocp-nic-sff"), module_standard("ocp-nic-tsff")
    dsff, tdsff = module_standard("ocp-nic-dsff"), module_standard("ocp-nic-tdsff")
    # The tall ones have 14.20 mm above the board in place of 11.50 mm (table 5).
    assert tsff.height_mm - sff.height_mm == pytest.approx(14.2 - 11.5)
    assert (dsff.height_mm, tdsff.height_mm) == (sff.height_mm, tsff.height_mm)
    # Two at 89 mm need 89 + 76 = 165 mm: a type C bay is 163.5 mm wide, so it takes one
    # column, where 2 mm between them would have let in two. A dual card goes in it.
    assert fit(sff, 163.5, 16.1, 318).across == 1
    assert fit(sff, 165, 16.1, 318).across == 2
    assert fit(dsff, 163.5, 16.1, 318).across == 1
    # A type D bay takes three, which spread evenly would be 84.8 mm apart: they stay at 89 mm.
    c = Chassis("c", (Bay("mgx-d", 1, module="ocp-nic-sff"),))
    at = sorted({p.x_mm for p, _ in seated_modules(c.equipment())})
    assert [round(b - a, 3) for a, b in pairwise(at)] == [89, 89]
    assert at[1] == pytest.approx(3.55 + 263.2 / 2)
    assert c.modules() == {"ocp-nic-sff": 6}


def test_a_full_row_is_centered_in_the_chassis():
    for bays in ([("b", 1), ("c", 2), ("b", 4)], [("d", 1), ("c", 3)], [("e", 1), ("b", 4)],
                 [("b", 1), ("b", 2), ("b", 3), ("a", 4)]):  # fmt: skip
        c = Chassis("c", tuple(Bay(f"mgx-{t}", at) for t, at in bays))
        places = list(c.places().values())
        assert c.check() == []
        assert places[0].box_mm[0] == pytest.approx(3.55)
        assert places[-1].box_mm[2] == pytest.approx(438 - 3.55)


def test_check_finds_what_is_wrong():
    assert _kinds(Bay("mgx-c", 1), Bay("mgx-b", 2)) == ["overlap"]
    assert _kinds(Bay("mgx-b", 1, row=2)) == ["outside"]
    assert _kinds(Bay("mgx-b", 1), depth_mm=300) == ["outside"]
    assert _kinds(Bay("mgx-a", module="crps-185-73")) == ["module"]
    assert _kinds(Bay("mgx-b", module="e1s-15mm", count=8)) == ["module"]
    # A two unit bay after a type A in one row and a type B in the other doesn't line up.
    assert _kinds(Bay("mgx-a", 1), Bay("mgx-b", 1, row=2), Bay("mgx-b", 2, units=2),
                  height_mm=88.9) == ["overlap"]  # fmt: skip
    with pytest.raises(RackError, match="can't start at 4"):
        Bay("mgx-c", 4)
    with pytest.raises(RackError, match="take the same place"):
        Chassis("c", (Bay("mgx-b"), Bay("mgx-b"))).equipment()


def test_unknown_names_say_what_there_is():
    for look, word in ((module_standard, "module standard"), (bay_type, "bay type"),
                       (chassis_type, "chassis"), (module_standards, "kind")):  # fmt: skip
        with pytest.raises(RackError, match=word):
            look("nothing")
    with pytest.raises(RackError, match="short or long"):
        Bay("mgx-b", deep="deep")


def test_the_generic_chassis_pass_their_own_check():
    for c in chassis_types().values():
        assert c.check() == []
        assert face_layout(c.equipment()).check() == []
        assert c.name in to_svg(part_sheet(c.equipment()))


def test_one_record_of_a_bay_makes_the_face_the_model_and_netbox():
    e = chassis_type("bay-server-1ru").equipment(load_w=500, weight_kg=15)
    places = {p.name: p for p, _ in seated_modules(e)}
    assert len(places) == 10
    model = equipment_model(e)
    parts = {x.name.split(" ", 1)[1]: x for x in model.elements[1:]}
    assert set(parts) == set(places)
    for name, p in places.items():
        left, low, _, _ = p.box_mm
        assert parts[name].origin == pytest.approx((left, 0, low), abs=0.01)
    data = fitted_to_netbox(FittedRack(rack_product("mgx"), (Placed(5, e),)), "R1", "s")
    bays = [b["name"] for b in data["module_bay_templates"]]
    assert bays == list(face_layout(e).places("bay"))
    assert {m["module_bay"] for m in data["modules"]} == set(places)
    # Each supply brings its inlet, so the chassis has none of its own.
    inlets = [p for p in data["power_port_templates"] if "module_type" in p]
    assert len(inlets) == 1 and "Single-phase AC, 240 V" in inlets[0]["description"]
    assert not [p for p in data["power_port_templates"] if p.get("name", "").startswith("AC")]


def test_the_model_s_chassis_is_open_where_a_bay_is():
    """The boxes of the chassis and its bays together are the whole chassis."""
    e = chassis_type("bay-chassis-1ru").equipment()
    boxes = [g.box for g in equipment_model(e).types[0].geometry]
    solid = sum(w * d * h for _, _, _, w, d, h in boxes)
    open_ = sum(p.width_mm * p.height_mm * p.depth_mm for p in face_layout(e).places().values())
    w, h, d = e.size_mm()
    assert solid + open_ == pytest.approx(w * h * d, rel=1e-4)
    # A bay that holds ports is no opening, and neither is a part with no bays.
    assert len(equipment_model(equipment("management-switch-1ru")).types[0].geometry) == 1


def test_the_bill_counts_the_modules():
    e = chassis_type("bay-server-2ru").equipment(weight_kg=20, load_w=700)
    rack = FittedRack(rack_product("mgx"), (Placed(1, e), Placed(4, e)))
    counts = {line[2]: line[0] for line in rack.bom()}
    assert counts["generic:e3s"] == 36
    assert counts["generic:pcie-full-height-full-length"] == 4


@pytest.mark.parametrize("slug", ["bbu-3kw", "psu-12kw", "pmm", "power-shelf-72kw"])
def test_leaders_are_upright_and_cross_no_name(slug):
    e = equipment(slug)
    for side in ("front", "rear"):
        named = face_callouts(face_layout(e, side))
        lines = [i for i in named.items if isinstance(i, Line)]
        words = [i for i in named.items if isinstance(i, Text)]
        assert lines and all(i.x1 == i.x2 for i in lines)
        assert len({(i.x1, i.y2 < 0) for i in lines}) == len(lines)
        for t in words:
            right = t.x + text_width(t.text, t.size)
            for line in lines:
                low, high = sorted((line.y1, line.y2))
                across = t.x < line.x1 < right and low < t.y < high
                assert not across, (t.text, line)


def test_a_folding_handle_stands_beside_its_mounts():
    e = equipment("bbu-3kw")
    handle = face_layout(e).places()["handle"]
    d = module_faces(e)
    shapes = [i for i, _ in leaf_shapes(d.items)]
    mounts = [i for i in shapes if isinstance(i, Circle) and i.style == "face-mount"]
    assert len(mounts) == 2
    assert all(m.cx == pytest.approx(handle.x_mm - 10) for m in mounts)
    holes = [i for i in shapes if isinstance(i, Polygon) and len(i.points) == 6]
    assert len(holes) > 50  # the fan's grille is a honeycomb


def test_long_notes_go_under_the_drawing_and_not_into_the_title_block():
    e = replace(equipment("power-shelf-72kw"), source="A long source. " * 40)
    d = part_sheet(e)
    heads = [i for i in d.items if isinstance(i, Text) and i.text == "Source"]
    assert len(heads) == 1 and heads[0].x < 170
