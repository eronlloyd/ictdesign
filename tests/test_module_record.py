"""A module type as a record, ``ictdesign.module`` (spaces.layout_record, #622)."""

import json

import pytest

from ictdesign import serialize
from ictdesign.modules.catalog import catalog, module
from ictdesign.modules.interfaces import Interface
from ictdesign.modules.rollup import Supply
from ictdesign.modules.stamps import Module, Override, SubModule, row
from ictdesign.serialize import SerializationError, from_dict, json_schema, to_dict
from ictdesign.spaces.capacity import Parameter, RackProfile
from ictdesign.spaces.clearances import clearance
from ictdesign.spaces.floor import Keepout, Pathway, RackRole, Space, rect
from ictdesign.spaces.racks import Device, DeviceType, Rack, device_type, rack_type


def pod() -> Module:
    """A pod of the designer's own: racks with devices in them, a row of the catalog's,
    a keepout, a pathway, a space, ratings with their owners, and an interface."""
    cab = rack_type("generic-cabinet-45u-800x1200")
    gpu = DeviceType("GPU server 8U", 8, maximum_draw=10200, slug="acme-gpu-8u")
    racks = [Rack(cab, [Device(gpu, 1, name="GPU1"), Device(gpu, 9, name="GPU2"),
                        Device(device_type("fiber-enclosure-1u"), 44, name="FO")],
                  name=f"A{i}") for i in range(1, 5)]  # fmt: skip
    members = (
        *row(racks, (0, 1200), role=RackRole("gpu", "GPU"),
             clearance=clearance("tia-569-equipment-room"),
             profile=RackProfile("gpu-40kw", it_kw=Parameter(40.0, "owner", "assumed"))),
        Keepout("CDU-1", rect(3400, 1200, 600, 1200), "equipment"),
        Pathway("Tray A", ((0, 600), (4000, 600)), width_mm=600),
        Space("eda", "Pod EDA", rect(0, 0, 4000, 3600)),
        SubModule(module("row-ai-5x40"), "R2", 0, 4000, mirror=True),
    )  # fmt: skip
    return Module(
        "acme-pod", "ACME pod", members, kind="pod",
        supplies=(Supply("power_kw", Parameter(160.0, "electrical", "assumed"), "A"),
                  Supply("liquid_cooling_kw", 160.0)),
        interfaces=(Interface("PWR-A", "power", (0, 0), power_kw=160.0, path="A"),),
        source="A test pod",
    )  # fmt: skip


@pytest.mark.parametrize("slug", sorted(catalog()))
def test_every_catalog_module_reads_back_as_it_was(slug):
    m = module(slug)
    text = serialize.dumps(m)
    assert serialize.loads(text) == m
    assert serialize.dumps(serialize.loads(text)) == text


def test_a_module_of_ones_own_reads_back_with_everything_in_it():
    m = pod()
    text = serialize.dumps(m)
    back = serialize.loads(text)
    assert back == m and serialize.dumps(back) == text
    assert back.members[0].rack.devices[0].device_type.maximum_draw == 10200
    assert back.supplies[0].rating == Parameter(160.0, "electrical", "assumed")
    # the TOML form keeps neither a rack's devices nor its owners' ratings
    data = json.loads(text)
    assert data["types"]["device-type"]["acme-gpu-8u"]["u_height"] == 8
    assert [x["is"] for x in data["members"]] == ["module-rack"] * 4 + [
        "keepout", "pathway", "space", "sub-module"]  # fmt: skip
    assert data["members"][-1]["module"] == "row-ai-5x40"  # the catalog's, by slug


def test_a_variant_keeps_its_overrides_and_a_changed_sub_module_is_written_out():
    base = pod()
    variant = base.variant(Override("A4"), Override("A3", Rack(rack_type("generic-4-post-42u"))))
    assert serialize.loads(serialize.dumps(variant)) == variant
    own_row = module("row-ai-5x40").variant(Override("R1"))
    block = Module("block", "Block", (SubModule(own_row, "R1"), SubModule(own_row, "R2", 0, 3000)))
    data = to_dict(block)
    assert list(data["types"]["module"]) == ["row-ai-5x40"]  # written once, used twice
    back = from_dict(data)
    assert back == block and back.members[0].module is back.members[1].module


def test_a_module_that_can_not_be_is_refused_by_the_field():
    data = to_dict(pod())
    data["members"][-1]["module"] = "no-such-pod"
    with pytest.raises(SerializationError, match=r"members\[7\].module: no module “no-such"):
        from_dict(data)
    data = to_dict(pod())
    data["members"][4]["is"] = "door"
    with pytest.raises(SerializationError, match=r"members\[4\]\.is: expected one of"):
        from_dict(data)


def test_the_module_schema_describes_its_records():
    schema = json_schema("module")
    assert schema["$id"] == "https://ictdesign.dev/schemas/module-1.schema.json"
    assert schema["required"] == ["format", "schema", "slug", "name"]
    jsonschema = pytest.importorskip("jsonschema")
    for m in (pod(), *catalog().values()):
        jsonschema.validate(json.loads(serialize.dumps(m)), schema)
    path = serialize.schema_file("module")
    assert json.loads(path.read_text(encoding="utf-8")) == schema
