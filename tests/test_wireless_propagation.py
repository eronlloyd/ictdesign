import doctest
import math

import pytest

from ictdesign.network.wireless import propagation as mod
from ictdesign.network.wireless.materials import Wall, crossed
from ictdesign.network.wireless.propagation import (
    PLANNING_SIGMA_DB,
    PathModel,
    PropagationError,
    default_model,
    free_space_db,
    inh_db,
    log_distance_db,
    multi_wall_db,
    p1238_db,
    p1238_floors_db,
    site_general,
)


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_free_space_matches_p525_practical_form():
    # 32.45 + 20 log f(MHz) + 20 log d(km)
    for d_m, mhz in ((1, 860), (30, 770), (100, 2600)):
        expect = 32.45 + 20 * math.log10(mhz) + 20 * math.log10(d_m / 1000)
        assert free_space_db(d_m, mhz) == pytest.approx(expect, abs=0.01)
    assert free_space_db(20, 1000) - free_space_db(10, 1000) == pytest.approx(6.02, abs=0.01)
    with pytest.raises(PropagationError):
        free_space_db(0, 800)
    with pytest.raises(PropagationError):
        free_space_db(1, 0)


def test_p1238_equation_1_by_hand():
    row = site_general("corridor", los=True)
    assert (row.alpha, row.beta, row.gamma) == (1.57, 29.46, 2.24)
    p = p1238_db(50, 1900, environment="corridor", los=True)
    expect = 15.7 * math.log10(50) + 29.46 + 22.4 * math.log10(1.9)
    assert p.loss_db == pytest.approx(expect, abs=0.01)
    assert p.valid and p.notes == ()


def test_p1238_flags_frequency_and_distance():
    vhf = p1238_db(10, 155)
    assert not vhf.valid and "155 MHz" in vhf.notes[0]
    corridor = p1238_db(10, 500, environment="corridor")  # corridor NLoS starts at 625 MHz
    assert not corridor.valid
    far = p1238_db(60, 1900)
    assert not far.valid and "60 m" in far.notes[0]
    with pytest.raises(PropagationError):
        site_general("cave")


def test_floor_losses():
    assert [p1238_floors_db(n, 900) for n in (0, 1, 2, 3)] == [0, 9, 19, 24]
    assert p1238_floors_db(3, 1900, environment="office") == 23
    assert p1238_floors_db(2, 1900, environment="commercial") == 9
    assert p1238_floors_db(2, 1900, environment="residential") == 8
    for floors, mhz in ((4, 900), (1, 770), (1, 2600)):
        with pytest.raises(PropagationError, match="measured"):
            p1238_floors_db(floors, mhz)
    with pytest.raises(PropagationError):
        p1238_floors_db(-1, 900)


def test_log_distance():
    assert log_distance_db(1, 800, exponent=3) == free_space_db(1, 800)
    assert log_distance_db(0.5, 800, exponent=3) == free_space_db(0.5, 800)
    assert log_distance_db(10, 800, exponent=3) == pytest.approx(free_space_db(1, 800) + 30)
    assert log_distance_db(10, 800, exponent=2) == pytest.approx(free_space_db(10, 800), abs=0.01)
    with pytest.raises(PropagationError):
        log_distance_db(10, 800, exponent=0)


def test_multi_wall_adds_walls_and_floors():
    assert multi_wall_db(10, 1900, walls_db=[3, 4.5], floors_db=15) == pytest.approx(
        free_space_db(10, 1900) + 22.5, abs=0.01
    )


def test_path_model_never_stacks_walls_on_p1238_or_log_distance():
    w = Wall((5, -5), (5, 5), "concrete", 0.2)
    for kind in ("p1238", "log-distance", "free-space"):
        with pytest.raises(PropagationError, match="multi-wall"):
            PathModel(kind).loss(distance_m=10, mhz=1900, walls=[w])
    m = PathModel("multi-wall", floors_db=9)
    path = crossed([w], (0, 0), (10, 0))
    got = m.loss(distance_m=10, mhz=1900, walls=path)
    assert got.loss_db == pytest.approx(free_space_db(10, 1900) + w.loss_db_at(1900) + 9, abs=0.01)
    assert got.valid


def test_path_model_refuses_material_walls_below_their_range():
    w = Wall((5, -5), (5, 5), "concrete", 0.2)
    with pytest.raises(PropagationError, match="measured"):
        PathModel("multi-wall").loss(distance_m=10, mhz=770, walls=[w])
    with pytest.raises(PropagationError):
        PathModel("multi-wall").loss(distance_m=10, mhz=770, walls=["concrete"])


def test_path_model_kinds():
    assert PathModel("free-space").loss(distance_m=10, mhz=800).loss_db == free_space_db(10, 800)
    p = PathModel("p1238", environment="industrial", los=True, floors_db=5)
    assert p.loss(distance_m=20, mhz=1900).loss_db == pytest.approx(
        p1238_db(20, 1900, environment="industrial", los=True).loss_db + 5
    )
    ld = PathModel("log-distance", exponent=3.5).loss(distance_m=10, mhz=800)
    assert ld.model == "log-distance, n = 3.5"
    with pytest.raises(PropagationError):
        PathModel("ray-tracing")  # type: ignore[arg-type]
    with pytest.raises(PropagationError):
        PathModel("p1238", environment="cave")


def test_inh_by_hand_and_nlos_floor_at_los():
    d, mhz = 40, 770
    f = mhz / 1000
    los = 32.4 + 17.3 * math.log10(d) + 20 * math.log10(f)
    nlos = 17.3 + 38.3 * math.log10(d) + 24.9 * math.log10(f)
    assert inh_db(d, mhz, los=True).loss_db == pytest.approx(los, abs=0.01)
    assert inh_db(d, mhz).loss_db == pytest.approx(max(los, nlos), abs=0.01)
    assert inh_db(d, mhz).sigma_db == 8.03
    assert inh_db(d, mhz, los=True).sigma_db == 3.0
    # very close in, the LoS formula is the larger
    assert inh_db(1, 3500).loss_db == inh_db(1, 3500, los=True).loss_db
    assert not inh_db(10, 450).valid
    assert not inh_db(200, 1900).valid


def test_p1238_below_1_ghz_carries_a_warning_note():
    p = p1238_db(15, 770)
    assert p.valid and "1 GHz" in p.notes[0]
    assert p1238_db(15, 1900).notes == ()
    # it is the most optimistic of the indoor models at 770 MHz, 40 m
    others = [inh_db(40, 770).loss_db, log_distance_db(40, 770, exponent=3.0)]
    assert p1238_db(40, 770).loss_db < min(others) - 10


def test_every_path_loss_carries_its_spread():
    assert PathModel("free-space").loss(distance_m=5, mhz=800).sigma_db == 0
    assert PathModel("log-distance").loss(distance_m=5, mhz=800).sigma_db == PLANNING_SIGMA_DB
    assert PathModel("multi-wall").loss(distance_m=5, mhz=800).sigma_db == PLANNING_SIGMA_DB
    assert PathModel("p1238").loss(distance_m=5, mhz=1900).sigma_db == 5.01
    assert PathModel("inh", sigma_db=6).loss(distance_m=5, mhz=1900).sigma_db == 6


def test_default_model():
    assert default_model(770, walls=True).kind == "multi-wall"
    assert default_model(1900, walls=True).kind == "multi-wall"
    m = default_model(770, walls=False)
    assert (m.kind, m.exponent) == ("log-distance", 3.0)
    assert default_model(155, walls=False).kind == "log-distance"
    assert default_model(1900, walls=False).kind == "inh"
    with pytest.raises(PropagationError):
        default_model(0, walls=False)
