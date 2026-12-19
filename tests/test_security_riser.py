import doctest

import pytest

from ictdesign.network.ipam import allocate, check
from ictdesign.security import riser
from ictdesign.security.access import Controller, Door
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.riser import Floor, Panel, System, needs, to_netbox

HS = HardwareSet("10", (Hardware("electric-strike", fail="secure"), Hardware("power-supply")))


def _panel(name, n):
    doors = tuple(
        Door(Opening(f"{name}-{i}", width_mm=915, height_mm=2134, hardware_set="10"), HS)
        for i in range(n)
    )
    return Panel(Controller(name, readers=4, inputs=4, outputs=4), doors)


def test_module_doctests():
    assert doctest.testmod(riser).failed == 0


def test_head_end_defaults_to_lowest_and_must_exist():
    s = System("B", floors=(Floor("L1"), Floor("L2")))
    assert s.head_end == "L1"
    with pytest.raises(DoorError, match="head end"):
        System("B", floors=(Floor("L1"),), head_end="Roof")
    with pytest.raises(DoorError, match="repeat"):
        System("B", floors=(Floor("L1"), Floor("L1")))


def test_needs_skip_empty_vlans_and_plan_cleanly():
    s = System("B", site="hq", floors=(Floor("L1", (_panel("ACP-1", 2),)),))
    (n,) = needs(s, access_vlan=40)
    assert (n.name, n.hosts, n.vlan, n.site) == ("Access control", 1, 40, "hq")
    assert check(allocate("10.0.0.0/28", needs(s))) == []


def test_netbox_names_must_be_unique():
    s = System("B", floors=(Floor("L1", cameras=("C1",)), Floor("L2", cameras=("C1",))))
    with pytest.raises(DoorError, match="unique"):
        to_netbox(s)


def test_riser_draws_empty_and_tall_systems():
    assert riser.riser(System("Empty")).title == "Empty: security riser"
    tall = System("T", floors=tuple(Floor(f"L{i}", (_panel(f"ACP-{i}", 1),)) for i in range(6)))
    assert riser.riser(tall).bounds() is not None
