"""Hall profiles: the OCP ML aisles, pitch, ceiling, row density and floor load (#184)."""

import pytest

from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, Structure, rect
from ictdesign.spaces.hall import (
    HallError,
    aisle_profile,
    aisle_profiles,
    check_profile,
    rack_envelopes,
    row_density,
)
from ictdesign.spaces.racks import Rack, RackType

ENV = rack_envelopes()["ocp-ml-rack"]
RT = RackType("ML", 52, outer_width_mm=ENV.width_mm, outer_depth_mm=ENV.row_depth_mm,
              outer_height_mm=ENV.height_mm, weight_kg=1000, slug="ml")  # fmt: skip


def hall(cold=2286.0, hot=1422.0, kw=50.0, ceiling=5486.0, rating=48.0, busways=2, rt=RT):
    fl = Floor("H", rect(0, 0, 20000, 20000), ceiling_mm=ceiling,
               structure=Structure(distributed_kn_m2=rating))  # fmt: skip
    lay = Layout(fl, profile="ocp-ml")
    y = 1000.0
    for k in range(3):
        g = RackGroup(f"r{k}", f"R{k}")
        lay.row([Rack(rt, name=f"{k}-{n}", power_budget_w=kw * 1000) for n in range(4)],
                (1000, y), facing="south" if k % 2 == 0 else "north", group=g)  # fmt: skip
        mid = y + rt.outer_depth_mm / 2
        for b in range(busways):
            lay.pathways.append(Pathway(f"bw{k}{b}", ((900, mid + b * 300), (4000, mid + b * 300)),
                                        150, 3600, service="power"))  # fmt: skip
        lay.pathways.append(Pathway(f"t{k}", ((900, mid), (4000, mid)), 300, 3000))
        y += rt.outer_depth_mm + (cold if k % 2 == 0 else hot)
    return lay


def kinds(lay):
    return sorted(p.kind for p in check_profile(lay))


def test_ocp_values_convert_from_inches():
    p = aisle_profile("ocp-ml")
    assert round(p.cold_aisle_mm) == 2083 and round(p.hot_aisle_mm) == 1372
    assert round(p.transit_aisle_mm) == 3658 and round(p.aisle_pitch_mm) == 7315
    assert round(p.ceiling_mm) == 5486 and p.ceiling_busways == 2
    assert (p.blended_kw_per_ft, p.peak_kw_per_ft) == (25, 350)
    assert round(ENV.load_kg) == 3629 and round(ENV.height_mm) == 2540
    assert round(ENV.row_depth_mm) == 1803
    assert ENV.load_kn_m2 == pytest.approx(3628.7 * 9.80665 / 1000 / (0.7112 * 1.2192), rel=1e-3)
    assert all(r.source for r in aisle_profiles().values())


def test_unknown_profile():
    with pytest.raises(HallError, match="ocp-ml"):
        aisle_profile("nope")


def test_a_hall_at_the_ocp_pitch_passes():
    lay = hall()
    assert check_profile(lay) == []
    assert not [p for p in lay.check() if p.kind in ("aisle", "pitch", "ceiling", "density")]


def test_no_profile_checks_nothing():
    lay = hall(hot=900)
    lay.profile = ""
    assert check_profile(lay) == []


def test_narrow_aisles():
    assert "aisle" in kinds(hall(hot=1300))
    assert "aisle" in kinds(hall(cold=2000))


def test_stricter_profile_governs():
    p = aisle_profile("ocp-ml")
    assert p.least("cold") == p.cold_aisle_mm  # OCP is the stricter here
    assert aisle_profile("generic").least("hot") == 900


def test_pitch_warning():
    [p] = [p for p in check_profile(hall(cold=2400, hot=1500)) if p.kind == "pitch"][:1]
    assert p.warning and "7315.2 mm" in p.message


def test_row_density_per_foot():
    [r, *_] = row_density(hall(kw=100))
    assert r.it_kw == 400 and r.length_mm == pytest.approx(4 * ENV.width_mm)
    assert r.kw_per_ft == pytest.approx(400 / (4 * 0.7112 / 0.3048))


def test_peak_and_blended_density():
    found = check_profile(hall(kw=700))  # 700 kW over 28 in is 300 kW/ft
    assert [p.severity for p in found if p.kind == "density"] == ["warning"]
    found = check_profile(hall(kw=900))
    assert sorted(p.severity for p in found if p.kind == "density") == ["error"] * 3 + ["warning"]


def test_ceiling_against_busways():
    assert kinds(hall(ceiling=4500)).count("ceiling") == 3
    assert "ceiling" not in kinds(hall(ceiling=4500, busways=1))


def test_floor_load_and_envelope():
    assert "load" in kinds(hall(rating=30))
    assert "load" not in kinds(hall(rating=42))
    tall = RackType("Tall", 60, outer_width_mm=711, outer_depth_mm=2000, outer_height_mm=2800,
                    slug="tall")  # fmt: skip
    found = [p for p in check_profile(hall(rt=tall, cold=2286, hot=1422)) if p.kind == "envelope"]
    assert len(found) == 12 and all(p.warning for p in found)


def test_layout_check_runs_the_profile():
    assert "ceiling" in {p.kind for p in hall(ceiling=4000).check()}
