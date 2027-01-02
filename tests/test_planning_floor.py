"""Hall templates: a hall as fields, dealt with a fabric's SUs, annotated and checked."""

import pytest

from ictdesign import serialize
from ictdesign.draw import Dim, Drawing, Rect, Text
from ictdesign.planning.floor import (
    HallError,
    HallTemplate,
    annotate,
    check,
    deal,
    lane_share,
    pod_box,
)
from ictdesign.spaces.floor import Layout


@pytest.fixture(scope="module")
def gb300():
    return deal(HallTemplate(), "dgx-gb300", 16)


def test_a_template_round_trips_through_toml(tmp_path):
    t = HallTemplate(name="Hall B", rows=7, network_row=3, corridor_mm=2400, row_tray_in=(30, 6))
    record = t.to_record()
    tables = [f"[[managers]]\nrole = \"{m['role']}\"\nsides = {m['sides']}"
              for m in record.pop("managers")]  # fmt: skip
    lines = []
    for k, v in record.items():
        lines.append(f"{k} = {v!r}".replace("'", '"').replace("(", "[").replace(")", "]"))
    lines += tables
    p = tmp_path / "hall.toml"
    p.write_text("\n".join(lines) + "\n")
    assert HallTemplate.from_toml(p) == t
    with pytest.raises(ValueError, match="no field finish"):
        HallTemplate.from_record({"finish": "red"})


def test_changing_a_field_changes_the_hall():
    base = HallTemplate()
    wider = HallTemplate(corridor_mm=2400)
    assert wider.width_mm - base.width_mm == pytest.approx(2400 - 1828.8)
    assert HallTemplate(rows=7, network_row=3).compute_rows == [2, 4, 1, 5, 0, 6]
    with pytest.raises(ValueError, match="network_row"):
        HallTemplate(rows=3, network_row=3)


def test_unused_positions_stay_blank(gb300):
    t = gb300.template
    placed = len(gb300.layout.racks)
    assert placed == 128 + 16 + 8  # compute, SU network, spine racks
    assert len(gb300.empty_positions) == t.compute_positions - 144
    corners = {(p.box_mm[0], p.box_mm[1]) for p in gb300.layout.racks}
    assert not corners & set(gb300.empty_positions)


def test_sus_fill_nearest_the_network_row_first(gb300):
    rows = [b.row for b in gb300.blocks]
    assert rows[:4] == [1, 1, 1, 1] and rows[4:8] == [3, 3, 3, 3]
    assert gb300.blocks[0].first == 0  # its network racks at the corridor


def test_too_many_sus_are_refused():
    with pytest.raises(ValueError, match="don't fit"):
        deal(HallTemplate(positions=8), "dgx-gb300", 16)


def test_every_su_is_numbered_and_dimensioned(gb300):
    d = annotate(Drawing(), gb300, mw=19.2)
    labels = [i.text for i in d.items if isinstance(i, Text)]
    assert [f"SU {n}" for n in range(1, 17)] == [x for x in labels if x.startswith("SU ")]
    dims = [i.text for i in d.items if isinstance(i, Dim)]
    assert dims.count("9 × 600 = 5,400") == 16
    assert any(x.startswith("Pod: 23,429") and "65 kW/m²" in x for x in dims)
    assert sum(isinstance(i, Rect) for i in d.items) == 16
    x0, y0, x1, y1 = pod_box(gb300)
    assert (round(x1 - x0), round(y1 - y0)) == (23429, 12666)


def test_lanes_are_sized_by_cord_area():
    t = HallTemplate()
    share = lane_share("dgx-gb300")
    one, two = t.lanes_mm(24, share)
    assert round(share, 2) == 0.73 and one + two == pytest.approx(609.6)
    assert lane_share("dgx-gb300", oob=True) < share  # Cat6 in a compute row takes room
    assert lane_share("dgx-h100") == 1.0  # no front-end factor tabulated
    with pytest.raises(ValueError, match="cord area"):
        t.lanes_mm(24)


def test_a_fixed_split_still_works():
    one, two = HallTemplate(lane1_fraction=0.8).lanes_mm(24, 0.5)
    assert (round(one, 1), round(two, 1)) == (487.7, 121.9)


def test_the_default_hall_follows_every_convention():
    assert check(HallTemplate()) == []


def test_fill_past_the_limit_warns():
    [p] = check(HallTemplate(fill_limit_pct=60))
    assert (p.kind, p.severity) == ("hall-fill", "warning")
    assert "convention" in p.source


def test_a_narrow_corridor_warns_about_fitting_clearance():
    fit, corridor = check(HallTemplate(corridor_mm=1200))
    assert fit.kind == "fitting-clearance" and "1,800" in fit.message
    assert corridor.kind == "corridor" and "1,829" in corridor.message
    [p] = check(HallTemplate(corridor_mm=1200, corridor_trays=2))[:1]
    assert p.kind == "fitting-clearance" and "2,029" in p.message  # two 30 in trays


def test_too_many_tray_tiers_warn():
    assert [p.kind for p in check(HallTemplate(backbone_tray_tiers=2))] == []
    [p] = check(HallTemplate(row_tray_tiers=2))
    assert p.kind == "tray-tiers" and "add a path" in p.message
    [p] = check(HallTemplate(backbone_tray_tiers=4))
    assert "split the route" in p.message


def test_a_ladder_tray_warns():
    [p] = check(HallTemplate(carrier="ladder"))
    assert p.kind == "tray-carrier"


def test_one_30_in_tray_down_the_corridor_meets_both_half_rows(gb300):
    from collections import Counter

    from ictdesign.pathways.components import components

    kinds = Counter(c.kind for c in components(gb300.layout))
    assert (kinds["cross"], kinds["tee"]) == (5, 0)  # each row's two halves meet the backbone
    trays = {p.name: p.width_mm for p in gb300.layout.pathways}
    assert trays["Backbone 1"] == pytest.approx(30 * 25.4)
    assert trays["Row 1W"] == trays["Row 1E"] == pytest.approx(24 * 25.4)
    t = gb300.template
    assert t.corridor_mm == pytest.approx(1828.8) and t.row_pitch_mm - t.rack_depth_mm == 1829


def test_two_corridor_trays_tee_each_half_row_into_its_side():
    from collections import Counter

    from ictdesign.pathways.components import components

    hall = deal(HallTemplate(corridor_trays=2, backbone_tray_in=(24, 6)), "dgx-gb300", 16)
    kinds = Counter(c.kind for c in components(hall.layout))
    assert (kinds["tee"], kinds["cross"]) == (2 * 5 + 2, 0)  # each half-row, and the tie
    assert "Corridor tie" in {p.name for p in hall.layout.pathways}
    with pytest.raises(ValueError, match="corridor_trays is 1 or 2"):
        deal(HallTemplate(corridor_trays=3), "dgx-gb300", 16)


def test_a_narrower_corridor_than_six_feet_warns():
    [p] = check(HallTemplate(corridor_mm=1800))
    assert p.kind == "corridor" and "6 ft" in p.message


def test_narrower_aisles_between_rows_than_six_feet_warn():
    [p] = check(HallTemplate(row_pitch_mm=2600))
    assert p.kind == "row-aisle" and "1,530 mm aisles" in p.message


def test_every_cord_routes(gb300):
    from ictdesign import routing
    from ictdesign.routing.demand import demand, plan

    graph = routing.build(gb300.layout)
    wanted = demand(gb300.topology, racks=gb300.racks)
    done = plan(graph, gb300.layout, wanted, slack_mm=2000, fill_limit_pct=50,
                iterations=0, splits=0)  # fmt: skip
    assert [p for p in done.assignment.placed if p.route is None] == []
    backbone = max(f.fill_pct for f in done.assignment.fills if f.pathway.startswith("Backbone"))
    assert backbone == pytest.approx(28.1, abs=0.1)  # 30 in carries it


@pytest.mark.parametrize(
    "template",
    [
        HallTemplate(),
        HallTemplate(name="Hall B", rows=7, network_row=3, corridor_mm=2400, row_tray_in=(30, 6)),
        HallTemplate(corridor_trays=2, backbone_tray_in=(24, 6), corridor_bend_radius_mm=200),
        HallTemplate(positions=23, rack_width_mm=800, rack_depth_mm=1200, row_pitch_mm=3100.5,
                     rack="generic-cabinet-45u-800x1200", wall_margin_mm=1500, ceiling_mm=5000),
    ],
)  # fmt: skip
def test_a_template_comes_back_from_a_saved_layout(template):
    layout = serialize.loads(serialize.dumps(deal(template, "dgx-gb300", 8).layout))
    assert HallTemplate.from_layout(layout) == template
    assert HallTemplate.from_layout(layout, row_tray_tiers=2).row_tray_tiers == 2


def test_a_layout_that_is_no_dealt_hall_is_refused(gb300):
    with pytest.raises(HallError, match="no rows of racks"):
        HallTemplate.from_layout(Layout(gb300.layout.floor))
    moved = gb300.layout.copy()
    moved.racks[20].x_mm += 100
    with pytest.raises(HallError, match="doesn't stand in a position"):
        HallTemplate.from_layout(moved)
