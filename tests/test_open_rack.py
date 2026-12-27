import pytest

from ictdesign.spaces.hall import aisle_profile
from ictdesign.spaces.racks import OPEN_U_MM, Rack, RackError, RackType, elevation, rack_height


def test_open_rack_units_are_48_mm():
    eia = RackType("EIA frame", 44, width=19)
    open_u = RackType("ORv3 frame", 44, width=21, unit_mm=OPEN_U_MM)
    # Hand: 44 × 44.45 = 1955.8; 44 × 48 = 2112; each plus the 100 mm allowance.
    assert rack_height(eia).mm == pytest.approx(2055.8, abs=1)
    assert rack_height(open_u).mm == 2212
    assert "OpenU" in rack_height(open_u).source
    with pytest.raises(RackError):
        RackType("odd", 42, unit_mm=50)


def test_open_rack_round_trips_and_draws_at_its_pitch():
    rt = RackType("ORv3 frame", 10, width=21, unit_mm=OPEN_U_MM)
    assert RackType.from_dict(rt.to_dict()) == rt
    tall = elevation(Rack(rt, name="A")).bounds()
    short = elevation(Rack(RackType("EIA frame", 10), name="B")).bounds()
    # 10 units drawn 35.5 mm taller (10 × 3.55)
    assert (tall[3] - tall[1]) - (short[3] - short[1]) == pytest.approx(35.5, abs=0.01)


@pytest.mark.parametrize(
    ("slug", "cold_mm", "hot_mm", "ceiling_mm"),
    [
        ("ocp-colo-acceptable", 1200, 900, 3100),
        ("ocp-colo-optimum", 1500, 1200, 4500),
        ("deschutes-redmond-hac", 1371.6, 1737.36, 4267.2),  # 54 in, 68.4 in, 14 ft
    ],
)
def test_ocp_hall_profiles(slug, cold_mm, hot_mm, ceiling_mm):
    p = aisle_profile(slug)
    assert p.cold_aisle_mm == pytest.approx(cold_mm)
    assert p.hot_aisle_mm == pytest.approx(hot_mm)
    assert p.ceiling_mm == pytest.approx(ceiling_mm)
