"""Modules and shelves: their power, their jacks and what is on their faces."""

import pytest

from ictdesign.cabling.rack_catalog import part_sheet
from ictdesign.data import rows
from ictdesign.draw import to_svg
from ictdesign.draw.parts import leaf_shapes
from ictdesign.spaces.device_faces import FaceError, FaceLayout, Slot, face_items, face_layout
from ictdesign.spaces.fitted_racks import (
    FittedRack,
    Placed,
    fitted_isometric,
    fitted_rack,
    fitted_to_netbox,
)
from ictdesign.spaces.rack_equipment import (
    PowerSpec,
    equipment,
    equipment_face,
    equipment_isometric,
    equipment_items,
    module_faces,
)
from ictdesign.spaces.rack_products import rack_product
from ictdesign.spaces.racks import AIRFLOWS, RackError

SIZED = [s for s, e in equipment_items().items() if e.width_mm]
MODULES = ["psu-3kw", "psu-12kw", "psu-18kw", "bbu-3kw", "pmm", "pmi"]


def test_rows_name_a_part_and_a_source():
    items = equipment_items()
    for table in ("power", "control"):
        assert all(r["item"] in items and r["source"] for r in rows("rack_equipment", table))
    assert {e.airflow for e in items.values()} - {""} <= set(AIRFLOWS)


@pytest.mark.parametrize("slug", [s for s, e in equipment_items().items() if e.holds] + MODULES)
def test_every_shelf_and_module_says_what_power_it_takes(slug):
    assert equipment(slug).power_in
    assert "power_in" not in equipment(slug).missing()


def test_a_supply_with_no_published_input_says_so():
    assert "power_in" in equipment("mgx-power-shelf").missing()
    assert "power_in" in equipment("management-switch-1ru").missing()


def test_power_is_read_as_its_documents_give_it():
    text = {s: [p.text() for p in equipment(s).power] for s in ("psu-3kw", "psu-18kw", "bbu-3kw")}
    assert text == {
        "psu-3kw": ["Single-phase AC, 200 to 277 V, 47 to 63 Hz", "DC, 51 V"],
        "psu-18kw": ["DC, ±400 to ±410 V", "DC, 50 V"],
        "bbu-3kw": ["DC, 50.5 to 51 V", "DC, 47.5 to 48 V"],
    }


def test_the_inputs_of_a_shelf_agree_with_its_ratings():
    # 62.5 A from +400 V to -400 V is 50 kW, and two of them the 100 kW the document gives.
    shelf = equipment("power-shelf-100kw-hvdc")
    (spec,) = shelf.power_in
    assert spec.current_a * spec.nominal_min_v == spec.power_w == 50000
    assert spec.quantity * spec.power_w == shelf.input_w
    # 277 V from a line to neutral is 480 V between lines.
    (ac,) = equipment("power-shelf-72kw").power_in
    assert round(277 * 3**0.5) == ac.nominal_max_v == 480


@pytest.mark.parametrize("slug", [s for s, e in equipment_items().items() if e.power_in])
def test_inputs_match_what_has_to_be_connected(slug):
    e = equipment(slug)
    joined = {c.kind: c.quantity for c in e.connections}
    for spec in e.power_in:
        kind = "ac-power" if spec.supply == "ac" else "hvdc-power" if spec.split else "busbar"
        if kind in joined:
            assert joined[kind] == spec.quantity


@pytest.mark.parametrize(
    "bad",
    [
        {"direction": "up", "supply": "dc"},
        {"direction": "in", "supply": "gas"},
        {"direction": "in", "supply": "ac"},
        {"direction": "in", "supply": "dc", "phase": "three-phase"},
        {"direction": "in", "supply": "ac", "phase": "single-phase", "split": True},
    ],
)
def test_power_that_makes_no_sense_is_refused(bad):
    with pytest.raises(RackError):
        PowerSpec(nominal_min_v=48, nominal_max_v=48, **bad)


@pytest.mark.parametrize("slug", SIZED)
@pytest.mark.parametrize("side", ["front", "rear"])
def test_nothing_on_a_face_overlaps_or_goes_over_its_edge(slug, side):
    assert [p.message for p in face_layout(equipment(slug), side).check()] == []


@pytest.mark.parametrize("slug", MODULES)
def test_a_module_has_a_connector_at_the_rear_and_a_latch_at_the_front(slug):
    e = equipment(slug)
    assert {"handle", "latch"} <= {s.kind for s in face_layout(e).slots}
    assert "connector" in {s.kind for s in face_layout(e, "rear").slots}


def test_module_faces_name_everything_and_mark_what_is_assumed():
    sure, loose = (to_svg(module_faces(equipment(s))) for s in ("psu-3kw", "psu-12kw"))
    for name in ("Fan", "Handle", "Latch", "Power light", "Fault light", "Exhaust"):
        assert f">{name}<" in sure
    assert "assumed" not in sure
    assert ">Power and signal connector *<" in loose and "place assumed" in loose


def test_contacts_and_lights():
    face = FaceLayout(80, 40, (Slot("connector", 40, 20, "power", width_mm=60, height_mm=12,
                                    contacts="HHSL"),))  # fmt: skip
    assert len([*leaf_shapes(face_items(face))]) == 1 + 3 + 12
    with pytest.raises(FaceError, match="contacts"):
        Slot("connector", 1, 1, "x", width_mm=1, height_mm=1, contacts="Q")
    with pytest.raises(FaceError, match="light"):
        Slot("light", 1, 1, "x", width_mm=1, height_mm=1, color="mauve")


def test_a_generic_chassis_shows_no_bays():
    assert len(equipment_face(equipment("chassis-1ou"), label=False)) == 1


def test_sheets_say_which_jacks_are_not_ethernet_and_which_ports_are_typical():
    monitor = to_svg(part_sheet(equipment("pmm")))
    assert (
        "not Ethernet" in monitor and "RS-485 Modbus" in monitor and "Network ports" not in monitor
    )
    assert "3 × 1000base-t *" in to_svg(part_sheet(equipment("mgx-switch-tray")))


@pytest.mark.parametrize("slug", SIZED)
def test_tables_stay_above_the_title_block(slug):
    d = part_sheet(equipment(slug))
    block = min(i.y for i in d.items if getattr(i, "text", "") == "Part number")
    source = next(i for i in d.items if getattr(i, "text", "") == "Source")
    # Under the tables, or under the drawings where the tables leave no room.
    assert source.y < block - 15 or source.x < d.view[2] / 2
    lines = [i for i in d.items if getattr(i, "size", 0) == 2.3 and i.x > d.view[2] / 2 + 20]
    assert all(i.y < block - 22 for i in lines)


def _netbox(**kwargs):
    shelf, battery = equipment("power-shelf-100kw-hvdc"), equipment("battery-shelf-15kw")
    rack = FittedRack(rack_product("orv3", {"busbar": 1}), (Placed(25, shelf), Placed(26, battery)))
    return fitted_to_netbox(rack, "R1", "hall", **kwargs)


def test_netbox_gets_the_kind_of_power():
    data = _netbox()
    inputs = [p for p in data["power_port_templates"] if p["name"].startswith("HVDC")]
    assert [(p["maximum_draw"], p["description"]) for p in inputs] == [
        (50000, "DC, ±400 to ±410 V")
    ] * 2
    assert data["power_feeds"] == []
    feeds = _netbox(power_panel="P1")["power_feeds"]
    assert len(feeds) == 2 and feeds[0]["name"] == "R1-power-shelf-25-HVDC1"
    assert (feeds[0]["supply"], feeds[0]["voltage"], feeds[0]["amperage"]) == ("dc", 800, 80)


def test_netbox_gets_serial_jacks_as_console_ports():
    data = _netbox()
    jacks = data["console_port_templates"]
    assert {"module_type": "Power monitoring module", "name": "PMM {module} Modbus 1",
            "type": "rj-45", "description": "RS-485 Modbus"} in jacks  # fmt: skip
    assert sum("module_type" in j for j in jacks) == 2 + 4
    assert not data["interface_templates"]
    models = {m["model"] for m in data["module_types"]}
    owners = {p["module_type"] for p in data["power_port_templates"] if "module_type" in p}
    assert owners == models


def test_every_part_with_a_size_says_what_it_does():
    for e in equipment_items().values():
        if e.width_mm:
            assert e.purpose, e.slug
            assert len(e.purpose) <= 200  # what NetBox takes as a description


def test_the_manifold_has_the_ports_of_its_drawing():
    manifold = equipment("blind-mate-manifold")
    assert [(c.kind, c.quantity, c.face) for c in manifold.connections] == [("liquid", 24, "front")]
    places = face_layout(manifold).places("inlet")
    assert len(places) == 24
    heights = sorted(round(p.z_mm, 2) for p in places.values())
    assert heights[0] == 230.41
    assert heights[12] == 1142.41
    assert round(heights[1] - heights[0], 2) == 66
    assert round(heights[2] - heights[0], 2) == 144


@pytest.mark.parametrize("slug", ["cdu-2mw", "power-rack", "rear-door-hx", "power-shelf-15kw"])
def test_an_isometric_view_shows_what_is_on_the_front(slug):
    e = equipment(slug)
    on_front = [i for i in equipment_face(e, label=False)[1:] if type(i).__name__ != "Text"]
    assert len(equipment_isometric(e, face=False)) == 3
    assert len(equipment_isometric(e)) == 3 + len(on_front)
    assert on_front


def test_the_fitted_rack_shows_its_fronts_in_isometric():
    plain = 3 * (41 + 6)
    d = fitted_isometric(fitted_rack("mgx-1.2-example"), title=False)
    assert len([*leaf_shapes(d.items)]) > 5 * plain


def test_the_cartridges_and_the_trays_have_the_same_interconnect():
    """27 connectors a cartridge (MGX 1.2.0, figure 78) and four a tray (figures 81 and 82): by
    hand, 4 x 27 = 108 joints, and 18 x 4 x 72 = 9 x 4 x 144 = 5,184 pairs."""
    cartridge, rack = equipment("interconnect-cartridge-27ru"), fitted_rack("mgx-1.2-cabled")
    compute, switch = (c for c in cartridge.connections if c.kind == "interconnect")
    assert (compute.quantity, switch.quantity) == (18, 9)
    assert compute.quantity * compute.pairs == switch.quantity * switch.pairs == 1296
    assert rack.interconnect() == {"cartridges": 4, "connectors": 108, "pairs": 5184}
    assert "interconnect" not in rack.connections() and not cartridge.power_in
    places = face_layout(cartridge).places("connector")
    assert len(places) == 27
    # The connectors run up the cartridge in the order the trays stand in the rack.
    names = sorted(places, key=lambda n: places[n].box_mm[1])
    kinds = [p.item.kind for p in sorted(rack.placed, key=lambda p: p.unit)
             if p.item.kind in ("compute", "switch") and p.item.ports
             and any(c.kind == "interconnect" for c in p.item.connections)]  # fmt: skip
    assert [n.split()[0] for n in names] == kinds
    assert not fitted_rack("mgx-1.2-example").interconnect()


def test_netbox_has_the_interconnect_ports_of_a_tray():
    data = fitted_to_netbox(fitted_rack("mgx-1.2-cabled"), "R1", "lab")
    ports = [i for i in data["interface_templates"] if i["name"].startswith("interconnect")]
    assert len(ports) == 4 + 4  # four on each kind of tray
