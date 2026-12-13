import pytest

from ictdesign.cabling.connectors import connectors
from ictdesign.draw import Circle, Rect, Text, to_svg
from ictdesign.draw.dxf import to_dxf
from ictdesign.draw.pdf import to_reportlab
from ictdesign.parts.plugs import (
    TONES,
    catalog,
    fiber_positions,
    plug,
    plug_face,
    plug_side,
    plugs,
    polish_profile,
    polishes,
    tone_for,
)  # fmt: skip


def test_every_connector_footprint_has_a_detailed_plug():
    assert set(connectors()) <= set(plugs())


def test_plugs_say_what_is_schematic():
    for p in plugs().values():
        assert p.source
        assert set(p.schematic) <= set(type(p).__dataclass_fields__)


def test_published_sizes():
    assert plug("lc").ferrule_mm == 1.25 and plug("sc").ferrule_mm == 2.5
    mpo = plug("mpo")
    assert (mpo.ferrule_w_mm, mpo.ferrule_h_mm, mpo.fiber_pitch_mm) == (6.4, 2.5, 0.25)
    rj45 = plug("8p8c")
    assert (rj45.housing_w_mm, rj45.housing_h_mm, rj45.contact_pitch_mm) == (11.68, 8.0, 1.02)
    with pytest.raises(ValueError):
        plug("nope")


def test_tones_follow_tia_568():
    assert tone_for("smf-os2", "apc") == "smf-apc"
    assert tone_for("smf-os2", "upc") == "smf-upc"
    assert tone_for("mmf-om4") == "mmf-om4"
    assert tone_for("mmf-om2") == "mmf"
    assert tone_for("cat6a") == "copper"
    assert all(k in TONES for k in ("smf-upc", "smf-apc", "mmf", "mmf-om4", "copper"))


def test_mt_faces_show_used_and_dark_places():
    assert fiber_positions(8) == [1, 2, 3, 4, 9, 10, 11, 12]
    assert fiber_positions(12) == list(range(1, 13))
    face = plug_face("mpo", 8, "pinned")
    dots = [
        it for it in face.items if isinstance(it, Circle) and it.style in ("fiber", "fiber-dark")
    ]
    assert len(dots) == 12
    assert sum(it.style == "fiber" for it in dots) == 8
    pins = [it for it in face.items if isinstance(it, Circle) and it.style == "pin"]
    assert len(pins) == 2
    holes = plug_face("mpo", 12, "unpinned")
    assert sum(isinstance(it, Circle) and it.style == "hole" for it in holes.items) == 2
    two_rows = plug_face("mpo", 24)
    ys = {it.cy for it in two_rows.items if isinstance(it, Circle) and it.style == "fiber"}
    assert len(ys) == 2


def test_rj45_face_has_eight_contacts_and_pin_one():
    face = plug_face("8p8c")
    assert sum(isinstance(it, Rect) and it.style == "contact" for it in face.items) == 8
    assert any(isinstance(it, Text) and it.text == "1" for it in face.items)


def test_side_views_are_components_named_by_tone():
    a, b = plug_side("lc", "smf-upc"), plug_side("lc", "smf-apc")
    assert a.name != b.name and plug_side("lc", "smf-upc") is a  # cached per tone


def test_catalog_renders_everywhere():
    d = catalog()
    assert "<svg" in to_svg(d)
    assert to_dxf(d)
    assert to_reportlab(d, 500, 700) is not None


def test_faces_look_like_the_plugs():
    from ictdesign.draw import Polygon

    lc = plug_face("lc", tone="smf-upc")
    styles = [it.style for it in lc.items]
    assert {"ferrule", "cladding", "core", "recess-smf-upc"} <= set(styles)
    assert any(it.style == "housing-smf-upc" and it.y < -2.25 for it in lc.items
               if isinstance(it, Rect))  # the latch, end on, above the housing  # fmt: skip
    mpo = plug_face("mpo", 12, "pinned", "mmf-om4")
    assert any(isinstance(it, Rect) and it.style == "mt" for it in mpo.items)
    assert any(isinstance(it, Circle) and it.style == "pin-shine" for it in mpo.items)
    assert any(isinstance(it, Polygon) and len(it.points) == 6 for it in plug_face("f").items)


def test_breakout_legs_curve():
    from ictdesign.cabling.assemblies import assembly, assembly_drawing
    from ictdesign.draw import Polyline

    d = assembly_drawing(assembly("mpo8-lc-breakout-os2-5m"))
    legs = [it for it in d.items if isinstance(it, Polyline) and it.style == "leg"]
    assert len(legs) == 8 and all(len(it.points) > 10 for it in legs)


def test_every_plug_names_its_standard_or_maker():
    assert plug("fc").standard == "IEC 61754-13" and plug("cs").standard == "Senko"
    assert all(p.standard for p in plugs().values())


def test_cs_ferrules_sit_side_by_side_and_sn_mdc_stacked():
    def ferrules(slug):
        face = plug_face(slug, 0, "", "smf-upc")
        return [(c.cx, c.cy) for c in face.items if isinstance(c, Circle) and c.style == "core"]

    assert ferrules("cs") == [(-1.9, 0.0), (1.9, 0.0)]  # 3.8 mm apart, across
    assert ferrules("mdc") == [(0.0, -1.1), (0.0, 1.1)]
    assert [x for x, _ in ferrules("sn")] == [0.0, 0.0]
    assert len(ferrules("fc")) == len(ferrules("st")) == len(ferrules("e2000")) == 1


def test_new_plugs_draw_their_coupling():
    fc, st = plug_face("fc", tone="smf-upc"), plug_face("st", tone="smf-upc")
    assert any(isinstance(i, Circle) and i.style == "nut" for i in fc.items)
    assert sum(isinstance(i, Rect) and i.style == "nut" for i in st.items) == 2  # bayonet lugs
    assert any(isinstance(i, Rect) and i.style == "key" for i in plug_face("e2000").items)
    from ictdesign.draw import Drawing, Use

    for slug in ("mu", "fc", "st", "e2000", "cs", "mdc"):
        d = Drawing(view=(-10, -10, 80, 20)).add(Use(plug_side(slug, "smf-apc")))
        assert f"plug-side-{slug}-smf-apc" in to_svg(d)


def test_polishes_and_their_profiles():
    assert [(p.name, p.angle_deg, p.tone) for p in polishes().values()] == [
        ("PC", 0, "mmf-om3"), ("UPC", 0, "smf-upc"), ("APC", 8, "smf-apc")]  # fmt: skip
    import math

    def tilt(slug):
        face = polish_profile(slug).items[0].points[1:-1]
        (x0, y0), (x1, y1) = face[0], face[-1]
        return math.degrees(math.atan2(x1 - x0, y1 - y0))

    assert tilt("upc") == pytest.approx(0, abs=1e-9)
    assert tilt("apc") == pytest.approx(8)
