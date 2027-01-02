"""spaces.rack_mounting: what fastens devices, a filled rack as one assembly, and NetBox."""

import pytest

from ictdesign.data import rows
from ictdesign.parts.assembly import AssemblyType, Occurrence, bom, explode
from ictdesign.spaces.rack_mounting import (
    filled_rack,
    mounting,
    mounting_to_netbox,
    rack_mounting,
)
from ictdesign.spaces.rack_products import rack_frames, rack_parts, rack_product
from ictdesign.spaces.racks import (
    Device,
    DeviceType,
    Rack,
    RackError,
    device_type,
    rack_type,
)

PANEL = DeviceType("Panel", 1, is_full_depth=False)
SERVER = DeviceType("Server", 2)
STRIP = DeviceType("Vertical PDU", 0)


def kinds(lines):
    return {ln.part.kind: ln.quantity for ln in lines}


def test_every_frame_has_a_rule_and_its_parts():
    rules = {r["rails"]: r for r in rows("assemblies_racks", "mounting")}
    for f in rack_frames().values():
        assert set(rules[f.rails]["parts"]) <= set(rack_parts(f.slug))


@pytest.mark.parametrize(
    ("units", "screws"), [(0.5, 4), (1, 4), (2, 4), (2.5, 8), (4, 8), (10, 20)]
)
def test_screws_by_height(units, screws):
    flat = DeviceType("Panel", units, is_full_depth=False)
    assert kinds(mounting(flat, "two-post-45u")) == {"screw": screws}
    assert kinds(mounting(flat)) == {"cage-nut": screws, "screw": screws}


def test_kits_by_frame():
    assert kinds(mounting(SERVER)) == {"rail-kit": 1}
    assert kinds(mounting(SERVER, "two-post-45u")) == {"screw": 4}  # no rear posts
    assert kinds(mounting(SERVER, "orv3")) == {"it-bracket": 1}
    assert mounting(SERVER, "mgx") == ()  # its brackets come with the trays
    assert kinds(mounting(STRIP)) == {"pdu-bracket": 1}
    assert mounting(STRIP, "two-post-45u") == ()


def test_a_device_on_a_shelf_needs_nothing():
    rack = Rack(rack_type("generic-4-post-42u"), [Device(SERVER, None, name="on a shelf"),
                                                  Device(STRIP, None, name="PDU-A")])  # fmt: skip
    found = rack_mounting(rack)
    assert list(found) == ["PDU-A"] and kinds(found["PDU-A"]) == {"pdu-bracket": 1}


def test_the_rails_of_a_plain_rack_type():
    square = {"cage-nut", "screw"}
    for slug, want in (("generic-2-post-45u", {"screw"}), ("generic-4-post-42u", square),
                       ("generic-wall-cabinet-12u", square)):  # fmt: skip
        lines = rack_mounting(Rack(rack_type(slug), [Device(PANEL, 1)]))["Panel"]
        assert set(kinds(lines)) == want


def test_a_filled_rack_counts_everything_once():
    product = rack_product("cabinet-45u", {"side-panel": 2, "screw": 10})
    devices = [Device(PANEL, 45), Device(PANEL, 44), Device(SERVER, 1, name="S1")]
    t = filled_rack(Rack(product.rack_type(), devices, name="A01"), product)
    counts = {name: q for q, _, _, name, _ in bom([Occurrence("rack:A01", t)])}
    assert counts["Panel"] == 2 and counts["Server"] == 1
    assert counts["Equipment mounting screw, M6, with washer"] == 18  # ten spare and eight
    assert counts["Side panel, with its bonding strap"] == 2
    assert "rack:A01/side-panel:2" in {o.key for o in explode(Occurrence("rack:A01", t))}
    assert AssemblyType.from_dict(t.to_dict()) == t
    bare = filled_rack(Rack(product.rack_type(), devices, name="A01"))
    assert "Side panel, with its bonding strap" not in {ln.part.name for ln in bare.parts()}


def test_another_product_is_refused():
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01")
    with pytest.raises(RackError, match="A01 is not the product Equipment cabinet, 45U"):
        filled_rack(rack, rack_product("cabinet-45u"))
    with pytest.raises(RackError, match="no units of 48 mm"):
        filled_rack(Rack(rack_type("ocp-orv3-44ou")), rack_product("cabinet-42u"))


def test_netbox_lists_kits_under_their_device():
    product = rack_product("cabinet-42u", {"front-door": 1})
    rack = Rack(product.rack_type(), [Device(device_type("server-1u"), 1, name="S1"),
                                      Device(PANEL, 2)], name="A01")  # fmt: skip
    data = mounting_to_netbox(rack, product)
    assert [(i["device"], i["part_id"]) for i in data["inventory_items"]] == [
        ("S1", "generic:cabinet-rail-kit")]  # fmt: skip
    assert {i["role"] for i in data["inventory_items"]} == {
        r["slug"] for r in data["inventory_item_roles"]}  # fmt: skip
    assert data["racks"][0]["comments"].startswith("1 x Front door")
    assert mounting_to_netbox(Rack(product.rack_type())) == {
        "inventory_item_roles": [], "inventory_items": [], "racks": []}  # fmt: skip
    with pytest.raises(RackError, match="name the device"):
        mounting_to_netbox(Rack(product.rack_type(), [Device(SERVER, 1)]))
