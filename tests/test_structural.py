"""The column grid estimate against hand calculations and layouts with known answers."""

import doctest
import math

import pytest

from ictdesign.data import rows
from ictdesign.draw import to_svg
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.structural import (
    ColumnGrid,
    Level,
    StructuralError,
    column_load_kn,
    column_plan,
    concrete_column,
    estimate,
    factored_kn_m2,
    fit_columns,
    framing,
    framings,
    hits,
    member_depth_mm,
    members,
    steel_column,
)

ROW = [(x, 11400.0, x + 600.0, 12600.0) for x in range(3000, 33000, 600)]


def test_an_even_grid_has_the_fewest_equal_spans():
    g = ColumnGrid.even(36000, 25000, max_span_x_mm=12000, max_span_y_mm=12000)
    assert g.spans_x_mm == (12000, 12000, 12000)
    assert g.spans_y_mm == (8333.333, 8333.334, 8333.333)
    assert g.centers[:2] == ((12000, 8333.333), (24000, 8333.333))
    assert g.names == ("A1", "A2", "B1", "B2")


def test_tributary_area_is_half_of_each_span_around_a_column():
    g = ColumnGrid(30000, 20000, (10000, 24000), (8000,))
    assert g.tributary_m2(0) == 12 * 10  # (10 + 14) / 2 by (8 + 12) / 2
    assert g.tributary_m2(1) == 10 * 10  # (14 + 6) / 2 by 10
    assert g.max_tributary_m2 == 120


def test_a_grid_refuses_lines_outside_the_room_or_out_of_order():
    with pytest.raises(StructuralError):
        ColumnGrid(30000, 20000, (31000,), ())
    with pytest.raises(StructuralError):
        ColumnGrid(30000, 20000, (20000, 10000), ())


def test_a_column_that_only_touches_a_cabinet_does_not_hit_it():
    g = ColumnGrid(36000, 24000, (12000,), (11100,))  # its south face on the row's north face
    assert hits(g, ROW) == []
    assert hits(g, ROW, gap_mm=50) != []
    assert len(hits(ColumnGrid(36000, 24000, (12000,), (11400,)), ROW)) == 2


def test_the_fit_steps_off_a_row_and_stays_as_even_as_it_can():
    fit = fit_columns(36000, 24000, cabinets=ROW)
    assert fit.ok
    assert fit.grid.xs_mm == (12000, 24000)
    assert fit.grid.ys_mm == (11100,)  # flush against the row, the nearest clear place to 12000


def test_the_fit_keeps_its_spans_in_range():
    fit = fit_columns(57000, 28200, cabinets=ROW, span_x_mm=(9000, 13000),
                      end_span_x_mm=(6000, 13000))  # fmt: skip
    spans = fit.grid.spans_x_mm
    assert all(9000 <= s <= 13000 for s in spans[1:-1])
    assert all(6000 <= s <= 13000 for s in (spans[0], spans[-1]))


def test_the_fit_gives_up_a_cabinet_before_it_stands_on_floor_kept_clear():
    wall_to_wall = [(x, 0.0, x + 600.0, 24000.0) for x in range(0, 36000, 600)]  # no way through
    corridor = [(11000.0, 0.0, 13000.0, 24000.0)]
    fit = fit_columns(36000, 24000, cabinets=wall_to_wall, keep_clear=corridor,
                      span_x_mm=(11000, 13000), span_y_mm=(24000, 24000))  # fmt: skip
    assert fit.blocked == ()
    assert fit.grid.ys_mm == ()  # one span across: no interior column at all
    fit = fit_columns(36000, 24000, cabinets=wall_to_wall, keep_clear=corridor,
                      span_x_mm=(11000, 13000))  # fmt: skip
    assert fit.blocked == ()
    assert fit.cabinets_hit


def test_equal_spans_are_equal_between_the_lines():
    fit = fit_columns(57000, 28200, cabinets=ROW, equal_spans=True)
    assert len(set(fit.grid.spans_x_mm[1:-1])) == 1
    assert fit.ok


def test_the_fit_finds_the_open_positions_of_a_hall():
    used = {2: 6, 5: 6}
    cabinets = [(s + k * d, 3000 + n * 3000, s + k * d + 600, 4200 + n * 3000)
                for n in range(8)
                for s, d in ((13200, -600), (15600, 600), (40800, -600), (43200, 600))
                for k in range(used.get(n, 20))]  # fmt: skip
    keep = [(13800, 0, 15600, 28200), (27600, 0, 29400, 28200), (41400, 0, 43200, 28200),
            (0, 0, 57000, 3000), (0, 25200, 57000, 28200)]  # fmt: skip
    keep += [(0, 4200 + k * 3000, 57000, 6000 + k * 3000) for k in range(7)]
    even = ColumnGrid.even(57000, 28200, max_span_x_mm=12000, max_span_y_mm=12000)
    assert len({k for _, k in hits(even, cabinets)}) == 8
    fit = fit_columns(57000, 28200, cabinets=cabinets, keep_clear=keep)
    assert fit.ok
    assert fit.grid.spans_y_mm == (9300, 9600, 9300)
    assert hits(fit.grid, cabinets) == hits(fit.grid, keep) == []
    tight = fit_columns(57000, 28200, cabinets=cabinets, keep_clear=keep, span_x_mm=(9000, 12000))
    assert len(tight.cabinets_hit) == 2
    assert not tight.blocked


def test_no_lines_fit_an_impossible_range():
    with pytest.raises(StructuralError, match="No column lines fit"):
        fit_columns(25000, 20000, span_x_mm=(14000, 15000), end_span_x_mm=(14000, 15000))


def test_the_governing_combination_matches_a_hand_calculation():
    roof = Level("Roof", dead_kn_m2=2.0, roof_live_kn_m2=1.0)
    assert factored_kn_m2([roof]) == (4.0, "1.2D + 1.6Lr + 1.0L")  # 1.2 * 2 + 1.6 * 1
    floor = Level("Floor", dead_kn_m2=5.0, live_kn_m2=10.0)
    assert factored_kn_m2([roof, floor]) == (24.9, "1.2D + 1.6L + 0.5Lr")  # 8.4 + 16 + 0.5
    assert factored_kn_m2([Level("Slab", dead_kn_m2=10.0)]) == (14.0, "1.4D")
    assert column_load_kn(100, [roof]) == 400.0


def test_snow_stands_in_for_the_roof_live_load_and_what_hangs_counts_as_dead():
    """1.2 x (1.2 + 1.0) + 1.0 x 2.5 = 5.14; 1.2 x 7.2 + 1.6 x 10 + 0.3 x 2.5 = 25.39."""
    roof = Level("Roof", dead_kn_m2=1.2, roof_live_kn_m2=0.96, hung_kn_m2=1.0, snow_kn_m2=2.5)
    assert factored_kn_m2([roof]) == (5.14, "1.2D + 1.0S + 1.0L")
    floor = Level("Floor", dead_kn_m2=5.0, live_kn_m2=10.0)
    assert factored_kn_m2([roof, floor]) == (25.39, "1.2D + 1.6L + 0.3S")
    both = Level("Roof", dead_kn_m2=2.2, roof_live_kn_m2=0.96)
    hung = Level("Roof", dead_kn_m2=1.2, roof_live_kn_m2=0.96, hung_kn_m2=1.0)
    assert factored_kn_m2([both]) == factored_kn_m2([hung])
    with pytest.raises(StructuralError, match="not negative"):
        Level("Roof", dead_kn_m2=1.0, snow_kn_m2=-1)


def test_a_least_column_size_holds_when_the_load_needs_less():
    assert steel_column(100, 4000, min_side_mm=250).side_mm == 254.0
    assert steel_column(100, 4000, min_side_mm=254).side_mm == 254.0
    assert concrete_column(10, min_side_mm=410).side_mm == 450
    with pytest.raises(StructuralError, match="of 450 mm or more"):
        steel_column(100, 4000, min_side_mm=450)
    g = ColumnGrid(36000, 24000, (12000, 24000), (12000,))
    roof = [Level("Roof", dead_kn_m2=2.0)]
    assert estimate(g, roof, height_mm=6000, min_column_mm=300).finished_mm == 404.8
    with pytest.raises(StructuralError, match="not negative"):
        estimate(g, roof, height_mm=6000, min_column_mm=-1)


def test_a_framing_brings_its_members_and_loads():
    """A joist roof by hand: 1.2 x (1.2 + 1.2) + 1.6 x 0.96 = 4.416 kN/m² on 144 m²."""
    g = ColumnGrid(36000, 24000, (12000, 24000), (12000,))
    e = framing("joist-roof").estimate(g, height_mm=6000, hung_kn_m2=1.2)
    assert (e.factored_kn_m2, e.load_kn) == (4.416, 635.9)
    assert (e.girder_depth_mm, e.beam_depth_mm) == (1000, 500)
    steel = framing("multistory-steel")
    assert [v.name for v in steel.levels()] == ["Roof", "Floor 1 above"]
    assert [v.name for v in steel.levels(floors_above=2)] == [
        "Roof", "Floor 2 above", "Floor 1 above"]  # fmt: skip
    assert steel.levels(live_kn_m2=25)[1].live_kn_m2 == 25
    assert framing("precast").estimate(g, height_mm=6000).beam_depth_mm == 400  # 12000 / 30
    for f in framings().values():
        assert {f.girder, f.beam} <= set(members())
        f.estimate(g, height_mm=6000, hung_kn_m2=1.2)
    with pytest.raises(StructuralError, match="Unknown framing 'timber'"):
        framing("timber")
    with pytest.raises(StructuralError, match="floors above"):
        steel.levels(floors_above=-1)


def test_a_steel_column_matches_a_hand_calculation():
    """HSS 203.2 x 9.53 at 6 m: t = 8.863, A = 6,889 mm², r = 79.42 mm, KL/r = 75.5,
    Fe = 345.9 MPa, Fcr = 0.658^(345/345.9) x 345 = 227.3 MPa, 0.9 x 227.3 x 6,889 = 1,409 kN."""
    t = 9.53 * 0.93
    area = 203.2**2 - (203.2 - 2 * t) ** 2
    r = math.sqrt((203.2**2 + (203.2 - 2 * t) ** 2) / 12)
    fe = math.pi**2 * 200000 / (6000 / r) ** 2
    by_hand_kn = 0.9 * 0.658 ** (345 / fe) * 345 * area / 1000
    assert by_hand_kn == pytest.approx(1409, abs=2)
    c = steel_column(1400, 6000)
    assert (c.side_mm, c.wall_mm) == (203.2, 9.53)
    assert c.capacity_kn == pytest.approx(by_hand_kn, abs=0.1)
    assert steel_column(1420, 6000).label != c.label


def test_a_steel_column_is_the_lightest_that_carries_the_load():
    light, heavy = steel_column(100, 4000), steel_column(3000, 4000)
    assert (light.side_mm, light.wall_mm) == (152.4, 6.35)
    assert heavy.capacity_kn >= 3000
    assert steel_column(500, 12000).side_mm > steel_column(500, 4000).side_mm  # slenderness
    with pytest.raises(StructuralError, match="No square HSS"):
        steel_column(50000, 6000)


def test_a_concrete_column_matches_a_hand_calculation():
    """0.65 x 0.80 x (0.85 x 35 x 0.98 + 420 x 0.02) = 19.53 MPa; 4,000 kN needs 204,830 mm²,
    a 453 mm side, so 500 mm, which carries 19.53 x 250,000 = 4,882 kN."""
    c = concrete_column(4000)
    assert c.side_mm == 500
    assert c.capacity_kn == pytest.approx(4882.1, abs=0.1)
    assert concrete_column(10).side_mm == 300  # never under the least side


def test_member_depths_follow_their_span_to_depth_rule():
    assert member_depth_mm(12000, "joist-girder") == 1000  # 12000 / 12
    assert member_depth_mm(12200, "steel-joist-roof") == 550  # 508, to the next 50
    assert member_depth_mm(12000, "steel-beam") == 500
    with pytest.raises(StructuralError, match="Unknown member"):
        member_depth_mm(12000, "timber")


def test_an_estimate_sizes_the_busiest_column_and_notes_what_to_look_at():
    g = ColumnGrid(36000, 24000, (12000, 24000), (12000,), column_mm=250)
    e = estimate(g, [Level("Roof", dead_kn_m2=2.0, roof_live_kn_m2=1.0)], height_mm=6000)
    assert (e.tributary_m2, e.load_kn, e.columns) == (144.0, 576.0, 2)
    assert e.column.capacity_kn >= e.load_kn
    assert e.finished_mm == e.column.side_mm + 100
    assert (e.girder_depth_mm, e.beam_depth_mm) == (1000, 500)
    assert any("fit it again" in n for n in e.notes)
    wide = ColumnGrid(80000, 24000, (40000,), (12000,))
    e = estimate(wide, [Level("Roof", dead_kn_m2=1.0)], height_mm=6000)
    assert any("joist girder of 40 m" in n for n in e.notes)


def test_girders_may_run_either_way():
    g = ColumnGrid(42000, 24000, (14000, 28000), (12000,))
    roof = [Level("Roof", dead_kn_m2=2.0)]
    assert estimate(g, roof, height_mm=6000).girder_depth_mm == 1200  # 14 m girders
    assert estimate(g, roof, height_mm=6000, girders_along="y").girder_depth_mm == 1000


def test_every_row_has_a_source_and_members_have_a_span_range():
    for table in (
        "member",
        "bay",
        "floor_load",
        "combination",
        "framing",
        "steel",
        "hss",
        "concrete",
    ):
        assert all(r["source"] for r in rows("structural", table))
    assert all(m.min_span_mm < m.max_span_mm and m.span_depth_ratio > 0
               for m in members().values())  # fmt: skip


def test_the_grid_goes_on_a_floor_as_keepouts_and_into_a_layout_file():
    g = ColumnGrid(36000, 24000, (12000, 24000), (12000,))
    lay = Layout(Floor("Hall", rect(0, 0, 36000, 24000), keepouts=g.keepouts()))
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1"), 11800, 11800)
    assert any("A1" in p.message for p in lay.check())
    assert g.columns_table(rows_along="y") == {
        "size_mm": 600.0,
        "along_rows_mm": [12000.0],
        "across_rows_mm": [12000.0, 24000.0],
    }


def test_the_plan_marks_hits_in_red():
    g = ColumnGrid(36000, 24000, (12000, 24000), (12000,))
    assert to_svg(column_plan(g, cabinets=ROW)).count('fill="#c53030"') == 4  # two cabinets each
    fit = fit_columns(36000, 24000, cabinets=ROW)
    svg = to_svg(column_plan(fit, cabinets=ROW, title="Fitted"))
    assert "#c53030" not in svg
    assert "Fitted" in svg


def test_the_first_column_lines_are_a_and_1():
    g = ColumnGrid(36000, 24000, (12000, 24000), (8000, 16000))
    assert g.names[0] == "A1"  # the walls are not grid lines
    assert g.names[-1] == "B2"
    svg = to_svg(column_plan(g))
    assert ">A<" in svg and ">1<" in svg
    assert ">C<" not in svg and ">3<" not in svg


def test_module_doctests():
    from ictdesign.spaces import structural

    assert doctest.testmod(structural).failed == 0
