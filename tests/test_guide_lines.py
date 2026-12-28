"""Guide lines: separate pathways joined into one route, and cables routed along it."""

import math
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Text
from ictdesign.draw.drawing import text_box
from ictdesign.pathways.guide_lines import GuideLineError, check, draw, handoffs
from ictdesign.pathways.transitions import hooks_along, through_conduits
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.search import shortest
from ictdesign.routing.views import iso
from ictdesign.serialize import from_dict, to_dict
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

TRAY = Pathway("T-1", ((500, 1500), (13500, 1500)), 304.8, 2700, product="generic:ladder-12x4")
CLOSED = rect(5000, 0, 4000, 3000)
AREA = [CableLine.of("cat6a", 120)]


def level(way=TRAY, cables=AREA, conduit="emt-103", **kw):
    """Two cabinets, and a route between them that crosses a closed ceiling in conduits."""
    lay = Layout(Floor("Level 1", rect(0, 0, 14000, 6000), ceiling_mm=3900))
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    for name, x in (("A01", 2500), ("B01", 11500)):
        lay.place(Rack(cabinet, name=name), x, 965, facing="south")
    lay.pathways += through_conduits(way, CLOSED, cables, conduit, **kw).pathways
    return lay


def test_cables_go_from_tray_to_conduit_to_tray_only_along_a_guide_line():
    lay = level()
    with pytest.raises(RoutingError):
        shortest(build(lay), "rack:A01", "rack:B01")
    before = build(lay).stamp
    draw(lay, "Route 1", TRAY.points)
    graph = build(lay)
    assert graph.stamp != before
    route = shortest(graph, "rack:A01", "rack:B01")
    on = list(dict.fromkeys(e.pathway for e in route.edges if e.kind == "run"))
    assert on[0] == "T-1"
    assert on[1].startswith("T-1 conduit-")
    assert on[2] == "T-1 after"
    across = [e for e in route.edges if e.kind == "handoff"]
    assert len(across) == 2


def test_the_length_is_the_whole_way_with_its_gaps():
    # One conduit on the tray's own line: the same way as one whole tray, but for the gaps' ends.
    lay = level(cables=[CableLine.of("cat6a", 20)])
    draw(lay, "Route 1", TRAY.points)
    whole = level()
    whole.pathways[:] = [TRAY]
    ours = shortest(build(lay), "rack:A01", "rack:B01")
    plain = shortest(build(whole), "rack:A01", "rack:B01")
    assert ours.length_mm == pytest.approx(plain.length_mm, abs=4)


def test_each_conduit_fills_to_its_own_limit_and_no_further():
    lay = level()  # 120 Cat 6A: two 4 in EMT, each good for 85
    draw(lay, "Route 1", TRAY.points)
    pipes = [w.name for w in lay.pathways if "conduit" in w.name]
    assert len(pipes) == 2
    ten = CableLine.of("cat6a", 10)
    reqs = [Request(f"C{k:02}", "rack:A01", "rack:B01", ten) for k in range(18)]
    done = assign(build(lay), lay, reqs, standard="nec")
    held = Counter(n for p in done.placed if p.route
                   for n in {e.pathway for e in p.route.edges} if n in pipes)  # fmt: skip
    assert {n: k * 10 for n, k in held.items()} == dict.fromkeys(pipes, 80)
    assert sum(p.route is None for p in done.placed) == 2
    assert {f.limit_pct for f in done.fills if f.pathway in pipes} == {40}
    assert all(f.fill_pct <= f.limit_pct for f in done.fills)


def test_a_conduit_is_measured_as_the_product_it_is():
    # Type and size come from the product, with nothing said to ``assign``.
    from ictdesign.pathways.conduit import calculate

    lay = level(cables=[CableLine.of("cat6a", 10)], conduit="pvc80-78")
    draw(lay, "Route 1", TRAY.points)
    ten = CableLine.of("cat6a", 10)
    done = assign(build(lay), lay, [Request("C", "rack:A01", "rack:B01", ten)])
    fill = next(f for f in done.fills if "conduit" in f.pathway)
    assert fill.fill_pct == pytest.approx(calculate("pvc80", 78, [ten]).fill_pct, abs=0.01)


def test_cables_go_on_in_hooks():
    lay = Layout(Floor("Office", rect(0, 0, 9000, 3000), ceiling_mm=3300))
    lay.pathways.append(replace(TRAY, points=((400, 1500), (4000, 1500))))
    onward = Pathway("H", ((4150, 1500), (8600, 1500)), 101.6, 2700)
    lay.pathways += [w for w, _ in hooks_along(onward, [CableLine.of("cat6a", 150)], 4)]
    line = draw(lay, "Office", ((400, 1500), (8600, 1500)))
    assert line.pathways == ("T-1", "H1", "H2")
    assert [(h.a, h.b) for h in handoffs(lay, line)] == [("T-1", "H1"), ("T-1", "H2")]
    assert check(lay) == []
    assert sum(e.kind == "handoff" for e in build(lay).edges) == 2


def test_hooks_turn_a_corner_and_hold_their_count():
    from ictdesign.pathways.jhooks import holds

    lay = level()
    tray = replace(TRAY, points=((500, 1500), (4000, 1500)))
    hooks = Pathway("H", ((4100, 1500), (8000, 1500), (8000, 5000)), 101.6, 2700,
                    product="generic:jhook-4")  # fmt: skip
    lay.pathways[:] = [tray, hooks]
    line = draw(lay, "Route 1", ((500, 1500), (8000, 1500), (8000, 5000)))
    assert check(lay) == []
    assert line.pathways == ("T-1", "H")
    graph = build(lay)
    (turn,) = [e for e in graph.edges if e.kind == "fitting"]
    assert (turn.turn_deg, turn.radius_mm) == (90, 304)
    assert turn.length_mm == round(math.pi / 2 * 304.8)
    corner = sum(e.length_mm for e in graph.edges if e.pathway == "H" and e.kind != "drop")
    assert corner == pytest.approx(3900 + 3500 - 2 * 304.8 + math.pi / 2 * 304.8, abs=3)
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    lay.place(Rack(cabinet, name="C01"), 7465, 3500, facing="east")
    ten = CableLine.of("cat6a", 10)
    reqs = [Request(f"C{k:02}", "rack:A01", "rack:C01", ten) for k in range(14)]
    done = assign(build(lay), lay, reqs, standard="nec")
    kept = 10 * sum(p.route is not None for p in done.placed)
    most = holds(4, [ten])
    assert kept == most // 10 * 10


def test_conduits_that_fan_out_past_the_tray_are_told():
    lay = level(conduit="emt-53")  # seven side by side, wider than the tray
    draw(lay, "Route 1", TRAY.points)
    assert [p.refs[1:] for p in check(lay)] == [
        ("T-1 conduit-A1", "T-1 after"), ("T-1 conduit-A7", "T-1 after"),
        ("T-1", "T-1 conduit-A1"), ("T-1", "T-1 conduit-A7")]  # fmt: skip


def test_a_route_that_turns_and_runs_the_other_way():
    bent = replace(TRAY, points=((13500, 5000), (13500, 1500), (500, 1500)))
    lay = level(bent)
    line = draw(lay, "Route 1", TRAY.points[::-1])
    assert "T-1" not in line.pathways  # its first leg is far off this line
    lay.guide_lines.clear()
    line = draw(lay, "Route 1", bent.points)
    assert line.pathways[0] == "T-1"
    assert check(lay) == []
    assert shortest(build(lay), "rack:A01", "rack:B01").length_mm > 9000


def test_what_breaks_a_line_is_told():
    lay = level(cables=[CableLine.of("cat6a", 20)])
    draw(lay, "Route 1", TRAY.points)
    after = lay.pathways[-1]
    lay.pathways[-1] = replace(after, points=((after.points[0][0] + 300, 1500), after.points[-1]))
    (p,) = check(lay)
    assert p.kind == "guide-break"
    assert "400 mm apart" in p.message
    with pytest.raises(RoutingError):
        shortest(build(lay), "rack:A01", "rack:B01")

    lay.pathways[-1] = replace(after, elevation_mm=3200)  # as near in plan, but far above
    assert [p.kind for p in check(lay)] == ["guide-break"]

    x = after.points[0][0]
    lay.pathways[-1] = replace(after, points=((x, 1500), (x, 5000)))
    kinds = [p.kind for p in check(lay)]
    assert kinds == ["guide-stray", "guide-corner"]

    lay.pathways.pop()
    assert [p.kind for p in check(lay)] == ["guide-missing"]


@pytest.mark.parametrize("move", [0, 2, 52, 53])
def test_the_gap_is_six_inches_and_no_more(move):
    lay = level(cables=[CableLine.of("cat6a", 20)])  # 100 mm gaps
    draw(lay, "Route 1", TRAY.points)
    after = lay.pathways[-1]
    lay.pathways[-1] = replace(after, points=((after.points[0][0] + move, 1500), after.points[-1]))
    assert bool(check(lay)) == (100 + move > 152.4)


def test_pathways_a_fitting_joins_need_no_handoff():
    lay = Layout(Floor("F", rect(0, 0, 9000, 6000), ceiling_mm=3900))
    lay.pathways += [replace(TRAY, name="A", points=((500, 1500), (4000, 1500))),
                     replace(TRAY, name="B", points=((4000, 1500), (8000, 1500))),
                     replace(TRAY, name="C", points=((8000, 1500), (8000, 5000)))]  # fmt: skip
    line = draw(lay, "R", ((500, 1500), (8000, 1500), (8000, 5000)))
    assert line.pathways == ("A", "B", "C")
    assert handoffs(lay, line) == []
    assert check(lay) == []


def test_a_line_is_saved_with_the_layout_and_is_no_part():
    from ictdesign.ifc.model import ifc_model
    from ictdesign.pathways.components import components

    lay = level()
    parts, model = components(lay), len(ifc_model(lay).elements)
    line = draw(lay, "Route 1", TRAY.points)
    assert components(lay) == parts
    assert len(ifc_model(lay).elements) == model
    back = from_dict(to_dict(lay))
    assert back.guide_lines == [line]
    assert build(back).stamp == build(lay).stamp


def test_the_way_across_starts_and_ends_square():
    lay = level(cables=AREA, conduit="emt-53", rows=2)
    draw(lay, "Route 1", TRAY.points)
    crossings = [e for e in build(lay).edges if e.kind == "handoff"]
    assert len(crossings) == 2 * sum("conduit" in w.name for w in lay.pathways)
    for e in crossings:
        for p, q in (e.points[:2], e.points[-2:]):
            assert abs(q[0] - p[0]) > abs(q[1] - p[1])
        assert e.length_mm >= math.dist(e.points[0], e.points[-1]) - 1


def test_what_makes_no_line():
    lay = level()
    with pytest.raises(GuideLineError, match="two points"):
        draw(lay, "R", ((0, 0), (0, 0)))
    with pytest.raises(GuideLineError, match="no pathway named X"):
        draw(lay, "R", TRAY.points, pathways=["X"])
    with pytest.raises(GuideLineError, match="No pathway runs along"):
        draw(lay, "R", ((500, 5500), (9000, 5500)))
    draw(lay, "R", TRAY.points)
    with pytest.raises(GuideLineError, match="already"):
        draw(lay, "R", TRAY.points)


def test_names_in_the_isometric_view_keep_clear_of_each_other():
    """Conduits a hand's width apart are named beside their own runs, not over one another."""
    ways = [Pathway(f"Conduit {n}", ((0, 200 * n), (6000, 200 * n)), 78, 2700,
                    product="conduit:emt-78") for n in (1, 2)]  # fmt: skip
    layout = Layout(Floor("L1", rect(0, -1000, 7000, 3000)), pathways=ways)
    names = [it for it in iso(build(layout)).items if isinstance(it, Text)]
    assert sorted(n.text for n in names) == [f"Conduit {n} · 2700 AFF" for n in (1, 2)]
    (ax, ay), (bx, by) = [[[p[i] for p in text_box(n)] for i in (0, 1)] for n in names]
    apart = max(ax) < min(bx) or max(bx) < min(ax) or max(ay) < min(by) or max(by) < min(ay)
    assert apart
