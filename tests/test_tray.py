import math

import pytest

from ictdesign.cabling.cables import CableLine, FillError
from ictdesign.pathways.components import components, fill
from ictdesign.pathways.tray import (
    DEPTH_CAP_MM,
    LOAD_CLASSES,
    STANDARDS,
    TRAY_WIDTHS_MM,
    LaneInput,
    LoadInput,
    calculate,
    calculate_lanes,
    channel_rating,
    rating_at_span,
)
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.units import ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m

IN, IN2 = 25.4, 25.4**2


def cables(**counts):
    return [CableLine.of(slug.replace("_", "-"), n) for slug, n in counts.items()]


def area(od_in, n):
    return n * math.pi / 4 * (od_in * IN) ** 2


def tray(standard, kind, w_in, d_in, lines, **kwargs):
    return calculate(standard, kind, in_to_mm(w_in), in_to_mm(d_in), lines, **kwargs)


class TestStandards:
    def test_limits(self):
        nec, tia = STANDARDS["nec"], STANDARDS["tia"]
        assert [nec.max_fraction(t) for t in ("ladder", "basket", "solid")] == [0.5, 0.5, 0.4]
        assert nec.target is None
        assert {tia.max_fraction(t) for t in ("ladder", "basket", "solid")} == {0.5}
        assert tia.target == 0.25


class TestFill:
    def test_ai_fabric_cords(self):
        # One tier of four GB300 NVL72 SUs: 2,304 MPO-12 cords of 3.0 mm (NVIDIA's DGX B300
        # data center guide), more than one line held before. A 12 x 4 in ladder holds 2,190
        # at 50 %: 2,190 x pi/4 x 3.0^2 = 15,480 mm^2 of 15,484.
        cords = CableLine.custom(3.0, 1152, label="MPO-12 cord")
        r = tray("tia", "ladder", 12, 4, [cords, cords])
        assert r.total_count == 2304 and not r.passes
        assert r.total_area_mm2 == pytest.approx(2304 * math.pi / 4 * 9)
        assert tray("tia", "ladder", 12, 4, [CableLine.custom(3.0, 2190)]).passes
        assert tray("tia", "ladder", 18, 4, [cords, cords]).passes

    def test_ladder_fill(self):
        r = tray("nec", "ladder", 12, 4, cables(cat6=40, cat6a=10))
        assert r.tray_area_mm2 == pytest.approx(48 * IN2)
        assert r.total_count == 50
        assert r.total_area_mm2 == pytest.approx(area(0.23, 40) + area(0.30, 10))
        assert r.fill_pct == pytest.approx(r.total_area_mm2 / (48 * IN2) * 100)
        assert r.limit_pct == 50 and r.passes
        assert r.target_pct is None and r.within_target is None
        assert r.remaining_area_mm2 == pytest.approx(24 * IN2 - r.total_area_mm2)

    def test_solid_bottom_limit_is_40_percent(self):
        lines = cables(cat6a=300)  # 44% of a 12 x 4
        assert tray("nec", "ladder", 12, 4, lines).passes
        assert not tray("nec", "solid", 12, 4, lines).passes
        assert tray("tia", "solid", 12, 4, lines).passes

    def test_depth_is_capped_at_six_inches(self):
        deep = tray("nec", "ladder", 12, 8, cables(cat6=10))
        assert DEPTH_CAP_MM == pytest.approx(152.4)
        assert deep.tray_area_mm2 == pytest.approx(72 * IN2)
        assert deep.depth_capped and deep.calc_depth_mm == pytest.approx(152.4)
        assert not tray("nec", "ladder", 12, 6, cables(cat6=10)).depth_capped

    def test_tia_initial_target(self):
        lines = cables(cat6a=150)
        low = tray("tia", "ladder", 12, 4, lines)
        assert low.passes and low.within_target and low.target_pct == 25
        high = tray("tia", "ladder", 9, 4, lines)
        assert high.passes and not high.within_target
        assert not tray("tia", "ladder", 6, 3, lines).passes

    def test_narrowest_passing_width(self):
        assert tray("nec", "ladder", 6, 4, cables(cat6a=300)).min_width_mm == pytest.approx(304.8)
        assert tray("nec", "ladder", 6, 3, cables(cat6a=1000)).min_width_mm is None
        assert TRAY_WIDTHS_MM[-1] == pytest.approx(36 * IN)

    def test_metric_sizes_work_too(self):
        r = calculate("nec", "ladder", 300, 100, cables(cat6=10))
        assert r.tray_area_mm2 == 30000

    @pytest.mark.parametrize(
        "args",
        [("ul", "ladder", 300, 100), ("nec", "ventilated", 300, 100), ("nec", "ladder", 0, 100),
         ("nec", "ladder", 300, 400), ("nec", "ladder", 2000, 100)],
    )  # fmt: skip
    def test_invalid(self, args):
        with pytest.raises(FillError):
            calculate(*args, cables(cat6=1))
        with pytest.raises(FillError):
            calculate("nec", "ladder", 300, 100, [])


class TestLoad:
    def test_against_default_rating(self):
        r = tray("nec", "ladder", 12, 4, cables(cat6=100, cat6a=50))
        expected = lb_per_ft_to_kg_per_m(100 * 0.026 + 50 * 0.04)
        assert r.cable_weight_kg_per_m == pytest.approx(expected)
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(50))
        assert r.load_default and "12A" in r.load_basis and r.load_passes

    def test_default_rating_follows_tray_type(self):
        r = tray("nec", "basket", 12, 4, cables(cat6=1), load=LoadInput(span_m=ft_to_m(5)))
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(30))
        assert not r.load_extrapolated
        r = tray("nec", "basket", 12, 4, cables(cat6=1))  # 12 ft span: well past its 5 ft
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(30) * (5 / 12) ** 2)
        assert r.load_extrapolated

    @pytest.mark.parametrize("kind", ["ladder", "basket", "solid"])
    @pytest.mark.parametrize(("cls", "span_ft", "lb_ft"), [
        ("12A", 12, 50), ("12B", 10, 75), ("8C", 8, 100), ("20B", 20, 75),
        ("12C", 16, 100 * 9 / 16),
    ])  # fmt: skip
    def test_nema_class_at_the_support_span(self, kind, cls, span_ft, lb_ft):
        load = LoadInput(span_m=ft_to_m(span_ft), load_class=cls.lower())
        r = tray("tia", kind, 12, 4, cables(cat6=10), load=load)
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(lb_ft))
        assert r.load_class == cls and r.load_basis == f"NEMA VE 1 class {cls}"
        assert r.load_extrapolated == (span_ft > int(cls[:-1]))

    def test_manufacturer_rating_at_its_span(self):
        load = LoadInput(span_m=ft_to_m(10), rating_kg_per_m=100, rating_span_m=ft_to_m(8),
                         tray_weight_kg_per_m=5)  # fmt: skip
        r = tray("tia", "ladder", 12, 4, cables(cat6=100), load=load)
        assert r.load_rating_kg_per_m == pytest.approx(100 * (8 / 10) ** 2)
        assert r.load_extrapolated and not r.load_default
        assert r.support_load_kg == pytest.approx((r.cable_weight_kg_per_m + 5) * ft_to_m(10))

    def test_all_classes(self):
        assert len(LOAD_CLASSES) == 12
        assert LOAD_CLASSES["16B"].load_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(75))
        assert rating_at_span(10, 3, 1.5) == 10  # no credit for a shorter span

    @pytest.mark.parametrize("kwargs", [
        {"load_class": "13A"}, {"span_m": 0.1}, {"span_m": 20}, {"rating_kg_per_m": 0},
        {"load_class": "12A", "rating_kg_per_m": 50}, {"tray_weight_kg_per_m": -1},
        {"rating_span_m": float("nan")},
    ])  # fmt: skip
    def test_bad_load_input(self, kwargs):
        with pytest.raises(FillError):
            LoadInput(**kwargs)

    def test_load_and_load_kg_per_m_are_exclusive(self):
        with pytest.raises(FillError):
            tray("nec", "ladder", 12, 4, cables(cat6=1), load_kg_per_m=5, load=LoadInput())

    def test_given_rating_and_weights(self):
        lines = [CableLine.of("cat6", 100, weight_kg_per_m=0.15)]
        r = tray("nec", "ladder", 12, 4, lines, load_kg_per_m=12)
        assert r.cable_weight_kg_per_m == pytest.approx(15)
        assert (r.load_rating_kg_per_m, r.load_default, r.load_passes) == (12, False, False)

    def test_custom_cables_without_weight_are_counted_out(self):
        lines = [CableLine.custom(7.6, 4), CableLine.custom(7.6, 2, weight_kg_per_m=0.07)]
        r = tray("nec", "ladder", 12, 4, lines + cables(cat6=10))
        assert r.unweighted_count == 4
        assert r.cable_weight_kg_per_m == pytest.approx(0.14 + lb_per_ft_to_kg_per_m(0.26))

    def test_bad_load(self):
        with pytest.raises(FillError):
            tray("nec", "ladder", 12, 4, cables(cat6=1), load_kg_per_m=0)


class TestLanes:
    def test_fixed_and_remaining_widths(self):
        lanes = [LaneInput(in_to_mm(4), cables(cat6=10), "Data"),
                 LaneInput(None, cables(cat6a=5))]  # fmt: skip
        r = calculate_lanes("nec", "ladder", in_to_mm(12), in_to_mm(4), lanes)
        assert r.lane_widths_mm == pytest.approx([4 * IN, 8 * IN])
        assert [c.label for c in r.lanes] == ["Data", "Lane 2"]
        assert [c.remaining_width for c in r.lanes] == [False, True]
        assert r.subdivided and r.min_width_mm is None

    def test_unused_width(self):
        r = calculate_lanes("nec", "ladder", 300, 100, [LaneInput(200, cables(cat6=1))])
        assert r.unused_width_mm == 100 and r.subdivided

    @pytest.mark.parametrize(
        "widths", [[None, None], [200, 200], [290, None], [10]],
    )  # fmt: skip
    def test_invalid(self, widths):
        lanes = [LaneInput(w, cables(cat6=1)) for w in widths]
        with pytest.raises(FillError):
            calculate_lanes("nec", "ladder", 300, 100, lanes)


# Limit cases (docs/contributing.md#testing): a tray takes up to eight lanes.
def test_a_tray_takes_at_most_eight_lanes():
    lane = LaneInput(in_to_mm(4), cables(cat6=1))  # 8 lanes of 4 in fit a 36 in tray
    assert len(calculate_lanes("nec", "ladder", in_to_mm(36), 100, [lane] * 8).lanes) == 8
    with pytest.raises(FillError, match="at most 8 lanes"):
        calculate_lanes("nec", "ladder", in_to_mm(36), 100, [lane] * 9)


# --- channel ----------------------------------------------------------------------------------


def _lb_per_ft(load):
    kg = rating_at_span(load.rating_kg_per_m, load.rating_span_m, load.span_m)
    return kg / lb_per_ft_to_kg_per_m(1)


def test_a_channel_segment_is_not_rated_as_a_ladder():
    # B-Line CA302006EN p. E-19: a 4 in aluminum channel carries 32 lb/ft at 6 ft and 12 at 10 ft,
    # so 32 x (6/8)^2 = 18 at 8 ft. It was rated class 12A, 50 lb/ft.
    lay = Layout(Floor("Room", rect(0, 0, 8000, 4000), ceiling_mm=3000))
    lay.pathways.append(Pathway("Drop", ((500, 500), (5500, 500)), product="generic:channel-4x2",
                                elevation_mm=2400))  # fmt: skip
    seg = next(c for c in components(lay) if c.kind == "segment")
    result = fill(seg, [CableLine.of("cat6", 10)])
    assert result.load_rating_kg_per_m / lb_per_ft_to_kg_per_m(1) == pytest.approx(18.0)
    assert result.load_basis.startswith("b-line-aluminum-4 at a 6 ft")


@pytest.mark.parametrize(("width_in", "span_ft", "material", "lb_per_ft"), [
    (4, 6, None, 32), (4, 10, None, 12), (4, 12, None, 8),  # as listed
    (4, 8, "steel", 36 * (6 / 8) ** 2),  # between listed spans: the square law from 6 ft
    (4, 20, None, 8 * (12 / 20) ** 2),  # past the last one
    (4, 3, None, 46),  # no credit for a span shorter than the first
    (2, 5, None, 17), (8, 5, None, 59),  # the narrowest and the widest rated
])  # fmt: skip
def test_channel_rating(width_in, span_ft, material, lb_per_ft):
    load = channel_rating(in_to_mm(width_in), ft_to_m(span_ft), material)
    assert _lb_per_ft(load) == pytest.approx(lb_per_ft)


def test_channel_rating_never_rises_with_the_span():
    for w in (3, 4, 6):
        got = [_lb_per_ft(channel_rating(in_to_mm(w), ft_to_m(s / 4))) for s in range(20, 90)]
        assert got == sorted(got, reverse=True)


def test_channel_rating_refuses_an_unrated_material():
    with pytest.raises(FillError, match="fiberglass"):
        channel_rating(in_to_mm(4), material="fiberglass")
