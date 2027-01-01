from dataclasses import replace

import pytest

from ictdesign.cabling import trace
from ictdesign.cabling.racksheet import rack_sheet
from ictdesign.ifc.model import ifc_model
from ictdesign.routing import build
from ictdesign.routing.catalog import _room, _tray
from ictdesign.routing.equipment import equip
from ictdesign.routing.tray_records import StudyDevice, StudyEnd, example, run
from ictdesign.spaces.hall import aisle_profile
from ictdesign.spaces.racks import (
    OPEN_U_MM,
    Device,
    Rack,
    RackError,
    RackType,
    device_type,
    elevation,
    rack_height,
    rack_type,
)

ORV3 = "ocp-orv3-44ou"  # 44 units of 48 mm


def test_open_rack_units_are_48_mm():
    eia = RackType("EIA frame", 44, width=19)
    open_u = RackType("ORv3 frame", 44, width=21, unit_mm=OPEN_U_MM)
    # Hand: 44 × 44.45 = 1955.8; 44 × 48 = 2112; each plus the 100 mm allowance.
    assert rack_height(eia).mm == pytest.approx(2055.8, abs=1)
    assert rack_height(open_u).mm == 2212
    assert "OpenU" in rack_height(open_u).source
    with pytest.raises(RackError):
        RackType("odd", 42, unit_mm=50)


def test_open_rack_round_trips_and_draws_at_its_pitch():
    rt = RackType("ORv3 frame", 10, width=21, unit_mm=OPEN_U_MM)
    assert RackType.from_dict(rt.to_dict()) == rt
    tall = elevation(Rack(rt, name="A")).bounds()
    short = elevation(Rack(RackType("EIA frame", 10), name="B")).bounds()
    # 10 units drawn 35.5 mm taller (10 × 3.55)
    assert (tall[3] - tall[1]) - (short[3] - short[1]) == pytest.approx(35.5, abs=0.01)


@pytest.mark.parametrize(
    ("slug", "cold_mm", "hot_mm", "ceiling_mm"),
    [
        ("ocp-colo-acceptable", 1200, 900, 3100),
        ("ocp-colo-optimum", 1500, 1200, 4500),
        ("deschutes-redmond-hac", 1371.6, 1737.36, 4267.2),  # 54 in, 68.4 in, 14 ft
    ],
)
def test_ocp_hall_profiles(slug, cold_mm, hot_mm, ceiling_mm):
    p = aisle_profile(slug)
    assert p.cold_aisle_mm == pytest.approx(cold_mm)
    assert p.hot_aisle_mm == pytest.approx(hot_mm)
    assert p.ceiling_mm == pytest.approx(ceiling_mm)


def _hall():
    """A hall with one Open Rack that holds a 1U panel at unit 1 and another at unit 41."""
    lay = _room()
    panels = [Device(device_type("patch-panel-24-1u"), u, name=f"PP{u}") for u in (1, 41)]
    lay.place(Rack(rack_type(ORV3), panels), 1000, 1000).facility_id = "A01"
    lay.pathways.append(_tray("T", ((800, 2200), (5000, 2200)), 2600))
    return lay


def test_routes_reach_a_port_at_the_racks_own_pitch():
    lay = _hall()
    g = equip(build(lay), lay, [])
    low, high = (g.nodes[f"rack:A01/PP{u}/front/1"].at[2] for u in (1, 41))
    assert high - low == pytest.approx(40 * 48, abs=1)  # by hand: 40 units of 48 mm, 1,920 mm
    # The rails are centered in 2,286 mm: (2286 - 44 x 48) / 2 = 87, and half a unit more.
    assert low == pytest.approx(87 + 24, abs=1)


def test_ifc_places_devices_at_the_racks_own_pitch():
    whole = ifc_model(_hall())
    low, high = (whole.element(f"device:PP{u}").geometry[0].box for u in (1, 41))
    assert high[2] - low[2] == pytest.approx(40 * 48, abs=0.1)
    assert low[5] == pytest.approx(48)  # one unit high


def test_drops_in_a_tray_study_use_the_racks_own_pitch():
    records = example()
    racks = tuple(replace(r, type=ORV3) for r in records.racks)
    drops = []
    for u in (41, 1):
        cable = replace(
            records.cables[0], a=StudyEnd("X", ("1",)), b=StudyEnd(rack="B3"), quantity=1
        )
        device = StudyDevice("X", "A1", u)
        study = replace(records, racks=racks, cables=(cable,), coils=(), devices=(device,))
        drops.append(run(study).reaches[0].drops_m)
    assert drops[1] - drops[0] == pytest.approx(1.92, abs=0.011)


def test_a_rack_sheet_draws_units_at_the_racks_own_pitch():
    record = {
        "trace": "0.1", "admin_class": 1,
        "racks": [{"id": "A01", "rack_type": ORV3, "devices": [
            {"name": f"PP{u}", "device_type": "patch-panel-24-1u", "position": u}
            for u in (1, 41)]}],
        "connections": [{"a": ["PP1 front 1"], "b": ["PP41 front 1"], "type": "cat6a"}],
    }  # fmt: skip
    drawn = rack_sheet(trace.Trace.from_dict(record), ["A01"]).drawing
    tops = {i.meta.id.split("-")[-1]: i.y for i in drawn.items
            if getattr(i, "meta", None) and i.meta.kind == "device"}  # fmt: skip
    assert tops["PP1"] - tops["PP41"] == pytest.approx(40 * 48)
