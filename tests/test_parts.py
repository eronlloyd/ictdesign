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
    # An equipment jack (8p8c-jack) takes the plug of its NetBox type.
    assert {c.slug if c.slug in plugs() else c.netbox_type for c in connectors().values()} <= set(
        plugs()
    )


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
    face = plug_face("mpo", 8, pins="pinned")
    dots = [
        it for it in face.items if isinstance(it, Circle) and it.style in ("fiber", "fiber-dark")
    ]
    assert len(dots) == 12
    assert sum(it.style == "fiber" for it in dots) == 8
    pins = [it for it in face.items if isinstance(it, Circle) and it.style == "pin"]
    assert len(pins) == 2
    holes = plug_face("mpo", 12, pins="unpinned")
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
    mpo = plug_face("mpo", 12, pins="pinned", tone="mmf-om4")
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
        face = plug_face(slug, 0, pins="", tone="smf-upc")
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


# --- form factors ------------------------------------------------------------------------------


def test_every_form_factor_has_its_sizes_lanes_and_a_netbox_type_where_netbox_has_one():
    from ictdesign.parts.formfactors import form_factors

    ffs = form_factors()
    assert ffs and all(slug == f.slug for slug, f in ffs.items())
    for f in ffs.values():
        assert 0 < f.height_mm < f.width_mm < f.in_cage_mm < f.length_mm, f.slug
        assert f.front_w_mm >= f.width_mm
        assert f.lanes in (1, 2, 4, 8, 16) and f.lane_gbps
        assert f.netbox == () or len(f.netbox) == len(f.lane_gbps), f.slug
    assert ffs["osfp-xd"].netbox == ()  # NetBox has no OSFP-XD interface type


def test_form_factors_of_one_family_share_a_module_and_differ_in_speed():
    from ictdesign.parts.formfactors import form_factors

    for family in ("sfp", "sfp-dd", "qsfp", "qsfp-dd"):
        members = [f for f in form_factors().values() if f.family == family]
        assert len({(f.width_mm, f.height_mm, f.length_mm) for f in members}) == 1
        assert len({f.gbps for f in members}) == len(members)


def test_a_module_matches_a_hand_reading_of_its_specification():
    from ictdesign.parts.formfactors import form_factor

    # SFF-8432 Table 4-3: T 47.50 behind the positive stop and A 10.00 in front of it.
    sfp = form_factor("sfp-plus")
    assert (sfp.in_cage_mm, sfp.front_mm, sfp.width_mm) == (47.5, 10.0, 13.55)
    # OSFP Rev 5.2 Figure 3-2: 100.40 overall, 69.8 in the cage.
    assert form_factor("osfp").front_mm == 30.6
    assert form_factor("qsfp28").speeds() == ["4 × 25G = 100G"]
    assert form_factor("osfp").speeds()[-1] == "8 × 200G = 1.6T"
    assert form_factor("qsfp28").max_power_w == 5.0 and form_factor("sfp112").max_power_w == 5.0
    # QSFP-DD Rev 7.1 Figure 42: 58.26 REF body and 20 MAX outside the cage; Table 12 to 14 W.
    qdd = form_factor("qsfp-dd800")
    assert (qdd.in_cage_mm, qdd.front_mm, qdd.max_power_w) == (58.26, 20.0, 14.0)
    assert qdd.speeds() == ["8 × 100G = 800G"]
    # SFP-DD Rev 5.2 Figure 27: 54.15 behind datum D and 10 MAX outside the cage, two lanes.
    assert form_factor("sfp-dd").front_mm == 10.0 and form_factor("sfp-dd").speeds() == [
        "2 × 50G = 100G"
    ]


def test_netbox_interface_types_find_their_form_factor_and_unknown_ones_are_refused():
    import pytest

    from ictdesign.parts.formfactors import by_netbox, form_factor

    assert by_netbox("400gbase-x-osfp-rhs").slug == "osfp-rhs"
    assert by_netbox("25gbase-x-sfp28").slug == "sfp28"
    with pytest.raises(ValueError, match="No form factor takes"):
        by_netbox("10gbase-t")
    with pytest.raises(ValueError, match="there are sfp, sfp-plus"):
        form_factor("xfp")


def test_a_module_is_drawn_to_its_sizes_with_its_port_and_kind():
    from ictdesign.draw import Anchor, Drawing, Slot, Use
    from ictdesign.draw.anchors import check_fit
    from ictdesign.parts.formfactors import (
        MODULE_STYLES,
        form_factor,
        module_end,
        module_meta,
        module_side,
        module_top,
    )

    f = form_factor("qsfp28")
    top = Drawing(styles=dict(MODULE_STYLES)).add(Use(module_top("qsfp28")))
    x0, y0, _, y1 = top.bounds()
    assert x0 == -f.front_mm  # the pull tab reaches the front of the module
    assert y1 - y0 == f.front_w_mm  # the front is the widest part
    port = next(a for a in module_top("qsfp28").items if isinstance(a, Anchor))
    assert port.direction == 180
    assert not any(isinstance(a, Anchor) for a in module_top("qsfp28", port=False).items)
    side = Drawing().add(Use(module_side("qsfp28"))).bounds()
    assert side[3] - side[1] == f.height_mm
    end = Drawing().add(Use(module_end("osfp"))).bounds()
    assert round(end[2] - end[0], 6) == form_factor("osfp").front_w_mm
    meta = module_meta("qsfp28")
    assert meta.kind == "qsfp28"
    cage = Slot("cage-1", 0, 0, 14, 9, ("sfp", "sfp28"))
    assert [p.message for p in check_fit(cage, meta.kind)] == [
        "cage-1 takes sfp, sfp28, not qsfp28."
    ]


def test_specifications_module_examples_run():
    import doctest

    from ictdesign.parts import specifications

    assert doctest.testmod(specifications).failed == 0


def test_every_specification_has_a_known_layer_status_and_a_dated_or_explained_revision():
    from ictdesign.parts.specifications import LAYERS, STATUSES, specifications

    specs = specifications()
    for s in specs.values():
        assert s.layer in LAYERS and s.status in STATUSES, s.slug
        assert s.covers and s.title and s.body, s.slug
        assert s.url or s.portal or s.note, s.slug  # somewhere to get it, or why not
        if not (s.revision and s.date):
            assert s.note or "Eron" in s.source, s.slug  # say why it is unread
        if s.date:
            y, m, d = (int(p) for p in s.date.split("-"))
            assert 1990 < y < 2100 and 1 <= m <= 12 and 1 <= d <= 31, s.slug
        assert bool(s.replaced_by) == (s.status == "superseded"), s.slug
        if s.replaced_by:
            assert specs[s.replaced_by].status != "superseded", s.slug
    assert len({s.name for s in specs.values()}) == len(specs)


def test_every_form_factor_has_a_defining_spec_and_its_management_spec():
    from ictdesign.parts.formfactors import form_factors
    from ictdesign.parts.specifications import by_name, defining

    for f in form_factors().values():
        layers = {s.layer for s in defining(f.slug)}
        assert "form-factor" in layers, f.slug
        assert f.slug in by_name(f.management).covers, f.slug


def test_dormant_specs_match_erons_list():
    from ictdesign.parts.specifications import by_status, specification

    dormant = {s.slug for s in by_status("dormant")}
    assert {"sfp-dd-hw", "dsfp"} <= dormant
    assert specification("cfp2-hw").status == "maintenance"
    assert specification("osfp-xd").max_gbps == 3200  # 16 lanes × 200G
