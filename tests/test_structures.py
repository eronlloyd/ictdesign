"""Outside plant structures and poles (pathways.structures, #670 phase 0)."""

import pytest

from ictdesign.pathways.structures import (
    KINDS,
    Pole,
    Structure,
    StructureError,
    check,
    pole_material,
    rating,
    ratings,
    schedule,
    schedule_csv,
    setting,
    setting_depth,
    settings,
    structure_type,
    structure_types,
)
from ictdesign.spaces.site import Site
from ictdesign.units import ft_to_m, in_to_mm


def test_every_type_has_a_known_kind_and_rating():
    for t in structure_types():
        assert t.kind in KINDS
        if t.kind == "pedestal":
            assert t.rating == ""
        else:
            rating(t.rating)


def test_manhole_is_another_name_for_a_maintenance_hole():
    assert structure_types("manhole") == structure_types("maintenance-hole")
    with pytest.raises(StructureError, match="Unknown structure kind"):
        structure_types("vault")


def test_catalog_inches_convert_to_mm():
    t = structure_type("handhole-17x30x24-t15")
    assert (t.inside_length_mm, t.inside_width_mm, t.inside_depth_mm) == (
        in_to_mm(30), in_to_mm(17), in_to_mm(24))  # fmt: skip


def test_ratings_rank_lightest_first_and_settings_name_one():
    ranks = [r.rank for r in ratings()]
    assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks)
    for s in settings():
        rating(s.min_rating)
    assert rating("tier-15").design_load_n == pytest.approx(66723, rel=1e-4)  # 15,000 lbf


def test_unknown_names_are_refused():
    with pytest.raises(StructureError, match="Unknown structure type"):
        Structure("X", 0, 0, "nope")
    with pytest.raises(StructureError, match="Unknown setting"):
        Structure("X", 0, 0, "handhole-13x24x18-t8", setting="moon")
    with pytest.raises(StructureError, match="Unknown load rating"):
        rating("tier-99")
    with pytest.raises(StructureError, match="Unknown pole material"):
        pole_material("bamboo")
    with pytest.raises(StructureError, match="setting depth"):
        setting_depth("deep")


@pytest.mark.parametrize(
    ("type_", "where", "ok"),
    [
        ("handhole-13x24x18-t8", "landscape", True),
        ("handhole-13x24x18-t8", "sidewalk", True),
        ("handhole-13x24x18-t8", "driveway", False),
        ("handhole-17x30x24-t15", "driveway", True),
        ("handhole-17x30x24-t15", "off-roadway", False),
        ("handhole-30x48x36-t22", "off-roadway", True),
        ("handhole-30x48x36-t22", "roadway", False),
        ("mh-4x6x7-h20", "roadway", True),
    ],
)
def test_cover_rating_against_setting(type_, where, ok):
    site = Site("S", structures=[Structure("A", 0, 0, type_, setting=where)])
    found = check(site)
    assert (found == []) is ok
    if not ok:
        assert found[0].kind == "rating" and found[0].refs == ("A",)
        assert found[0].source == setting(where).source


def test_a_pedestal_has_no_rating_to_check():
    site = Site("S", structures=[Structure("PED-1", 0, 0, "pedestal-10x10x36", setting="roadway")])
    assert not site.structures[0].below_grade
    assert check(site) == []


def test_pole_depth_by_rule_by_hand():
    # 45 ft: 4.5 ft + 2 ft = 6.5 ft = 1.9812 m set, 38.5 ft = 11.7348 m above grade
    p = Pole("P-1", 0, 0, length_m=ft_to_m(45), pole_class="3", grade_mm=1500)
    assert p.setting_depth_m == pytest.approx(1.9812)
    assert p.height_m == pytest.approx(11.7348)
    assert p.top_mm == pytest.approx(1500 + 11734.8)


def test_pole_set_shallow_is_a_warning():
    site = Site("S", poles=[Pole("P-1", 0, 0, length_m=ft_to_m(40), depth_m=1.5)])
    [p] = check(site)
    assert (p.kind, p.severity, p.refs) == ("setting-depth", "warning", ("P-1",))
    deep = Site("S", poles=[Pole("P-2", 0, 0, length_m=ft_to_m(40), depth_m=2.0)])
    assert check(deep) == []


def test_pole_class_and_length_are_checked():
    with pytest.raises(StructureError, match="class is one of"):
        Pole("P", 0, 0, length_m=12, pole_class="11")
    Pole("P", 0, 0, length_m=12, pole_class="SC-7", material="steel")  # a maker's class
    with pytest.raises(StructureError, match="more than 0"):
        Pole("P", 0, 0, length_m=0)
    with pytest.raises(StructureError, match="nothing above grade"):
        Pole("P", 0, 0, length_m=2, depth_m=2)


def test_outline_turns_counter_clockwise_on_the_page():
    s = Structure("HH", 1000, 1000, "pull-box-12x12x12-t8")
    assert s.outline()[0] == pytest.approx((1000 - 152.4, 1000 - 152.4))
    turned = Structure("HH", 0, 0, "handhole-24x36x24-t15", rotation_deg=90)
    xs = [x for x, _ in turned.outline()]
    ys = [y for _, y in turned.outline()]
    # the 36 in length now runs north-south
    assert max(ys) - min(ys) == pytest.approx(in_to_mm(36))
    assert max(xs) - min(xs) == pytest.approx(in_to_mm(24))


def test_schedule_lists_structures_then_poles():
    site = Site("S", structures=[Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway")],
                poles=[Pole("P-1", 0, 0, length_m=ft_to_m(40))])  # fmt: skip
    rows = schedule(site)
    assert [r[0] for r in rows] == ["MH-1", "P-1"]
    assert rows[1][2] == "Wood, 40 ft class 4"
    text = schedule_csv(site)
    assert text.splitlines()[0].startswith("Id,Tag,Kind,Type")
    assert [r.split(",")[0] for r in text.splitlines()[1:]] == ["structure:MH-1", "pole:P-1"]
    assert len(text.splitlines()) == 3
