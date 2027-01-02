"""Label rules read from a QGIS style file, and what it says didn't carry over."""

from xml.sax.saxutils import quoteattr

import pytest

from ictdesign.draw import Drawing, Meta, Rect, Style
from ictdesign.draw.label_rules import place
from ictdesign.draw.qgis import QgisError, expression, read_qml
from ictdesign.draw.styles import StyleSheet, dumps_style, loads_style


def settings(text="name", *, isexpr=1, look="", inside="", placement="", rendering="", more=""):
    return f"""<settings calloutType="simple">
      <text-style fieldName={quoteattr(text)} isExpression="{isexpr}" {look}>{inside}</text-style>
      <text-format decimals="3" formatNumbers="0"/>
      <placement {placement or 'placement="2"'}/>
      <rendering drawLabels="1" {rendering}/>{more}</settings>"""


def simple(*args, **kw):
    return (f'<!DOCTYPE qgis PUBLIC "http://mrcc.com/qgis.dtd" "SYSTEM">\n<qgis version="3.34">'
            f'<labeling type="simple">{settings(*args, **kw)}</labeling></qgis>')  # fmt: skip


def rule(filter="", *, name="", body=None, active="", scales="", children=""):
    return (f"<rule filter={quoteattr(filter)} description={quoteattr(name)} {active} {scales}>"
            f"{settings() if body is None else body}{children}</rule>")  # fmt: skip


def ruled(*rules):
    return ('<qgis version="3.34"><labeling type="rule-based"><rules key="r">'
            f"{''.join(rules)}</rules></labeling></qgis>")  # fmt: skip


@pytest.mark.parametrize(("qgis", "ours"), [
    ('"diameter" > 100 AND "use" IS NOT NULL', "diameter > 100 and use is not null"),
    ("\"fill %\" || '\\n' || 'it''s'", "\"fill %\" || '\n' || 'it''s'"),
    ("concat(name, ' ', size)", "coalesce(name, '') || ' ' || coalesce(size, '')"),
    ("upper(concat(a, b))", "upper((coalesce(a, '') || coalesce(b, '')))"),
    ("CASE WHEN a = 1 THEN 'x' WHEN a IN (2, 3) THEN 'y' END",
     "if(a = 1, 'x', if(a in (2, 3), 'y', null))"),
    ("round(\"len\" / 1000, 1) -- in meters", "round(len / 1000, 1)"),
    ("@map_scale < 500", "$scale < 500"),
    ("to_real(a) * (b + 2)", "to_number(a) * (b + 2)"),
])  # fmt: skip
def test_an_expression_is_written_in_the_librarys_terms(qgis, ours):
    assert expression(qgis) == ours


@pytest.mark.parametrize("text", [
    "$length / 1000", "regexp_replace(name, 'a', 'b')", "name LIKE 'A%'", "(a", "a)", "a ^ 2",
    "CASE WHEN a THEN b", "concat(a", "CASE END", "", "(" * 5000,
])  # fmt: skip
def test_an_expression_that_cant_be_written_says_so(text):
    with pytest.raises(QgisError):
        expression(text)


def test_a_field_gets_the_librarys_name():
    assert expression('"DIA" > 50', {"DIA": "width_mm"}) == "width_mm > 50"
    found = read_qml(simple("DIA mm", isexpr=0), rename={"DIA mm": "width_mm"})
    assert found.rules[0].text == "width_mm"
    assert read_qml(simple("DIA mm", isexpr=0)).rules[0].text == '"DIA mm"'


def test_the_look_of_a_simple_label():
    inside = """<text-buffer bufferDraw="1" bufferSize="0.5" bufferSizeUnits="MM"
        bufferColor="250,250,250,255,rgb:0.98,0.98,0.98,1"/>
      <background shapeDraw="1" shapeType="0" shapeRadiiX="1" shapeFillColor="255,255,200,255"
        shapeBorderColor="0,0,0,255" shapeBorderWidth="0.2" shapeBorderWidthUnit="MM"/>
      <shadow shadowDraw="1"/>"""
    found = read_qml(simple(
        look='fontSize="10" fontSizeUnit="Point" textColor="200,30,30,255" fontFamily="Arial"',
        inside=inside,
        placement='placement="1" priority="8" repeatDistance="20" repeatDistanceUnits="MM"',
        more='<callout type="simple"><Option type="Map"><Option name="enabled" value="1"/>'
             "</Option></callout>"), scale=100)  # fmt: skip
    (r,) = found.rules
    assert r.size == pytest.approx(352.778, abs=0.001)
    assert isinstance(r.style, Style)
    assert r.style.background is not None
    assert (r.style.color, r.style.halo, r.style.halo_width) == ("#c81e1e", "#fafafa", 50)
    assert (r.style.background.shape, r.style.background.width) == ("round", 20)
    assert (r.place, r.priority, r.repeat, r.callout) == ("inside", 8, 2000, True)
    assert found.notes == ("labels: the font, Arial", "labels: the shadow")


def test_sizes_on_paper_need_a_scale():
    found = read_qml(simple(look='fontSize="10" fontSizeUnit="Point"'))
    assert found.rules[0].size is None
    assert "give the scale" in found.notes[0]
    found = read_qml(simple(look='fontSize="0.2" fontSizeUnit="MapUnit"'))  # meters on the ground
    assert (found.rules[0].size, found.notes) == (200, ())
    with pytest.raises(QgisError, match="scale is over 0"):
        read_qml(simple(), scale=0)


def test_settings_from_data():
    def prop(name, said):
        return (f'<Option name="{name}" type="Map"><Option name="active" value="true"/>'
                f'<Option name="expression" value={quoteattr(said)}/></Option>')  # fmt: skip

    props = (prop("Size", "8 + cables / 50") + prop("Show", "cables > 0") + prop("Bold", "true")
             + prop("Color", "if(fill > 40, '255,0,0,255', '#000000')"))  # fmt: skip
    found = read_qml(simple(look='fontSizeUnit="MM"', more=(
        '<dd_properties><Option type="Map"><Option name="properties" type="Map">'
        f"{props}</Option></Option></dd_properties>")), scale=50)  # fmt: skip
    (r,) = found.rules
    assert r.size == "(8 + cables / 50) * 50"
    assert r.when == "cables > 0"
    assert r.color == "if(fill > 40, '#ff0000', '#000000')"
    assert found.notes == ("labels: Bold from data",)


def test_nested_rules_else_and_scales():
    found = read_qml(ruled(
        rule("kind = 'tray'", name="Trays", children=rule("fill > 40", name="Full")),
        rule("ELSE", name="Rest", scales='scalemindenom="50" scalemaxdenom="200"'),
        rule("x = 1", name="Old", active='active="0"')))  # fmt: skip
    assert [(r.name, r.when) for r in found.rules] == [
        ("Trays", "kind = 'tray'"),
        ("Full", "kind = 'tray' and fill > 40"),
        ("Rest", "not coalesce(kind = 'tray', false) and "
                 "($scale is null or $scale >= 50 and $scale <= 200)"),
    ]  # fmt: skip
    assert found.notes == ("Old: turned off, so left out",)


def test_a_rule_that_cant_be_written_is_left_out_with_what_depends_on_it():
    found = read_qml(ruled(
        rule("$length > 5", name="Long", children=rule("a = 1", name="Under")),
        rule("ELSE", name="Rest"), rule("b = 1", name="Kept")))  # fmt: skip
    assert [r.name for r in found.rules] == ["Kept"]
    assert [n.split(":")[0] for n in found.notes] == ["Long", "Rest"]


def test_rules_with_one_name_are_told_apart():
    found = read_qml(ruled(rule("a = 1", name="Tray"), rule("a = 2", name="Tray")))
    assert [r.name for r in found.rules] == ["Tray", "Tray (2)"]


def test_the_rules_label_a_drawing_and_keep_in_a_style_file():
    d = Drawing((0, 0, 9000, 3000))
    for n, (wide, y) in enumerate(((50, 500), (150, 2000))):
        d.add(Rect(500, y, 8000, wide, meta=Meta.of(f"c{n}", "conduit", name=f"C-{n}", dia=wide)))
    rules = read_qml(ruled(
        rule("dia > 100", name="Big", body=settings("name || ' big'")), rule("ELSE", name="Rest"),
    )).rules  # fmt: skip
    placed = place(d, rules)[1]
    assert sorted(i.text for i in placed.items if hasattr(i, "text")) == ["C-0", "C-1 big"]
    sheet = StyleSheet("From QGIS", labels=rules)
    assert loads_style(dumps_style(sheet)) == sheet


@pytest.mark.parametrize(("text", "why"), [
    ("<svg/>", "not a QGIS style"), ("no", "not XML"),
    ('<!DOCTYPE qgis [<!ENTITY a "b">]><qgis/>', "entities"),
])  # fmt: skip
def test_a_file_that_isnt_a_style_is_refused(text, why):
    with pytest.raises(QgisError, match=why):
        read_qml(text)


def test_a_file_without_labels_says_so(tmp_path):
    path = tmp_path / "a.qml"
    path.write_text('<qgis labelsEnabled="0"/>')
    found = read_qml(path)
    assert found.rules == ()
    assert found.notes[0] == "the file has no labels"
    old = '<qgis><labeling type="other"/></qgis>'
    assert read_qml(old).notes == ("labels of the kind 'other' aren't read",)
