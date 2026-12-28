"""Materials: one style file colors the 2D drawings, the model view and the IFC writer's
surface styles (step 8 of the style engine)."""

from dataclasses import replace

import pytest

from ictdesign.draw import Material, Style, to_svg
from ictdesign.draw.store import dumps, loads
from ictdesign.draw.styles import (
    Categorized,
    Rule,
    RuleBased,
    Single,
    StyleFileError,
    StyleSheet,
    builtin_style,
    dumps_style,
    loads_style,
    material_of,
)
from ictdesign.errors import ICTDesignError
from ictdesign.ifc import view
from ictdesign.ifc.model import STYLES, element_record, ifc_model, surface

from .ifc_room import needs_ifc, room

ORANGE = Material("#ff8000", 0.25, "#000000")


def _room(**status):
    lay, plant = room()
    lay.racks[:] = [replace(p, status=status.get(p.rack.name, p.status)) for p in lay.racks]
    return lay, plant


# --- the material itself -----------------------------------------------------------------------


def test_a_material_checks_its_color_and_transparency():
    assert Material().rgb() == (0.6, 0.6, 0.6)
    assert Material("#fff").rgb() == (1.0, 1.0, 1.0)
    with pytest.raises(ICTDesignError, match="transparency"):
        Material(transparency=1.5)
    with pytest.raises(ICTDesignError, match="hex"):
        Material("orange")


def test_a_style_file_reads_and_writes_a_material():
    text = """
[style]
name = "Mine"
[styles.rack]
stroke = "#333333"
material = { color = "#ff8000", transparency = 0.25, edges = "#000000" }
"""
    sheet = loads_style(text)
    assert sheet.styles["rack"].material == ORANGE
    assert loads_style(dumps_style(sheet)) == sheet
    assert "material = { color = " in dumps_style(sheet)


def test_a_style_file_names_a_bad_material():
    with pytest.raises(StyleFileError, match=r"\[styles.rack\].material"):
        loads_style('[style]\nname = "x"\n[styles.rack]\nmaterial = { color = "red" }\n')
    with pytest.raises(StyleFileError, match="unknown key 'shine'"):
        loads_style('[style]\nname = "x"\n[styles.rack]\nmaterial = { shine = 1 }\n')
    with pytest.raises(StyleFileError, match="material is a table"):
        loads_style('[style]\nname = "x"\n[styles.rack]\nmaterial = "#ff8000"\n')


def test_a_stored_drawing_keeps_its_materials():
    from ictdesign.draw import Drawing, Rect

    d = Drawing(styles={"rack": Style(stroke="#333333", material=ORANGE)})
    d.add(Rect(0, 0, 10, 10, style="rack"))
    assert loads(dumps(d)).drawing.styles["rack"].material == ORANGE


def test_a_style_over_another_keeps_or_takes_the_material():
    assert Style(stroke="#111111").over(Style(material=ORANGE)).material == ORANGE
    assert Style(material=Material()).over(Style(material=ORANGE)).material == Material()


# --- which material a part gets ----------------------------------------------------------------


def test_the_first_renderer_with_a_material_wins_then_the_kinds_style():
    gray, red = Material("#888888"), Material("#cc0000")
    renderers = (
        Single("plain", Style(stroke="#000000")),  # no material: passed over
        RuleBased("hot", (Rule("hot", "red", "temp > 30"),)),
        Categorized("site", "site", (Rule("B", Style(material=ORANGE)),)),
    )
    sheet = StyleSheet("x", {"rack": Style(material=gray), "red": Style(material=red)}, renderers)
    assert material_of(sheet, {"kind": "rack"}) == gray
    assert material_of(sheet, {"kind": "rack", "temp": "35"}) == red
    assert material_of(sheet, {"kind": "rack", "temp": "35", "site": "B"}) == red
    assert material_of(sheet, {"kind": "rack", "site": "B"}) == ORANGE
    assert material_of(sheet, {"kind": "tray"}) is None


def test_an_otherwise_rule_gives_its_material_only_when_no_rule_holds():
    sheet = StyleSheet("x", renderers=(RuleBased("r", (
        Rule("a", Style(material=ORANGE), "kind = 'rack'"),
        Rule("else", Style(material=Material("#00ff00")), otherwise=True),
    ), applies="kind <> 'space'"),))  # fmt: skip
    assert material_of(sheet, {"kind": "rack"}) == ORANGE
    assert material_of(sheet, {"kind": "tray"}).color == "#00ff00"
    assert material_of(sheet, {"kind": "space"}) is None


def test_an_element_record_carries_its_kind_class_and_phase():
    m = ifc_model(*_room(A01="active", A03="deprecated"))
    types = {t.key: t for t in m.types}
    racks = {e.name: element_record(e, types) for e in m.elements if e.ifc_class == "IfcFurniture"}
    assert {n: r["phase"] for n, r in racks.items()} == {"A01": "existing", "A02": "new",
                                                         "A03": "demolish"}  # fmt: skip
    assert racks["A01"]["kind"] == "cabinet" and racks["A01"]["ifc_class"] == "IfcFurniture"


def test_surface_falls_back_to_the_librarys_colors():
    assert surface({"kind": "conduit"}) == STYLES["conduit"]
    assert surface({"kind": "conduit"}, StyleSheet("empty")) == STYLES["conduit"]
    assert surface({"kind": "nothing"}) == (0.6, 0.6, 0.6, 0.0)


# --- the model view ----------------------------------------------------------------------------


def test_a_sheet_without_materials_leaves_the_model_view_as_it_was():
    m = ifc_model(*room())
    plain = to_svg(view.model_view(m))
    assert (
        to_svg(view.model_view(m, style=StyleSheet("none", {"rack": Style(stroke="#f00")})))
        == plain
    )


def test_a_material_colors_the_model_view_with_its_edges_and_transparency():
    m = ifc_model(*room())
    sheet = StyleSheet("x", {"telecom-carrier": Style(material=ORANGE)})
    d = view.model_view(m, style=sheet)
    svg = to_svg(d)
    assert d.styles["see-through-25"].opacity == 0.75
    faces = [it for it in d.items if getattr(it, "style", "") == "see-through-25"]
    assert faces and all(f.stroke in ("#000000", None) for f in faces)  # cut in two: no seam
    rgb = [tuple(int(f.fill[i : i + 2], 16) for i in (1, 3, 5)) for f in faces]
    assert all(r > g > b == 0 for r, g, b in rgb)  # orange, shaded
    assert svg.count("#000000") > 10


def test_the_phase_style_grays_existing_racks_and_sees_through_removed_ones():
    m = ifc_model(*_room(A01="active", A03="deprecated"))
    d = view.model_view(m, style=builtin_style("phases"))
    assert "see-through-60" in d.styles
    edges = {it.stroke for it in d.items if getattr(it, "style", "") == "see-through-60"}
    assert "#52514e" in edges
    assert any(getattr(it, "stroke", "") == "#8c8a84" for it in d.items)  # existing edges


# --- the IFC writer ----------------------------------------------------------------------------


def _surface_styles(f):
    out = {}
    for s in f.by_type("IfcSurfaceStyle"):
        shading = s.Styles[0]
        c = shading.SurfaceColour
        out[s.Name] = (round(c.Red, 3), round(c.Green, 3), round(c.Blue, 3),
                       shading.Transparency)  # fmt: skip
    return out


@needs_ifc
def test_the_writer_is_unchanged_without_a_sheet_and_colors_with_one():
    from ictdesign.ifc.write import model_to_ifc, to_ifc

    lay, plant = room()
    plain = to_ifc(lay, plant, issued="2026-12-14").to_string()
    none = to_ifc(lay, plant, issued="2026-12-14", style=StyleSheet("none")).to_string()
    assert none == plain
    sheet = StyleSheet("x", {"cabinet": Style(material=ORANGE)})
    styled = _surface_styles(model_to_ifc(ifc_model(lay, plant), issued="2026-12-14",
                                          style=sheet))  # fmt: skip
    assert styled["cabinet"] == (1.0, 0.502, 0.0, 0.25)
    assert styled["conduit"] == STYLES["conduit"][:3] + (None,)


@needs_ifc
def test_a_style_colored_two_ways_gets_two_surface_styles():
    from ictdesign.ifc.write import to_ifc

    lay, plant = _room(A01="active", A03="deprecated")
    styles = _surface_styles(to_ifc(lay, plant, issued="2026-12-14",
                                    style=builtin_style("phases")))  # fmt: skip
    cabinets = {n: v for n, v in styles.items() if n.startswith("cabinet")}
    assert sorted(cabinets) == ["cabinet", "cabinet 2", "cabinet 3"]
    assert (0.549, 0.541, 0.518, 0.6) in cabinets.values()  # removed: see-through
