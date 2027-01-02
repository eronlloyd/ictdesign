"""Routed cables carried down the managers of their racks (``pathways.rack_paths``)."""

import doctest

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Circle, Polyline, Rect, Text
from ictdesign.pathways import rack_paths as module
from ictdesign.pathways.elevation import route_elevation
from ictdesign.pathways.rack_paths import Landing, rack_paths, unit_height_mm
from ictdesign.pathways.routing import Cable, RoutingError, route_cables
from ictdesign.routing.tray_coils import SlackCoil
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type, with_managers

CAT6A = CableLine.of("cat6a", 24)


def room(elevation=2700, managers=True, facing="south", cables=3):
    kind = rack_type("generic-cabinet-45u-800x1200")
    if managers:
        kind = with_managers(kind, 100, 150)
    lay = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3600))
    for name, x in (("A", 1000), ("B", 5000)):
        device = Device(device_type("cable-manager-1u"), 39, name="HCM")
        lay.place(Rack(kind, [device], name=name), x, 1400 if facing == "east" else 1000,
                  facing=facing)  # fmt: skip
    lay.pathways.append(Pathway("Row", ((500, 2300), (7000, 2300)), 304.8, elevation,
                                kind="overhead" if elevation > 0 else "underfloor"))  # fmt: skip
    names = [f"C{n}" for n in range(1, cables + 1)]
    return lay, route_cables(lay, [Cable(n, "A", "B", CAT6A, slack_m=3) for n in names])


def landings(cables=3, u=40, **kw):
    return [Landing(f"C{n}", "a", u, **kw) for n in range(1, cables + 1)]


def coil(length_m=40):
    return SlackCoil(CableLine.custom(3.0, 1), length_m, 400)


def test_doctests():
    assert doctest.testmod(module).failed == 0


def test_a_managers_fill_is_its_cables_over_its_inside():
    lay, plan = room(cables=1)
    found = rack_paths(lay, plan, landings(1))
    vertical, horizontal = found.managers
    area = 24 * 3.14159265 / 4 * CAT6A.od_mm**2
    assert vertical.area_mm2 == pytest.approx(area)
    assert vertical.fill_pct == pytest.approx(100 * area / (100 * 150))
    depth = device_type("cable-manager-1u").depth_mm
    assert horizontal.fill_pct == pytest.approx(100 * area / (44.45 * depth))
    assert not found.problems


def test_cables_are_shared_out_and_an_overfull_manager_is_a_warning():
    lay, plan = room()
    found = rack_paths(lay, plan, landings())
    assert [found.end(c, "a").vertical for c in ("C1", "C2", "C3")] == [
        "front left manager", "front right manager", "front left manager"]  # fmt: skip
    assert found.manager("A", "HCM").count == 48  # the two from the left; the third meets neither
    (problem,) = found.problems
    assert (problem.kind, problem.refs, problem.severity) == (
        "manager-fill", ("A", "HCM"), "warning")  # fmt: skip
    assert not rack_paths(lay, plan, landings(), fill_fraction=0.5).problems


def test_a_landing_may_name_its_manager():
    lay, plan = room()
    found = rack_paths(lay, plan, landings(manager="front right manager"))
    assert found.manager("A", "front right manager").count == 72
    assert found.manager("A", "front left manager") is None


@pytest.mark.parametrize("elevation", [2700, -300])
def test_only_the_cables_that_pass_a_section_fill_it(elevation):
    """The fullest section is at the top from overhead, and at the bottom from below."""
    lay, plan = room(elevation, cables=2)
    name = "front left manager"
    found = rack_paths(lay, plan, [Landing("C1", "a", 5, manager=name),
                                   Landing("C2", "a", 30, manager=name)])  # fmt: skip
    above = elevation > 0
    assert all(e.above is above for e in found.ends)
    assert found.manager("A", name).count == 48
    down = {e.cable: e.inside_m for e in found.ends}
    assert (down["C1"] > down["C2"]) is above


@pytest.mark.parametrize(("u", "through"), [(41, "HCM"), (42, ""), (37, "HCM"), (36, "")])
def test_a_port_uses_a_horizontal_manager_within_two_units(u, through):
    lay, plan = room(cables=1)
    assert rack_paths(lay, plan, landings(1, u)).end("C1", "a").horizontal == through


def test_a_rack_with_no_managers_takes_the_cable_straight_to_its_port():
    lay, plan = room(managers=False, cables=1)
    found = rack_paths(lay, plan, landings(1, 20, face="rear"))
    end = found.end("C1", "a")
    assert (end.vertical, end.horizontal, found.managers) == ("", "", ())
    top = lay.racks[0].rack.rack_type
    assert end.inside_m == pytest.approx(
        (module_height(top) - unit_height_mm(lay.racks[0], 20)) / 1000, abs=0.01)  # fmt: skip


def module_height(kind):
    from ictdesign.spaces.rack_views import frame

    return frame(kind).height_mm


@pytest.mark.parametrize(
    ("bad", "says"),
    [
        ([Landing("C1", "a", 46)], "has no unit 46"),
        ([Landing("C1", "a", 1), Landing("C1", "a", 2)], "lands twice"),
        ([Landing("C1", "a", 1, manager="rear left")], "no vertical manager 'rear left'"),
        ([Landing("C9", "a", 1)], "C9"),
    ],
)
def test_landings_that_do_not_fit_are_refused(bad, says):
    lay, plan = room()
    with pytest.raises(RoutingError, match=says):
        rack_paths(lay, plan, bad)


@pytest.mark.parametrize("facing", ["north", "south", "east"])
def test_the_elevation_carries_the_cable_to_its_unit(facing):
    lay, plan = room(facing=facing)
    found = rack_paths(lay, plan, landings())
    d = route_elevation(lay, plan, "C1", paths=found)
    cable = next(i for i in d.items if isinstance(i, Polyline) and i.style == "cable")
    port = next(i for i in d.items if isinstance(i, Circle) and "U40" in (i.title or ""))
    ends = [(p[0], p[1]) for p in (cable.points[0], cable.points[-1])]
    assert (pytest.approx(port.cx), pytest.approx(port.cy)) in ends
    shown = [i for i in d.items if isinstance(i, Rect) and i.meta and i.meta.kind == "manager"]
    assert len(shown) == 3  # cabinet B has no landing, so only its outline shows
    assert [i.style for i in shown if "HCM" in i.title] == ["over"]
    assert any("OVER its limit" in i.text for i in d.items if isinstance(i, Text))


def test_coils_lie_on_the_tray_and_pile_up_where_they_overlap():
    lay, plan = room(cables=1)
    d = route_elevation(lay, plan, "C1", coils=[(1, coil()), (1.2, coil()), (3, coil())])
    low, piled, apart = [i for i in d.items if isinstance(i, Rect) and i.style == "coil"]
    assert low.y + low.h == pytest.approx(-2700)
    assert piled.y + piled.h == pytest.approx(low.y)
    assert apart.y == pytest.approx(low.y)
    with pytest.raises(RoutingError, match="no coil lies 9 m"):
        route_elevation(lay, plan, "C1", coils=[(9, coil())])
