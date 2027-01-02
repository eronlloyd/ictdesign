"""A TRACE record's cables with their routes (``pathways.trace_routes``)."""

import csv
import doctest
import io
from dataclasses import replace

import pytest

from ictdesign.cabling import trace
from ictdesign.cabling.cables import CableLine
from ictdesign.cabling.racksheet import rack_sheet
from ictdesign.draw import to_svg
from ictdesign.pathways import trace_routes as module
from ictdesign.pathways.routing import RoutingError, cables_from_trace, route_cables
from ictdesign.pathways.trace_routes import (
    BREAKOUT_COLUMNS,
    ROUTE_COLUMNS,
    breakout_schedule,
    breakouts_from_trace,
    check_lengths,
    route_schedule,
    route_schedule_csv,
    trace_routes,
)
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = "generic-cabinet-42u-600x1070"
FAN = "MPO-12/APC/pinned → 12 × LC/UPC, OS2, 13 m, type A, legs 5 m"
LINES = {"multimode": CableLine.custom(8.0, 1), "single-mode": CableLine.custom(3.0, 1)}


def hall():
    """Six cabinets under a row tray, and an MDA beside the spine that crosses its end."""
    lay = Layout(Floor("Hall", rect(0, 0, 12000, 8000), ceiling_mm=3600))
    for i in range(6):
        lay.place(Rack(rack_type(CAB), name=f"A{i + 1}"), 1800 + i * 600, 1330)
    lay.place(Rack(rack_type(CAB), name="MDA"), 10700, 4330)
    lay.pathways += [
        Pathway("Row", ((1200, 1865), (10500, 1865)), 304.8, 2700),
        Pathway("Spine", ((10500, 1865), (10500, 6000)), 304.8, 2700),
    ]
    return lay


def record(legs=("A6", "A5", "A4"), fan=FAN, trunk="mpo12-trunk-om4-15m"):
    """A trunk from A1 to the MDA, a breakout from the MDA, and a cord within A1."""
    each = 12 // len(legs)
    return trace.Trace.from_dict({
        "trace": "0.1",
        "racks": [{"id": n, "rack_type": CAB, "devices": [
            {"name": f"FE-{n}", "device_type": "fiber-enclosure-1u", "position": 42}]}
            for n in ("A1", "A4", "A5", "A6", "MDA")],
        "connections": [
            {"label": "T1", "a": ["FE-A1 rear MPO 1"], "b": ["FE-MDA rear MPO 1"],
             "assembly": trunk},
            {"label": "B1", "a": ["FE-MDA rear MPO 2"],
             "b": [f"FE-{r} front {n}" for r in legs for n in range(1, each + 1)],
             "assembly": fan},
            {"label": "C1", "a": ["FE-A1 front 1"], "b": ["FE-A1 front 2"],
             "assembly": "lc-lc-duplex-om4-2m"},
        ],
    })  # fmt: skip


def routed(doc, lay, slack_m=1.0):
    fans = breakouts_from_trace(doc, lay, slack_m=slack_m)
    plan = route_cables(lay, cables_from_trace(doc, lay, lines=LINES, slack_m=slack_m))
    return fans, plan, trace_routes(doc, plan, breakouts=fans)


def test_doctests():
    assert doctest.testmod(module).failed == 0


def test_each_cable_between_racks_gets_its_route():
    _, plan, routes = routed(record(), hall())
    assert list(routes) == ["T1", "B1"]  # the cord within A1 has none
    t = routes["T1"]
    assert t.pathways == ("Row", "Spine") and t.segments == plan.cable("T1").segments
    assert t.routed_m == pytest.approx(plan.cable("T1").length_m, abs=0.01)
    assert t.spare_m == pytest.approx(15 - t.routed_m)


def test_a_breakouts_route_is_its_trunk_and_farthest_leg():
    fans, _, routes = routed(record(), hall())
    b, r = fans["B1"], routes["B1"]
    assert r.pathways == ("Spine", "Row") and (r.fan_out, r.trunk_m) == (b.pathway, b.trunk_m)
    assert r.routed_m == pytest.approx(b.trunk_m + b.legs[-1].needs_m, abs=0.01)
    assert r.spare_m == pytest.approx(b.legs[-1].spare_m, abs=0.01)
    assert str(r).endswith("fans out at 8 m")


def test_the_breakout_schedule_has_the_trunk_and_a_row_a_leg():
    lay = hall()
    fans, *_ = routed(record(), lay)
    rows = breakout_schedule(lay, fans)
    assert all(tuple(r) == BREAKOUT_COLUMNS for r in rows)
    assert [(r["part"], r["to"], r["connectors"]) for r in rows] == [
        ("trunk", "fan-out in Row", 1), ("leg 1", "A6", 4), ("leg 2", "A5", 4),
        ("leg 3", "A4", 4)]  # fmt: skip
    assert rows[0]["pathways"] == "Spine, Row" and rows[1]["pathways"] == "Row"
    assert rows[0]["length_m"] == pytest.approx(13 - 5)


def test_unequal_shares_keep_a_row_a_connector():
    doc = record()
    ports = [*doc.connections[1].b[:8], "FE-A4 front 1", "FE-A4 front 2", "FE-A5 front 5",
             "FE-A5 front 6"]  # fmt: skip
    doc.connections[1] = replace(doc.connections[1], b=tuple(ports))
    fans = breakouts_from_trace(doc, hall())
    assert [leg.connectors for leg in fans["B1"].legs] == [1] * 12


def test_the_records_own_length_counts():
    doc = record()
    doc.connections[1] = replace(doc.connections[1], length_m=12.0)
    doc.connections[0] = replace(doc.connections[0], length_m=30.0)
    fans, _, routes = routed(doc, hall())
    assert fans["B1"].trunk_m == pytest.approx(12 - 5)
    assert routes["T1"].spare_m == pytest.approx(30 - routes["T1"].routed_m)


def test_a_breakout_half_in_its_own_rack_is_refused():
    with pytest.raises(RoutingError, match=r"B1: .*where its trunk starts"):
        breakouts_from_trace(record(legs=("A6", "MDA")), hall())


def test_a_breakout_within_its_rack_is_left_out():
    assert breakouts_from_trace(record(legs=("MDA",)), hall()) == {}


def test_lengths():
    doc = record()
    _, _, routes = routed(doc, hall(), slack_m=5)
    (p,) = check_lengths(routes)
    assert (p.kind, p.refs, p.severity) == ("cable-length", ("T1",), "error")
    assert check_lengths(routed(doc, hall(), slack_m=0)[2]) == []


def test_the_schedule():
    doc = record()
    _, _, routes = routed(doc, hall())
    rows = route_schedule(doc, routes)
    assert [r["route"] for r in rows] == ["Row, Spine", "Spine, Row", ""]
    assert [r["fans_out"] for r in rows] == ["", "Row, 8 m", ""]
    read = list(csv.DictReader(io.StringIO(route_schedule_csv(doc, routes))))
    assert tuple(read[0]) == (*trace.SCHEDULE_COLUMNS, *ROUTE_COLUMNS)
    assert read[2]["routed_m"] == ""


def test_the_rack_sheet_says_each_route():
    doc = record()
    _, _, routes = routed(doc, hall())
    sheet = rack_sheet(doc, "MDA", faces=("rear",), routes=routes)
    svg = to_svg(sheet.drawing)
    assert all(str(r) in svg for r in routes.values())
    assert [r["route"] for r in sheet.rows] == [str(routes["T1"]), str(routes["B1"])]
    assert sheet.schedule_csv().splitlines()[0].endswith(",route")
    assert sheet.table().columns[-1].heading == "Route"


def test_a_badge_says_its_route_too():
    doc = record()
    _, _, routes = routed(doc, hall())
    svg = to_svg(rack_sheet(doc, ["A1", "MDA"], faces=("rear",), routes=routes).drawing)
    assert str(routes["T1"]) in svg


def test_a_sheet_with_no_routed_cable_is_as_before():
    doc = record()
    _, _, routes = routed(doc, hall())
    plain = rack_sheet(doc, "A1", faces=("front",))
    given = rack_sheet(doc, "A1", faces=("front",), routes=routes)
    assert to_svg(plain.drawing) == to_svg(given.drawing)
    assert plain.schedule_csv() == given.schedule_csv()


def test_a_badge_gives_the_specification_of_a_line():
    line = "MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 15 m, type B"
    svg = to_svg(rack_sheet(record(trunk=line), ["A1", "MDA"], faces=("rear",)).drawing)
    assert "Type-B · 15 m" in svg


def filled(legs=("A6", "A5", "A4"), **options):
    """The hall's plan with its breakout given to ``route_cables``."""
    lay = hall()
    doc = record(legs)
    fans = breakouts_from_trace(doc, lay, slack_m=1.0)
    cables = cables_from_trace(doc, lay, lines=LINES, slack_m=1.0)
    return lay, fans, route_cables(lay, cables, breakouts=fans, **options)


def on(plan, x_mm):
    """The breakout's trunk and legs in the row's tray at ``x_mm``."""
    for s in plan.segments:
        a, b = sorted((s.component.points[0][0], s.component.points[1][0]))
        if s.pathway == "Row" and a < x_mm < b:
            t = abs(x_mm - s.component.points[0][0])
            for piece in s.stretches:
                if piece.start_mm < t < piece.end_mm:
                    return {n for n in piece.cables if n.startswith("B1")}
    raise AssertionError(x_mm)


def test_the_fill_counts_the_trunk_then_each_leg_to_its_rack():
    lay, fans, plan = filled()
    body = fans["B1"].body[0]
    a4, a5, a6 = ((b[0] + b[2]) / 2 for b in (lay.racks[i].box_mm for i in (3, 4, 5)))
    assert a6 < body < 10500
    assert on(plan, body + 50) == {"B1"}
    assert on(plan, body - 50) == {"B1 leg 1", "B1 leg 2", "B1 leg 3"}
    assert on(plan, (a5 + a6) / 2) == {"B1 leg 2", "B1 leg 3"}
    assert on(plan, (a4 + a5) / 2) == {"B1 leg 3"}
    assert on(plan, a4 - 100) == set()


def test_a_legs_area_is_its_connectors_at_the_diameter_given():
    plan = filled(leg_od_mm=3.0)[2]
    leg = next(c for c in plan.laid if c.cable.name == "B1 leg 3")
    assert (leg.cable.line.od_mm, leg.cable.line.count) == (3.0, 4)
    assert [c.cable.name for c in plan.cables] == ["T1", "B1"]
    thin = filled()[2]
    assert max(s.fill_pct for s in thin.segments) < max(s.fill_pct for s in plan.segments)


def test_the_trunk_drops_out_only_at_its_start_and_a_leg_only_at_its_end():
    _, _, plan = filled()
    drops = {c.cable.name: c.drops for c in plan.laid}
    assert drops["B1"] == ("Spine", "") and drops["B1 leg 2"] == ("", "Row")


def test_a_plan_without_breakouts_is_as_before():
    doc, lay = record(), hall()
    cables = cables_from_trace(doc, lay, lines=LINES, slack_m=1.0)
    assert route_cables(lay, cables) == route_cables(lay, cables, breakouts={})


def test_support_loads_take_a_plan_with_legs():
    from ictdesign.pathways.components import support_loads

    lay, _, plan = filled()
    loads, _ = support_loads(lay, plan)
    assert loads == [] or loads[0].unweighted


def test_breakouts_that_do_not_fit_the_cables_are_refused():
    lay, fans, _ = filled()
    cables = cables_from_trace(record(), lay, lines=LINES, slack_m=1.0)
    with pytest.raises(RoutingError, match="No cable is named 'B9'"):
        route_cables(lay, cables, breakouts={"B9": fans["B1"]})
    with pytest.raises(RoutingError, match="but its breakout at"):
        route_cables(lay, cables, breakouts={"T1": fans["B1"]})
    with pytest.raises(RoutingError, match="leg_od_mm must be more than 0"):
        route_cables(lay, cables, breakouts=fans, leg_od_mm=0)
    clash = [*cables, replace(cables[0], name="B1 leg 2")]
    with pytest.raises(RoutingError, match="Two cables are named 'B1 leg 2'"):
        route_cables(lay, clash, breakouts=fans)
