import doctest
import math
from statistics import NormalDist

import pytest

from ictdesign.network.wireless import coverage as mod
from ictdesign.network.wireless.antennas import antenna
from ictdesign.network.wireless.coverage import CoverageError, calibrate, coverage
from ictdesign.network.wireless.das import downlink, parse, uplink
from ictdesign.network.wireless.materials import Wall
from ictdesign.network.wireless.placement import PlacedAntenna, Placement
from ictdesign.network.wireless.propagation import (
    PathModel,
    PropagationError,
    free_space_db,
    log_distance_db,
)

TREE = parse("BDA 30dBm/2 > coax:1/2:10 > ant:ceiling-omni:A1")
ONE = Placement((PlacedAntenna("A1", 5000, 5000, height_m=3.0),))
ROOM = ((0, 0), (20000, 0), (20000, 10000), (0, 10000))


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_one_cell_by_hand():
    c = coverage(TREE, ONE, mhz=770, outline=ROOM, cell_mm=1000)
    cell = c.at(12500, 5500)  # the cell centered there
    assert (cell.x_mm, cell.y_mm) == (12500, 5500)
    dx, dy, dz = 7.5, -0.5, 1.2 - 3.0
    d = math.sqrt(dx * dx + dy * dy + dz * dz)
    port = downlink(TREE, mhz=770).antenna("A1").per_channel_dbm
    g = antenna("ceiling-omni").gain_at_dbi(dx_m=dx, dy_m=dy, dz_m=dz, mhz=770)
    expect = port + g - log_distance_db(d, 770, exponent=3.0)
    assert cell.dbm == pytest.approx(expect, abs=0.01)
    assert cell.server == "A1" and cell.sigma_db == 8.0 and cell.valid
    assert len(c.cells) == 200 and c.area_m2 == 200
    assert c.servers() == {"A1": 200}


def test_grid_follows_the_outline():
    ell = ((0, 0), (10000, 0), (10000, 4000), (4000, 4000), (4000, 10000), (0, 10000))
    c = coverage(TREE, Placement((PlacedAntenna("A1", 2000, 2000),)), mhz=770, outline=ell)
    assert len(c.cells) == 10 * 4 + 4 * 6
    with pytest.raises(CoverageError):
        coverage(TREE, ONE, mhz=770, outline=((0, 0), (1, 0), (0, 1)), cell_mm=1000)
    with pytest.raises(CoverageError):
        coverage(TREE, ONE, mhz=770, outline=ROOM, cell_mm=0)
    with pytest.raises(CoverageError):
        coverage(TREE, ONE, mhz=770, outline=((0, 0), (1, 0)))


def test_walls_cost_their_loss_and_choose_multi_wall():
    wall = Wall((10000, 0), (10000, 10000), loss_db=10.0)
    walled = coverage(TREE, ONE, mhz=770, outline=ROOM, walls=[wall])
    assert walled.model.startswith("multi-wall")
    open_ = coverage(TREE, ONE, mhz=770, outline=ROOM, model=PathModel("multi-wall"))
    near, far = (5500, 5500), (15500, 5500)
    assert walled.at(*near).dbm == open_.at(*near).dbm
    assert walled.at(*far).dbm == pytest.approx(open_.at(*far).dbm - 10, abs=0.01)
    with pytest.raises(PropagationError):
        coverage(TREE, ONE, mhz=770, outline=ROOM, walls=[wall], model=PathModel("p1238"))
    with pytest.raises(CoverageError):
        coverage(TREE, ONE, mhz=770, outline=ROOM, walls=["drywall"])


def test_material_walls_refuse_public_safety_bands_without_a_measured_loss():
    wall = Wall((10000, 0), (10000, 10000), "concrete", 0.2)
    with pytest.raises(PropagationError, match="measured"):
        coverage(TREE, ONE, mhz=770, outline=ROOM, walls=[wall])
    assert coverage(TREE, ONE, mhz=1900, outline=ROOM, walls=[wall]).cells


def test_best_server_and_facing():
    tree = parse("BDA 30dBm/1 > split:2(ant:ceiling-omni:A1 | ant:ceiling-omni:A2)")
    place = Placement((PlacedAntenna("A1", 2000, 5000), PlacedAntenna("A2", 18000, 5000)))
    c = coverage(tree, place, mhz=770, outline=ROOM, model=PathModel("free-space"))
    assert c.at(1000, 5000).server == "A1" and c.at(19000, 5000).server == "A2"
    assert sum(c.servers().values()) == len(c.cells)
    panel = parse("BDA 30dBm/1 > ant:wall-panel:P")
    north = Placement((PlacedAntenna("P", 10000, 5000, height_m=2.5, facing_deg=90),))
    c = coverage(panel, north, mhz=770, outline=ROOM, model=PathModel("free-space"))
    assert c.at(10500, 1500).dbm > c.at(10500, 8500).dbm + 10  # up the page is north


def test_share_critical_and_reliability():
    lobby = ((0, 0), (4000, 0), (4000, 4000), (0, 4000))
    c = coverage(TREE, ONE, mhz=770, outline=ROOM, critical=[lobby])
    crit = [x for x in c.cells if x.critical]
    assert len(crit) == 16
    t = -35.0
    assert c.share(t, critical=True) == round(sum(x.dbm >= t for x in crit) / 16, 2)
    z = NormalDist().inv_cdf(0.95)
    assert c.share(t, reliability=0.95) == round(
        sum(x.dbm - z * 8.0 >= t for x in c.cells) / len(c.cells), 2
    )
    assert c.share(t, reliability=0.95) <= c.share(t)
    assert len(c.failed(t)) == round((1 - c.share(t)) * len(c.cells))
    with pytest.raises(CoverageError):
        c.share(t, reliability=1.0)
    with pytest.raises(CoverageError):
        coverage(TREE, ONE, mhz=770, outline=ROOM).share(t, critical=True)


def test_uplink_by_hand():
    c = coverage(TREE, ONE, mhz=770, outline=ROOM, model=PathModel("free-space"),
                 portable_dbm=30.0, uplink_mhz=800, bda_noise_figure_db=5)  # fmt: skip
    cell = c.at(12500, 5500)
    dx, dy, dz = 7.5, -0.5, -1.8
    d = math.sqrt(dx * dx + dy * dy + dz * dz)
    g = antenna("ceiling-omni").gain_at_dbi(dx_m=dx, dy_m=dy, dz_m=dz, mhz=800)
    path = uplink(TREE, mhz=800, bda_noise_figure_db=5).antenna("A1").path_gain_db
    assert cell.uplink_dbm == pytest.approx(30 + g - free_space_db(d, 800) + path, abs=0.01)
    with pytest.raises(CoverageError):
        coverage(TREE, ONE, mhz=770, outline=ROOM, portable_dbm=30.0)


def test_placement_must_match_the_tree():
    with pytest.raises(CoverageError, match="not placed"):
        coverage(TREE, Placement(()), mhz=770, outline=ROOM)


def test_calibrate_and_shift():
    c = coverage(TREE, ONE, mhz=770, outline=ROOM)
    a, b = c.at(5500, 5500), c.at(15500, 5500)
    cal = calibrate(c, [(a.x_mm, a.y_mm, a.dbm - 3), (b.x_mm, b.y_mm, b.dbm - 5)])
    assert (cal.offset_db, cal.rms_db, cal.points) == (-4.0, 1.0, 2)
    moved = c.shifted(cal.offset_db)
    assert moved.at(5500, 5500).dbm == pytest.approx(a.dbm - 4)
    with pytest.raises(CoverageError):
        calibrate(c, [])
