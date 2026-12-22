"""Sectors and translucent fills in DXF (draw.fans, #419)."""

from math import hypot

import pytest

from ictdesign.draw import Drawing, Polygon, Style
from ictdesign.draw.fans import SectorError, sector_points, sectors


def test_sector_points_reach_the_radius_and_close_through_the_apex():
    pts = sector_points((100, 100), 1000, 0, 90)
    assert pts[0] == (100.0, 100.0)
    assert pts[1] == (1100.0, 100.0) and pts[-1] == (100.0, -900.0)  # 90° is up the page
    assert all(hypot(x - 100, y - 100) == pytest.approx(1000, abs=0.01) for x, y in pts[1:])


def test_annular_and_whole_circle():
    ring = sector_points((0, 0), 1000, 30, 30, inner_mm=400)  # a sweep of 360
    radii = sorted({round(hypot(x, y)) for x, y in ring})
    assert radii == [400, 1000]
    disc = sector_points((0, 0), 500, 0, 360)
    assert (0.0, 0.0) not in disc and len(disc) == 180
    wrap = sector_points((0, 0), 10, 350, 10, step_deg=1)  # runs counter-clockwise across 0
    assert len(wrap) == 22
    with pytest.raises(SectorError):
        sector_points((0, 0), 10, 0, 90, inner_mm=10)


def test_sectors_band_and_label():
    shapes, styles = sectors((0, 0), 45, 135, [(1000, "Near", "#ff0000"), (3000, "Far", "#00f")],
                             start_mm=200, opacity=0.3)  # fmt: skip
    near, far, label = shapes
    assert near.title == "Near" and styles[near.style].opacity == 0.3
    assert min(round(hypot(x, y)) for x, y in far.points) == 1000
    assert label.text == "90°" and label.x == 0.0 and label.y < -3000
    with pytest.raises(SectorError, match="inside"):
        sectors((0, 0), 0, 90, [(100, "A", "#000"), (50, "B", "#000")])
    with pytest.raises(SectorError):
        sectors((0, 0), 0, 90, [])
    whole, _ = sectors((0, 0), 0, 360, [(100, "All", "#000")])
    assert len(whole) == 1  # no angle on a whole circle


def test_dxf_writes_translucent_fills_as_transparent_hatches():
    ezdxf = pytest.importorskip("ezdxf")
    import io

    from ictdesign.draw.dxf import to_dxf

    see = Polygon(((0, 0), (10, 0), (10, 10)), style="see")
    solid = Polygon(((0, 0), (10, 0), (0, 10)), fill="#00ff00")
    d = Drawing(styles={"see": Style(fill="#ff0000", opacity=0.25)}).add(see, solid)
    doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
    hatches = doc.modelspace().query("HATCH")
    assert len(hatches) == 1  # the opaque fill stays an outline, as before
    h = hatches[0]
    assert h.transparency == pytest.approx(0.75, abs=0.01)
    assert h.rgb == (255, 0, 0)
