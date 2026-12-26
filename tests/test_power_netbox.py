import json

import pytest

from ictdesign.cabling.trace import Connection, Plane, TraceFeed, dumps, is_power, loads
from ictdesign.network.netbox import Build
from ictdesign.network.netbox import to_netbox as build_to_netbox
from ictdesign.power.circuits import Feed
from ictdesign.power.netbox import PowerConnection, PowerNetboxError, PowerPanel, PowerPlan, end
from ictdesign.spaces.racks import (
    DeviceType,
    PowerOutletTemplate,
    PowerPortTemplate,
    device_type,
)

PDU, SRV = device_type("pdu-1u"), device_type("server-1u")


def _plan(conns, feeds=None, devices=None):
    feeds = feeds or [Feed("A-1", 208, 20, power_panel="PP-A"),
                      Feed("B-1", 208, 20, power_panel="PP-B", kind="redundant")]  # fmt: skip
    devices = devices or {"PDU-A": PDU, "PDU-B": PDU, "S1": SRV, "S2": SRV}
    return PowerPlan([PowerPanel("PP-A"), PowerPanel("PP-B")], feeds, devices,
                     [PowerConnection(a, b) for a, b in conns])  # fmt: skip


GOOD = [("feed A-1", "PDU-A power Input"), ("feed B-1", "PDU-B power Input"),
        ("PDU-A outlet 1", "S1 power PSU1"), ("PDU-B outlet 1", "S1 power PSU2")]  # fmt: skip


def test_templates():
    assert [t.names() for t in SRV.power_ports] == [["PSU1", "PSU2"]]
    data = PDU.to_netbox()
    assert data["power_port_templates"] == [
        {"device_type": "pdu-1u", "name": "Input", "type": "iec-60320-c20"}
    ]
    assert len(data["power_outlet_templates"]) == 8
    assert data["power_outlet_templates"][0]["power_port"] == "Input"
    assert "power_port_templates" not in device_type("patch-panel-24-1u").to_netbox()
    with pytest.raises(ValueError):
        DeviceType("X", power_outlets=(PowerOutletTemplate("iec-60320-c13", power_port="In"),))
    with pytest.raises(ValueError):
        PowerOutletTemplate("iec-60320-c13", feed_leg="D")
    with pytest.raises(ValueError):
        PowerPortTemplate("iec-60320-c14", maximum_draw=-1)
    with pytest.raises(ValueError):
        PowerPortTemplate("", 1)


def test_ends():
    assert str(end("feed PP-1A-12")) == "feed PP-1A-12"
    assert end("PDU A power Input").device == "PDU A"
    assert end("PDU-A outlet 3").kind == "outlet"
    with pytest.raises(PowerNetboxError):
        end("PDU-A front 3")


def test_plan_good_and_utilization():
    plan = _plan(GOOD)
    assert plan.problems() == []
    use = plan.utilization()
    assert use["A-1"].allocated_w == 200 and use["B-1"].allocated_w == 200
    assert plan.feeds_of() == {"PDU-A": {"Input": "A-1"}, "PDU-B": {"Input": "B-1"},
                               "S1": {"PSU1": "A-1", "PSU2": "B-1"}}  # fmt: skip
    # either way round
    flipped = _plan([(b, a) for a, b in GOOD])
    assert flipped.problems() == [] and flipped.utilization()["A-1"].allocated_w == 200


def test_plan_problems():
    bad = _plan(
        [
            ("feed A-1", "PDU-A outlet 1"),
            ("feed Z", "S1 power PSU1"),
            ("PDU-A outlet 9", "S2 power PSU1"),
            ("PDU-B outlet 1", "S2 power PSU1"),
            ("PDU-B power Input", "S1 power PSU2"),
            ("nonsense", "S1 power PSU2"),
        ]
    )
    text = "\n".join(bad.problems())
    for want in (
        "joins a feed or an outlet to a power port",
        "no feed Z",
        "no power outlet 9",
        "S2 power PSU1 is connected 2 times",
        "not “feed <name>”",
    ):
        assert want in text, want
    lonely = PowerPlan([], [Feed("A-1", 208, 20, power_panel="PP-X")])
    assert "no power panel" in lonely.problems()[0]


def test_over_and_single_feed():
    big = DeviceType("Big", power_ports=(PowerPortTemplate("iec-60320-c20", allocated_draw=2000),))
    plan = _plan([("feed A-1", "PDU-A power Input"), ("PDU-A outlet 1", "B1 power PSU1"),
                  ("PDU-A outlet 2", "B2 power PSU1")],
                 devices={"PDU-A": PDU, "B1": big, "B2": big})  # fmt: skip
    assert "4000 W allocated" in plan.problems()[0]
    one = _plan(GOOD[:3] + [("PDU-A outlet 2", "S1 power PSU2")])
    assert "all take power from feed A-1" in one.problems()[0]


def test_to_netbox():
    plan = _plan(GOOD)
    plan.racks["A-1"] = "A07"
    data = plan.to_netbox()
    assert data["power_feeds"][0]["rack"] == "A07"
    assert data["power_feeds"][0]["power_panel"] == "PP-A"
    cable = data["power_cables"][2]
    assert cable["a_terminations"][0] == {"object_type": "dcim.poweroutlet", "device": "PDU-A",
                                          "name": "1"}  # fmt: skip
    assert cable["b_terminations"][0]["object_type"] == "dcim.powerport"
    assert json.dumps(data)


def test_network_build_carries_power_templates():
    b = Build("x", devices={"S1": SRV})
    assert len(build_to_netbox(b)["power_port_templates"]) == 2


RECORD = {
    "trace": "0.1", "admin_class": 1,
    "planes": [{"name": "power"}, {"name": "storage"}],
    "feeds": [{"name": "A-1", "power_panel": "PP-A", "voltage_v": 208, "amperage_a": 20},
              {"name": "B-1", "power_panel": "PP-B", "voltage_v": 208, "amperage_a": 20,
               "kind": "redundant"}],
    "racks": [{"id": "AD02", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
        {"name": "PP-A", "device_type": "fiber-enclosure-1u", "position": 42},
        {"name": "PDU-A", "device_type": "pdu-1u", "position": 1},
        {"name": "PDU-B", "device_type": "pdu-1u", "position": 2},
        {"name": "S1", "device_type": "server-1u", "position": 10}]},
        {"id": "AD03", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
            {"name": "PP-B", "device_type": "fiber-enclosure-1u", "position": 42}]}],
    "connections": [
        {"a": ["feed A-1"], "b": ["PDU-A power Input"], "plane": "power"},
        {"a": ["PP-A rear MPO 1"], "b": ["PP-B rear MPO 1"],
         "assembly": "mpo12-trunk-om4-15m", "plane": "storage"},
        {"a": ["feed B-1"], "b": ["PDU-B power Input"], "plane": "power"},
        {"a": ["PDU-A outlet 1"], "b": ["S1 power PSU1"], "plane": "power", "length_m": 1.5},
        {"a": ["PDU-B outlet 1"], "b": ["S1 power PSU2"], "plane": "power"},
    ],
}  # fmt: skip


def test_trace_power_plane():
    doc = loads(json.dumps(RECORD))
    assert doc.problems() == []
    assert loads(dumps(doc)) == doc
    assert [is_power(c) for c in doc.connections] == [True, False, True, True, True]
    rows = doc.schedule()
    assert rows[3]["kind"] == "power" and rows[3]["media"] == ""
    assert rows[3]["id"] == "PDU-A outlet 1 / S1 power PSU1" and rows[3]["length_m"] == 1.5
    # the data path still finds its connection by its place among all the connections
    hops = doc.path("PP-A front 1")
    assert [h.connection for h in hops if h.connection is not None] == [1]
    assert doc.path_drawing("PP-A front 1")
    plan = doc.power_plan()
    assert plan.feeds_of()["S1"] == {"PSU1": "A-1", "PSU2": "B-1"}
    assert plan.racks["S1"] == "AD02"
    assert plan.to_netbox()["power_cables"][2]["length"] == 1.5


def test_trace_power_rules():
    def problems(change):
        d = json.loads(json.dumps(RECORD))
        change(d)
        return [str(p) for p in loads(json.dumps(d)).problems()]

    def unplaned(d):
        d["connections"][0]["plane"] = ""

    def undeclared(d):
        d["planes"] = [{"name": "storage"}]

    def wrong_end(d):
        d["connections"][0]["b"] = ["PP-A front 1"]

    def two_outlets(d):
        d["connections"][4]["b"] = ["PDU-A outlet 2"]

    def same_feed(d):
        d["connections"][4]["a"] = ["PDU-A outlet 2"]

    def assembly(d):
        d["connections"][3]["assembly"] = "mpo12-trunk-om4-15m"

    assert problems(unplaned)[0].startswith("PW-1")
    assert problems(undeclared)[0].startswith("R-4")
    assert problems(wrong_end)[0].startswith("PW-1")
    assert problems(two_outlets)[0].startswith("PW-1")
    assert problems(same_feed) == [
        "PW-5: S1's 2 power supplies all take power from feed A-1: put them on two feeds."
    ]
    assert problems(assembly)[0].startswith("PW-1")


def test_trace_power_feed_over():
    d = json.loads(json.dumps(RECORD))
    d["feeds"][0]["amperage_a"] = 1
    d["feeds"][0]["voltage_v"] = 120
    out = [str(p) for p in loads(json.dumps(d)).problems()]
    assert out and out[0].startswith("PW-4")


def test_trace_record_device_types_with_power():
    d = json.loads(json.dumps(RECORD))
    d["device_types"] = {
        "pdu-x": {
            "model": "PDU X",
            "power_ports": [{"type": "iec-60320-c20", "name": "Input"}],
            "power_outlets": [
                {"type": "iec-60320-c13", "count": 4, "power_port": "Input", "feed_leg": "A"}
            ],
        }
    }
    d["racks"][0]["devices"][1]["device_type"] = "pdu-x"
    doc = loads(json.dumps(d))
    assert doc.problems() == []
    assert loads(dumps(doc)).device_types["pdu-x"].power_outlets[0].feed_leg == "A"
    assert isinstance(doc.connections[0], Connection) and isinstance(doc.planes[0], Plane)
    assert isinstance(doc.feeds[0], TraceFeed)
