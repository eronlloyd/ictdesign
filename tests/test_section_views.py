"""Conduits, trays, microtrenches and duct banks cut across, and the optical budgets drawn."""

import doctest
import math

import pytest

from ictdesign.cabling.cables import CableLine, FillError
from ictdesign.draw import Circle, Dim, Earth, Group, Polygon, Rect, Ring, Text, to_svg
from ictdesign.errors import ICTDesignError
from ictdesign.optical import budget, budget_views
from ictdesign.pathways import (
    conduit,
    ductbank,
    ductbank_views,
    fill_views,
    microtrench,
    microtrench_views,
    tray,
)
from ictdesign.pathways.ductbank_views import envelope_section
from ictdesign.pathways.fill_views import conduit_section, tray_section
from ictdesign.pathways.microducts import MicroCable, Product
from ictdesign.pathways.microtrench_views import trench_key, trench_section

CAT6, CAT6A = CableLine.of("cat6", 12), CableLine.of("cat6a", 4)
MM = pytest.approx


def flat(drawing):
    """Every shape in a drawing, out of its groups."""
    for item in drawing.items:
        yield from item.items if isinstance(item, Group) else (item,)


def texts(drawing):
    return [t.text for t in flat(drawing) if isinstance(t, Text)]


def cables(drawing):
    return [c for c in flat(drawing) if isinstance(c, Circle) and c.layer == "cabling"]


@pytest.mark.parametrize(
    "module",
    [budget_views, ductbank_views, fill_views, microtrench_views],
    ids=lambda m: m.__name__,
)
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


# --- conduit and tray ----------------------------------------------------------------------------


def _conduit(*subducts):
    return conduit.calculate("emt", 103, [CAT6, CAT6A], subducts=list(subducts))


def test_every_cable_is_drawn_to_scale_inside_the_bore():
    result = _conduit()
    cut = conduit_section(result)
    drawn = cables(cut.drawing)
    assert len(drawn) == result.total_count == 16 and cut.unplaced == 0
    assert {round(c.r * 2, 3) for c in drawn} == {round(x.od_mm, 3) for x in (CAT6, CAT6A)}
    assert all(math.hypot(c.cx, c.cy) + c.r <= result.bore_mm / 2 + 1e-4 for c in drawn)
    assert [(k.letter, k.style, k.line.count) for k in cut.key] == [("A", "c0", 12), ("B", "c1", 4)]
    assert texts(cut.drawing).count("A") == 12
    assert "20 mm" in texts(cut.drawing) or "50 mm" in texts(cut.drawing)  # the scale bar


def test_inches_are_the_same_drawing_at_another_scale():
    for section, result in ((conduit_section, _conduit()), (tray_section, _tray())):
        mm, inch = section(result).drawing, section(result, units="in").drawing
        assert (mm.units, inch.units) == ("mm", "in")
        for a, b in zip(cables(mm), cables(inch), strict=True):
            assert (a.cx, a.cy, a.r) == MM((b.cx * 25.4, b.cy * 25.4, b.r * 25.4))
    with pytest.raises(FillError, match="mm or in"):
        conduit_section(_conduit(), units="ft")


def test_one_kind_of_cable_needs_no_letters():
    cut = conduit_section(conduit.calculate("emt", 53, [CAT6]))
    assert "A" not in texts(cut.drawing) and len(cables(cut.drawing)) == 12


def test_cables_lie_in_their_subducts():
    hdpe = conduit.Subduct(conduit.SubductSpec.preset("hdpe-1"), [CableLine.of("cat6", 3)])
    mesh = conduit.Subduct(conduit.SubductSpec.custom("mesh", 30), [CableLine.of("cat6a", 2)])
    cut = conduit_section(_conduit(hdpe, mesh))
    walls = [c for c in flat(cut.drawing) if getattr(c, "style", "").startswith("sub-wall")]
    assert [w.style for w in walls] == ["sub-wall", "sub-wall-mesh"]
    bores = [c for c in flat(cut.drawing) if getattr(c, "style", "") == "sub-bore"]
    inside = [
        sum(math.hypot(c.cx - b.cx, c.cy - b.cy) < b.r for c in cables(cut.drawing)) for b in bores
    ]
    assert inside == [3, 2] and len(cables(cut.drawing)) == 21


def test_what_does_not_fit_is_counted():
    pipe = conduit.Subduct(conduit.SubductSpec.preset("hdpe-2"), [CableLine.of("cat6", 3)])
    result = conduit.calculate("emt", 53, [CableLine.of("cat6a", 60)], subducts=[pipe])
    cut = conduit_section(result)
    assert cut.unplaced_subducts == 1  # 60.3 mm across, in a bore of 52.5 mm
    assert len(cables(cut.drawing)) + cut.unplaced == result.total_count
    level = conduit_section(result, max_drawn=10)
    assert level.level and level.unplaced_subducts == 1 and not cables(level.drawing)


def test_a_fill_level_holds_the_fill():
    result = conduit.calculate("emt", 103, [CableLine.of("cat6", 120)])
    cut = conduit_section(result, max_drawn=100)
    (band,) = (p for p in flat(cut.drawing) if isinstance(p, Polygon))
    sides = zip(band.points, (*band.points[1:], band.points[0]), strict=True)
    area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in sides)) / 2
    assert cut.level and "fill level" in cut.drawing.desc
    assert area / result.conduit_area_mm2 == MM(result.fill_pct / 100, rel=0.01)
    assert fill_views._half_angle(1.2) == math.pi


def _tray(kind="ladder", width=600.0, depth=200.0):
    lanes = [tray.LaneInput(200, [CAT6], "Voice"), tray.LaneInput(None, [CAT6A, CAT6], "Data")]
    return tray.calculate_lanes("nec", kind, width, depth, lanes)


def test_a_trays_cables_lie_in_their_lanes_on_its_floor():
    cut = tray_section(_tray())
    drawn = cables(cut.drawing)
    voice = [c for c in drawn if c.cx < -100]  # the 200 mm lane from the left rail at x = -300
    assert len(voice) == 12 and all(-300 <= c.cx - c.r and c.cx + c.r <= -100 + 1e-4 for c in voice)
    assert max(c.cy + c.r for c in drawn) == MM(200, abs=1e-4)
    shown = texts(cut.drawing)
    for text in ("Voice", "Data", "200 mm", "400 mm", "600 mm", "152 mm calc."):
        assert text in shown
    assert [k.line.count for k in cut.key] == [24, 4]  # Category 6, counted over both lanes


@pytest.mark.parametrize(
    ("kind", "floor", "sides"),
    [("ladder", True, False), ("solid", False, False), ("basket", True, True)],
)
def test_a_trays_openings_show_as_dashes(kind, floor, sides):
    rails = [
        i for i in tray_section(_tray(kind)).drawing.items if getattr(i, "style", "") == "rail"
    ]
    assert (sum(r.x1 != r.x2 for r in rails) > 1) is floor
    assert (sum(r.x1 == r.x2 for r in rails) > 2) is sides


def test_width_left_over_and_a_trays_fill_level():
    lanes = [tray.LaneInput(200, [CAT6]), tray.LaneInput(100, [CAT6A])]
    cut = tray_section(tray.calculate_lanes("nec", "solid", 600, 100, lanes), max_drawn=5)
    (unused,) = (r for r in cut.drawing.items if getattr(r, "style", "") == "unused")
    assert (unused.x, unused.w) == MM((0, 300))
    bands = [r for r in cut.drawing.items if getattr(r, "style", "") == "band"]
    assert cut.level and [b.w for b in bands] == MM([200, 100])
    assert bands[0].h == MM(12 * math.pi / 4 * CAT6.od_mm**2 / 200)


# --- underground ---------------------------------------------------------------------------------


def _trench(**kw):
    bundle = Product.make("fp", 7, microduct="8.5-6", count=2)
    jetted = (MicroCable(1, 1, 4.0, "Feeder"), MicroCable(1, 9, 4.5, "Spur"))
    kw = {"products": (bundle,), "cables": jetted} | kw
    return microtrench.calculate(microtrench.TrenchInput(50, 400, **kw))


def test_a_trench_is_drawn_to_scale_with_its_products_enlarged():
    result = _trench()
    d = trench_section(result)
    rings = [r for r in d.items if isinstance(r, Ring)]
    assert len(rings) == 28  # two bundles of seven, in the trench and enlarged
    small = [r for r in rings if 0 < r.cx < 50]
    assert len(small) == 14 and {round(r.r_outer * 2, 3) for r in small} == {8.5}
    assert {"1", "7", "8", "14"} <= set(texts(d))  # numbered across the stacked copies
    dims = {i.text for i in d.items if isinstance(i, Dim)}
    assert {"50 mm", "400 mm"} < dims and any(t.endswith("cover") for t in dims)


def test_a_trenchs_cables_are_in_their_microducts():
    result = _trench()
    d = trench_section(result)
    key = trench_key(result)
    assert [(k.letter, k.line.cable.name) for k in key] == [("A", "Feeder"), ("B", "Spur")]
    drawn = cables(d)
    assert [c.style for c in drawn] == [key[0].style, key[0].style, key[1].style, key[1].style]
    assert [c.title for c in drawn][::2] == ["Microduct 1: Feeder (ok)", "Microduct 9: Spur (ok)"]
    rings = [(r.cx, r.cy) for r in d.items if isinstance(r, Ring)]
    assert all(any(math.dist((c.cx, c.cy), at) < 1e-6 for at in rings) for c in drawn)


@pytest.mark.parametrize(
    ("product", "tubes"),
    [
        (Product.make("flat", 3, microduct="18-14", on_edge=True), 3),
        (Product.make("flex", 4, microduct="12.7-10"), 4),
        (Product.make("md", 1, microduct="18-14"), 1),
        (Product.make("hybrid", 10, microduct="18-14"), 10),
    ],
    ids=lambda v: getattr(v, "kind", ""),
)
def test_each_kind_of_product_lies_inside_its_sheath(product, tubes):
    d = trench_section(
        microtrench.calculate(microtrench.TrenchInput(150, 400, (product,))), units="in"
    )
    rings = [r for r in d.items if isinstance(r, Ring)]
    assert d.units == "in" and len(rings) == 2 * tubes
    sheaths = [p for p in d.items if isinstance(p, Polygon) and p.style == "sheath"]
    assert len(sheaths) == (0 if product.kind == "md" else 2)
    if product.on_edge:
        assert len({round(r.cx, 6) for r in rings}) == 2  # one above another, in both views
    if product.kind == "hybrid":
        assert {"1", "8"} <= set(texts(d)) and "9" not in texts(d)


def test_more_than_two_products_are_enlarged_in_two_columns():
    tubes = tuple(Product.make("md", 1, microduct=m) for m in ("18-14", "12.7-10", "8.5-6"))
    d = trench_section(_trench(products=tubes, cables=()))
    names = [t for t in d.items if isinstance(t, Text) and "·" in t.text]
    assert len({t.x for t in names}) == 2 and len({t.y for t in names}) == 2


def _bank(**kw):
    rows = ((103, 103), (53, None))
    return ductbank.calculate(ductbank.DuctBankInput("pvc40", rows, **kw))


def test_an_envelope_is_drawn_under_the_grade_at_its_depth():
    result = _bank(depth_mm=762)
    d = envelope_section(result)
    envelope = next(i for i in d.items if isinstance(i, Rect))
    assert (envelope.y, envelope.w, envelope.h) == MM((762, result.width_mm, result.height_mm))
    assert sum(isinstance(i, Earth) for i in d.items) == 1
    assert "762 mm cover" in {i.text for i in d.items if isinstance(i, Dim)}
    bare = envelope_section(_bank())
    assert not any(isinstance(i, Earth) for i in bare.items) and "grade" not in bare.desc
    inches = envelope_section(result, units="in")
    assert "2'-6\" cover" in {i.text for i in inches.items if isinstance(i, Dim)}
    assert '4"' in texts(inches) and "103" in texts(d)


def test_bars_their_tie_and_the_conduits_too_close_to_them():
    rebar = ductbank.Rebar("perimeter", clear_cover_mm=60, tie="10")
    result = _bank(rebar=rebar, depth_mm=600)
    colors = {"A1": ("White", "#ffffff")}
    d = envelope_section(result, colors=colors)
    bars = [i for i in d.items if getattr(i, "style", "") == "rebar"]
    assert len(bars) == len(result.bars) and "reinforcing bars" in d.desc
    assert result.clashes == ["A1", "A2"]
    rings = {r.title.split(":")[0]: r for r in d.items if isinstance(r, Ring)}
    assert rings["A1"].stroke == "#ffffff" and rings["A1"].title == "A1: 103, white"
    assert rings["A2"].stroke == "#b42318"  # A1 keeps its color, in a red ring
    assert sum(isinstance(i, Circle) and i.stroke == "#b42318" for i in d.items) == 1
    with pytest.raises(ICTDesignError, match="B2"):
        envelope_section(result, colors={"B2": ("White", "#ffffff")})
    with pytest.raises(ICTDesignError, match="mm or in"):
        envelope_section(result, units="cm")


# --- optical budgets -----------------------------------------------------------------------------


def _loss(**kw):
    kw = {"length_km": 20, "connector_count": 4, "splitter": "1x8", "budget_db": 28} | kw
    return budget.calculate_loss(budget.LossInput(1310, **kw))


def test_a_loss_bar_is_as_long_as_its_losses():
    result = _loss()
    d = budget_views.loss_bar(result)
    parts = {i.style: i for i in d.items if getattr(i, "style", "").startswith("seg-")
             and isinstance(i, Rect)}  # fmt: skip
    assert list(parts) == ["seg-fiber", "seg-connectors", "seg-splitter", "seg-margin"]
    per_db = {round(parts[f"seg-{i.key}"].w / i.loss_db, 6) for i in result.items if i.loss_db}
    assert len(per_db) == 1
    assert "Budget 28 dB" in texts(d) and "28 dB" in d.desc
    assert any(getattr(i, "style", "") == "pass" for i in d.items)


def test_a_loss_over_its_budget_and_one_without():
    over = budget_views.loss_bar(_loss(budget_db=12))
    assert any(getattr(i, "style", "") == "fail" for i in over.items)
    free = budget_views.loss_bar(_loss(budget_db=None))
    assert not any("Budget" in t for t in texts(free))


def _power(**kw):
    ends = {"launch_power_min_dbm": -3, "launch_power_max_dbm": 2, "rx_sensitivity_dbm": -28,
            "rx_overload_dbm": -8}  # fmt: skip
    return budget.calculate_power(budget.PowerInput("custom", **(ends | kw)))


def test_power_levels_show_what_arrives():
    d = budget_views.power_levels(_power(attenuation_max_db=18, attenuation_min_db=12,
                                         path_penalty_db=1))  # fmt: skip
    shown = texts(d)
    assert "Launched at S: -3 to 2 dBm" in shown and "Received at R: -21 to -10 dBm" in shown
    assert "−12 to −18 dB" in shown and "+ penalty & margin -27" in shown
    bars = {i.style: i for i in d.items if isinstance(i, Rect)}
    assert bars["rx-pass"].w / bars["tx-bar"].w == MM(11 / 5)
    weak, window = bars["zone-weak"], bars["zone-window"]
    assert weak.x + weak.w == MM(window.x)


def test_power_levels_without_a_path_and_too_weak():
    assert not any("Received" in t for t in texts(budget_views.power_levels(_power())))
    weak = budget_views.power_levels(_power(attenuation_max_db=30, launch_power_max_dbm=-3))
    assert "Launched at S: -3 dBm" in texts(weak) and "−30 dB" in texts(weak)
    assert any(getattr(i, "style", "") == "rx-fail" for i in weak.items)


def test_a_page_can_restyle_them():
    svg = to_svg(conduit_section(_conduit()).drawing, classes=True)
    assert all(f'd-{name}"' in svg or f"d-{name} " in svg for name in ("bore", "wall", "c0", "c1"))


def test_marks_near_the_edges_are_named_inside_the_drawing():
    wide = {"launch_power_min_dbm": 1.5, "launch_power_max_dbm": 5}
    left = budget_views.power_levels(_power(**wide, rx_sensitivity_dbm=-27))
    right = budget_views.power_levels(_power(rx_overload_dbm=7))
    names = {t.text: t for d in (left, right) for t in flat(d) if isinstance(t, Text)}
    assert names["Sensitivity -27"].x < 28 and names["Sensitivity -27"].anchor == "start"
    assert names["Overload 7"].x > 133 and names["Overload 7"].anchor == "end"
    assert names["Overload -8"].anchor == "start"
