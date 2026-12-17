"""Hand hole and maintenance hole details, to scale (pathways.structure_details, #670)."""

import pytest

from ictdesign.draw import Circle, Rect, Text, svg_file
from ictdesign.pathways.structure_details import (
    cover_text,
    detail,
    detail_types,
    gallery,
    heaviest_setting,
    rating_text,
    size_text,
)
from ictdesign.pathways.structures import BELOW_GRADE, StructureError, structure_type
from ictdesign.precision import EPS
from ictdesign.units import in_to_mm


def _texts(d):
    return [it.text for it, _, _ in d.walk() if isinstance(it, Text)]


def test_every_below_grade_type_gives_its_cover_wall_and_use():
    for t in detail_types():
        assert t.kind in BELOW_GRADE and t.wall_mm > 0 and t.use, t.slug
        assert t.round_cover or (t.cover_length_mm > 0 and t.cover_pieces >= 1), t.slug
        if t.round_cover:
            assert t.has_floor and t.neck_mm > 0, t.slug


def test_types_run_smallest_footprint_first():
    areas = [t.inside_length_mm * t.inside_width_mm for t in detail_types()]
    assert areas == sorted(areas)
    assert next(t.slug for t in detail_types(["pull-box", "handhole"])) == "pull-box-12x12x12-t8"


def test_sizes_read_in_inches_and_millimeters():
    assert size_text(in_to_mm(17)) == "17 in · 432 mm"
    assert size_text(in_to_mm(144)) == "144 in · 3658 mm"


def test_the_heaviest_setting_a_rating_suits():
    assert heaviest_setting("tier-8").slug == "sidewalk"
    assert heaviest_setting("tier-22").slug == "off-roadway"
    assert heaviest_setting("h20").slug == "roadway"


def test_a_detail_is_drawn_to_its_scale():
    t = structure_type("handhole-17x30x24-t15")
    d = detail(t, scale_ratio=20)
    # the plan's outline is the inside length and width plus two walls, at 1:20
    outline = next(it for it, _, _ in d.walk() if isinstance(it, Rect) and it.layer ==
               "pathways/structures")  # fmt: skip
    assert outline.w == pytest.approx((t.inside_length_mm + 2 * t.wall_mm) / 20, abs=EPS)
    assert outline.h == pytest.approx((t.inside_width_mm + 2 * t.wall_mm) / 20, abs=EPS)
    texts = _texts(d)
    assert "L 30 in · 762 mm" in texts
    assert "W 17 in\n432 mm" in texts and "D 24 in\n610 mm" in texts
    assert t.label in texts and f"Use: {t.use}" in " ".join(texts)


def test_a_hand_calculated_maintenance_hole_depth():
    # 12 in of grade rings, an 8 in roof, 84 in inside and an 8 in floor: 112 in, 2845 mm
    d = detail("mh-6x12x7-h20", scale_ratio=50)
    assert "Grade to\nbottom\n112 in\n2845 mm" in _texts(d)
    cover = [it for it, _, _ in d.walk() if isinstance(it, Circle)]
    assert min(c.r for c in cover) == pytest.approx(in_to_mm(36) / 2 / 50, abs=EPS)


def test_covers_and_ratings_say_what_they_are():
    assert cover_text(structure_type("handhole-30x48x36-t22")) == (
        "Cover 48 × 30 in (1219 × 762 mm), 2 pieces"
    )
    assert cover_text(structure_type("mh-4x6x7-h20")).startswith("Frame and cover 30 in (762 mm)")
    assert rating_text(structure_type("pull-box-12x12x12-t8")) == (
        "SCTE 77 Tier 8, 8,000 lbf: up to sidewalk, occasional non-deliberate vehicle"
    )


def test_a_pedestal_has_no_below_grade_detail():
    with pytest.raises(StructureError, match="below-grade"):
        detail("pedestal-10x10x36")


def test_a_gallery_names_every_type_and_draws_the_same_each_time():
    g = gallery(scale_ratio=50, columns=4)
    texts = _texts(g)
    for t in detail_types():
        assert t.label in texts
    assert any("1:50" in s for s in texts)
    assert svg_file(g) == svg_file(gallery(scale_ratio=50, columns=4))


def test_an_empty_gallery_is_refused():
    with pytest.raises(StructureError):
        gallery([])
