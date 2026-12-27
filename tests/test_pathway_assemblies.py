"""pathways.assemblies: each pathway piece as an assembly of parts, and the bill of materials."""

import pytest

from ictdesign.parts.assembly import explode, parent_key
from ictdesign.pathways.assemblies import (
    assembly_lines,
    assembly_type,
    bom,
    bom_drawing,
    bom_table,
    occurrences,
    part_types,
)
from ictdesign.pathways.components import components
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.units import in_to_mm


def _room(product="generic:ladder-12x4", raised=False):
    lay = Layout(Floor("TR", rect(0, 0, 8000, 6000), ceiling_mm=3000))
    kw = {"kind": "underfloor", "elevation_mm": 300} if raised else {"elevation_mm": 2400}
    lay.pathways += [
        Pathway("Main", ((500, 500), (7500, 500), (7500, 5500)), product=product, **kw),
        Pathway("Branch", ((3000, 500), (3000, 4000)), product=product, **kw),
    ]
    return lay


def _counts(lay, **kw):
    return {slug: q for q, _, slug, _, _ in bom(lay, **kw)}


def test_every_component_is_one_occurrence_under_its_key():
    lay = _room()
    parts = components(lay)
    occ = occurrences(lay, parts)
    assert [o.key for o in occ] == [c.key for c in parts]
    for o in occ:
        assert all(parent_key(p.key) == o.key for p in explode(o)[1:] if p.parent == o.key)


def test_ladder_counts_follow_the_data_rows():
    lay = _room()
    parts = components(lay)
    c = _counts(lay)
    segments = [p for p in parts if p.kind == "segment"]
    joints = sum(p.key.rsplit(":", 1)[-1] not in ("s1",) and ":s" in p.key for p in segments)
    arms = sum(len(p.arms) for p in parts if p.kind in ("bend", "tee", "cross"))
    supports = sum(p.kind == "support" for p in parts)
    assert c["generic:ladder-12x4-straight"] == len(segments)
    assert c["generic:ladder-12x4-bend-90"] == 1 and c["generic:ladder-12x4-tee"] == 1
    assert c["generic:splice-plate-kit"] == joints + arms
    assert c["generic:splice-bolt"] == 8 * (joints + arms)
    # A strut 127 mm (5 in) past the tray on each side.
    strut_m = (304.8 + 254) / 1000
    assert c["generic:strut-41x41-12ga-slotted"] == pytest.approx(strut_m * supports)
    assert c["generic:hold-down-clip"] == 2 * supports
    # Two rods a trapeze: the 600 mm drop to the tray, the 41.3 mm strut and 50 mm for the nut.
    assert c["generic:rod-3-8"] == pytest.approx(2 * 0.6913 * supports, abs=0.001 * supports)


def test_basket_turns_in_the_field_or_from_radius_kits():
    lay = _room("generic:basket-12x4")
    field, prefab = _counts(lay), _counts(lay, field_turns=())
    turns = 2  # the bend and the tee, 12 in wide
    assert field["generic:basket-12x4-straight"] == prefab["generic:basket-12x4-straight"] + turns
    assert field["generic:basket-field-bend-kit"] == 6 + 4
    assert prefab["generic:basket-radius-kit"] == turns
    assert "generic:basket-radius-kit" not in field
    tee = next(o for o in occurrences(lay) if o.type.kind == "tee")
    assert tee.type.slug == "generic:basket-12x4-tee-field"


@pytest.mark.parametrize(
    ("width_in", "kits"), [(2, 2), (4, 3), (8, 3), (12, 4), (24, 4), (30, 5), (32, 5), (36, 5)]
)
def test_a_wider_basket_takes_more_splice_kits(width_in, kits):
    # Cablofil installation instructions p. 8 and B-Line CA302006EN p. D-15: the larger.
    for on in ("section-joint", "fitting-arm", "connector"):
        lines = assembly_lines(on, "basket", in_to_mm(width_in))
        assert [(p.slug, n) for p, n in lines] == [("generic:basket-splice-kit", kits)]


def test_a_metric_basket_counts_as_the_inch_size_it_is_sold_as():
    assert assembly_lines("section-joint", "basket", 300) == assembly_lines(
        "section-joint", "basket", in_to_mm(12)
    )


@pytest.mark.parametrize(("turn", "at_12_in", "at_24_in"),
                         [("bend", 6, 11), ("tee", 4, 4), ("cross", 8, 8)])  # fmt: skip
def test_field_turns_are_counted_by_width_and_kind(turn, at_12_in, at_24_in):
    for width_in, clamps in ((12, at_12_in), (24, at_24_in)):
        lines = assembly_lines("field-turn", "basket", in_to_mm(width_in), turn)
        assert [n for _, n in lines] == [clamps]


def test_a_cross_takes_two_radius_kits():
    assert {t: assembly_lines("prefab-turn", "basket", turn=t)[0][1]
            for t in ("bend", "tee", "cross")} == {"bend": 1, "tee": 1, "cross": 2}  # fmt: skip


def test_the_bill_of_materials_uses_the_trays_own_width():
    narrow, wide = (_counts(_room(f"generic:basket-{w}x4")) for w in (12, 24))
    assert wide["generic:basket-field-bend-kit"] == 11 + 4
    assert narrow["generic:basket-field-bend-kit"] == 6 + 4


def test_ladder_made_in_the_field_on_request():
    c = _counts(_room(), field_turns=("ladder",))
    assert "generic:ladder-12x4-bend-90" not in c
    assert "generic:ladder-field-bend-kit" not in c  # ladder has no field-turn rows


def test_stands_under_a_raised_floor():
    lay = _room(raised=True)
    c = _counts(lay)
    supports = sum(p.kind == "support" for p in components(lay))
    assert c["generic:floor-stand"] == supports and c["generic:slab-anchor"] == 2 * supports
    assert not any(slug.startswith("generic:strut") for slug in c)


def test_vertical_bends_risers_jhooks_and_waterfalls():
    lay = _room("generic:basket-12x4")
    lay.pathways.append(Pathway("Low", ((3000, 4000), (3000, 5500)),
                                product="generic:basket-12x4", elevation_mm=1800))  # fmt: skip
    lay.pathways.append(Pathway("Hooks", ((500, 3000), (2500, 3000)), product="generic:jhook-2",
                                elevation_mm=2600))  # fmt: skip
    parts = components(lay)
    c = _counts(lay)
    assert c["generic:basket-12x4-vertical-outside-bend-90"] == 1
    assert c["generic:basket-12x4-vertical-inside-bend-90"] == 1
    hooks = sum(p.kind == "jhook" for p in parts)
    assert c["generic:jhook-2"] == hooks == c["generic:jhook-fastener"]
    riser = next(p for p in parts if p.kind == "riser")
    assert assembly_type(riser).lines[0].part.slug == "generic:basket-12x4-straight"


def test_lines_and_parts_come_from_the_data():
    assert set(part_types()) >= {"generic:splice-plate-kit", "generic:hold-down-clip"}
    assert assembly_lines("trapeze", "runway") == []  # runway has no hold-down clips
    assert [p.slug for p, _ in assembly_lines("trapeze", "ladder")] == ["generic:hold-down-clip"]
    assert assembly_lines("field-turn", "ladder") == []


def test_bom_table_and_drawing():
    lay = _room()
    t = bom_table(lay, title="TR bill of materials")
    lines = t.csv().splitlines()
    assert lines[0] == "Group,Qty,Unit,Part,Name"
    assert [ln.split(",")[0] for ln in lines[1:]] == sorted(
        [ln.split(",")[0] for ln in lines[1:]],
        key=["Pathway pieces", "Accessories", "Hardware"].index,
    )
    d = bom_drawing(lay)
    assert d.title == "Pathway bill of materials" and d.items
