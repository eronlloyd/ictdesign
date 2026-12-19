"""APC end faces drawn angled on side views (#364, step 5)."""

import math

from ictdesign.draw import Polygon, Rect
from ictdesign.parts.plugs import plug_side, polishes


def _ferrules(slug, tone):
    return [i for i in plug_side(slug, tone).items if getattr(i, "style", "") == "ferrule"]


def test_an_apc_ferrule_is_cut_at_the_polish_angle_to_scale():
    (face,) = _ferrules("sc", "smf-apc")
    assert isinstance(face, Polygon)
    (x0, y0), _, _, (x3, y3) = face.points
    angle = math.degrees(math.atan2(x3 - x0, y3 - y0))
    assert math.isclose(angle, polishes()["apc"].angle_deg)


def test_upc_and_plain_ferrules_stay_square():
    for tone in ("", "smf-upc", "mmf"):
        assert all(isinstance(f, Rect) for f in _ferrules("sc", tone))


def test_an_apc_mt_ferrule_is_angled_too():
    (face,) = _ferrules("mpo", "smf-apc")
    assert isinstance(face, Polygon)
