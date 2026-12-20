from ictdesign.network import pon
from ictdesign.network.pon import Odn
from ictdesign.network.pon.schedules import (
    bom,
    bom_table,
    ont_table,
    port_table,
    splitter_table,
    to_netbox,
)


def odn():
    return pon.cascaded([4, 8], 2000, distribution_m=[800], drop_m=50, onts=28)


def test_splitter_schedule_counts_outputs():
    rows = splitter_table(odn()).rows
    assert len(rows) == 5
    last = rows[-1]
    assert last[0] == "s2-4" and last[7:] == ("8", "4", "4")


def test_ont_schedule_matches_the_budget():
    o = odn()
    b = pon.ont_budgets(o.graph, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25,
                        write=False)  # fmt: skip
    t = ont_table(o, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)
    row = next(r for r in t.rows if r[0] == "ont-28")
    assert row[7] == f"{b['ont-28'].max_loss_db:.2f}"
    assert row[-1] == ("yes" if b["ont-28"].passes else "no")
    assert len(t.rows) == 28


def test_ports_and_bom_over_two_ports():
    a = odn()
    c = pon.centralized(32, 3000, distribution_m=400, drop_m=50, onts=20)
    t = port_table({"1/1": a, "1/2": c})
    assert [r[:4] for r in t.rows] == [("1/1", "5", "28", "4"), ("1/2", "1", "20", "12")]
    items = {i: q for i, q, _ in bom({"1/1": a, "1/2": c})}
    assert items["OLT PON port"] == 2 and items["ONT"] == 48 and items["Splitter 1:32"] == 1
    assert items["Fiber, feeder"] == 5000.0
    assert bom_table({"1/1": a}).csv().startswith("Item,Quantity,Unit\n")


def test_taps_in_the_bom():
    t = pon.tapped([10, 15], 4, feeder_m=2000, spacing_m=500, excess_loss_db=0.5)
    items = [i for i, _, _ in bom({"p": t})]
    assert any(i.startswith("Tap ") for i in items)


def test_netbox_export_wires_every_leg():
    o = Odn()
    o.splitter("fdh-1", "olt", split="1:8", length_m=3000, kind="fdh", site="FDH 1")
    o.ont("ont-1", "fdh-1", length_m=400, port=3)
    data = to_netbox({"pon0": o}, olt="OLT-A", site="Elm")
    assert [d["name"] for d in data["devices"]] == ["OLT-A", "fdh-1", "ont-1"]
    feeder, drop = data["cables"]
    assert feeder["a_terminations"][0] == {"object_type": "dcim.interface", "device": "OLT-A",
                                           "name": "pon0"}  # fmt: skip
    assert drop["a_terminations"][0]["name"] == "OUT 4" and drop["length"] == 400.0
    fronts = data["front_port_templates"]
    assert len(fronts) == 8 and fronts[7]["rear_ports"][0]["rear_port_position"] == 8
    assert data["devices"][1]["comments"] == "Site: FDH 1"
    two = to_netbox({"a": o, "b": o})
    assert "a fdh-1" in [d["name"] for d in two["devices"]]
