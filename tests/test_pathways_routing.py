import doctest
import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import to_svg
from ictdesign.pathways import routing
from ictdesign.pathways.routing import Cable, RoutingError, fill_plan, route_cables
from ictdesign.pathways.tray import calculate
from ictdesign.precision import fmt
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.routes import route

CAB = "generic-cabinet-42u-600x1070"
LADDER_12 = 304.8


def hall(row_tray="generic:ladder-12x4", row_width=LADDER_12):
    """Two rows of six cabinets, each under a row tray, joined by a spine to the MDA."""
    lay = Layout(Floor("Hall 1", rect(0, 0, 12000, 8000), ceiling_mm=3600))
    cab = rack_type(CAB)
    for row, y in (("A", 1330), ("B", 5330)):
        for i in range(6):
            lay.place(Rack(cab, name=f"{row}{i + 1}"), 1800 + i * 600, y)
    lay.place(Rack(cab, name="MDA"), 10700, 3330)
    lay.pathways += [
        Pathway("Row A", ((1200, 1865), (10500, 1865)), row_width, product=row_tray),
        Pathway("Row B", ((1200, 5865), (10500, 5865)), row_width, product=row_tray),
        Pathway("Spine", ((10500, 1865), (10500, 5865)), 457.2,
                product="generic:ladder-18x4"),
    ]  # fmt: skip
    return lay


def trunks(lay, count=48):
    return [Cable(f"{p.rack.name}-MDA", p.rack.name, "MDA", CableLine.of("cat6a", count),
                  slack_m=3) for p in lay.racks if p.rack.name != "MDA"]  # fmt: skip


def test_doctests():
    assert doctest.testmod(routing).failed == 0


def test_route_matches_spaces_routes():
    lay = hall()
    plan = route_cables(lay, trunks(lay))
    a1 = plan.cable("A1-MDA")
    r = route(lay, 0, 12, slack_m=3)
    assert a1.route == r
    assert a1.length_m == r.length_m == 17.938
    assert a1.segments == ("pathway:Row A:1", "pathway:Spine:1")
    assert a1.fittings == ("fitting:Row A:v1+Spine:v0", "fitting:Row A:v1+Spine:v0:reducer")
    assert a1.waterfalls == ("waterfall:A1:Row A", "waterfall:MDA:Spine")


def test_fill_by_stretch():
    lay = hall()
    plan = route_cables(lay, trunks(lay))
    row = plan.segment("pathway:Row A:1")
    # the fullest stretch carries all six trunks, past the last cabinet
    assert row.count == 288 and row.status == "dense"
    assert len(row.cables) == 6
    counts = [t.count for t in row.stretches]
    assert counts == [0, 48, 96, 144, 192, 240, 288]
    assert row.stretches[0].cables == () and row.stretches[-1].end_mm == pytest.approx(
        row.component.length_mm, abs=1e-3
    )
    # by hand: 288 cables of Cat 6A over a 12 in by 4 in ladder's cross-section
    od = CableLine.of("cat6a", 1).od_mm
    area = 288 * math.pi * od**2 / 4
    assert row.fill_pct == pytest.approx(area / (LADDER_12 * 101.6) * 100)
    same = calculate("tia", "ladder", LADDER_12, 101.6, [CableLine.of("cat6a", 288)])
    assert row.fill_pct == pytest.approx(same.fill_pct)
    # the spine carries each row's trunks only as far as the MDA's drop-out
    spine = plan.segment("pathway:Spine:1")
    assert [t.count for t in spine.stretches] == [288, 288]
    assert spine.count == 288


def test_problems():
    lay = hall()
    plan = route_cables(lay, trunks(lay))
    assert [(p.kind, p.severity, p.refs[0]) for p in plan.problems] == [
        ("dense-fill", "warning", "pathway:Row A:1"),
        ("dense-fill", "warning", "pathway:Row B:1"),
        ("dense-fill", "warning", "pathway:Spine:1"),
    ]
    assert "42.4 % full from 3.9 to 8.84 m along it" in plan.problems[0].message
    over = route_cables(lay, trunks(lay, 72))
    assert [p.kind for p in over.problems if "fill" in p.kind] == ["fill", "fill", "dense-fill"]
    assert over.problems[0].is_error
    assert "over its 50 % limit (TIA-569 / BICSI practice)" in over.problems[0].message
    nec = route_cables(lay, trunks(lay), standard="nec")
    assert nec.problems == ()  # NEC has no target for the initial installation
    tight = route_cables(lay, trunks(lay), standard="nec", dense_pct=40)
    assert [p.refs[0] for p in tight.problems] == ["pathway:Row A:1", "pathway:Row B:1"]
    assert "a designer's limit" in tight.problems[0].message


def test_wider_trays_clear_the_warnings():
    lay = hall("generic:ladder-24x4", 609.6)
    plan = route_cables(lay, trunks(lay))
    assert {s.status for s in plan.segments if s.pathway != "Spine"} == {"ok"}


def test_schedule():
    lay = hall()
    rows = route_cables(lay, trunks(lay)).schedule()
    assert len(rows) == 12
    assert rows[0] == {"cable": "A1-MDA", "from": "A1", "to": "MDA", "count": 48,
                       "pathways": "Row A, Spine", "length_m": 17.938,
                       "fullest_segment": "pathway:Row A:1", "fullest_pct": 42.4}  # fmt: skip


def test_rack_references():
    lay = hall()
    line = CableLine.of("cat6a", 1)
    by_index = route_cables(lay, [Cable("x", 0, 12, line)])
    by_rack = route_cables(lay, [Cable("x", lay.racks[0], lay.racks[12], line)])
    by_name = route_cables(lay, [Cable("x", "A1", "MDA", line)])
    assert by_index.segments == by_rack.segments == by_name.segments
    assert by_index.cables[0].route == by_name.cables[0].route
    for bad in ("Z9", 99, True):
        with pytest.raises(RoutingError):
            route_cables(lay, [Cable("x", bad, "MDA", line)])
    with pytest.raises(RoutingError, match="same rack"):
        route_cables(lay, [Cable("x", "A1", "A1", line)])
    with pytest.raises(RoutingError, match="Two cables"):
        route_cables(lay, [Cable("x", "A1", "MDA", line), Cable("x", "A2", "MDA", line)])
    with pytest.raises(RoutingError, match="dense_pct"):
        route_cables(lay, [Cable("x", "A1", "MDA", line)], dense_pct=0)
    with pytest.raises(RoutingError, match="slack_m"):
        Cable("x", "A1", "MDA", line, slack_m=-1)
    with pytest.raises(RoutingError, match="No cable"):
        by_name.cable("y")
    with pytest.raises(RoutingError, match="No cable runs"):
        by_name.segment("pathway:Nowhere:1")


def test_unrouted_rack():
    lay = hall()
    lay.place(Rack(rack_type(CAB), name="Lone"), 6000, 3330)
    with pytest.raises(RoutingError, match="Lone-MDA: Lone has no pathway"):
        route_cables(lay, [Cable("Lone-MDA", "Lone", "MDA", CableLine.of("cat6a", 1))])


def test_fill_plan_draws_every_stretch():
    lay = hall()
    plan = route_cables(lay, trunks(lay))
    d = fill_plan(lay, plan)
    svg = to_svg(d)
    shaded = sum(1 for s in plan.segments for t in s.stretches if t.cables)
    bands = [it for it, _, _ in d.walk()
             if getattr(it, "style", "") in ("fill-ok", "fill-dense", "fill-over")]  # fmt: skip
    assert len(bands) == shaded + len(routing.STATUSES) - 1  # and the legend's swatches
    assert "42 %" in svg and "28 %" in svg and "Tray fill" in svg
    assert d.title == "Hall 1: tray fill"
    assert "Over the limit" in svg  # the legend always lists every status
    bare = fill_plan(lay, plan, routes=False, title="Fill")
    assert bare.title == "Fill" and "17.8 m" not in to_svg(bare)


FIBER = ("fiber-osp",)


def laned(lanes=None, extra=()):
    lay = hall("generic:ladder-24x4", 609.6)
    fiber = [Cable(f"{p.rack.name}-MDA-F", p.rack.name, "MDA", CableLine.of("fiber-osp", 2))
             for p in lay.racks if p.rack.name != "MDA"]  # fmt: skip
    if lanes is None:
        lanes = {n: (routing.Lane("fiber", 150, FIBER), routing.Lane("copper"))
                 for n in ("Row A", "Row B")}  # fmt: skip
    return lay, route_cables(lay, trunks(lay) + fiber + list(extra), lanes=lanes)


def test_lanes_fill_each_lane():
    _, plan = laned()
    row = plan.segment("pathway:Row A:1")
    full = row.stretches[-1]
    assert [(ln.name, ln.width_mm, ln.count) for ln in full.lanes] == [
        ("fiber", 150, 12),
        ("copper", pytest.approx(459.6), 288),
    ]
    assert [ln.status for ln in full.lanes] == ["ok", "dense"]
    # the stretch takes its fullest lane's fill and status
    assert (full.fill_pct, full.status) == (full.lanes[1].fill_pct, "dense")
    # by hand: 288 Cat 6A in the copper lane, 459.6 mm by 4 in
    od = CableLine.of("cat6a", 1).od_mm
    assert full.lanes[1].fill_pct == pytest.approx(288 * math.pi * od**2 / 4
                                                   / (459.6 * 101.6) * 100)  # fmt: skip
    assert full.lanes[0].cables == tuple(f"{r}{i}-MDA-F" for r in "A" for i in range(1, 7))
    kinds = [(p.kind, p.refs[0]) for p in plan.problems]
    assert kinds == [("dense-fill", "pathway:Row A:1"), ("dense-fill", "pathway:Row B:1"),
                     ("dense-fill", "pathway:Spine:1"),
                     # its fiber is outside plant cable, 10 times 10.5 mm: over a 4 in waterfall
                     ("bend-radius", "rack:A1")]  # fmt: skip
    assert ", lane copper, is 28.1 % full" in plan.problems[0].message
    assert "use a wider lane" in plan.problems[0].message
    # the spine has no lanes
    assert plan.segment("pathway:Spine:1").stretches[0].lanes == ()


def test_a_cable_names_its_lane():
    _, plan = laned(extra=[Cable("A1-MDA-X", "A1", "MDA", CableLine.of("cat6a", 200),
                                   lane="fiber")])  # fmt: skip
    over = [p for p in plan.problems if p.kind == "fill"]
    assert over and ", lane fiber," in over[0].message and "A1-MDA-X" in over[0].refs
    with pytest.raises(RoutingError, match="names lane 'spare'"):
        laned(extra=[Cable("x", "A1", "MDA", CableLine.of("cat6a", 1), lane="spare")])


def test_lane_rules():
    two = {"Row A": (routing.Lane("left", 200), routing.Lane("right"))}
    with pytest.raises(RoutingError, match="name its lane"):
        laned(two)
    typed = {"Row A": (routing.Lane("fiber", 200, FIBER),)}
    with pytest.raises(RoutingError, match="No lane of Row A takes"):
        laned(typed)
    with pytest.raises(RoutingError, match="not a pathway"):
        laned({"Row Z": (routing.Lane("a"),)})
    with pytest.raises(RoutingError, match="same name"):
        laned({"Row A": (routing.Lane("a", 100), routing.Lane("a"))})
    with pytest.raises(RoutingError, match="Row A: The lanes add up"):
        laned({"Row A": (routing.Lane("a", 400, FIBER), routing.Lane("b", 400))})
    with pytest.raises(RoutingError, match="needs a name"):
        routing.Lane("")


def test_fill_plan_draws_lanes():
    lay, plan = laned()
    d = fill_plan(lay, plan)
    items = [it for it, _, _ in d.walk()]
    assert sum(getattr(it, "style", "") == "lane-divider" for it in items) == 2
    assert sum(getattr(it, "style", "") == "lane-label" for it in items) == 4
    assert "copper 28 %" in to_svg(d)


def test_bend_radius_rules():
    from ictdesign.pathways.routing import bend_radius

    r, src = bend_radius(CableLine.of("cat6a", 1))
    assert r == pytest.approx(4 * CableLine.of("cat6a", 1).od_mm) and "TIA-568.2-D" in src
    r, src = bend_radius(CableLine.of("fiber-osp", 1))
    assert r == pytest.approx(10 * CableLine.of("fiber-osp", 1).od_mm) and "568.3-D" in src
    assert bend_radius(CableLine.custom(10, 1, min_bend_radius_mm=150))[0] == 150
    assert bend_radius(CableLine.of("rg6", 1)) == (None, "")


def test_bends_and_radius_kits():
    lay = hall()
    big = Cable("BIG", "A1", "MDA", CableLine.custom(40, 1, min_bend_radius_mm=600))
    plan = route_cables(lay, trunks(lay) + [big])
    assert plan.cable("A1-MDA").bends == ("fitting:Row A:v1+Spine:v0",)
    assert plan.cable("A1-MDA").drops == ("Row A", "Spine")
    p, *drops = [p for p in plan.problems if p.kind == "bend-radius"]
    # it doesn't fit where it leaves the trays either: off each tray, and over the waterfalls
    assert [(d.is_error, d.refs) for d in drops] == [
        (False, ("rack:A1", "BIG")),
        (False, ("rack:MDA", "BIG")),
        (True, ("rack:A1", "rack:MDA", "BIG")),
    ]
    assert "over a waterfall of 101 mm at A1, MDA, tighter than the 600 mm" in drops[2].message
    assert p.is_error and p.refs == ("fitting:Row A:v1+Spine:v0", "BIG")
    assert "over a 304.8 mm inside radius (usual for ladder)" in p.message
    assert "the 600 mm BIG needs" in p.message
    assert "NEMA BI 50015" in p.source
    kit = route_cables(lay, [big], radius_kits={"fitting:Row A:v1+Spine:v0": 610})
    assert [p.refs[0] for p in kit.problems] == ["rack:A1", "rack:MDA", "rack:A1"]
    small = route_cables(lay, [big], radius_kits={"Row A": 400})
    assert "over a 400 mm inside radius (a bend radius kit)" in small.problems[0].message


def test_square_runway_junction_needs_a_kit():
    from dataclasses import replace

    lay = hall("generic:runway-12", LADDER_12)
    lay.pathways[2] = replace(lay.pathways[2], product="generic:runway-18")
    plan = route_cables(lay, [Cable("x", "A1", "MDA", CableLine.of("cat6a", 1))])
    [p] = [p for p in plan.problems if p.kind == "bend-radius"]
    assert "over a square junction (usual for runway)" in p.message
    fixed = route_cables(lay, [Cable("x", "A1", "MDA", CableLine.of("cat6a", 1))],
                         radius_kits={"Row A": 300})  # fmt: skip
    assert not [p for p in fixed.problems if p.kind == "bend-radius"]


def test_a_drop_with_no_waterfall(monkeypatch):
    from ictdesign.pathways import components as comp

    lay = hall()
    real = comp.components
    monkeypatch.setattr(
        routing, "components", lambda layout: [c for c in real(layout) if c.kind != "waterfall"]
    )
    plan = route_cables(lay, [Cable("x", "A1", "MDA", CableLine.of("cat6a", 1))])
    drops = [p for p in plan.problems if p.kind == "drop"]
    assert [p.refs for p in drops] == [("Row A", "x"), ("Spine", "x")]
    assert drops[0].warning and "to A1 with no waterfall" in drops[0].message


def test_cable_dams():
    lay = hall()
    assert not [p for p in route_cables(lay, trunks(lay)).problems if p.kind == "cable-dam"]
    plan = route_cables(lay, trunks(lay, 72))
    dams = [p for p in plan.problems if p.kind == "cable-dam"]
    assert [p.refs for p in dams] == [("pathway:Row A:1", "A6-MDA"),
                                      ("pathway:Row B:1", "B6-MDA")]  # fmt: skip
    # by hand: 5 x 72 Cat 6A cables over a 12 in tray, against half its 4 in depth
    od = CableLine.of("cat6a", 1).od_mm
    depth = 360 * math.pi * od**2 / 4 / LADDER_12
    assert depth > 101.6 / 2
    assert (
        f"a bundle about {fmt(depth, 'mm')} deep, over 50 % of the 101.6 mm tray" in dams[0].message
    )
    assert dams[0].warning and "72 cables drop out of Row A" in dams[0].message
    assert not [p for p in route_cables(lay, trunks(lay, 72), dam_pct=60).problems
                if p.kind == "cable-dam"]  # fmt: skip
    with pytest.raises(RoutingError, match="dam_pct"):
        route_cables(lay, trunks(lay), dam_pct=0)


def test_cable_dams_across_lanes():
    lay = hall("generic:ladder-24x4", 609.6)
    fiber = [Cable(f"{p.rack.name}-F", p.rack.name, "MDA", CableLine.of("fiber-osp", 2))
             for p in lay.racks if p.rack.name != "MDA"]  # fmt: skip
    lanes = {n: (routing.Lane("fiber", 150, FIBER), routing.Lane("copper"))
             for n in ("Row A", "Row B")}  # fmt: skip
    # the waterfalls are on the tray's right (south), so fiber on the left crosses copper
    plan = route_cables(lay, trunks(lay, 120) + fiber, lanes=lanes)
    dams = [p for p in plan.problems if p.kind == "cable-dam"]
    assert [p.refs for p in dams] == [("pathway:Row A:1", "A6-F"), ("pathway:Row B:1", "B6-F")]
    assert "in the lanes between theirs and the drop" in dams[0].message
    # with the fiber lane on the drop's side, nothing is crossed
    near = {n: (routing.Lane("copper"), routing.Lane("fiber", 150, FIBER))
            for n in ("Row A", "Row B")}  # fmt: skip
    plan = route_cables(lay, trunks(lay, 120) + fiber, lanes=near)
    assert not [p for p in plan.problems if p.kind == "cable-dam"]


def test_support_loads_from_routed_cables():
    from ictdesign.pathways.components import components, support_loads

    lay = hall()
    plan = route_cables(lay, trunks(lay))
    loads, problems = support_loads(lay, plan)
    spine = [r for r in loads if r.pathway == "Spine"]
    assert spine and not problems
    # the supports share the spine's cables between them: each stretch's count x weight x length
    w = CableLine.of("cat6a", 1).weight_kg_per_m
    seg = next(s for s in plan.segments if s.pathway == "Spine")
    by_hand = sum(t.count * w * (t.end_mm - t.start_mm) / 1000 for t in seg.stretches)
    assert sum(r.cable_kg for r in spine) == pytest.approx(by_hand, abs=0.05 * len(spine))
    run = seg.component
    assert sum(r.tributary_m for r in spine) == pytest.approx(run.length_mm / 1000, abs=0.005)
    assert all(r.rated_kg and r.load_pct < 100 for r in spine)
    assert {r.key for r in loads} <= {c.key for c in components(lay) if c.kind == "support"}
    # heavy enough to pass the rating: a warning on each support over it
    heavy = route_cables(lay, trunks(lay, 400))
    _, over = support_loads(lay, heavy)
    assert over and over[0].kind == "support-load" and over[0].warning


def test_floor_stands_on_racks_and_perforated_tiles():
    from ictdesign.pathways.components import check_supports, components
    from ictdesign.spaces.floor import Grid, Structure

    raised = Structure(raised_floor_mm=600, tile_mm=600)
    lay = Layout(Floor("Hall", rect(0, 0, 6000, 4000), ceiling_mm=3600, structure=raised,
                       grids=[Grid()]))  # fmt: skip
    lay.place(Rack(rack_type(CAB), name="A1"), 1500, 1200)
    lay.pathways.append(Pathway("Under", ((300, 1800), (5700, 1800)), 300, depth_mm=100,
                                elevation_mm=-300, kind="underfloor",
                                carrier="basket"))  # fmt: skip
    stands = [c for c in components(lay) if c.kind == "support"]
    assert stands and all(c.mount == "stand" for c in stands)
    found = [p for p in check_supports(lay) if p.kind == "support-stand"]
    under = [c for c in stands if 1500 < c.points[0][0] < 2100]
    assert [p.refs[0] for p in found] == [c.key for c in under]
    assert found and "A1" in found[0].message
    clear = next(c for c in stands if c.points[0][0] > 2500)
    lay.perforated.append(clear.points[0][:2])
    tiles = [p for p in check_supports(lay) if p.kind == "support-stand" and "perforated" in
             p.message]  # fmt: skip
    assert [p.refs[0] for p in tiles] == [clear.key]


def test_fill_plan_marks_problems_at_their_place():
    lay = hall()
    plan = route_cables(lay, trunks(lay, 72))
    dams = [p for p in plan.problems if p.kind == "cable-dam"]
    a6 = next(p for p in lay.racks if p.rack.name == "A6").box_mm
    assert dams[0].at_mm == ((a6[0] + a6[2]) / 2, 1865.0)
    assert all(p.at_mm is None for p in plan.problems if p.kind in ("fill", "dense-fill"))
    d = fill_plan(lay, plan)
    circles = [it for it in d.items if getattr(it, "style", "") == "marker-warning"]
    assert len(circles) == len(dams) and circles[0].title.startswith("1: 72 cables drop out")
    notes = [it.text for it in d.items if getattr(it, "style", "") == "marker-label"]
    assert "1 Cable dam: pathway:Row A:1" in notes
    plain = fill_plan(lay, plan, markers=False)
    assert not [it for it in plain.items if str(getattr(it, "style", "")).startswith("marker")]


def test_bend_and_drop_problems_carry_their_place(monkeypatch):
    from ictdesign.pathways import components as comp

    lay = hall()
    big = Cable("BIG", "A1", "MDA", CableLine.custom(40, 1, min_bend_radius_mm=600))
    tight = [p for p in route_cables(lay, [big]).problems if p.kind == "bend-radius"]
    fit = next(c for c in comp.components(lay) if c.key == tight[0].refs[0])
    assert tight[0].at_mm == (round(fit.points[0][0], 1), round(fit.points[0][1], 1))
    real = comp.components
    monkeypatch.setattr(
        routing, "components", lambda layout: [c for c in real(layout) if c.kind != "waterfall"]
    )
    plan = route_cables(lay, [Cable("x", "A1", "MDA", CableLine.of("cat6a", 1))])
    a1 = next(p for p in lay.racks if p.rack.name == "A1").box_mm
    drop = next(p for p in plan.problems if p.kind == "drop")
    assert drop.at_mm == ((a1[0] + a1[2]) / 2, (a1[1] + a1[3]) / 2)


def _trace(lay):
    import json

    from ictdesign.cabling.trace import loads

    for i, p in enumerate(lay.racks):  # TRACE names racks by TIA-606 identifier
        p.facility_id = f"AA{i + 1:02d}"
    racks = [{"id": f"1DC.{p.facility_id}", "rack_type": CAB,
              "devices": [{"name": f"PP-{p.rack.name}", "device_type": "patch-panel-24-1u",
                           "position": 42},
                          {"name": f"FE-{p.rack.name}", "device_type": "fiber-enclosure-1u",
                           "position": 41}]}
             for p in lay.racks]  # fmt: skip
    conns = [{"a": [f"PP-{p.rack.name} rear 1"], "b": ["PP-MDA rear 1"],
              "assembly": "cat6a-8p8c-3m"} for p in lay.racks[:2]]  # fmt: skip
    conns.append({"a": ["FE-A1 rear MPO 1"], "b": ["FE-MDA rear MPO 1"],
                  "assembly": "mpo12-trunk-om4-15m"})  # fmt: skip
    conns.append({"a": ["PP-A1 front 1"], "b": ["FE-A1 front 1"], "assembly": "cat6a-8p8c-3m"})
    return loads(json.dumps({"trace": "0.1", "racks": racks, "connections": conns}))


def test_cables_from_a_trace_record():
    from ictdesign.pathways.routing import cables_from_trace

    lay = hall()
    doc = _trace(lay)
    with pytest.raises(RoutingError, match="multimode"):
        cables_from_trace(doc, lay)
    trunk = CableLine.custom(8.0, 1, label="OM4 trunk")
    cables = cables_from_trace(doc, lay, lines={"multimode": trunk}, slack_m=3)
    assert [c.name for c in cables] == [r["id"] for r in doc.schedule()[:3]]
    assert [(c.a, c.b) for c in cables] == [(0, 12), (1, 12), (0, 12)]
    assert cables[0].line.label == CableLine.of("cat6a", 1).label and cables[2].line is trunk
    plan = route_cables(lay, cables)
    assert plan.cable(cables[2].name).segments == plan.cable(cables[0].name).segments
