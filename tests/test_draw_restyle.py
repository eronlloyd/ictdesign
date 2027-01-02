"""A timeline that changes the look of its drawing, and the hashes of an animated file."""

import base64
import hashlib
import re
from xml.etree import ElementTree

import pytest

from ictdesign.draw import Circle, Component, Drawing, Group, Meta, Rect, Style, Use, svg_file
from ictdesign.draw.animate import Timeline, TimelineError
from ictdesign.draw.label_rules import LabelRule
from ictdesign.draw.styles import Rule, RuleBased, StyleSheet
from ictdesign.draw.svg import style_hashes, to_svg
from ictdesign.draw.transform import translate

RACK = Component("rack", (Rect(0, 0, 5, 5, style="tray"),))


def sheet(color, when="fill_pct > 40"):
    full = RuleBased("full", (Rule("yes", Style(fill=color), when),))
    return StyleSheet(color, renderers=(full,))


def shelf():
    return Drawing(view=(0, 0, 60, 30),
                   styles={"tray": Style(fill="#cccccc"), "tray:up": Style(fill="#00ff00")}).add(
        Group((Rect(2, 2, 20, 4, style="tray", meta=Meta.of("a", "tray", fill_pct=50)),)),
        Rect(2, 8, 20, 4, style="tray", meta=Meta.of("b", "tray", fill_pct=10)),
        Use(RACK, translate(30, 2), meta=Meta.of("r", "rack", fill_pct=60)),
    )  # fmt: skip


def fills(d):
    return re.findall(r'<(?:rect|circle)[^>]* fill="(#\w+)"', to_svg(d))


def test_the_parts_a_rule_takes_change_and_change_back():
    drawing = shelf()
    t = Timeline(drawing).wait(1).restyle(sheet("#ff0000"), for_s=1).wait(1)
    t.restyle(sheet("#0000ff"), for_s=0).wait(1).restyle(None, for_s=0).wait(1)
    plain = ["#cccccc"] * 3
    assert sorted(fills(t.at(0.5))) == plain
    assert sorted(fills(t.at(2.5))) == ["#cccccc", "#ff0000", "#ff0000"]
    assert sorted(fills(t.at(3.5))) == ["#0000ff", "#0000ff", "#cccccc"]
    assert sorted(fills(t.at(4.5))) == plain
    both = t.at(1.25)  # the new look a quarter there, over the old one
    assert 'opacity="0.25"' in to_svg(both) and len(fills(both)) == 5
    assert list(drawing.styles) == ["tray", "tray:up"]  # left as it was


def test_a_part_keeps_its_look_as_it_comes_in_and_changes_state():
    t = Timeline(shelf()).restyle(StyleSheet("s", {"tray:up": Style(fill="#123456")}), for_s=0)
    t.show("b", for_s=1).set_state("b", state="up")
    assert len(fills(t.at(0))) == 2
    assert "#123456" in fills(t.at(2))
    svg = t.svg().decode()
    ElementTree.fromstring(svg)
    assert "#123456" in svg


def test_a_file_has_a_copy_for_each_look_it_shows():
    def copies(t):
        return len(fills(t.at(0))), t.svg().decode().count("<rect")

    later = Timeline(shelf()).wait(1).restyle(sheet("#ff0000"))
    at_once = Timeline(shelf()).restyle(sheet("#ff0000"), for_s=0).wait(1)
    assert copies(later)[1] > copies(at_once)[1]


def test_a_sheets_labels_are_left_out():
    s = StyleSheet("s", {"tray": Style(fill="#ff0000")}, labels=(LabelRule("n", "id"),))
    assert "<text" not in to_svg(Timeline(shelf()).restyle(s, for_s=0).wait(1).at(1))


def test_looks_cant_overlap():
    t = Timeline(shelf()).restyle(sheet("#ff0000"), at_s=0, for_s=2)
    with pytest.raises(TimelineError, match="before the one before it ends"):
        t.restyle(sheet("#0000ff"), at_s=1)


def test_the_hashes_are_those_of_the_stylesheets_a_browser_reads():
    d = Drawing(styles={"led": Style(fill="#7a7872", animation="blink")})
    d.add(Circle(5, 5, 1, style="led"))
    svg = svg_file(d, animate=True)
    read = [e.text for e in ElementTree.fromstring(svg).iter() if e.tag.endswith("}style")]
    want = [base64.b64encode(hashlib.sha256(css.encode()).digest()).decode() for css in read]
    assert list(style_hashes(svg)) == [f"'sha256-{h}'" for h in want] != []
    assert style_hashes(svg_file(Drawing().add(Circle(5, 5, 1)))) == ()
