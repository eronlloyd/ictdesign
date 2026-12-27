"""Curved cords (#309): the ``Curve`` shape in every output, and ``draw.cords``, which routes
a cord from port to port with its slack and checks its bend."""

import io
import itertools
import math

import pytest

from ictdesign.draw import Anchor, Curve, Drawing, Group, Meta, Rect, to_svg, translate
from ictdesign.draw.anchors import find
from ictdesign.draw.cords import cord
from ictdesign.draw.drawing import curve_points
from ictdesign.draw.lower import flatten, lower
from ictdesign.draw.sheets import clip
from ictdesign.draw.store import from_dict, to_dict

S = Curve(((0, 0), (0, 40), (60, 40), (60, 0)), stroke="#c00", width=1)


class TestCurve:
    def test_takes_one_and_three_n_points(self):
        with pytest.raises(ValueError, match="1 \\+ 3n points"):
            Curve(((0, 0), (1, 1), (2, 2)))

    def test_svg_draws_the_curve_itself(self):
        assert '<path d="M0 0C0 40 60 40 60 0" fill="none" stroke="#c00" stroke-width="1"/>' \
            in to_svg(Drawing().add(S))  # fmt: skip

    def test_bounds_follow_the_curve_not_its_control_points(self):
        assert Drawing().add(S).bounds() == pytest.approx((0, 0, 60, 30))

    def test_lowered_and_flattened_within_tolerance(self):
        (op,) = lower(Drawing().add(S))
        assert op.segments == (("M", 0.0, 0.0), ("C", 0.0, 40.0, 60.0, 40.0, 60.0, 0.0))
        (pts, closed), = flatten(op.segments, tolerance=0.05)  # fmt: skip
        assert not closed and pts[0] == (0.0, 0.0) and pts[-1] == pytest.approx((60, 0))
        exact = curve_points(S.points, steps=4000)
        mids = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in itertools.pairwise(pts)]
        assert max(min(math.dist(m, e) for e in exact) for m in mids) < 0.06

    def test_a_line_is_always_inked(self):
        assert Drawing().style(Curve(S.points)).stroke == "#0b0b0b"

    def test_pdf_png_and_dxf(self):
        pytest.importorskip("reportlab")
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesign.draw.dxf import to_dxf
        from ictdesign.draw.pdf import pdf_file
        from ictdesign.draw.png import to_image

        d = Drawing().add(S).fit(2)
        assert pdf_file(d).startswith(b"%PDF")
        image = to_image(d, dpi=96).convert("RGB")
        low = image.getpixel((round(32 / 64 * image.width), round(31.9 / 34 * image.height)))
        assert low[0] > 150 and low[1] < 100  # the curve's red at its lowest point
        (spline,) = ezdxf.read(io.StringIO(to_dxf(d).decode())).modelspace().query("SPLINE")
        assert spline.dxf.degree == 3 and len(spline.control_points) == 4
        assert list(spline.knots) == [0, 0, 0, 0, 1, 1, 1, 1]

    def test_dxf_splines_of_several_pieces(self):
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesign.draw.dxf import to_dxf

        two = Curve((*S.points, (60, -40), (120, -40), (120, 0)))
        (spline,) = ezdxf.read(io.StringIO(to_dxf(Drawing().add(two)).decode())).modelspace()
        assert list(spline.knots) == [0, 0, 0, 0, 1, 1, 1, 2, 2, 2, 2]

    def test_cropped_as_the_line_it_is_drawn_as(self):
        pieces = clip(S, (0, 0, 30, 100))
        assert len(pieces) == 1 and max(x for x, _ in pieces[0].points) == pytest.approx(30)

    def test_stored(self):
        d = Drawing().add(S)
        assert from_dict(to_dict(d)).items == d.items


class TestCord:
    def test_leaves_each_port_the_way_its_plug_does(self):
        c = cord((0, 0, 270), (100, 0, 270))
        p = c.curve.points
        assert p[0] == (0, 0) and p[1][0] == 0 and p[1][1] > 0  # straight down
        assert p[-1] == (100, 0) and p[-2][0] == 100 and p[-2][1] > 0

    def test_hangs_to_its_length(self):
        for length in (150, 220, 400):
            c = cord((0, 0, 270), (100, 0, 270), length_mm=length, bend_radius_mm=10)
            assert c.length_mm == pytest.approx(length, abs=0.5) and c.passes

    def test_too_short_for_its_route(self):
        c = cord((0, 0, 270), (500, 0, 270), length_mm=300)
        assert [p.kind for p in c.problems] == ["length"]
        assert c.problems[0].message.startswith("The route takes 515.7 mm and the cord is 300 mm")

    def test_too_tight_a_bend(self):
        c = cord((0, 0, 270), (20, 0, 270), bend_radius_mm=30, lead_mm=5)
        assert [p.kind for p in c.problems] == ["bend"] and c.min_radius_mm < 30
        assert "tighter than its 30 mm minimum" in c.problems[0].message

    def test_dressed_through_points_with_the_slack_between_them(self):
        via = ((0, 60), (200, 60))
        c = cord((0, 0, 270), (200, 0, 270), via, length_mm=500, bend_radius_mm=10)
        assert c.passes and c.length_mm == pytest.approx(500, abs=0.5)
        pts = curve_points(c.curve.points)
        assert max(y for _, y in pts) > 60  # the slack hangs below the run
        assert all(min(abs(x), abs(x - 200)) < 1e-6 for x, y in pts if y < 30)  # straight

    def test_from_anchors(self):
        port = Group((Rect(0, 0, 10, 10), Anchor("lc", 5, 10, 270, "lc")),
                     translate(20, 0), meta=Meta.of("p1"))  # fmt: skip
        other = Group((Anchor("lc", 5, 10, 270, "lc"),), translate(120, 0), meta=Meta.of("p2"))
        d = Drawing().add(port, other)
        c = cord(find(d, "p1:lc"), find(d, "p2:lc"), style="cord", title="Cord 1")
        assert c.curve.points[0] == (25, 10) and c.curve.points[-1] == (125, 10)
        assert c.curve.style == "cord" and c.curve.title == "Cord 1"

    def test_negative_lengths_are_refused(self):
        with pytest.raises(ValueError, match="can't be negative"):
            cord((0, 0, 0), (1, 0, 180), length_mm=-1)
