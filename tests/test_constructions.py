import doctest
import math

import pytest

from ictdesign.cabling import constructions
from ictdesign.cabling.constructions import (
    CONSTRUCTIONS,
    ConstructionError,
    bundle_mm,
    cable,
    cables,
    cross_section,
    fits,
    hex_points,
    rings,
    sources,
)
from ictdesign.draw import Circle, Rect


def test_module_doctests():
    assert doctest.testmod(constructions).failed == 0


def test_every_cable_is_sourced_and_sane():
    found = cables()
    assert len({c.slug for c in found}) == len(found) and {c.construction for c in found} == set(
        CONSTRUCTIONS
    )
    for c in found:
        assert c.source and c.od_mm > 0 and c.fibers > 0 and c.fiber_um in (190, 200, 250)
        if c.units and c.fibers_per_unit:
            assert c.units * c.fibers_per_unit >= c.fibers, c.slug
    assert len(sources(found)) == 5


def test_density_grows_from_loose_tube_to_rollable_ribbon():
    def best(kind):
        return max(c.fibers_per_mm2 for c in cables(kind))

    assert best("loose-tube") < best("flat-ribbon") < best("rollable-ribbon")
    assert cable("afl-wtc-swr-6912").fibers_per_mm2 == pytest.approx(6912 / (3.14159265 * 14.9**2))


def test_filters_and_errors():
    assert [c.maker for c in cables("flat-ribbon")] == ["Corning"] * 4
    assert cables(maker="prysmian")[0].fibers == 864
    with pytest.raises(ConstructionError, match="No construction 'tight'"):
        cables("tight")
    with pytest.raises(ConstructionError, match="No cable 'nope'"):
        cable("nope")


def test_geometry_helpers():
    pts = hex_points(7, 1.0)
    assert pts[0] == (0.0, 0.0) and len(pts) == 7
    assert bundle_mm(7, 1.0) == pytest.approx(3.0)
    assert rings(6, 2.5) == [(pytest.approx(2.5), 6)]
    (r1, n1), (r2, n2) = rings(24, 2.5)
    assert n1 + n2 == 24 and r2 >= r1 + 2.5 - 1e-9


def test_cross_sections_draw_what_the_data_says():
    altos = cross_section(cable("corning-altos-288"))
    tubes = [c for c in altos if isinstance(c, Circle) and abs(c.r - 1.2) < 1e-9]
    assert len(tubes) == 2 * 24  # positions, all lit for 288 fibers: outline and color
    assert {c.stroke for c in tubes[::2]} == {"#8f8e84"}  # so the white tube shows
    jacket = altos[0]
    assert isinstance(jacket, Circle) and jacket.r == pytest.approx(18.2 / 2)
    flat = cross_section(cable("corning-sst-ultraribbon-864"))
    assert len([r for r in flat if isinstance(r, Rect)]) == 864 // 24
    assert len([c for c in flat if isinstance(c, Circle) and c.r < 0.2]) == 864
    rollable = cross_section(cable("corning-rocketribbon-xd-1728"))
    assert len([c for c in rollable if isinstance(c, Circle)]) == 2 + 2 * 6 + 1728
    core = 20.1 / 2 * 0.9 - 0.3
    units = [c for c in rollable if isinstance(c, Circle) and c.fill == "#fbfaf6"]
    assert max(math.hypot(c.cx, c.cy) + c.r for c in units) == pytest.approx(core, abs=1e-6)
    assert [c.slug for c in cables() if not fits(c)] == ["corning-altos-432"]
