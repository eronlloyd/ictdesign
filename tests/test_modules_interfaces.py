"""Module interfaces and the links between copies (#548, phase 4)."""

import pytest

from ictdesign.modules import (
    Interface,
    Link,
    Module,
    ModuleError,
    check,
    check_interfaces,
    check_links,
    check_module,
    placed,
    rollup,
    row,
    stamp,
)
from ictdesign.modules.interfaces import water_class_c
from ictdesign.spaces.capacity import RackProfile
from ictdesign.spaces.floor import Keepout, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")
AI = RackProfile("ai-120", it_kw=120, liquid_fraction=0.85, depth_mm=1070)


def pod(**extra) -> Module:
    """Five 120 kW racks: 600 kW IT, 510 kW to liquid, 90 kW to air."""
    interfaces = (
        Interface("PWR-A", "power", (0, 500), power_kw=700, system="dc", voltage_v=800, path="A"),
        Interface("PWR-B", "power", (0, 1500), power_kw=700, system="dc", voltage_v=800, path="B"),
        Interface("TCS", "liquid", (3000, 1135), power_kw=600, water_class="W32",
                  flow_l_min=900, pressure_kpa=300),
        Interface("FIBER", "network", (1500, 0), ports=16, gbps=800, media="MPO-16 SMF"),
        Interface("BMS", "controls", (3000, 0), protocol="BACnet", required=False),
    )  # fmt: skip
    return Module("pod", "Pod", row([Rack(CAB, name=f"R{i}") for i in range(1, 6)], (0, 600),
                                    profile=AI), size_mm=(3000, 2270),
                  interfaces=extra.get("interfaces", interfaces))  # fmt: skip


def block(kw: float = 2000, **kw_extra) -> Module:
    return Module("pb", "Power block", (Keepout("Skid", rect(0, 0, 3000, 2000)),), interfaces=(
        Interface("A", "power", (0, 500), "out", power_kw=kw, system="dc", voltage_v=800,
                  path="A", **kw_extra),
        Interface("B", "power", (0, 1500), "out", power_kw=kw, system="dc", voltage_v=800,
                  path="B", **kw_extra),
    ))  # fmt: skip


def plant(water_class: str = "W27") -> Module:
    return Module("cdu", "Cooling block", (Keepout("CDU", rect(0, 0, 1200, 1000)),), interfaces=(
        Interface("TCS", "liquid", (1200, 500), "out", power_kw=2000, water_class=water_class),
        Interface("NET", "network", (0, 500), "out", ports=64, gbps=800, media="MPO-16 SMF"),
    ))  # fmt: skip


def site(n_pods=2, **kw):
    pods = [stamp(pod(), f"P{i}", (3000 * (i - 1), 0)) for i in range(1, n_pods + 1)]
    others = [stamp(block(**kw), "PB", (0, 3000)), stamp(plant(), "CP", (4000, 3000))]
    links = [lk for i in range(1, n_pods + 1) for lk in (
        Link("PB/A", f"P{i}/PWR-A"), Link("PB/B", f"P{i}/PWR-B"), Link("CP/TCS", f"P{i}/TCS"),
        Link("CP/NET", f"P{i}/FIBER"))]  # fmt: skip
    return [*pods, *others], links


def test_a_linked_site_has_no_problems():
    copies, links = site()
    assert check_links(copies, links) == []
    assert check(copies, links=links) == []


def test_out_interfaces_supply_their_module_in_the_rollup():
    r = rollup(block())
    power = [(b.path, b.supply_value) for b in r.copies[0].balances if b.service == "power_kw"]
    assert power == [("A", 2000), ("B", 2000)]


def test_a_source_asked_for_more_than_it_provides_by_hand():
    # Four pods of 600 kW on each path: 2,400 kW from a 2,000 kW path; and 4 × 510 = 2,040 kW
    # of heat to a 2,000 kW cooling plant.
    copies, links = site(4)
    got = [(p.kind, p.refs) for p in check_links(copies, links)]
    assert got == [("overload", ("PB/A",)), ("overload", ("PB/B",)), ("overload", ("CP/TCS",))]
    assert "asked for 2,400 kW and provides 2,000 kW" in check_links(copies, links)[0].message


def test_a_load_over_its_own_interface_rating():
    small = pod().interfaces
    small = (Interface("PWR-A", "power", (0, 500), power_kw=500, system="dc", voltage_v=800,
                       path="A"), *small[1:])  # fmt: skip
    copies = [stamp(pod(interfaces=small), "P1"), stamp(block(), "PB", (0, 3000))]
    got = check_links(copies, [Link("PB/A", "P1/PWR-A")])
    assert ("overload", ("P1/PWR-A",)) in [(p.kind, p.refs) for p in got]


def test_ports_run_out():
    pods = [stamp(pod(), f"P{i}", (3000 * i, 0)) for i in range(5)]
    copies = [*pods, stamp(plant(), "CP", (0, 3000))]
    links = [Link("CP/NET", f"P{i}/FIBER") for i in range(5)]
    got = [p for p in check_links(copies, links) if p.kind == "overload"]
    assert [p.message for p in got] == ["CP/NET is asked for 80 ports and has 64."]


@pytest.mark.parametrize(("source", "why"), [
    (Interface("A", "power", (0, 0), "out", power_kw=9999, system="ac-3ph", voltage_v=415),
     "ac-3ph feeds dc"),
    (Interface("A", "power", (0, 0), "out", power_kw=9999, system="dc", voltage_v=380),
     "380 V feeds 800 V"),
    (Interface("A", "liquid", (0, 0), "out", power_kw=9999), "a liquid source feeds a power load"),
])  # fmt: skip
def test_mismatches(source, why):
    src = Module("s", "S", (), size_mm=(10, 10), interfaces=(source,))
    copies = [stamp(pod(), "P1"), stamp(src, "S", (5000, 0))]
    got = [
        p.message for p in check_links(copies, [Link("S/A", "P1/PWR-A")]) if p.kind == "mismatch"
    ]
    assert got == [f"S/A → P1/PWR-A: {why}."]


def test_voltage_within_tolerance_matches():
    src = Module("s", "S", (), size_mm=(10, 10), interfaces=(
        Interface("A", "power", (0, 0), "out", power_kw=9999, system="dc", voltage_v=790,
                  tolerance_pct=2),))  # fmt: skip
    copies = [stamp(pod(), "P1"), stamp(src, "S", (5000, 0))]
    assert not [p for p in check_links(copies, [Link("S/A", "P1/PWR-A")]) if p.kind == "mismatch"]


def test_water_warmer_than_the_load_class_allows():
    copies = [stamp(pod(), "P1"), stamp(plant("W40"), "CP", (5000, 0))]
    got = [p.message for p in check_links(copies, [Link("CP/TCS", "P1/TCS")])
           if p.kind == "mismatch"]  # fmt: skip
    assert got == ["CP/TCS → P1/TCS: W40 water feeds a W32 load."]
    assert water_class_c("W17") == 17 and water_class_c("W+") == float("inf")


def test_links_that_are_missing_or_backwards_and_unlinked_inputs():
    copies = [stamp(pod(), "P1"), stamp(block(), "PB", (0, 3000))]
    got = check_links(copies, [Link("PB/Z", "P1/PWR-A"), Link("P1/PWR-B", "PB/B")])
    kinds = [(p.kind, p.refs) for p in got]
    assert kinds[:2] == [("link", ("PB/Z",)), ("link", ("P1/PWR-B", "PB/B"))]
    # Every required input is now unlinked; BMS is optional.
    assert [r for k, r in kinds if k == "unlinked"] == [("P1/PWR-A",), ("P1/PWR-B",), ("P1/TCS",),
                                                       ("P1/FIBER",)]  # fmt: skip


def test_interfaces_land_on_the_floor_with_their_side_turned():
    p = placed(stamp(pod(), "P1", (1000, 2000), rotation_deg=90))
    # Turned 90° counterclockwise, the module's west edge faces south.
    pwr = p[0]
    assert (pwr.name, pwr.side) == ("P1/PWR-A", "south")
    fiber = p[3]
    assert fiber.side == "west" and fiber.x_mm == 1000


def test_interfaces_off_the_edge_or_named_twice():
    bad = Module("m", "M", (), size_mm=(1000, 1000), interfaces=(
        Interface("X", "power", (500, 500)), Interface("Y", "air", (0, 10)),
        Interface("Y", "air", (0, 20))))  # fmt: skip
    got = [p.message for p in check_interfaces(bad)]
    assert got == ["m has two interfaces named Y.", "X of m is not on the edge of its footprint."]
    assert [p.kind for p in check_module(bad)] == ["interface", "interface"]


@pytest.mark.parametrize(("kw", "message"), [
    ({"name": "A/B"}, "without a slash"),
    ({"kind": "steam"}, "kind is one of"),
    ({"direction": "both"}, "in or out"),
    ({"system": "ac-2ph"}, "system is one of"),
    ({"water_class": "W99x"}, "ASHRAE water class"),
    ({"power_kw": -1}, "0 or more"),
])  # fmt: skip
def test_bad_interfaces_are_refused(kw, message):
    with pytest.raises(ModuleError, match=message):
        Interface(**{"name": "I", "kind": "power", "at": (0, 0), **kw})
