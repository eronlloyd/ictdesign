import math

import pytest

from ictdesign.cabling.cables import CableLine, FillError
from ictdesign.pathways.conduit import (
    CONDUIT_SIZES,
    CONDUIT_TYPES,
    Subduct,
    SubductSpec,
    calculate,
    fill_limit,
)
from ictdesign.pathways.sizes import BY_TRADE_IN, TRADE_SIZES

IN2 = 25.4**2
INSIDE_DIAMETERS = {  # inches
    "emt": [0.622, 0.824, 1.049, 1.380, 1.610, 2.067, 2.731, 3.356, 3.834, 4.334],
    "rmc": [0.632, 0.836, 1.063, 1.394, 1.624, 2.083, 2.489, 3.090, 3.570, 4.050, 5.073, 6.093],
    "pvc40": [0.602, 0.804, 1.029, 1.360, 1.590, 2.047, 2.445, 3.042, 3.521, 3.998, 5.016, 6.031],
    "pvc80": [0.526, 0.722, 0.936, 1.255, 1.476, 1.913, 2.290, 2.864, 3.326, 3.786, 4.768, 5.709],
    "imc": [0.660, 0.864, 1.105, 1.448, 1.683, 2.150, 2.557, 3.176, 3.671, 4.166],
    "ent": [0.560, 0.760, 1.000, 1.340, 1.570],
    "fmc": [0.635, 0.824, 1.020, 1.275, 1.538, 2.040, 2.500, 3.000, 3.500, 4.000],
}


@pytest.mark.parametrize("slug", CONDUIT_TYPES)
def test_table_areas_match_inside_diameters(slug):
    """Catches transcription errors: each area must equal pi/4 * ID^2 (to table rounding)."""
    assert len(INSIDE_DIAMETERS[slug]) == len(CONDUIT_TYPES[slug].areas_mm2)
    for size, diameter in zip(CONDUIT_SIZES, INSIDE_DIAMETERS[slug], strict=False):
        expected = math.pi / 4 * diameter**2 * IN2
        assert CONDUIT_TYPES[slug].areas_mm2[size] == pytest.approx(expected, abs=0.006 * IN2)


def test_designators_are_hard_conversions():
    assert TRADE_SIZES[27].trade == "1" and BY_TRADE_IN[1.25].metric == 35
    assert TRADE_SIZES[103].label == "103 (4)"


def test_fill_limits():
    assert (fill_limit(1), fill_limit(2), fill_limit(3), fill_limit(100)) == (0.53, 0.31, 0.4, 0.4)


class TestCalculate:
    def test_four_cat6_in_one_inch_emt(self):
        r = calculate("emt", 27, [CableLine.of("cat6", 4)])
        assert r.conduit_area_mm2 == pytest.approx(0.864 * IN2)
        assert r.total_count == 4 and r.trade_size == "1"
        assert r.total_area_mm2 == pytest.approx(4 * math.pi / 4 * (0.23 * 25.4) ** 2)
        assert r.fill_pct == pytest.approx(19.24, abs=0.01)
        assert r.limit_pct == 40 and r.passes
        assert r.min_size == 21  # 16 (1/2") EMT would be 55% full

    def test_over_limit_and_smallest_size(self):
        lines = [CableLine.of("cat6a", 12)]
        r = calculate("emt", 35, lines)
        assert not r.passes and r.remaining_area_mm2 < 0
        assert r.fill_pct == pytest.approx(56.7, abs=0.1)
        assert r.min_size == 53
        assert calculate("emt", 53, lines).passes

    def test_two_and_one_cable_limits(self):
        two = [CableLine.custom(12.7, 2)]
        assert not calculate("emt", 27, two).passes  # 45% > 31%
        assert calculate("emt", 35, two).passes
        one = calculate("emt", 16, [CableLine.custom(0.38 * 25.4, 1)])
        assert one.limit_pct == 53 and one.passes

    def test_no_size_fits(self):
        r = calculate("pvc80", 103, [CableLine.of("rg11", 200)])
        assert not r.passes and r.min_size is None

    def test_invalid(self):
        cat6 = [CableLine.of("cat6", 1)]
        for args in (("steel", 27, cat6), ("emt", 1, cat6), ("emt", 129, cat6), ("emt", 27, [])):
            with pytest.raises(FillError):
                calculate(*args)


class TestSubducts:
    def test_subducts_count_as_cables_of_their_outside_diameter(self):
        spec = SubductSpec.preset("hdpe-1", limit_pct=50, name="North")
        r = calculate("pvc40", 103, [], subducts=[Subduct(spec, [CableLine.of("cat6", 10)])] * 3)
        assert spec.inner_mm == pytest.approx(1.101 * 25.4)
        assert r.occupied_area_mm2 == pytest.approx(3 * math.pi / 4 * (1.315 * 25.4) ** 2)
        assert [c.label for c in r.subducts] == ["North"] * 3
        assert r.subducts[0].limit_pct == 50 and r.total_count == 30

    def test_custom(self):
        mesh = SubductSpec.custom("mesh", 50)
        assert mesh.outer_mm == 50 and mesh.kind == "mesh" and not mesh.is_preset
        solid = SubductSpec.custom("solid", 25, outer_mm=30)
        assert solid.area_mm2 == pytest.approx(math.pi / 4 * 625)

    @pytest.mark.parametrize(
        "args",
        [("solid", 25), ("solid", 25, 25), ("mesh", 5), ("mesh", 200), ("mesh", 50, 40),
         ("foam", 25, 30), ("mesh", 50, None, 0)],
    )  # fmt: skip
    def test_invalid_custom(self, args):
        kind, inner_mm, *rest = args
        options = dict(zip(("outer_mm", "limit_pct"), rest, strict=False))
        with pytest.raises(FillError):
            SubductSpec.custom(kind, inner_mm, **options)

    def test_unknown_preset(self):
        with pytest.raises(FillError):
            SubductSpec.preset("hdpe-9")


# Limit cases (docs/contributing.md#testing): a subduct's fill limit runs from 1 to 100 percent.
@pytest.mark.parametrize(
    ("limit_pct", "ok"), [(0.99, False), (1, True), (100, True), (100.01, False)]
)
def test_subduct_fill_limit_bounds_are_inclusive(limit_pct, ok):
    if ok:
        assert SubductSpec.preset("hdpe-1", limit_pct=limit_pct).limit_pct == limit_pct
    else:
        with pytest.raises(FillError, match="between 1 and 100"):
            SubductSpec.preset("hdpe-1", limit_pct=limit_pct)


@pytest.mark.parametrize(("count", "ok"), [(11, True), (12, True), (13, False)])
def test_a_conduit_takes_at_most_twelve_subducts(count, ok):
    sub = Subduct(SubductSpec.custom("mesh", 25), [CableLine.of("cat6", 1)])
    if ok:
        assert len(calculate("pvc40", 103, [], subducts=[sub] * count).subducts) == count
    else:
        with pytest.raises(FillError, match="at most 12 subducts"):
            calculate("pvc40", 103, [], subducts=[sub] * count)
