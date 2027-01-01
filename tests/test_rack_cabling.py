"""spaces.rack_cabling and cabling.rack_catalog: transceivers and cables in a rack, and the PDF."""

from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.cabling.build import parse
from ictdesign.cabling.rack_catalog import master_catalog, part_sheet, rack_sheets, write_catalog
from ictdesign.data import by_slug, rows
from ictdesign.draw import to_svg
from ictdesign.ifc.racks import rack_model
from ictdesign.optical.transceivers import transceiver
from ictdesign.spaces.fitted_racks import fitted_rack, fitted_to_netbox, fitted_view
from ictdesign.spaces.rack_cabling import (
    Link,
    Seated,
    cabling_elevation,
    cabling_problems,
    link_path,
    link_up,
    needed_m,
    uplinks,
)
from ictdesign.spaces.rack_equipment import equipment, equipment_items, port_places
from ictdesign.spaces.racks import RackError

COPPER = "8P8C → 8P8C, Cat6A, {m} m"
FIBER = "MPO-16/APC/unpinned → MPO-16/APC/unpinned, OS2, {m} m, type B"


@pytest.fixture(scope="module")
def cabled():
    return fitted_rack("mgx-1.2-cabled")


@pytest.fixture(scope="module")
def bare():
    return fitted_rack("mgx-1.2-example")


def test_rows_name_real_things():
    items, racks = equipment_items(), by_slug("fitted_racks", "rack")
    assert all(r["item"] in items and r["source"] for r in rows("rack_equipment", "port"))
    for table in ("module", "patch"):
        assert all(r["rack"] in racks and r["item"] in items for r in rows("fitted_racks", table))


@pytest.mark.parametrize("slug", [s for s, e in equipment_items().items() if e.ports])
def test_ports_are_on_the_front_and_apart(slug):
    e = equipment(slug)
    width, height, _ = e.size_mm()
    boxes = [(x - w / 2, z - h / 2, x + w / 2, z + h / 2) for x, z, w, h in port_places(e).values()]
    assert all(a >= 0 and b >= 0 and c <= width and d <= height for a, b, c, d in boxes)
    for i, p in enumerate(boxes):
        for q in boxes[i + 1 :]:
            assert p[2] <= q[0] or q[2] <= p[0] or p[3] <= q[1] or q[3] <= p[1]


def test_the_example_is_fully_cabled(cabled, bare):
    # 18 trays with 4 optics and an uplink from each switch; 12 + 18 + 9 × 3 management ports.
    assert len(cabled.modules) == 18 * 4 + 2
    assert len(cabled.links) - len(uplinks(cabled)) == 12 + 18 + 27
    assert len(uplinks(cabled)) == 74
    assert cabling_problems(cabled) == []
    assert cabled.placed == bare.placed
    # The load is the trays' own: a module's power is part of it.
    assert cabled.load_w() == bare.load_w()


def test_the_parts_list_counts_modules_and_cables(cabled):
    counts = {slug: n for n, _, slug, _, _ in cabled.bom(racks=2)}
    assert counts["generic:osfp-800gbase-dr8"] == 144
    assert counts["generic:mpo16af-mpo16af-os2-15m-b"] == 144
    cords = sum(n for slug, n in counts.items() if slug.startswith("generic:rj45"))
    assert cords == 2 * 57


def test_a_length_by_hand(bare):
    # 10/mgmt to 45/1: out, across to the upright, up 35 units, across and in.
    link = link_up(bare, [("10/mgmt", "45/1")], COPPER, length_m=3).links[0]
    path = link_path(replace(bare, links=(link,)), 0)
    up = abs(path[3][2] - path[2][2])
    # The tray's port is at the middle of its unit, 22.225 mm up, and the switch's at 30 mm.
    assert up == pytest.approx(35 * 44.45 + 30 - 22.225, abs=0.01)
    assert 2.0 < needed_m(bare, link) <= 3.0


def test_link_up_takes_the_shortest_that_reaches(cabled):
    for k in cabled.links:
        if k.b:
            need = needed_m(cabled, k)
            shorter = [m for m in (1, 2, 3, 5) if m < k.assembly.length_m]
            assert need <= k.assembly.length_m
            assert all(m < need for m in shorter)


def test_link_up_refuses(bare):
    with pytest.raises(RackError, match="one length"):
        link_up(bare, [], COPPER)
    with pytest.raises(RackError, match="No stock part"):
        link_up(bare, [], COPPER, stock="string")
    with pytest.raises(RackError, match="no port"):
        link_up(bare, [("10/net9", "")], COPPER, stock="cat6a-patch")
    with pytest.raises(RackError, match="not in the rack"):
        link_up(bare, [("9/mgmt", "")], COPPER, stock="cat6a-patch")


def _kinds(rack):
    return Counter(p.kind for p in cabling_problems(rack))


def test_what_cannot_work_is_found(bare):
    dr8, sr = transceiver("osfp-800gbase-dr8"), transceiver("sfp28-25gbase-sr")
    copper, fiber = parse(COPPER.format(m=3)), parse(FIBER.format(m=15))
    seated = replace(bare, modules=(Seated("10/osfp1", dr8),))
    link = Link("10/net1", "", fiber)

    def of(rack, *links):
        return _kinds(replace(rack, links=links))

    assert of(seated, link) == {}
    assert of(bare, link) == {"module": 1}
    assert of(seated, link, link) == {"double": 1}
    assert of(seated, Link("10/net1", "", parse(FIBER.format(m=800)))) == {"reach": 1}
    assert of(seated, Link("10/net1", "", copper))["connector"] == 1
    assert of(bare, Link("10/mgmt", "", fiber)) == {"connector": 1}
    assert of(bare, Link("10/mgmt", "45/1", parse(COPPER.format(m=1)))) == {"length": 1}
    assert of(bare, Link("10/mgmt", "45/99", copper)) == {"port": 1}
    assert _kinds(replace(bare, modules=(Seated("10/osfp1", sr),)))["cage"] == 1
    assert _kinds(replace(bare, modules=(Seated("10/osfp9", dr8),))) == {"port": 1}
    assert _kinds(replace(bare, modules=(Seated("1/osfp1", dr8),))) == {"port": 1}
    assert _kinds(replace(bare, modules=(Seated("10/osfp1", dr8),) * 2)) == {"double": 1}


def test_a_direct_attach_cable_brings_its_own_module(bare):
    dac = parse("OSFP → OSFP, dac-passive, 2 m")
    assert _kinds(replace(bare, links=(Link("10/net1", "11/net1", dac),))) == {}
    wrong = parse("QSFP28 → QSFP28, dac-passive, 2 m")
    assert _kinds(replace(bare, links=(Link("45/up1", "46/up1", wrong),))) == {"cage": 2}


def test_the_model_connects_every_cable(cabled):
    m = rack_model(cabled)
    ports = {p.key for e in m.elements for p in e.ports}
    assert all(a in ports and b in ports for a, b in m.connections)
    # Two ends in the rack for 57 cables, one for the 74 that leave.
    assert len(m.connections) == 2 * 57 + 74
    assert len({a for a, _ in m.connections}) == len(m.connections)
    kinds = Counter(e.object_type for e in m.elements)
    assert (kinds["TRANSCEIVER"], kinds["CARTRIDGE"]) == (74, 4)
    keys = [e.key for e in m.elements]
    assert len(keys) == len(set(keys))


def test_cartridges_clear_the_busbar_and_stay_in_the_rack(cabled, bare):
    boxes = cabled.cartridges_mm()
    middle = cabled.product.frame.outer_width_mm / 2
    assert len(boxes) == 4
    assert bare.cartridges_mm() == []
    for x, y, z, w, d, h in boxes:
        assert x + w <= middle - 17.5 or x >= middle + 17.5
        assert y + d < cabled.product.frame.outer_depth_mm
        assert z + h < cabled.product.frame.outer_height_mm


def test_netbox_has_the_modules_and_cables(cabled):
    data = fitted_to_netbox(cabled, "R01", "hall-1")
    kinds = {d["name"]: d["device_type"] for d in data["devices"]}
    interfaces = {(i["device_type"], i["name"]) for i in data["interface_templates"]}
    bays = {(b["device_type"], b["name"]) for b in data["module_bay_templates"]}
    assert all((kinds[m["device"]], m["module_bay"]) in bays for m in data["modules"])
    ends = [t for c in data["cables"] for t in (*c["a_terminations"], *c["b_terminations"])]
    assert all((kinds[t["device"]], t["name"]) in interfaces for t in ends)
    assert len(data["cables"]) == 57


def test_drawings(cabled):
    svg = to_svg(cabling_elevation(cabled))
    assert "72 to leaf switches, outside this rack" in svg
    assert "2 to management spine, outside this rack" in svg
    assert "4 interconnect cartridges join the" in svg and svg.count("interconnect cartridge<") == 4
    assert "Copper: 57" in svg
    assert "module in osfp1" in to_svg(fitted_view(cabled, "front"))
    assert "interconnect cartridge" in to_svg(fitted_view(cabled, "rear"))


def test_the_catalog_has_a_page_for_everything(cabled):
    pages = master_catalog()
    titles = [p.title for p in pages]
    sized = [s for s, e in equipment_items().items() if e.width_mm]
    assert set(sized) <= set(titles)
    assert {k.assembly.part_number for k in cabled.links} <= set(titles)
    anchors = [p.anchor for p in pages]
    assert all(anchors)
    assert len(anchors) == len(set(anchors))
    front = to_svg(pages[0])
    assert 'href="#sheet-1"' in front
    # The numbers in the title blocks count every page.
    assert f"{len(pages)} of {len(pages)}" in to_svg(pages[-1])
    assert "CC BY 4.0" in to_svg(pages[-1])


def test_single_sheets(bare):
    assert [p.title for p in rack_sheets(bare)] == [
        "mgx-1.2-example, views", "mgx-1.2-example, parts"]  # fmt: skip
    svg = to_svg(part_sheet(equipment("uqd-02")))
    assert "Not published" in svg


def test_the_pdf(tmp_path):
    pytest.importorskip("reportlab")
    assert write_catalog(tmp_path / "c.pdf").read_bytes().startswith(b"%PDF")


def test_netbox_gets_a_definition_of_every_custom_field_it_is_sent(cabled):
    for rack in (cabled, fitted_rack("mgx-1.2-example")):
        data = fitted_to_netbox(rack, "R01", "hall-1")
        assert next(iter(data)) == "custom_fields"  # NetBox needs them first
        defined = {f["name"] for f in data["custom_fields"]}
        sent = {f for rows in data.values() for r in rows for f in r.get("custom_fields", ())}
        assert defined == sent
