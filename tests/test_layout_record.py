"""A whole layout as a record, ``ictdesign.layout`` (spaces.layout_record, #622)."""

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from ictdesign import package, serialize
from ictdesign.cabling.devices import AccessSwitch, Device
from ictdesign.cabling.devices import DeviceType as OutletDeviceType
from ictdesign.cabling.enclosures import Enclosure
from ictdesign.cabling.horizontal import ConsolidationPoint, Jack, Outlet
from ictdesign.cabling.splices import FiberCable, SplicePlan
from ictdesign.draw import Style
from ictdesign.draw.svg import to_svg
from ictdesign.draw.symbols import SimpleLine
from ictdesign.ifc.model import ifc_model
from ictdesign.network.wireless.wifi import AccessPoint
from ictdesign.pathways.drops import Drop, PullBox, Sleeve, SurfaceRaceway
from ictdesign.pathways.firestop import RatedBarrier
from ictdesign.pathways.systems import PathwaySystem
from ictdesign.routing.rules import Plenum
from ictdesign.serialize import SerializationError, from_dict, json_schema, to_dict
from ictdesign.spaces.backbone import Riser
from ictdesign.spaces.bonding import Bond, Busbar
from ictdesign.spaces.clearances import Clearance, clearance
from ictdesign.spaces.entrance import Demarc, EntranceCable, EntranceConduit, Protector
from ictdesign.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    LayoutError,
    Pathway,
    Space,
    floor_plan,
    rect,
)
from ictdesign.spaces.hall import Containment, CoordinationZone, Heights
from ictdesign.spaces.racks import (
    Device as RackDevice,
)
from ictdesign.spaces.racks import (
    DeviceType,
    InstalledModule,
    Rack,
    RackType,
    device_type,
    module_type,
    rack_type,
)

ROOT = Path(__file__).resolve().parent.parent


def office() -> Layout:
    """An office floor with one of everything a layout holds."""
    tr = Space("telecommunications-room", "TR-2", rect(30000, 14000, 6000, 6000))
    open_office = Space("work-area", "Open office", rect(0, 0, 24000, 14000), served_by=tr)
    # listed before the space it is in, which the record allows
    quiet = Space("work-area", "Quiet room", rect(0, 0, 4000, 4000), parent=open_office,
                  served_by=tr)  # fmt: skip
    lay = Layout(
        Floor("Level 2", rect(0, 0, 36000, 20000), grids=(Grid(),), code="2",
              keepouts=[Keepout("Column C3", rect(12000, 7000, 600, 600), "column")]),
        spaces=[quiet, tr, open_office],
        name="HQ level 2",
    )  # fmt: skip
    own = RackType("Wall cabinet 12U", 12, "wall-cabinet", outer_width_mm=600,
                   outer_depth_mm=450, slug="acme-wall-12u")  # fmt: skip
    switch = DeviceType("Access switch 48", 1, airflow="front-to-rear", maximum_draw=740,
                        slug="acme-access-48")  # fmt: skip
    panel = RackDevice(
        device_type("fiber-enclosure-1u-4-slot"),
        40,
        name="FO-1",
        modules=(InstalledModule("Slot 1", module_type("cassette-mpo12-lc12")),),
    )
    a01 = Rack(rack_type("generic-cabinet-42u-600x1070"), [panel, RackDevice(switch, 38,
               name="SW1"), RackDevice(switch, 36, name="SW2")], name="A01")  # fmt: skip
    lay.place(a01, 33000, 15500, space=tr, clearance=clearance("tia-569-equipment-room"))
    lay.place(Rack(own, name="W01"), 31000, 19000, facing="north", space=tr,
              clearance=Clearance(front_mm=1000, name="Owner standard"))  # fmt: skip
    lay.pathways += [
        Pathway("C-1", ((24500, 15500), (24500, 8000), (30500, 8000)), width_mm=27,
                carrier="conduit", product="conduit:emt-27"),
        Pathway("RW-1", ((30000, 17200), (36000, 17200)), width_mm=300),
    ]  # fmt: skip
    lay.systems.append(
        PathwaySystem(
            "Telecom",
            ["C-1", "RW-1"],
            "telecom",
            "Level 2 telecom",
            Style(stroke="#6b5a17", symbol=(SimpleLine("#6b5a17", 4), SimpleLine("#f3d36b", 3))),
        )
    )
    lay.consolidation_points.append(ConsolidationPoint("CP-1", 12000, 7000, served_from="TR-2"))
    lay.outlets += [
        Outlet("2-100", 3000, 4500, faceplate="4-port-furniture", served_from="TR-2",
               jacks=(Jack("cat6a", "2TR.A01-40:01", cp="CP-1"), Jack(link="2TR.A01-40:02"))),
        Outlet("2-AP1", 6000, 7000, faceplate="2-port-ceiling", use="wireless",
               served_from="TR-2", jacks=(Jack(), Jack())),
    ]  # fmt: skip
    lay.switches.append(AccessSwitch("SW1", rack="A01", budget_w=370, pse="Type 4"))
    kiosk = OutletDeviceType("kiosk", "Lobby kiosk", "display", pd_class=4)
    lay.devices += [
        AccessPoint("AP-1", 6000, 7600, type="wifi6e-tri-band", outlet="2-AP1"),
        Device("PH-1", 3700, 5900, type="ip-phone", outlet="2-100", jacks=(2,)),
        Device("KS-1", 3900, 5900, type=kiosk, outlet="2-100"),
    ]
    lay.pathway_items += [
        Drop("D-201", 24200, 3500, outlets=("2-100",)),
        Sleeve("S-1", 24000, 5000, diameter_mm=27, outlets=("2-100",), rated=True),
        SurfaceRaceway("R-1", ((30200, 3500), (35800, 3500)), outlets=("2-AP1",)),
        PullBox("PB-1", 30500, 8000, "C-1"),
    ]
    lay.barriers.append(RatedBarrier("TR-2 wall", ((24000, 14000), (30000, 14000)), 2, "masonry"))
    lay.plenums.append(Plenum("Ceiling plenum", rect(0, 0, 36000, 20000), 2800, 3600))
    lay.bonding += [
        Busbar("SBB-2", 30800, 19600, panel=True),
        Bond("BC-1", "rbc", "SBB-2", "A01", points=((33300, 19600),)),
    ]
    lay.entrance += [
        EntranceConduit("EC-1", ((0, 16000), (3000, 16000)), provider="Telco"),
        EntranceCable("OSP-1", "Telco", "copper", "EC-1", od_mm=40, end="PR-1", pairs=100),
        Protector("PR-1", 3800, 15200, "Telco", pairs=100),
        Demarc("DM-1", 3800, 16600, "Telco"),
    ]
    riser, local = FiberCable("BB-3", 24), FiberCable("TE-3 FO", 12)
    fiber = SplicePlan([riser], [local])
    fiber.join(riser, 1, local, 1, count=12)
    lay.enclosures.append(Enclosure("SC-2", 17500, 1200, "wall-splice-48", plan=fiber))
    lay.risers.append(Riser("R-2", 30500, 19500, "SLV-A"))
    lay.containment.append(Containment("A", "B"))
    lay.zones.append(CoordinationZone("TR-2 trays", "ict-pathway", 2400, 2800, parent=tr))
    lay.heights = Heights(above_rack_mm=300)
    lay.perforated.append((600.0, 1200.0))
    lay.power_separation_mm = 300
    return lay


def halls() -> dict[str, Layout]:
    sys.path.insert(0, str(ROOT / "examples/floor"))
    try:
        import data_hall
        import hall_views
        import ocp_ml_hall
    finally:
        sys.path.pop(0)
    return {"office": office(), "data hall": data_hall.layout(), "hall views": hall_views.hall(),
            "OCP ML hall": ocp_ml_hall.layout() if hasattr(ocp_ml_hall, "layout")
            else ocp_ml_hall.hall()}  # fmt: skip


@pytest.fixture(scope="module")
def layouts() -> dict[str, Layout]:
    return halls()


@pytest.mark.parametrize("name", ["office", "data hall", "hall views", "OCP ML hall"])
def test_a_layout_reads_back_as_it_was_and_writes_the_same_bytes(layouts, name):
    lay = layouts[name]
    text = serialize.dumps(lay)
    back = serialize.loads(text)
    assert back == lay
    assert serialize.dumps(back) == text
    assert serialize.dumps(lay) == text  # the same layout, the same bytes


def test_spaces_are_written_once_and_named_everywhere_else(layouts):
    back = from_dict(to_dict(layouts["office"]))
    quiet, tr, open_office = back.spaces
    assert quiet.parent is open_office and quiet.served_by is tr and open_office.served_by is tr
    assert back.racks[0].space is tr and back.zones[0].parent is tr
    data = to_dict(layouts["office"])
    assert data["spaces"][0]["parent"] == "Open office"
    assert data["racks"][0]["space"] == "TR-2" and data["zones"][0]["parent"] == "TR-2"


def test_catalog_types_are_slugs_and_the_designers_own_are_written_once(layouts):
    data = to_dict(layouts["office"])
    a01, w01 = data["racks"]
    assert a01["rack"]["rack_type"] == "generic-cabinet-42u-600x1070"
    assert a01["rack"]["devices"][0]["device_type"] == "fiber-enclosure-1u-4-slot"
    assert a01["rack"]["devices"][0]["modules"] == [
        {"bay": "Slot 1", "module_type": "cassette-mpo12-lc12"}
    ]
    assert [d["device_type"] for d in a01["rack"]["devices"][1:]] == ["acme-access-48"] * 2
    assert w01["rack"]["rack_type"] == "acme-wall-12u"
    assert set(data["types"]) == {"rack-type", "device-type"}
    assert list(data["types"]["device-type"]) == ["acme-access-48"]
    assert data["types"]["rack-type"]["acme-wall-12u"]["u_height"] == 12
    # a published clearance by its slug; one of the designer's own written out
    assert a01["clearance"] == "tia-569-equipment-room"
    assert w01["clearance"] == {"front_mm": 1000, "name": "Owner standard"}
    back = from_dict(data)
    assert back.racks[0].rack.devices[1].device_type is back.racks[0].rack.devices[2].device_type


def test_a_changed_catalog_type_is_written_out(layouts):
    lay = layouts["office"]
    changed = replace(rack_type("generic-cabinet-42u-600x1070"), weight_kg=140.0)
    lay = replace(
        lay, racks=[replace(lay.racks[0], rack=replace(lay.racks[0].rack, rack_type=changed))]
    )
    data = to_dict(lay)
    assert data["types"]["rack-type"]["generic-cabinet-42u-600x1070"]["weight_kg"] == 140
    assert from_dict(data).racks[0].rack.rack_type == changed


def test_entries_of_more_than_one_kind_say_what_they_are(layouts):
    data = to_dict(layouts["office"])
    assert [i["is"] for i in data["pathway_items"]] == ["drop", "sleeve", "surface-raceway",
                                                        "pull-box"]  # fmt: skip
    assert [i["is"] for i in data["devices"]] == ["access-point", "device", "device"]
    assert [i["is"] for i in data["bonding"]] == ["busbar", "bond"]
    assert [i["is"] for i in data["entrance"]] == ["entrance-conduit", "entrance-cable",
                                                   "protector", "demarc"]  # fmt: skip
    assert data["devices"][2]["type"]["is"] == "device-type"
    assert "is" not in data["outlets"][0]  # an outlet is only ever an outlet
    back = from_dict(data)
    assert type(back.devices[0]) is AccessPoint and type(back.pathway_items[3]) is PullBox


def test_a_splice_plan_and_a_style_are_written_as_their_own_formats(layouts):
    data = to_dict(layouts["office"])
    plan = data["enclosures"][0]["plan"]
    assert plan["format"] == "ictdesign.splice-plan" and plan["schema"] == 1
    style = data["systems"][0]["style"]
    assert style["symbol"][0] == {"type": "line", "stroke": "#6b5a17", "width": 4}
    back = from_dict(data)
    assert back.enclosures[0].plan == layouts["office"].enclosures[0].plan
    assert back.systems[0].style == layouts["office"].systems[0].style


def test_a_layout_is_much_smaller_than_its_racks_written_out(layouts):
    text = serialize.dumps(layouts["data hall"])
    assert len(text) < 250_000  # 1.1 MB with every rack's types copied in


def test_the_same_ifc_model_and_floor_plan_after_a_round_trip(layouts):
    lay = layouts["office"]
    back = serialize.loads(serialize.dumps(lay))
    assert ifc_model(back) == ifc_model(lay)
    assert to_svg(floor_plan(back)) == to_svg(floor_plan(lay))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda d: d["racks"][0].update(space="TR-9"), r"racks\[0\]\.space: no space “TR-9”"),
        (lambda d: d["spaces"][1].update(name="Quiet room"), r"spaces\[1\]\.name: “Quiet room”"),
        (
            lambda d: d["racks"][1]["rack"].update(rack_type="nope"),
            r"racks\[1\]\.rack\.rack_type: no rack type “nope”",
        ),
        (lambda d: d["pathway_items"][0].pop("is"), r"pathway_items\[0\]: say what it is"),
        (
            lambda d: d["pathway_items"][0].update({"is": "duct"}),
            r"pathway_items\[0\]\.is: expected one of drop",
        ),
        (lambda d: d["racks"][0].update(clearance="tia-9999"), "no published clearance"),
        (lambda d: d.update(floors=[]), "unknown field"),
        (lambda d: d["types"].update(cable={}), r"types: .*not cable"),
        (lambda d: d["outlets"][0].update(hue="blue"), r"outlets\[0\]: unknown field"),
    ],
)
def test_a_layout_that_can_not_be_is_refused_by_the_field(layouts, change, why):
    data = json.loads(json.dumps(to_dict(layouts["office"])))
    change(data)
    with pytest.raises(SerializationError, match=why):
        from_dict(data)


def test_a_space_that_is_not_in_the_layout_can_not_be_saved(layouts):
    lay = layouts["office"]
    stray = Space("telecommunications-room", "TR-3", rect(0, 0, 3000, 3000))
    lay = replace(lay, racks=[replace(lay.racks[0], space=stray)])
    with pytest.raises(LayoutError, match="TR-3"):
        to_dict(lay)
    twice = replace(lay, spaces=[stray, replace(stray)])
    with pytest.raises(LayoutError, match="Two spaces are named “TR-3”"):
        to_dict(twice)


def test_two_different_types_with_one_slug_can_not_be_saved():
    lay = Layout(Floor("Level 3", rect(0, 0, 9000, 9000)))
    lay.place(Rack(RackType("Wall cabinet 12U", 12, slug="acme")), 0, 0)
    lay.place(Rack(RackType("Wall cabinet 9U", 9, slug="acme")), 0, 900)
    with pytest.raises(LayoutError, match="Two different rack types are named “acme”"):
        to_dict(lay)


def test_the_schema_describes_the_record(layouts):
    schema = json_schema("layout")
    assert schema["$id"] == "https://ictdesign.dev/schemas/layout-1.schema.json"
    assert schema["required"] == ["format", "schema", "floor"]
    defs = schema["$defs"]
    assert defs["Drop"]["properties"]["is"] == {"const": "drop"}
    assert "is" not in defs["Outlet"]["properties"]
    kinds = set(schema["properties"]["types"]["properties"])
    assert kinds == {"rack-type", "device-type", "module-type", "module"}
    jsonschema = pytest.importorskip("jsonschema")
    for lay in layouts.values():
        jsonschema.validate(json.loads(serialize.dumps(lay)), schema)


def test_the_schema_file_is_current():
    path = serialize.schema_file("layout")
    assert json.loads(path.read_text(encoding="utf-8")) == json_schema("layout")


def test_a_package_holds_a_layout(layouts, tmp_path):
    file = tmp_path / "HQ.ict"
    package.save(package.package("HQ", layouts["office"]), file)
    assert package.load(file).only("layout") == layouts["office"]


@pytest.mark.parametrize("name", ["data hall", "hall views"])
def test_routing_reads_the_same_layout_after_a_round_trip(layouts, name):
    from ictdesign.routing import graph

    lay = layouts[name]
    back = serialize.loads(serialize.dumps(lay))
    assert graph.inputs(back) == graph.inputs(lay)
    assert graph.build(back).stamp == graph.build(lay).stamp
