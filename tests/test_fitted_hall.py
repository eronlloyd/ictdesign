"""planning.fitted_hall: fitted racks on a floor, summed for the trades, and read back."""

from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.planning.fitted_hall import fitted_hall
from ictdesign.planning.power_cooling import power_and_cooling
from ictdesign.planning.reference import PlanningError
from ictdesign.spaces.fitted_racks import FittedRack, Placed, fitted_rack
from ictdesign.spaces.floor import Floor, Layout, RackGroup, Space, rect
from ictdesign.spaces.rack_equipment import equipment
from ictdesign.spaces.rack_products import rack_product
from ictdesign.spaces.racks import Rack, rack_report, rack_type

MGX = fitted_rack("mgx-1.2-cabled")
OWN = FittedRack(
    rack_product("orv3", {"cross-brace": 1}),
    (*(Placed(1 + 2 * i, equipment("chassis-2ou"), load_w=4500, weight_kg=60) for i in range(8)),
     Placed(17, equipment("chassis-2ou"), load_w=9000, weight_kg=60),
     Placed(25, equipment("power-shelf-72kw"), weight_kg=45)),
    name="Own rack", slug="own-rack",
)  # fmt: skip


def room(*rows):
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000), ceiling_mm=4500))
    for i, racks in enumerate(rows):
        lay.row(racks, (1000, 1000 + 3000 * i), group=RackGroup(f"r{i}", f"Row {i}"))
    return lay


def test_a_fitted_rack_is_a_rack_with_its_devices():
    r = OWN.as_rack("A01")
    assert (r.rack_type.unit_mm, r.rack_type.u_height, r.rack_type.slug) == (48, 44, "own-rack")
    assert [(d.position, d.device_type.u_height) for d in r.devices][-1] == (25, 1)
    report = rack_report(r)
    assert report.weight_kg == OWN.gear_kg() == 585
    assert sum(d.device_type.maximum_draw or 0 for d in r.devices) == OWN.load_w() == 45000
    # One part with two loads is two device types.
    assert {d.device_type.slug for d in r.devices} == {"chassis-2ou", "chassis-2ou-2",
                                                       "power-shelf-72kw"}  # fmt: skip


def test_sums_are_the_racks_times_their_count():
    lay = room([MGX.as_rack(f"A{i}") for i in range(3)], [OWN.as_rack(f"B{i}") for i in range(2)])
    hall = fitted_hall(lay, {"own-rack": OWN}, rise_c=18)
    assert hall.products() == {"mgx-1.2-cabled": 3, "own-rack": 2}
    total, loop = hall.total(), hall.loops["mgx-1.2-cabled"]
    assert total.racks == 5
    assert total.it_kw == pytest.approx(3 * MGX.load_w() / 1000 + 90, abs=0.1)
    assert total.flow_lpm == pytest.approx(3 * loop.flow_lpm, abs=0.1)
    assert total.liquid_kw + total.air_kw == pytest.approx(total.it_kw, abs=0.2)
    rows = hall.by_row()
    assert [(d.name, d.racks) for d in rows] == [("Row 0", 3), ("Row 1", 2)]
    assert sum(d.it_kw for d in rows) == pytest.approx(total.it_kw, abs=0.1)
    assert [d.name for d in hall.by_product()] == [MGX.name, "Own rack"]
    assert [d.name for d in hall.by_space()] == ["No space"]
    counts = {name: q for q, _, _, name, _ in hall.bom()}
    assert counts["MGX rack frame, on the Open Rack V3 frame"] == 3
    assert sum(q for name, q in counts.items() if name.startswith("Open Rack V3 frame")) == 2


def test_the_schedule_has_what_enters_a_rack():
    lay = room([MGX.as_rack("A1"), MGX.as_rack("A2")], [OWN.as_rack("B1")])
    hall = fitted_hall(lay, {"own-rack": OWN})
    found = {(c.trade, c.rack): (c.each, c.total) for c in hall.connections()}
    assert found["cooling", MGX.name] == (2, 4)  # a hose to each manifold, not to each tray
    assert found["electrical", "Own rack"] == (2, 2)
    assert sum(c.each for c in hall.connections() if c.trade == "telecom") == 74
    power = next(c for c in hall.connections() if c.trade == "electrical")
    assert power.spec == "Three-phase AC, 400 to 480 V, 50 to 60 Hz"
    table = hall.schedule()
    assert [r.text for r in table.rows if hasattr(r, "text")] == [
        "Electrical", "Cooling", "Telecom"]  # fmt: skip
    assert any("no power inlet" in n for n in table.notes)


def test_a_saved_floor_still_knows_its_products():
    lay = room([MGX.as_rack("A1")], [OWN.as_rack("B1")])
    back = serialize.loads(serialize.dumps(lay))
    assert back == lay
    a, b = (fitted_hall(x, {"own-rack": OWN}) for x in (lay, back))
    assert a.total() == b.total() and a.connections() == b.connections()


def test_check_names_what_is_left_out():
    dry = replace(MGX, slug="no-loads", name="No loads", modules=(), links=(),
                  placed=tuple(replace(p, load_w=None) for p in MGX.placed))  # fmt: skip
    lay = room([dry.as_rack("A1"), Rack(rack_type("generic-cabinet-42u-600x1070"), name="X1")])
    hall = fitted_hall(lay, {"no-loads": dry})
    kinds = {p.kind for p in hall.check()}
    assert {"cooling", "catalog", "inlet"} <= kinds
    assert "1 of 2 racks are no fitted rack" in hall.check()[-1].message
    assert hall.total().racks == 1 and hall.cdus() == 0
    with pytest.raises(PlanningError, match="has the slug “no-loads”"):
        fitted_hall(lay, {"other": dry})


def test_power_and_cooling_takes_its_loads():
    lay = room([MGX.as_rack(f"A{i}") for i in range(4)])
    lay.spaces.append(Space("eda", "Pod", rect(1000, 1000, 2400, 1200)))
    for p in lay.racks:
        p.space = lay.spaces[0]
    hall = fitted_hall(lay, rise_c=18)
    plan = power_and_cooling(lay, hall.rack_loads())
    assert plan.rows[0].load_kw == pytest.approx(hall.total().it_kw, abs=0.1)
    assert hall.cdus() == 1 and hall.cdus(spare=1) == 2
    lay.racks[0].rack.name = ""
    with pytest.raises(PlanningError, match="Name every rack"):
        fitted_hall(lay).rack_loads()
