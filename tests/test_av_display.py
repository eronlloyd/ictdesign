import doctest
from math import atan, degrees, pi

import pytest

from ictdesign import data
from ictdesign.av import display
from ictdesign.av.display import (
    Display,
    DisplayError,
    Image,
    aspect,
    category,
    center,
    check,
    check_contrast,
    contrast_ratio,
    farthest_viewer_mm,
    image_height_mm,
    luminance_nits,
    panel,
    panels,
    projected_contrast,
    throw_distance_mm,
    throw_ratio,
    viewing,
)
from ictdesign.av.rooms import Room
from ictdesign.av.seating import Seat, SeatingPlan, arrange, layout
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(display).failed == 0


def test_every_row_has_a_source_and_is_pending_validation():
    for table in ("aspect", "panel", "category", "viewing"):
        for row in data.rows("av_displays", table):
            assert "needs validation (#411)" in row["source"]


def test_discas_by_hand():
    # BDM: 200 element heights; a 1 m image with 4 % text: 40 mm elements, 8 m away
    assert farthest_viewer_mm(1000, element_height_pct=4) == 8000.0
    assert image_height_mm(8000, element_height_pct=4) == 1000.0
    # ADM: 1080 rows on a 1 m image are 0.926 mm pixels, 1 arcminute at 3.18 m
    assert farthest_viewer_mm(1000, "adm", vertical_px=1080) == round(1000 / 1080 * 3438, 1)
    assert image_height_mm(3183.3, "adm", vertical_px=1080) == pytest.approx(1000, abs=0.1)
    assert display.ADM_PIXELS_PER_RADIAN == round(180 * 60 / pi)


def test_sizing_needs_its_input():
    with pytest.raises(DisplayError):
        farthest_viewer_mm(1000)
    with pytest.raises(DisplayError):
        image_height_mm(5000, "adm")
    with pytest.raises(DisplayError):
        image_height_mm(5000, "big", element_height_pct=3)  # type: ignore[arg-type]


def test_images_by_diagonal_height_and_aspect():
    img = Image.from_diagonal(diagonal_in=100)
    assert (img.width_mm, img.height_mm, img.nominal_in) == (2213.8, 1245.3, 100)
    assert img.diagonal_in == 100.0
    assert Image.from_diagonal(1000, ratio="4:3").width_mm == 800.0
    assert Image.from_height(1080, "16:9").width_mm == 1920.0
    assert aspect("21:9").ratio == pytest.approx(64 / 27)
    with pytest.raises(DisplayError):
        Image.from_diagonal()
    with pytest.raises(DisplayError):
        Image(0, 100)
    with pytest.raises(DisplayError):
        aspect("5:4")


def test_panels_are_sorted_and_panel_picks_the_smallest_that_is_tall_enough():
    sizes = [p.nominal_in for p in panels()]
    assert sizes == sorted(sizes) and sizes[0] == 43
    assert panel(800).nominal_in == 65
    assert panel(810).nominal_in == 75
    assert panels("4:3") == [] and panel(500, "4:3") is None


def _plan(seats):
    room = Room("R", rect(0, 0, 6000, 10_000), type="conference")
    return SeatingPlan(room, layout("theater"), tuple(seats))


def test_viewing_angles_by_hand():
    tv = Display("TV", Image(2000, 1125), bottom_mm=1200)  # centered on the 6 m north wall
    assert center(_plan([]), tv) == (3000.0, 0.0)
    # 3 m in front of the left edge (x = 2000) and 3 m to its left: 45 degrees, inside 60
    ok = Seat((0.0, 2000.0), "A", 1)
    assert check(_plan([ok]), tv) == []
    # 1 m deep and 2 m left of the left edge: 63.4 degrees
    wide = Seat((0.0, 1000.0), "A", 2)
    [p] = [p for p in check(_plan([wide]), tv) if p.kind == "viewing-angle"]
    assert "A2" in p.refs
    # top of image 1125 mm over a 1200 mm eye at 1.5 m: 36.9 degrees, a warning
    close = Seat((3000.0, 1500.0), "A", 3)
    [q] = check(_plan([close]), tv)
    assert (q.kind, q.severity) == ("vertical-angle", "warning")
    assert "seat A3 looks up more than 30 degrees" in q.message
    assert degrees(atan(1125 / 1500)) > viewing().max_vertical_deg


def test_vertical_angle_message_names_many_seats_in_the_plural():
    tv = Display("TV", Image(2000, 1125), bottom_mm=1200)
    near = [Seat((2400.0 + 150 * i, 1500.0), "A", i + 1) for i in range(8)]
    [q] = [p for p in check(_plan(near), tv) if p.kind == "vertical-angle"]
    assert "8 seats (A1, A2, A3...) look up more than 30 degrees" in q.message


def test_mounting_problems():
    tv = Display("Wall", Image(7000, 3000), bottom_mm=0)
    kinds = [p.kind for p in check(_plan([]), tv)]
    assert kinds == ["mounting", "mounting"]
    with pytest.raises(DisplayError):
        Display("x", Image(1000, 500), kind="hologram")
    with pytest.raises(DisplayError):
        Display("x", Image(1000, 500), category="cinema")
    with pytest.raises(DisplayError):
        Display("x", Image(1000, 500), bottom_mm=-1)


def test_adm_sizing_is_stricter_and_passive_is_not_sized():
    room = Room("Ops", rect(0, 0, 8000, 9000), type="training", seats=24)
    plan = arrange(room, aisles=0)
    img = Image.from_diagonal(diagonal_in=98)
    assert not [p for p in check(plan, Display("D", img)) if p.kind == "image-size"]
    adm = Display("D", img, category="adm", vertical_px=2160)
    [p] = [p for p in check(plan, adm) if p.kind == "image-size"]
    assert "analytical" in p.message and "2160 rows" in p.message
    assert Display("D", img, category="passive").farthest_viewer_mm() is None


def test_display_on_a_side_wall_and_offset():
    room = Room("Side", rect(0, 0, 10_000, 6000), type="conference", front_wall=2)
    tv = Display("TV", Image.from_diagonal(diagonal_in=75), offset_mm=2000)
    assert center(SeatingPlan(room, layout("theater"), ()), tv) == (10_000.0, 2000.0)


def test_projection_and_contrast_by_hand():
    assert throw_distance_mm(2000, 1.2) == 2400.0
    assert throw_ratio(2400, 2000) == 1.2
    img = Image(2000, 1250)  # 2.5 m²
    assert luminance_nits(5000, img, gain=1.0) == pytest.approx(5000 / (pi * 2.5))
    assert contrast_ratio(100, 0, 0.0001) == pytest.approx(1e6 + 1)
    dark = projected_contrast(5000, img, ambient_lux=0, native_contrast=1500)
    assert dark == pytest.approx(1500)
    lit = projected_contrast(5000, img, ambient_lux=300, native_contrast=1500)
    assert lit < category("bdm").min_contrast < dark
    assert check_contrast("P", lit, "bdm")[0].kind == "contrast"
    assert check_contrast("P", 90, "video") == []
    with pytest.raises(DisplayError):
        throw_distance_mm(2000, 0)
    with pytest.raises(DisplayError):
        category("cinema")
