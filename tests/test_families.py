"""Plan symbol families (draw.families, #419)."""

import pytest

from ictdesign.draw import DISCIPLINE_LAYERS, Drawing, Text, to_svg
from ictdesign.draw.families import (
    Family,
    FamilyError,
    FamilySymbol,
    families,
    family,
    legend_entries,
)


def test_every_symbol_is_on_its_disciplines_layer_and_draws():
    assert families() == ("av", "security")
    for name in families():
        f = family(name)
        assert len(f.slugs()) >= 12
        for slug in f.slugs():
            s = f.symbol(slug)
            assert s.layer in DISCIPLINE_LAYERS[name]
            assert s.draw(400.0), slug
            c = f.component(slug)
            assert c.name == f"{name}.{slug}" and c.title == s.name


def test_symbols_that_turn_carry_no_letters():
    for name, slug in [("security", "camera-fixed"), ("av", "camera"), ("av", "wall-speaker"),
                       ("security", "motion")]:  # fmt: skip
        assert not [it for it in family(name).symbol(slug).draw(400) if isinstance(it, Text)]


def test_place_writes_one_definition_and_a_use_each():
    sec = family("security")
    d = Drawing().add(*(sec.place("reader", (i * 1000, 0), tag=f"R{i}") for i in range(3)))
    svg = to_svg(d.fit(100))
    assert svg.count('id="c-security-reader"') == 1 and svg.count("<use") == 3
    assert [u.meta.id for u in d.items] == ["R0", "R1", "R2"]
    small = sec.place("reader", (0, 0), size=200)
    assert small.component.name == "security.reader@200"


def test_legend_lists_what_is_placed_once_in_family_order():
    av, sec = family("av"), family("security")
    d = Drawing().add(sec.place("motion", (0, 0)), av.place("display", (0, 0)),
                      sec.place("camera-fixed", (0, 0)), sec.place("motion", (9, 9)))  # fmt: skip
    assert [t for _, t in legend_entries(d)] == [
        "Flat panel display",
        "Camera, fixed",
        "Motion sensor",
    ]
    assert legend_entries(Drawing()) == []


def test_own_family_and_unknown_names():
    mine = Family(
        "mine", (FamilySymbol("x", "Thing", "equipment", lambda s: (Text(0, 0, "X", s),)),)
    )
    d = Drawing().add(mine.place("x", (0, 0)))
    assert legend_entries(d) == [] and [t for _, t in legend_entries(d, (mine,))] == ["Thing"]
    with pytest.raises(FamilyError, match="no symbol"):
        family("av").symbol("lamp")
    with pytest.raises(FamilyError, match="No symbol family"):
        family("hvac")
    with pytest.raises(FamilyError, match="twice"):
        Family("dup", mine.symbols * 2)


def test_general_sheet_lists_family_symbols():
    from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

    plan = Drawing().add(family("av").place("projector", (500, 500)))
    ss = SheetSet(Project("P"), [], cover=False, index_number="", general_number="T-002")
    ss.sheets.append(Sheet("T-101", "Plan", [View(plan, ss.split()[0], "1:50", "Plan", "1")]))
    assert "Projector" in [t for _, t in ss.symbols()]


def test_dxf_writes_blocks():
    pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf

    d = Drawing().add(family("security").place("keypad", (0, 0)))
    assert b"\nsecurity_keypad" in to_dxf(d)  # a block, named as CAD allows
