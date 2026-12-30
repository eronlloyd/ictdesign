"""Services over a row, the openings in cabinets, and the connections between them (#1139)."""

import math
from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways.connections import OVER_FRONT, Link, check_connections, connect, link
from ictdesign.pathways.racking import check_racking, put_up
from ictdesign.pathways.services import (
    RowService,
    ServiceError,
    ServiceRun,
    check_services,
    over_row,
)
from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
from ictdesign.spaces.racks import (
    Device,
    Opening,
    Rack,
    RackError,
    VerticalManager,
    device_types,
    rack_type,
    with_managers,
)
from ictdesign.supports.racking import Racking

ALL = (
    RowService("telecom-tray", 300, 3000, "generic:ladder-18x4"),
    RowService("dc-busbar", 560, 2600),
    RowService("coolant-supply", 740, 2600, "dn100"),
    RowService("coolant-return", 900, 2600, "dn100"),
)


def row(facing="south", services=ALL, count=3, cabinet="generic-cabinet-42u-600x1070"):
    kind = rack_type(cabinet) if isinstance(cabinet, str) else cabinet
    group = RackGroup("row-1", "Row 1")
    side = facing in ("east", "west")
    racks = [
        PlacedRack(Rack(kind, name=f"A{n}"), *((2000, 2000 + 600 * n) if side
                                              else (2000 + 600 * n, 2000)), facing, group)
        for n in range(count)
    ]  # fmt: skip
    lay = Layout(Floor("Hall", rect(0, 0, 8000, 8000), ceiling_mm=4500), racks=racks)
    return over_row(lay, "Row 1", services)


def kinds(problems):
    return sorted(p.kind for p in problems)


def test_a_pipe_weighs_its_steel_and_its_coolant():
    pipe = next(r for r in row().service_runs if r.kind == "coolant-supply")
    # 114.3 mm outside, 3.048 mm wall: bore 108.204 mm
    steel = math.pi / 4 * (0.1143**2 - 0.108204**2) * 8000
    coolant = math.pi / 4 * 0.108204**2 * 1020
    assert pipe.kg_per_m == pytest.approx(steel + coolant, abs=0.06)


@pytest.mark.parametrize(("facing", "front"), [("south", 3070), ("north", 2000),
                                               ("east", 3070), ("west", 2000)])  # fmt: skip
def test_every_service_goes_where_the_design_says(facing, front):
    across = 1 if facing in ("south", "north") else 0
    into = -1 if facing in ("south", "east") else 1
    lay = row(facing)
    bar = next(r for r in lay.service_runs if r.kind == "dc-busbar")
    assert {p[across] for p in bar.points} == {front + into * 560}
    assert lay.pathways[0].points[0][across] == front + into * 300
    lay = connect(lay)
    assert check_connections(lay) == []
    assert len(lay.connections) == 3 * 4


def test_services_that_clash_or_drip_are_found():
    bar = RowService("dc-busbar", 560, 2600)
    lay = row(services=(bar, RowService("coolant-supply", 600, 2600)))
    assert kinds(check_services(lay)) == ["service-clash"]
    lay = row(services=(bar, RowService("coolant-supply", 680, 2600)))
    assert kinds(check_services(lay)) == ["service-gap"]
    over = RowService("coolant-supply", 560, 3000)
    lay = row(services=(RowService("dc-busbar", 560, 2600), over))
    assert kinds(check_services(lay)) == ["pipe-above"]
    lay = row(services=(RowService("dc-busbar", 560, 2600), replace(over, drip_pan=True)))
    assert check_services(lay) == []
    low = row(services=(RowService("coolant-supply", 560, 1950),))
    assert kinds(check_services(low)) == ["service-clash"] * 3
    high = row(services=(RowService("coolant-supply", 560, 4450),))
    assert kinds(check_services(high)) == ["service-clash"]


def turn_radii(points):
    """The radius of the circle through each three points of a line."""
    for a, b, c in zip(points, points[1:], points[2:], strict=False):
        p, q, r = math.dist(a, b), math.dist(b, c), math.dist(a, c)
        s = (p + q + r) / 2
        area = math.sqrt(max(s * (s - p) * (s - q) * (s - r), 0))
        if area > 1e-3 * r * r:
            yield p * q * r / (4 * area)


def boxes(lay):
    from ictdesign.pathways.components import components
    from ictdesign.pathways.connections import _solids, _sources

    return _solids(lay, _sources(lay, components(lay)))


@pytest.mark.parametrize("supply_back_mm", range(620, 1060, 40))
def test_connections_bend_no_tighter_and_go_round_what_is_there(supply_back_mm):
    services = (
        RowService("telecom-tray", 260, 3000, "generic:ladder-12x4"),
        RowService("power-tray", 480, 2700, "generic:ladder-6x4"),
        RowService("coolant-supply", supply_back_mm, 2700),
        RowService("coolant-return", supply_back_mm + 160, 2700),
    )
    lay = connect(row(services=services))
    assert not [p for p in check_connections(lay) if p.kind != "no-connection"]
    solids = boxes(lay)
    openings = {o.name: o for o in lay.racks[0].rack.rack_type.openings}
    for c in lay.connections:
        assert all(r >= c.bend_radius_mm * 0.96 for r in turn_radii(c.points)), c.name
        rack = next(p for p in lay.racks if p.rack.name == c.rack)
        if c.opening == OVER_FRONT:
            continue
        o = openings[c.opening]
        x, y = rack.local(o.left_mm, o.back_mm)
        end = c.points[-1]
        assert abs(end[0] - x) <= (o.width_mm - c.od_mm) / 2 + 0.1
        assert abs(end[1] - y) <= (o.depth_mm - c.od_mm) / 2 + 0.1
        for a, b in zip(c.points, c.points[1:], strict=False):
            for k in range(11):
                q = [p + (r - p) * k / 10 for p, r in zip(a, b, strict=True)]
                for name, s in solids:
                    inside = all(s[i] < q[i] < s[i + 3] for i in range(3))
                    assert not inside or name == c.run, (c.name, name, q)


def test_two_things_in_one_opening_keep_apart():
    lay = connect(row())
    for rack in ("A0", "A1", "A2"):
        ends = [(c.points[-1], c.od_mm) for c in lay.connections if c.rack == rack]
        for i, (a, da) in enumerate(ends):
            for b, db in ends[:i]:
                assert math.dist(a, b) >= (da + db) / 2 + 9.9


def test_openings_are_shared_only_when_they_run_out():
    lay = connect(row())
    by = {(c.rack, c.opening): set() for c in lay.connections}
    for c in lay.connections:
        by[c.rack, c.opening].add(c.service)
    assert all(len(v) == 1 for v in by.values())
    one = replace(rack_type("generic-cabinet-42u-600x1070"),
                  openings=(Opening("rear", 300, 900, 300, 225),))  # fmt: skip
    lay = connect(row(cabinet=one, services=ALL[1:]))
    assert kinds(check_connections(lay)) == ["opening-shared"] * 3


def test_a_cabinet_that_cannot_take_a_service_is_told():
    kind = rack_type("generic-cabinet-42u-600x1070")
    dry = replace(kind, openings=tuple(replace(o, takes=("telecom", "power"))
                                       for o in kind.openings))  # fmt: skip
    lay = connect(row(cabinet=dry, count=1))
    assert kinds(check_connections(lay)) == ["no-opening"] * 2
    lay = connect(row(count=1), links={"coolant": Link(120, 300)})
    assert kinds(check_connections(lay)) == ["no-connection"] * 2
    lay = connect(row(count=1))
    lay.racks[0].x_mm += 300
    assert "connection-moved" in kinds(check_connections(lay))


def test_the_racking_carries_the_pipes():
    up = Racking("Pod", (1900, 3900), (1950, 3120), (2600, 3000), plate_mm=(101.6, 250))
    one = row(services=(RowService("coolant-supply", 500, 2600),))
    [(_, result)] = check_racking(put_up(one, up))
    assert result.problems == ()
    [(_, bare)] = check_racking(put_up(row(services=()), up))
    pipe = one.service_runs[0]
    span_m = (pipe.points[1][0] - pipe.points[0][0]) / 1000
    more = sum(p.down_kg for p in result.posts) - sum(p.down_kg for p in bare.posts)
    assert more == pytest.approx(pipe.kg_per_m * span_m, abs=0.5)
    low = row(services=(RowService("coolant-supply", 500, 2560),))
    [(_, hit)] = check_racking(put_up(low, up))
    assert "racking-clash" in kinds(hit.problems)


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_all_of_it_is_in_the_model(schema):
    m = ifc_model(connect(row()), schema=schema)
    found = {e.key: e for e in m.elements}
    assert found["service:Row 1 coolant supply"].predefined == "RIGIDSEGMENT"
    assert found["service:Row 1 DC busbar"].predefined == "BUSBARSEGMENT"
    assert found["connection:Row 1 coolant supply to A0"].predefined == "FLEXIBLESEGMENT"
    assert sum(k.startswith("opening:") for k in found) == 3 * 2


def test_a_layout_with_services_is_saved_and_read():
    lay = connect(row())
    again = serialize.from_dict(serialize.to_dict(lay))
    assert again.service_runs == lay.service_runs
    assert again.connections == lay.connections


def test_what_makes_no_sense_is_refused():
    with pytest.raises(ServiceError):
        RowService("steam", 300, 2600)
    with pytest.raises(ServiceError):
        row(services=(RowService("coolant-supply", 300, 2600, "dn9"),))
    with pytest.raises(ServiceError):
        row(services=(ALL[1], ALL[1]))
    with pytest.raises(ServiceError):
        over_row(row(), "Row 9", ALL)
    with pytest.raises(ServiceError):
        connect(row(), links={"Row 9 pipe": link("dn25")})
    with pytest.raises(ServiceError):
        link("dn9")
    with pytest.raises(ServiceError):
        ServiceRun("x", "dc-busbar", ((0, 0), (5, 5)), 2600, 100, 100, 1)
    for bad in ({"width_mm": 0}, {"takes": ("steam",)}, {"face": "door"}):
        with pytest.raises(RackError):
            Opening(**{"name": "x", "left_mm": 0, "back_mm": 0, "width_mm": 9, "depth_mm": 9,
                       **bad})  # fmt: skip


def telecom(lay, rack="A0"):
    return [c for c in lay.connections if c.rack == rack and c.service == "telecom"]


def test_cables_go_to_both_vertical_managers_of_an_open_rack():
    lay = connect(row(cabinet="ocp-orv3-44ou"))
    assert check_connections(lay) == []
    for rack in ("A0", "A1", "A2"):
        assert [c.opening for c in telecom(lay, rack)] == ["front left", "front right"]
    whole = link("telecom").od_mm ** 2
    assert sum(c.od_mm**2 for c in telecom(lay)) == pytest.approx(whole, rel=0.01)
    rear = {c.opening for c in lay.connections if c.service != "telecom"}
    assert rear == {"rear left", "rear right"}


def test_the_zone_of_an_open_rack_holds_what_its_document_says():
    for m in rack_type("ocp-orv3-44ou").managers:
        assert m.width_mm * m.depth_mm == pytest.approx(3090, rel=0.01)


@pytest.mark.parametrize("facing", ["south", "north", "east", "west"])
def test_managers_outside_are_reached_from_above(facing):
    kind = with_managers(rack_type("generic-cabinet-42u-600x1070"), 150, 300, outside=True)
    lay = connect(row(facing, cabinet=kind, count=1))
    assert check_connections(lay) == []
    side = 1 if facing in ("east", "west") else 0
    at = sorted(c.points[-1][side] for c in telecom(lay))
    assert at == pytest.approx([2000 - 75, 2600 + 75], abs=65)


def test_managers_outside_need_room_beside_the_cabinet():
    kind = with_managers(rack_type("generic-cabinet-42u-600x1070"), 150, 300, outside=True)
    assert "manager-clash" in kinds(check_connections(connect(row(cabinet=kind))))


def test_a_manager_with_no_opening_over_it_is_told():
    kind = replace(rack_type("generic-cabinet-42u-600x1070"),
                   managers=(VerticalManager("middle", 300, 500, 60, 100),))  # fmt: skip
    found = check_connections(connect(row(cabinet=kind, count=1)))
    assert kinds(found) == ["no-opening"]
    assert "over its vertical managers" in found[0].message


@pytest.mark.parametrize(("units", "bundles"), [((), 1), ((40,), 1), ((40, 30, 20), 3)])
def test_with_no_vertical_manager_cables_flow_over_the_front(units, bundles):
    lay = row(count=1)
    kind = device_types()["cable-manager-1u"]
    lay.racks[0].rack.devices += [Device(kind, u) for u in units]
    lay = connect(lay)
    assert check_connections(lay) == []
    found = telecom(lay)
    assert len(found) == bundles
    assert all(c.opening == OVER_FRONT for c in found)
    front = lay.racks[0].box_mm[3]
    for c in found:
        assert c.points[-1][1] - c.od_mm / 2 >= front  # clear of the cabinet's face
        assert all(q[1] - c.od_mm / 2 >= front for q in c.points if q[2] < 2000)
    ends = [c.points[-1][2] for c in found]
    assert ends == sorted(ends, reverse=True)
    if bundles == 3:
        assert ends[0] - ends[1] == pytest.approx(10 * 44.45, abs=0.2)


def test_a_bundle_that_finds_no_way_is_told():
    lay = connect(row(cabinet="ocp-orv3-44ou", count=1), links={"telecom": Link(60, 75)})
    assert "no-connection" in kinds(check_connections(lay))


def test_a_manager_that_makes_no_sense_is_refused():
    for bad in ({"width_mm": 0}, {"takes": ("steam",)}):
        with pytest.raises(RackError):
            VerticalManager(**{"name": "x", "left_mm": 0, "back_mm": 0, "width_mm": 9,
                               "depth_mm": 9, **bad})  # fmt: skip
    with pytest.raises(RackError):
        with_managers(rack_type("ocp-orv3-44ou"), 50, 50, face="side")


def test_whips_go_in_at_the_front_when_the_cables_still_fit():
    """Kept out of a front opening for the cables' sake, a whip would share one with the coolant."""
    lay = row(
        services=[
            RowService("telecom-tray", 200, 2700, "generic:ladder-18x4"),
            RowService("coolant-supply", 620, 2700, "dn150"),
            RowService("coolant-return", 880, 2700, "dn150"),
            *(RowService("ac-busway", back, 3160, "track-1000a", f"Busway {path}")
              for path, back in zip("ABCD", (235, 435, 635, 835), strict=True)),
        ]
    )  # fmt: skip
    joined = connect(lay)
    assert not check_connections(joined)
    into = {c.run: c.opening for c in joined.connections if c.rack == "A1"}
    assert "front left" in into.values() and into["Row 1 coolant supply"] == "rear left"
