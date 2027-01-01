"""Label rules: what gets a label, what it says and where it goes (#1223)."""

from dataclasses import replace

import pytest

from ictdesign.draw import Drawing, Group, Line, Meta, Polyline, Rect, Style, Text, Transform
from ictdesign.draw.label_rules import LabelRule, LabelRuleError, fields, label, place, things
from ictdesign.draw.labels import text_box
from ictdesign.draw.styles import (
    SEP,
    Rule,
    RuleBased,
    StyleFileError,
    StyleSheet,
    apply_style,
    dumps_style,
    highlight,
    loads_style,
)


def _trays(*fills, **more):
    d = Drawing(view=(0, 0, 400, 300), font=5)
    for i, fill in enumerate(fills):
        meta = Meta.of(f"T-{i + 1}", "tray", fill_pct=fill, **more)
        d.add(Rect(20, 40 + 60 * i, 300, 10, meta=meta))
    return d


def _texts(d):
    return [it.text for it in d.items if isinstance(it, Text)]


def test_every_rule_that_holds_labels_a_part_and_otherwise_takes_the_rest():
    rules = [
        LabelRule("full", "id || ' full'", when="fill_pct > 40"),
        LabelRule("very", "'!'", when="fill_pct > 90"),
        LabelRule("rest", "id", otherwise=True),
    ]
    assert sorted(_texts(label(_trays(20, 50, 95), rules))) == ["!", "T-1", "T-2 full", "T-3 full"]


def test_a_text_that_comes_to_nothing_gives_no_label():
    assert _texts(label(_trays(20), [LabelRule("a", "owner")])) == []


def test_a_table_adds_attributes_by_id():
    d = label(_trays(20, 30), [LabelRule("a", "owner")], {"T-2": {"owner": "Network"}})
    assert _texts(d) == ["Network"]


def test_parts_that_share_a_field_share_one_label_on_the_longest():
    d = Drawing(view=(0, 0, 400, 300), font=5)
    for i, long in enumerate((80, 300, 120)):
        d.add(Rect(20, 40 + 60 * i, long, 10, meta=Meta.of(f"T-{i}", "tray", system="S")))
    assert _texts(label(d, [LabelRule("a", "system || ' ' || id", per="system")])) == ["S T-1"]


def test_a_part_in_several_shapes_and_a_moved_group_is_one_part():
    d = Drawing(view=(0, 0, 400, 300), font=5)
    shapes = (Rect(0, 0, 100, 10), Line(0, 5, 100, 5))
    d.add(Group(shapes, transform=Transform.translate(50, 50), meta=Meta.of("T-1", "tray")))
    (part,) = things(d)
    assert min(x for o in part.outlines for x, _ in o) == 50
    assert _texts(label(d, [LabelRule("a", "id")])) == ["T-1"]


def test_a_long_part_is_labeled_along_it_and_a_compact_one_inside():
    d = Drawing(view=(0, 0, 400, 300), font=5)
    d.add(Rect(100, 20, 10, 250, meta=Meta.of("Up", "tray")))
    d.add(Rect(200, 100, 100, 100, meta=Meta.of("Room", "space")))
    up, room = (it for it in label(d, [LabelRule("a", "id")]).items if isinstance(it, Text))
    assert up.rotate == 90
    assert (room.x, room.y, room.rotate) == (250, 150, 0)
    around = label(d, [LabelRule("a", "id", when="id = 'Room'", place="around")]).items[-1]
    assert min(x for x, _ in text_box(around)) > 300 or min(y for _, y in text_box(around)) < 100


def test_size_and_color_can_come_from_the_part():
    rule = LabelRule(
        "a", "id", size="4 + fill_pct / 10", color="if(fill_pct > 40, '#c92a2a', null)"
    )
    small, big = (it for it in label(_trays(20, 60), [rule]).items if isinstance(it, Text))
    assert (small.size, small.color, big.size, big.color) == (6, None, 10, "#c92a2a")


def test_a_condition_can_ask_for_the_scale():
    rule = LabelRule("a", "id", when="$scale <= 100")
    assert _texts(label(_trays(20), [rule], scale=50)) == ["T-1"]
    assert _texts(label(_trays(20), [rule], scale=200)) == []


def test_the_drawing_s_own_labels_can_make_room():
    d = _trays(20)
    d.add(Text(100, 45, "own", 5, layer="old"), Text(100, 250, "note", 5, layer="notes"))
    assert _texts(label(d, [LabelRule("a", "id")], clear=("old",))) == ["note", "T-1"]
    assert "own" in _texts(d)
    assert _texts(apply_style(d, StyleSheet("S", clear_labels=("o*",)))) == ["note"]


def test_what_has_no_room_is_told():
    d = Drawing(view=(0, 0, 40, 40), font=20)
    d.add(Rect(0, 0, 40, 40, meta=Meta.of("R", "rack")))
    out, where = place(d, [LabelRule("a", "'much too long to fit in here'", callout=False)])
    assert [lb.text for lb in where.unplaced] == ["much too long to fit in here"]
    assert _texts(out) == []


@pytest.mark.parametrize(
    ("rule", "says"),
    [
        ({"text": "id ||"}, "text"),
        ({"text": ""}, "text"),
        ({"text": "id", "when": "fill >"}, "when"),
        ({"text": "id", "place": "over"}, "place is one of"),
        ({"text": "id", "when": "id", "otherwise": True}, "both a condition and otherwise"),
    ],
)
def test_a_rule_that_cannot_be_used_says_why(rule, says):
    with pytest.raises(LabelRuleError, match=says):
        LabelRule("a", **rule)


def test_two_rules_of_one_name_and_a_style_that_is_not_there():
    with pytest.raises(LabelRuleError, match="Two label rules"):
        label(_trays(1), [LabelRule("a", "id"), LabelRule("a", "kind")])
    with pytest.raises(LabelRuleError, match="no style 'big'"):
        label(_trays(1), [LabelRule("a", "id", style="big")])


def test_a_style_file_keeps_the_label_rules():
    sheet = StyleSheet(
        "Fill",
        renderers=(RuleBased("fill", (Rule("over", Style(fill="#ffc9c9"), "fill_pct > 40"),)),),
        labels=(
            LabelRule("a", "id || '\n' || fill_pct || ' %'", when="fill_pct > 40", per="system"),
            LabelRule("b", "id", otherwise=True, style=Style(color="#868e96"), size=3.5),
        ),
        clear_labels=("pathways/labels",),
    )
    again = loads_style(dumps_style(sheet))
    assert again == sheet
    d = apply_style(_trays(20, 60, system="S"), again)
    assert _texts(d) == ["T-2\n60 %", "T-1"]
    assert [d.styles[it.style].fill for it in d.items if isinstance(it, Rect) and it.style] == [
        "#ffc9c9"
    ]


def test_a_style_file_says_which_label_rule_is_wrong():
    text = dumps_style(StyleSheet("S")) + '\n[[labels]]\nname = "a"\ntext = "id"\nwen = "id"\n'
    with pytest.raises(StyleFileError, match="wen"):
        loads_style(text)
    with pytest.raises(StyleFileError, match="a name and a text"):
        loads_style(dumps_style(StyleSheet("S")) + '\n[[labels]]\nname = "a"\n')


def test_one_rule_in_one_call():
    d = highlight(_trays(20, 60), "fill_pct > 40", Style(fill="#ffc9c9"))
    assert [bool(it.style) for it in d.items] == [False, True]


def test_a_rule_laid_over_keeps_the_outline_and_leaves_label_boxes():
    d = Drawing(styles={"tray": Style(fill="#ffffff", stroke="#000000")})
    d.add(Group((Rect(0, 0, 9, 1, style="tray"), Rect(1, 0, 3, 1, style="tray", layer="p/labels")),
                meta=Meta.of("T-1", "tray")))  # fmt: skip
    red = Style(fill="#ffc9c9")
    body, box = highlight(d, "id = 'T-1'", red).items[0].items
    assert highlight(d, "id = 'T-1'", red).styles[body.style] == Style(
        fill="#ffc9c9", stroke="#000000"
    )
    assert box.style == "tray"
    sheet = StyleSheet("R", renderers=(RuleBased("r", (Rule("a", red, "id = 'T-1'"),)),))
    assert apply_style(d, sheet).styles[f"r{SEP}a"] == red
    laid = replace(sheet, renderers_merge="over")
    assert loads_style(dumps_style(laid)) == laid


def test_the_fields_of_a_drawing():
    assert fields(_trays(20, 60))["fill_pct"] == ("20", "60")


def test_a_long_run_has_its_label_again_and_again():
    def count(repeat, **more):
        rules = [LabelRule("a", "id", repeat=repeat, **more)]
        return _texts(label(_trays(20), rules))

    assert count(None) == count(200) == count(1000) == ["T-1"]
    assert count(100) == ["T-1"] * 3
    drawn = label(_trays(20), [LabelRule("a", "id", repeat=100)])
    xs = sorted(it.x for it in drawn.items if isinstance(it, Text))
    assert [round(x) for x in xs] == [70, 170, 270]
    with pytest.raises(LabelRuleError, match="over 0"):
        LabelRule("a", "id", repeat=0)
    sheet = StyleSheet("S", labels=(LabelRule("a", "id", repeat=100),))
    assert loads_style(dumps_style(sheet)) == sheet


def test_parts_that_share_a_label_repeat_it_where_they_are_long_enough():
    d = Drawing(view=(0, 0, 400, 300), font=5)
    for i, long in enumerate((80, 300, 120)):
        d.add(Rect(20, 40 + 60 * i, long, 10, meta=Meta.of(f"T-{i}", "tray", system="S")))
    assert _texts(label(d, [LabelRule("a", "id", per="system", repeat=100)])) == [
        "T-1", "T-1", "T-1", "T-2"]  # fmt: skip


def test_a_line_is_labeled_beside_its_longest_straight_and_along_all_of_it():
    route = ((10, 10), (10, 60), (200, 60), (200, 260))
    d = Drawing(view=(0, 0, 300, 300), font=5)
    d.add(Polyline(route, meta=Meta.of("C", "cable")))
    (one,) = (it for it in label(d, [LabelRule("a", "id")]).items if isinstance(it, Text))
    assert one.x > 190 and abs(one.y - 160) < 20 and one.rotate == 90
    many = label(d, [LabelRule("a", "id", repeat=100)])
    spots = [(round(it.x), round(it.y)) for it in many.items if isinstance(it, Text)]
    assert len(spots) == 4
    assert sum(y < 60 for _, y in spots) >= 1  # and some on the way across
    for place_ in ("inside", "around"):
        (near,) = (
            it
            for it in label(d, [LabelRule("a", "id", place=place_)]).items
            if isinstance(it, Text)
        )
        assert abs(near.x - 200) < 20 and abs(near.y - 160) < 20


def _labeled_room():
    from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
    from ictdesign.spaces.racks import Rack, rack_type

    walls = rect(0, 0, 9000, 6000)
    pillar = Keepout("Pillar", rect(6000, 4200, 900, 900), "column")
    room = Layout(
        Floor("Room", walls, keepouts=[pillar]),
        spaces=[Space("equipment-room", "Main room", walls)],
    )
    room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A1"), 1800, 3330)
    room.pathways.append(Pathway("Main", ((1200, 1500), (7900, 1500)), 304.8, 2700))
    return room


def _said(d):
    out = []

    def walk(items):
        for it in items:
            if isinstance(it, Group):
                walk(it.items)
            elif isinstance(it, Text):
                out.append(it.text)

    walk(d.items)
    return out


def test_a_plans_own_labels_are_built_in_rules():
    from ictdesign.draw.styles import apply_style, builtin_style
    from ictdesign.spaces.attributes import attributes
    from ictdesign.spaces.floor import floor_plan

    room = _labeled_room()
    plan, own = floor_plan(room), builtin_style("plan-labels")
    again = _said(apply_style(plan, own, attributes(room)))
    assert sorted("\n".join(_said(plan)).split("\n")) == sorted("\n".join(again).split("\n"))


@pytest.mark.parametrize(("name", "gone"), [
    ("rack-label", ["A1"]), ("space-label", ["ER · Main room", "54 m²"]),
    ("keepout-label", ["Pillar"]), ("pathway-label", ["Main · 304.8 wide · 2700 AFF"]),
])  # fmt: skip
def test_one_of_a_plans_own_labels_can_be_turned_off(name, gone):
    from ictdesign.draw.styles import StyleSheet, apply_style, builtin_style
    from ictdesign.spaces.attributes import attributes
    from ictdesign.spaces.floor import floor_plan

    room = _labeled_room()
    plan = floor_plan(room)
    bare = apply_style(plan, StyleSheet("Off", clear_labels=(name,)))
    left = _said(bare)
    assert [t for t in _said(plan) if t not in gone] == left
    assert name != "pathway-label" or not [
        i for i in bare.items if getattr(i, "style", "") == "pathway-tag"]  # fmt: skip
    ruled = _said(apply_style(plan, builtin_style("plan-labels").relabeled(off=[name]),
                              attributes(room)))  # fmt: skip
    assert not set(gone) & set("\n".join(ruled).split("\n"))


def test_turning_off_fill_tags_keeps_the_legend():
    from ictdesign.cabling.cables import CableLine
    from ictdesign.draw.styles import apply_style, builtin_style
    from ictdesign.pathways.routing import Cable, fill_plan, route_cables
    from ictdesign.spaces.attributes import attributes
    from ictdesign.spaces.racks import Rack, rack_type

    room = _labeled_room()
    room.racks.clear()
    for name, x in (("A1", 1800), ("B1", 7000)):
        room.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=name), x, 965)
    cables = route_cables(room, [Cable("C", "A1", "B1", CableLine.of("cat6a", 100))])
    plan, own = fill_plan(room, cables), builtin_style("fill-labels")
    tags = [t for t in _said(plan) if t.endswith(" %")]
    assert tags
    off = _said(apply_style(plan, own.relabeled(off=["fill-label"])))
    assert not [t for t in off if t.endswith(" %")]
    assert "Tray fill" in off and "Within the target" in off
    on = _said(apply_style(plan, own, attributes(room, cables=cables)))
    assert set(tags) <= set(on)


def test_relabeled_replaces_a_rule_by_name():
    from ictdesign.draw.styles import StyleFileError, builtin_style

    own = builtin_style("plan-labels")
    mine = own.relabeled(LabelRule("rack-label", "units"), LabelRule("more", "name"))
    assert [r.name for r in mine.labels] == [*(r.name for r in own.labels), "more"]
    assert mine.labels[0].text == "units"
    assert mine.clear_labels == own.clear_labels
    with pytest.raises(StyleFileError, match="no label rule 'racks'"):
        own.relabeled(off=["racks"])
