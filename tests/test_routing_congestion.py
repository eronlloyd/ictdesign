"""The tray congestion heat map: fill near each run, fading with distance."""

import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import Request, assign, build, congestion, congestion_map
from ictdesign.routing.catalog import hall
from ictdesign.routing.views import HEAT_BANDS


def _routed(count=500):
    lay = hall(2, 4)
    g = build(lay)
    reqs = [Request("a", "rack:R000", "rack:R103", CableLine.custom(3.0, count))]
    return lay, g, assign(g, lay, reqs)


def test_heat_is_the_nearest_runs_fill_fading_with_distance():
    _, g, done = _routed()
    heat = congestion(g, done, cell_mm=100.0, radius_mm=1000.0)
    fullest = max(f.fill_pct for f in done.fills)
    peak = max(h for _, _, h in heat)
    assert 0.99 * fullest < peak <= fullest
    # A cell one radius from every run reads about 1/e of the run's fill, so none reads more
    # than the fullest run's, and the field stops where it falls under 1 %.
    assert all(1.0 <= h <= fullest for _, _, h in heat)
    assert min(h for _, _, h in heat) < fullest / math.e


def test_no_cables_no_heat():
    lay = hall(1, 3)
    g = build(lay)
    assert congestion(g, assign(g, lay, [])) == []
    with pytest.raises(ValueError, match="above 0"):
        congestion(g, assign(g, lay, []), cell_mm=0)


def test_map_shades_cells_by_band_with_a_key():
    lay, g, done = _routed()
    d = congestion_map(lay, g, done)
    cells = [i for i in d.items if getattr(i, "style", "").startswith("heat-")]
    assert len(cells) > len(HEAT_BANDS)  # the cells and the key's swatches
    assert d.title.endswith("tray congestion")
