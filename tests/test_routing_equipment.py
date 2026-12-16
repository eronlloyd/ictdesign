"""The equipment layer (#605, R12): ports, panels and paths through vertical managers."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import build, shortest
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import _cab, _room, _tray
from ictdesign.routing.equipment import Manager, equip, ports
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.verify import verify
from ictdesign.spaces.racks import Device, device_type

CAT6A = CableLine.of("cat6a", 1)


def _two(**kw):
    lay = _room()
    for name, x in (("A01", 1000), ("A02", 4000)):
        _cab(lay, name, x, 1000).rack.devices.extend([
            Device(device_type("patch-panel-24-1u"), 30, name="PP"),
            Device(device_type("patch-panel-24-1u"), 20, name="PP2"),
        ])  # fmt: skip
    lay.pathways.append(_tray("T", ((800, 2200), (5000, 2200)), 2400))
    managers = [Manager("VCM-A01", "rack:A01", **kw), Manager("VCM-A02", "rack:A02", "right", **kw)]
    return lay, equip(build(lay), lay, managers)


def test_every_port_of_every_racked_device_is_a_node():
    lay, g = _two()
    want = {f"rack:{r}/{d}/{face}/{n}" for r in ("A01", "A02") for d in ("PP", "PP2")
            for face in ("front", "rear") for n in range(1, 25)}  # fmt: skip
    have = {n for n in g.nodes if n.count("/") == 3}
    assert have == want  # a patch panel's 24 jacks in front, 24 terminations behind
    rear = g.nodes["rack:A01/PP/rear/1"].at
    front = g.nodes["rack:A01/PP/front/1"].at
    assert rear[1] < front[1]  # A01 faces south: its rear is north of its front
    assert list(ports(lay.racks[0].rack.devices[0]))[:2] == [("front", "1"), ("front", "2")]


def test_a_port_to_port_route_goes_through_both_managers_and_verifies():
    lay, g = _two()
    r = shortest(g, "rack:A01/PP2/front/3", "rack:A02/PP/front/24", cable=CAT6A)
    assert (r.edges[0].key, r.edges[1].key) == ("rack:A01/PP2", "VCM-A01")
    assert r.edges[-1].key == "rack:A02/PP" and "VCM-A02" in {e.key for e in r.edges}
    assert verify(r, lay) == []
    rack_to_rack = shortest(g, "rack:A01", "rack:A02").length_mm
    assert r.length_mm > rack_to_rack + 2 * 1000  # down two managers and across to each port


def test_equipping_a_cabinet_leaves_rack_to_rack_routes_as_they_were():
    lay, g = _two()
    before = shortest(build(lay), "rack:A01", "rack:A02")
    after = shortest(g, "rack:A01", "rack:A02")
    assert after.length_mm == before.length_mm and verify(after, lay) == []


def test_the_managers_finger_radius_bounds_the_cables_it_carries():
    _, g = _two()  # 150 mm wide: fingers of 75 mm
    turns = [e.radius_mm for e in g.edges if e.kind == "cabinet" and e.turn_deg]
    assert turns and max(turns) == 75
    with pytest.raises(RoutingError):
        shortest(g, "rack:A01/PP/front/1", "rack:A02/PP/front/1", bend_radius_mm=100)
    _, wide = _two(width_mm=250)
    r = shortest(wide, "rack:A01/PP/front/1", "rack:A02/PP/front/1", bend_radius_mm=100)
    assert min(e.radius_mm for e in r.edges if e.kind in ("cabinet", "manager")
               and e.turn_deg) >= 100  # fmt: skip


def test_with_no_manager_a_cabinet_routes_down_its_own_side_in_free_air():
    lay = _room()
    for name, x in (("A01", 1000), ("A02", 4000)):
        _cab(lay, name, x, 1000).rack.devices.append(
            Device(device_type("patch-panel-24-1u"), 30, name="PP")
        )
    lay.pathways.append(_tray("T", ((800, 2200), (5000, 2200)), 2400))
    g = equip(build(lay), lay)
    r = shortest(g, "rack:A01/PP/front/1", "rack:A02/PP/front/1")
    inside = [e for e in r.edges if e.kind in ("cabinet", "manager")]
    assert {e.key for e in inside if e.kind == "manager"} == {"rack:A01 side", "rack:A02 side"}
    assert all(e.radius_mm is None for e in inside) and verify(r, lay) == []


def test_assignment_routes_cables_port_to_port():
    lay, g = _two()
    reqs = [Request(f"C{k}", f"rack:A01/PP/front/{k}", f"rack:A02/PP/front/{k}", CAT6A)
            for k in (1, 2, 3)]  # fmt: skip
    a = assign(g, lay, reqs)
    assert all(p.route for p in a.placed)
    (fill,) = [f for f in a.fills if f.key == "pathway:T:1:s1"]
    assert sorted(fill.cables) == ["C1", "C2", "C3"]


def test_the_equipped_graph_is_deterministic_and_stamped_apart():
    lay, g = _two()
    _, again = _two()
    assert g.stamp == again.stamp != build(lay).stamp


def test_bad_managers_are_refused():
    lay, _ = _two()
    with pytest.raises(RoutingError):
        equip(build(lay), lay, [Manager("X", "rack:Z99")])
    with pytest.raises(RoutingError):
        equip(build(lay), lay, [Manager("X", "rack:A01"), Manager("Y", "rack:A01")])
    with pytest.raises(RoutingError):
        Manager("X", "rack:A01", side="top")
