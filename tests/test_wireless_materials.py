import doctest
import math

import pytest

from ictdesign.network.wireless import materials as mod
from ictdesign.network.wireless.materials import (
    MaterialError,
    Wall,
    crossed,
    element,
    elements,
    material,
    materials,
)


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_every_row_loads_and_cites_p2040():
    found = materials()
    assert {m.slug for m in found} >= {"concrete", "brick", "plasterboard", "wood", "glass"}
    for m in found:
        assert "P.2040" in m.source
        lo, hi = m.ghz
        assert 0 < lo < hi <= 100


def test_permittivity_follows_equations_57_to_59():
    m = material("plasterboard")
    e = m.permittivity(5000)
    sigma = 0.0085 * 5**0.9395
    assert e.real == pytest.approx(2.73)
    assert e.imag == pytest.approx(-17.98 * sigma / 5, abs=1e-4)


def test_thick_slab_is_its_absorption_plus_a_little_reflection():
    # the dielectric-limit attenuation rate of P.2040 equation (27): 1636·σ/√ε' dB/m
    m = material("concrete")
    for mhz in (1000, 1900, 2600):
        f = mhz / 1000
        rate_db_per_m = 1636 * m.c * f**m.d / math.sqrt(m.a)
        loss = m.slab_loss_db(mhz, thickness_m=0.3)
        assert 0 < loss - rate_db_per_m * 0.3 < 3


def test_loss_rises_with_thickness_and_frequency():
    m = material("brick")
    assert m.slab_loss_db(1900, thickness_m=0.2) > m.slab_loss_db(1900, thickness_m=0.1)
    assert material("concrete").slab_loss_db(3500, thickness_m=0.2) > material(
        "concrete"
    ).slab_loss_db(1000, thickness_m=0.2)


def test_oblique_incidence_and_polarization():
    m = material("concrete")
    normal = m.slab_loss_db(1900, thickness_m=0.2)
    assert m.slab_loss_db(1900, thickness_m=0.2, angle_deg=60) > normal
    assert m.slab_loss_db(1900, thickness_m=0.2, angle_deg=0, polarization="tm") == normal
    with pytest.raises(MaterialError):
        m.slab_loss_db(1900, thickness_m=0.2, angle_deg=90)
    with pytest.raises(MaterialError):
        m.slab_loss_db(1900, thickness_m=0.2, polarization="x")
    with pytest.raises(MaterialError):
        m.slab_loss_db(1900, thickness_m=0)


def test_metal_blocks_without_overflow():
    assert material("metal").slab_loss_db(1900, thickness_m=0.002) > 200


def test_refuses_below_the_measured_range():
    for slug in ("concrete", "brick", "plasterboard"):
        with pytest.raises(MaterialError, match="measured loss_db"):
            material(slug).slab_loss_db(800, thickness_m=0.1)
    # wood and glass rows reach below 1 GHz
    assert material("wood").slab_loss_db(155, thickness_m=0.04) >= 0
    assert material("glass").slab_loss_db(770, thickness_m=0.006) >= 0
    with pytest.raises(MaterialError):
        material("unobtainium")


def test_walls():
    w = Wall((0, 0), (0, 5), "concrete", 0.2)
    assert w.loss_db_at(1900) == material("concrete").slab_loss_db(1900, thickness_m=0.2)
    measured = Wall((0, 0), (0, 5), "concrete", 0.2, loss_db=10)
    assert measured.loss_db_at(770) == 10
    with pytest.raises(MaterialError):
        w.loss_db_at(770)
    for bad in (
        {"start": (0, 0), "end": (0, 0), "loss_db": 1},
        {"start": (0, 0), "end": (0, 1)},
        {"start": (0, 0), "end": (0, 1), "material": "concrete"},
        {"start": (0, 0), "end": (0, 1), "material": "concrete", "thickness_m": -1},
        {"start": (0, 0), "end": (0, 1), "loss_db": -1},
    ):
        with pytest.raises(MaterialError):
            Wall(**bad)


def test_crossed_orders_and_angles():
    a = Wall((2, -5), (2, 5), loss_db=1, name="a")
    b = Wall((6, -5), (6, 5), loss_db=1, name="b")
    side = Wall((0, 3), (10, 3), loss_db=1, name="side")
    found = crossed([b, side, a], (0, 0), (8, 0))
    assert [(w.name, angle) for w, angle in found] == [("a", 0.0), ("b", 0.0)]
    diag = crossed([a], (0, 0), (4, 2))
    assert diag[0][1] == pytest.approx(math.degrees(math.atan(0.5)))
    # touching an end or running along a wall is not a crossing
    assert crossed([a], (0, 5), (4, 5)) == []
    assert crossed([side], (0, 3), (10, 3)) == []


# --- building elements ---------------------------------------------------------------------


def test_every_element_names_a_known_material_at_a_positive_thickness():
    found = elements()
    assert len(found) >= 8
    for e in found:
        assert material(e.material) and e.thickness_mm > 0 and e.source


def test_an_element_loses_what_its_material_slab_does():
    e = element("concrete-8")
    assert e.loss_db(5500) == material("concrete").slab_loss_db(5500, thickness_m=0.203)
    assert e.wall((0, 0), (1000, 0)).loss_db_at(5500) == e.loss_db(5500)


def test_an_element_refuses_frequencies_its_material_has_no_values_for():
    with pytest.raises(MaterialError, match="not at 770 MHz"):
        element("gypsum-board-5-8").loss_db(770)
    with pytest.raises(MaterialError, match="No element 'adobe'"):
        element("adobe")
