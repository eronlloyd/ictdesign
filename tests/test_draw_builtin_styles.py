"""Built-in style files and what they need: style-name patterns, a replace merge, the
grayscale color filter, and the migration of the Revit look and the IFC colors into style
files with the output unchanged (step 9 of the style engine)."""

import pytest

from ictdesign.draw import Drawing, Material, Meta, Polyline, Rect, Style, Text, to_svg
from ictdesign.draw.styles import (
    StyleFileError,
    StyleSheet,
    apply_style,
    builtin_style,
    builtin_styles,
    dumps_style,
    gray,
    loads_style,
)
from ictdesign.ifc.model import STYLES
from ictdesign.pathways import detail
from ictdesign.pathways.routing import fill_plan, route_cables

from .test_pathways_detail import room
from .test_pathways_routing import hall, trunks


def _plan() -> Drawing:
    return Drawing(styles={"rail-steel": Style(fill="#aaaaaa", stroke="#333333", width=4.0,
                                               opacity=0.6),
                           "rail-edge-steel": Style(stroke="#aaaaaa", width=25.0),
                           "rail-ink": Style(stroke="#333333", width=25.0),
                           "label": Style(color="#111111")})  # fmt: skip


def test_every_builtin_style_reads_and_writes_back():
    assert set(builtin_styles()) >= {"phases", "tray-fill", "colorblind", "monochrome", "revit",
                                     "ifc"}  # fmt: skip
    for name in builtin_styles():
        sheet = builtin_style(name)
        assert sheet.source == "ictdesign.dev" and sheet.description
        assert loads_style(dumps_style(sheet)) == sheet


# --- patterns and merging ----------------------------------------------------------------------


def test_a_pattern_restyles_every_style_it_matches_and_exact_names_win():
    sheet = StyleSheet("x", {"rail-ink": Style(stroke="#ff0000"), "rail-*": Style(fill="#ffffff")})
    out = apply_style(_plan(), sheet).styles
    assert out["rail-steel"].fill == "#ffffff" and out["rail-steel"].opacity == 0.6  # over
    assert out["rail-edge-steel"].fill == "#ffffff"
    assert out["rail-ink"] == Style(stroke="#ff0000", width=25.0)  # its exact entry, laid over
    assert out["label"] == Style(color="#111111")
    assert "rail-*" not in out


def test_a_style_takes_the_first_pattern_that_matches():
    sheet = StyleSheet("x", {"rail-edge-*": Style(stroke="#00ff00"), "rail-*": Style(fill="#fff")})
    out = apply_style(_plan(), sheet).styles
    assert out["rail-edge-steel"].stroke == "#00ff00" and out["rail-edge-steel"].fill is None
    assert out["rail-steel"].fill == "#fff"


def test_replace_puts_the_sheets_style_in_place_of_the_drawings():
    sheet = StyleSheet("x", {"rail-*": Style(stroke="#000000")}, merge="replace")
    out = apply_style(_plan(), sheet).styles
    assert out["rail-steel"] == Style(stroke="#000000")
    assert loads_style(dumps_style(sheet)).merge == "replace"
    with pytest.raises(StyleFileError, match="merge is over or replace"):
        StyleSheet("x", merge="under")


# --- grayscale ---------------------------------------------------------------------------------


def test_monochrome_grays_styles_symbols_and_the_parts_own_colors():
    from ictdesign.draw.symbols import SimpleLine

    d = Drawing(styles={"tray": Style(symbol=(SimpleLine("#c53030", 2.0),)),
                        "tag": Style(color="#2b6cb0", halo="#fefcbf")})  # fmt: skip
    d.add(
        Polyline(((0, 0), (10, 0)), style="tray", meta=Meta.of("T1", "tray", note="#c53030")),
        Rect(0, 0, 5, 5, fill="#00b8c7", stroke="#000"),
        Text(0, 0, "#1", 2.0, style="tag"),
    )
    out = apply_style(d, builtin_style("monochrome"))
    assert out.styles["tray"].symbol[0].stroke == gray("#c53030") == "#505050"
    assert (out.styles["tag"].color, out.styles["tag"].halo) == (gray("#2b6cb0"), gray("#fefcbf"))
    line, rect, text = out.items
    assert rect.fill == "#929292" and rect.stroke == "#000000"
    assert dict(line.meta.data)["note"] == "#c53030" and text.text == "#1"  # data, not color
    svg = to_svg(out)
    assert "#c53030" not in svg.replace('data-note="#c53030"', "")


def test_an_unknown_color_filter_is_refused():
    with pytest.raises(StyleFileError, match="grayscale"):
        StyleSheet("x", colors="sepia")
    with pytest.raises(StyleFileError, match="unknown key 'tint'"):
        loads_style('[style]\nname = "x"\ntint = "red"\n')


# --- built-ins on real drawings ----------------------------------------------------------------


def test_colorblind_recolors_the_fill_plans_statuses():
    lay = hall()
    d = fill_plan(lay, route_cables(lay, trunks(lay)))
    out = apply_style(d, builtin_style("colorblind"))
    assert out.styles["fill-ok"].fill == "#0072b2" and out.styles["fill-ok"].opacity == 0.35
    assert out.styles["fill-over"].dash is True
    assert out.styles["fill-over-tag"].fill == "#ffffff"
    assert "#2e7d32" not in to_svg(out)


def test_tray_fill_shades_tagged_trays_by_fill():
    d = Drawing(stroke=0.5)
    for i, fill in enumerate((22, 44, 61)):
        d.add(Polyline(((0, i * 10), (50, i * 10)), meta=Meta.of(f"T{i}", "tray", fill_pct=fill)))
    out = apply_style(d, builtin_style("tray-fill"))
    looks = [out.style(it) for it in out.items]
    assert [s.stroke for s in looks] == ["#2f855a", "#d69e2e", "#c53030"]
    assert looks[0].width == 2.0 and looks[2].pattern == (3.0, 1.0)  # in lines of 0.5


# --- the migrations ----------------------------------------------------------------------------


def test_the_revit_look_comes_from_its_style_file():
    lay = room()
    d = detail.pathway_plan(lay, look="revit")
    line = Style(fill="#ffffff", stroke=detail.REVIT_LINE, width=detail.REVIT_WIDTH,
                 layer="pathways/carriers")  # fmt: skip
    rails = [n for n in d.styles if n.startswith("rail-") and n not in ("rail-ink",)
             and not n.startswith("rail-edge-")]  # fmt: skip
    assert rails and all(d.styles[n] == line for n in rails)
    assert all(d.styles[n].fill is None for n in d.styles if n.startswith("rail-edge-"))
    assert d.styles["waterfall-edge"].stroke == detail.INK  # not a waterfall-* style
    assert d.styles["riser-key"].width == 12.0  # the legend swatch keeps its look
    assert d.styles["tray-open"].opacity is None


def test_the_ifc_colors_come_from_their_style_file():
    sheet = builtin_style("ifc")
    assert len(STYLES) == len(sheet.styles) == 24
    assert STYLES["space"] == (0.82, 0.86, 0.9, 0.85)
    assert sheet.styles["fiber"].material == Material((0.0, 0.72, 0.78))


def test_a_material_color_can_be_red_green_and_blue():
    assert Material([0.5, 0.25, 1]).rgb() == (0.5, 0.25, 1.0)
    with pytest.raises(Exception, match="red, green and blue"):
        Material((0.5, 2.0, 0.1))
    with pytest.raises(Exception, match="red, green and blue"):
        Material((0.5, 0.1))
