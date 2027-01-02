"""``draw.layers``: layers of your own, for a drawing or a sheet set, from code or a file."""

import io

import pytest

from ictdesign.draw import Circle, Component, Drawing, Group, Layer, Rect, Style, Text, Use
from ictdesign.draw.drawing import LayerError
from ictdesign.draw.graphics import read_graphic
from ictdesign.draw.layers import (
    LayerRow,
    LayerTable,
    LayerTableError,
    layer_names,
    loads_layers,
    read_layers,
)
from ictdesign.draw.pens import PenTable
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.draw.svg import to_svg

BRACKET = '<svg viewBox="0 0 30 10"><path fill="#555555" d="M0 0H30V10H20V3H0Z"/></svg>'


def plan() -> Drawing:
    jack = Component("jack", (Circle(0, 0, 1, layer="cabling/fiber"),))
    return Drawing(
        layers={"spaces": Layer(8), "cabling": Layer(3, label="Cabling")},
        styles={"rack": Style(stroke="#000000", layer="equipment")},
    ).add(
        Text(4, 4, "R1", 2, layer="labels"),
        Rect(0, 0, 9, 9, style="rack"),
        Group((Rect(0, 0, 2, 2), Rect(1, 1, 2, 2, layer="cabling/copper")), layer="cabling"),
        Use(jack, layer="cabling"),
        Rect(0, 0, 50, 50, layer="spaces"),
    )


def table(*rows: LayerRow) -> LayerTable:
    return LayerTable(rows)


def test_a_table_moves_everything_on_a_layer_and_leaves_the_drawing_alone():
    d = plan()
    before = layer_names(d)
    out = table(LayerRow("T-CABL", takes=("cabling",)), LayerRow("T-EQPM", ("equipment",))).apply(d)
    assert before == layer_names(d) == ["spaces", "cabling", "cabling/copper", "equipment",
                                        "labels"]  # fmt: skip
    assert layer_names(out) == ["spaces", "T-CABL", "T-CABL/copper", "T-EQPM", "labels"]
    assert {layer for _, _, layer in out.walk()} == {
        "spaces", "T-CABL", "T-CABL/copper", "T-CABL/fiber", "T-EQPM", "labels"}  # fmt: skip
    assert out.layer("T-CABL") == Layer(3)  # its color kept; its name is the new one
    assert out.bounds() == d.bounds()


def test_the_nearest_layer_taken_wins_and_several_can_share_one():
    t = table(LayerRow("T-CABL", ("cabling",)), LayerRow("T-GLAS", ("cabling/fiber", "osp")))
    assert [t.layer_for(n) for n in ("cabling/fiber/om4", "cabling/copper", "osp", "cablings")] == [
        "T-GLAS/om4", "T-CABL/copper", "T-GLAS", "cablings"]  # fmt: skip


def test_rows_set_how_a_layer_starts_and_where_it_lies():
    t = table(LayerRow("spaces", above="cabling", visible=False, label="Rooms"),
              LayerRow("labels", below="spaces", printable=False, locked=True, color=2),
              LayerRow("equipment", above="nowhere"))  # fmt: skip
    out = t.apply(plan())
    assert layer_names(out) == ["cabling", "cabling/copper", "labels", "spaces", "equipment"]
    assert out.layer("spaces") == Layer(8, label="Rooms", visible=False)
    assert out.layer("labels") == Layer(2, printable=False, locked=True)
    assert 'inkscape:label="Rooms"' in to_svg(out)


def test_an_empty_table_changes_nothing():
    d = plan()
    assert to_svg(table().apply(d)) == to_svg(d)


def test_sublayers_are_placed_among_themselves():
    d = Drawing().add(*(Rect(0, 0, 1, 1, layer=f"static/{n}") for n in ("a", "b", "c")))
    out = table(LayerRow("static/a", above="static/c")).apply(d)
    assert layer_names(out) == ["static", "static/b", "static/c", "static/a"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("[[layer]]\nname = 'a'\ntakes = ['b']\n[[layer]]\nname = 'c'\ntakes = ['b']", "two rows"),
        ("[[layer]]\nname = 'a'\n[[layer]]\nname = 'a'", "has two rows"),
        ("[[layer]]\nname = 'a'\nabove = 'b'\nbelow = 'c'", "not both"),
        ("[[layer]]\nname = 'a/b'\nabove = 'c'", "same parent"),
        ("[[layer]]\nname = 'a'\ncolor = 300", "1 to 255"),
        ("[[layer]]\nname = 'a'\ncolor = true", "color can't be True"),
        ("[[layer]]\nname = 'a'\nlinetype = 'wavy'", "no line type"),
        ("[[layer]]\nname = 'a'\nhidden = true", "no setting hidden"),
        ("[[layer]]\nname = 'a*'", "CAD programs refuse"),
        ("[[layer]]\nname = '0'", "on no layer"),
        ("[[layer]]\ncolor = 1", "Layer 1 has no name"),
        ("layer = 3", r"list of \[\[layer\]\]"),
        ("[[layer", "Not TOML"),
    ],
)
def test_a_wrong_file_says_why(text, said):
    with pytest.raises(LayerTableError, match=said):
        loads_layers(text)


# --- static graphics and sheets ------------------------------------------------------------------


def graphic(id: str, layer: str) -> Drawing:
    return read_graphic(BRACKET, id, license="CC0-1.0", layer=layer)


def test_static_graphics_are_grouped_on_layers_that_switch_together():
    photo, detail = graphic("p1", "static/photos"), graphic("d1", "static/details")
    views = [View(photo, (60, 60, 200, 100)), View(detail, (60, 200, 200, 100))]
    ss = SheetSet(Project("Example"), [Sheet("T-501", "Details", views)], cover=False,
                  index_number="", pens=PenTable.standard())  # fmt: skip
    (page,) = ss.pages()
    assert layer_names(page)[-3:] == ["static", "static/photos", "static/details"]
    assert page.layer("static").label == "Static graphics"
    assert ss.check() == []
    with pytest.raises(LayerError):
        graphic("p1", "a*b")


def test_a_graphic_on_any_layer_is_still_artwork():
    line = '<path fill="none" stroke="#000" stroke-width=".01" d="M0 0H9"/>'
    thin = f'<svg viewBox="0 0 9 9">{line}</svg>'
    d = read_graphic(thin, "d1", license="CC0-1.0", layer="equipment")
    ss = SheetSet(Project("Example"), [Sheet("T-501", "Details", [View(d, (60, 60, 200, 100))])],
                  cover=False, index_number="", pens=PenTable.standard())  # fmt: skip
    assert ss.check() == []  # its thin line is its maker's: no pen, and no finding


def test_a_set_takes_its_layers_from_a_file(tmp_path):
    file = tmp_path / "layers.toml"
    file.write_text("""
[[layer]]
name = "T-FRAME"
takes = ["frame"]

[[layer]]
name = "G-PHOT"
takes = ["static/photos"]
printable = false
""")
    views = [View(graphic("p1", "static/photos"), (60, 60, 200, 100), title="Bracket")]
    plain = SheetSet(Project("Example"), [Sheet("T-501", "Details", views)], cover=False,
                     index_number="")  # fmt: skip
    ours = SheetSet(Project("Example"), [Sheet("T-501", "Details", views)], cover=False,
                    index_number="", layers=file)  # fmt: skip
    (page,) = ours.pages()
    assert ours.layers == read_layers(file)
    assert {"T-FRAME", "G-PHOT"} < set(layer_names(page))
    assert not {"frame", "static/photos", "static"} & set(layer_names(page))
    assert page.layer("T-FRAME").locked and not page.layer("G-PHOT").printable
    assert ours.check(ours.pages()) == plain.check()  # the checks still know the title block

    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    root = pypdf.PdfReader(io.BytesIO(ours.pdf())).trailer["/Root"]
    named = {g.get_object()["/Name"] for g in root["/OCProperties"]["/OCGs"]}
    assert {"T-FRAME", "G-PHOT"} < named


def test_custom_layers_reach_cad():
    ezdxf = pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf

    out = table(LayerRow("T-CABL", ("cabling",), color=5, visible=False)).apply(plan())
    doc = ezdxf.read(io.StringIO(to_dxf(out).decode()))
    assert doc.layers.get("T-CABL").color == 5 and doc.layers.get("T-CABL").is_off()
    assert "cabling" not in doc.layers
