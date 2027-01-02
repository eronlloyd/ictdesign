"""Tests for ictdesign.draw.sankey: the chart, and flows laid along their routes."""

import itertools
import math

import pytest

from ictdesign.draw import Drawing, Polygon, Rect, Style, Text, to_svg
from ictdesign.draw.chart import ChartError
from ictdesign.draw.sankey import Flow, FlowMap, SankeyChart, corners, differences

POWER = (Flow("Utility", "UPS", 500), Flow("Utility", "Cooling", 100), Flow("UPS", "A", 300),
         Flow("UPS", "B", 175))  # fmt: skip


def bands(items):
    return {
        (m["source"], m["target"]): it
        for it in items
        if isinstance(it, Polygon) and it.meta.kind == "flow" and (m := dict(it.meta.data))
    }


def boxes(chart):
    return {it.title.split(":")[0]: it for it in chart.items() if isinstance(it, Rect) and it.title}


def ends(band):
    """The heights of a band where it starts and where it ends."""
    pts, half = band.points, len(band.points) // 2
    return pts[-1][1] - pts[0][1], pts[half][1] - pts[half - 1][1]


def test_what_goes_in_and_does_not_come_out():
    assert differences(POWER) == {"UPS": 25}
    assert differences((Flow("a", "b", 0.1), Flow("a", "b", 0.2), Flow("b", "c", 0.3))) == {}
    assert differences((Flow("a", "b", 1), Flow("b", "c", 3))) == {"b": -2}


def test_bands_are_as_wide_as_their_amounts_at_both_ends():
    chart = SankeyChart(POWER, unit="kW", losses="Losses")
    each = {k: ends(b) for k, b in bands(chart.items()).items()}
    assert set(each) == {(f.source, f.target) for f in POWER} | {("UPS", "Losses")}
    scale = each["UPS", "A"][0] / 300
    for f in (*POWER, Flow("UPS", "Losses", 25)):
        assert each[f.source, f.target] == pytest.approx((f.amount * scale,) * 2)


def test_boxes_stay_in_the_chart_and_off_each_other():
    chart = SankeyChart(POWER, unit="kW", losses="Losses", title="Power", notes=("Sample.",))
    found = list(boxes(chart).values())
    assert len(found) == 6
    for i, a in enumerate(found):
        assert a.x >= 0 and a.y >= 0 and a.x + a.w <= 160.01 and a.y + a.h <= 90
        for b in found[i + 1 :]:
            assert a.x + a.w < b.x or b.x + b.w < a.x or a.y + a.h < b.y or b.y + b.h < a.y


def test_a_difference_is_drawn_or_stated():
    assert "25 kW of what goes in" in to_svg(SankeyChart(POWER, unit="kW").drawing())
    drawn = SankeyChart(POWER, unit="kW", losses="Losses")
    assert drawn.notes == () and drawn.columns()[2] == ("A", "B", "Losses")
    more = SankeyChart((Flow("a", "b", 1), Flow("b", "c", 3)), losses="Losses")
    assert more.notes == ("b: 2 more comes out than goes in.",)


def test_steps_are_ordered_so_that_bands_do_not_cross():
    flows = (Flow("a", "x", 5), Flow("b", "y", 5), Flow("y", "p", 5), Flow("x", "q", 5))
    found = boxes(SankeyChart(flows))
    assert (found["a"].y < found["b"].y) == (found["x"].y < found["y"].y)
    assert (found["x"].y < found["y"].y) == (found["q"].y < found["p"].y)


def test_a_flow_that_passes_a_column_goes_round_its_steps():
    flows = (Flow("a", "b", 5), Flow("b", "c", 5), Flow("a", "c", 5))
    chart = SankeyChart(flows)
    b = boxes(chart)["b"]
    long = [i for i in chart.items() if isinstance(i, Polygon) and i.title.startswith("a to c")]
    assert len(long) == 2
    ys = [y for i in long for x, y in i.points if b.x - 0.01 <= x <= b.x + b.w + 0.01]
    assert min(ys) >= b.y + b.h or max(ys) <= b.y


def test_a_step_nothing_feeds_stands_just_before_the_one_it_feeds():
    flows = (Flow("a", "b", 5), Flow("b", "c", 5), Flow("late", "c", 5))
    assert SankeyChart(flows).columns() == (("a",), ("b", "late"), ("c",))


def test_steps_kept_in_order_share_a_column_and_the_rest_arrange_round_them():
    # "B" feeds nothing that "A" does, so alone it would stand in another column.
    flows = (Flow("In", "A", 5), Flow("A", "Out", 5), Flow("B", "Far", 2), Flow("In", "C", 3))
    c = SankeyChart(flows, keep=("C", "B", "A"), balance=False)
    assert c.columns()[1] == ("A", "B", "C")
    boxes = {i.title.split(":")[0]: i for i in c.items() if isinstance(i, Rect) and i.title}
    assert boxes["A"].x == boxes["B"].x == boxes["C"].x
    assert boxes["C"].y < boxes["B"].y < boxes["A"].y
    with pytest.raises(ChartError, match="once"):
        SankeyChart(flows, keep=("A", "D"))
    with pytest.raises(ChartError, match="may feed another"):
        SankeyChart((Flow("A", "B", 1), Flow("B", "C", 1)), keep=("A", "B"))


def test_without_a_balance_a_step_counts_all_that_joins_it():
    flows = (Flow("Switch", "Trays", 10), Flow("Trays", "Leaf", 40))
    c = SankeyChart(flows, balance=False, height_mm=60)
    assert c.amounts() == {"Switch": 10, "Trays": 50, "Leaf": 40}
    assert c.notes == ()
    assert "more comes out" in SankeyChart(flows).notes[0]
    with pytest.raises(ChartError, match="Losses"):
        SankeyChart(flows, balance=False, losses="Lost")


def test_kinds_have_layers_colors_and_a_legend():
    flows = (
        Flow("Rack", "Loop", 417, kind="Liquid"),
        Flow("Rack", "Room", 74, kind="Air", color="#ff0000"),
    )
    chart = SankeyChart(flows)
    assert [n for n in chart.layers() if n.startswith("data/")] == ["data/liquid", "data/air"]
    assert bands(chart.items())["Rack", "Room"].stroke == "#ff0000"
    assert any(isinstance(i, Text) and i.text == "Air" for i in chart.items())
    assert not any(isinstance(i, Text) and i.text == "Flows" for i in SankeyChart(POWER).items())


@pytest.mark.parametrize(
    ("make", "match"),
    [
        (lambda: Flow("a", "b", 0), "above zero"),
        (lambda: Flow("a", "b", math.nan), "above zero"),
        (lambda: Flow("a", "a", 1), "ends where it starts"),
        (lambda: SankeyChart(()), "at least one flow"),
        (lambda: SankeyChart((Flow("a", "b", 1), Flow("b", "a", 1))), "round in a circle"),
        (lambda: SankeyChart(POWER, stages=("One",)), "3 columns; 1 stages"),
        (lambda: SankeyChart(POWER, height_mm=12).items(), "make it taller"),
        (lambda: SankeyChart(POWER, step_mm=60).items(), "make the chart wider"),
        (lambda: SankeyChart(tuple(Flow("a", str(i), 1, kind=str(i)) for i in range(9))).colors(),
         "9 kinds"),
        (lambda: FlowMap(()), "at least one flow"),
        (lambda: FlowMap((Flow("a", "b", 1),)), "needs the points"),
        (lambda: FlowMap((Flow("a", "b", 1, points=((0, 0), (9, 0))),), widest=0), "widest"),
    ],
)  # fmt: skip
def test_what_cannot_be_drawn_says_why(make, match):
    with pytest.raises(ChartError, match=match):
        make()


# --- over a drawing ---

TREE = (
    Flow("P", "right", 2, points=((0, 0), (100, 0), (100, 50))),
    Flow("P", "on", 1, points=((0, 0), (200, 0))),
    Flow("P", "left", 1, points=((0, 0), (100, 0), (100, -50))),
)


def laid(flows, **kw):
    m = FlowMap(flows, widest=8, font=4, **kw)
    return bands(m.onto(Drawing(view=(-20, -80, 260, 160))).items)


def test_flows_that_share_a_way_lie_side_by_side_the_first_to_turn_off_outermost():
    found = laid(TREE)
    start = {k[1]: sorted(y for x, y in b.points if x == 0) for k, b in found.items()}
    assert start == {"left": [-4, -2], "on": [-2, 0], "right": [0, 4]}  # y goes down the page
    assert FlowMap(TREE).most() == 4


def test_a_band_keeps_its_width_round_a_corner_and_points_at_its_end():
    band = laid(TREE)["P", "right"]
    assert max(y for _, y in band.points) == 50 and (100.0, 50.0) in band.points
    xs = [x for x, y in band.points if y > 20 and y < 50]
    assert max(xs) - min(xs) == pytest.approx(4)


def test_the_edges_of_a_turn_have_one_center():
    way = ((0, 0), (100, 0), (100, 70))
    band = laid([Flow("a", "b", 1, points=way)], bend=30)["a", "b"]
    center = [math.dist(p, (70, 30)) for p in band.points if p[0] > 70 and p[1] < 30]
    assert {round(r, 6) for r in center} == {26, 34}  # 8 wide, round the middle's 30


def test_a_turn_with_less_room_is_tighter():
    flow = Flow("a", "b", 1, points=((0, 0), (100, 0), (100, 20)))
    band = laid([flow], bend=500)["a", "b"]
    assert max(x for x, _ in band.points) == pytest.approx(104)
    assert min(x for x, y in band.points if y > 5) >= 80


def test_a_tray_tag_moves_out_from_under_the_bands():
    plan = Drawing(view=(-20, -80, 260, 160), styles={
        "pathway-tag": Style(fill="#fff", stroke="#c27c00"), "pathway-label": Style()})  # fmt: skip
    plan.add(Rect(40, -5, 50, 10, style="pathway-tag"),
             Text(42, 0, "Main", 5, anchor="start", style="pathway-label"),
             Rect(0, 60, 50, 10, style="pathway-tag"),
             Text(2, 65, "Other", 5, anchor="start", style="pathway-label"))  # fmt: skip
    d = FlowMap(TREE, widest=8, font=4).onto(plan)
    tags = {b.text: a for a, b in itertools.pairwise(d.items)
            if isinstance(a, Rect) and a.style == "pathway-tag"}  # fmt: skip
    assert (tags["Other"].x, tags["Other"].y) == (0, 60)
    main = tags["Main"]
    assert (main.w, main.h) == (50, 10) and (main.y >= 4 or main.y + 10 <= -4)
    assert len(plan.items) == 4 and plan.items[0].x == 40


def test_flows_going_opposite_ways_lie_side_by_side():
    way = ((0, 0), (100, 0))
    found = laid((Flow("a", "b", 1, points=way), Flow("b", "a", 1, points=way[::-1])))
    spans = [sorted({round(y, 6) for _, y in b.points}) for b in found.values()]
    assert sorted((s[0], s[-1]) for s in spans) == [(-4, 0), (0, 4)]


def test_a_corner_of_one_flow_in_the_middle_of_anothers_run_splits_it():
    flows = (Flow("a", "b", 1, points=((0, 0), (200, 0))),
             Flow("c", "b", 1, points=((100, 60), (100, 0), (200, 0))))  # fmt: skip
    ys = [y for x, y in laid(flows)["a", "b"].points if x == 0]
    assert sorted(ys) == [-2, 2]  # alone at first: on the middle of the way


def test_onto_leaves_the_drawing_alone_and_labels_every_end_in_the_clear():
    plan = Drawing(view=(-20, -80, 260, 160)).add(Rect(180, -10, 20, 20, title="rack"))
    d = FlowMap(TREE, unit="kW", title="Power").onto(plan)
    assert len(plan.items) == 1 and not plan.layers
    texts = {i.text for i in d.items if isinstance(i, Text)}
    assert {"P", "right", "on", "left", "4 kW", "2 kW", "Power"} <= texts
    cards = [i for i in d.items if isinstance(i, Rect) and i.layer == "flows/labels" and i.stroke]
    assert len(cards) == 5
    for c in cards:
        assert c.x >= 200 or c.x + c.w <= 180 or c.y >= 10 or c.y + c.h <= -10


def test_a_map_states_what_does_not_add_up_and_what_is_too_thin():
    way = ((0, 0), (100, 0), (200, 0))
    flows = (Flow("a", "b", 1000, points=way[:2]), Flow("b", "c", 1, points=way[1:]))
    svg = to_svg(FlowMap(flows, unit="kW").onto(Drawing(view=(-20, -80, 260, 160))))
    assert "b: 999 kW of what goes in does not come out." in svg and "is a thin line" in svg


def test_the_corners_of_a_route():
    sweep = [(0, 0, 0), (0, 0, 9), (900, 0, 9), (970, 30, 9), (1000, 100, 9), (1000, 900, 9),
             (1010, 950, 9), (1010, 900, 0)]  # fmt: skip
    assert corners(sweep, 500) == ((0, 0), (1000, 0), (1000, 900), (1010, 900))
    assert corners([(0, 0), (1, 0), (1, 1)], 500) == ((0, 0), (1, 0), (1, 1))  # nothing long
    jog = [(0, 0), (900, 0), (950, 50), (1900, 50)]
    assert corners(jog, 500) == ((0, 0), (900, 0), (950, 50), (1900, 50))
