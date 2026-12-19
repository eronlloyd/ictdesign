import pytest

from ictdesign.draw import Drawing, Group, Meta, Rect, Text
from ictdesign.draw.keynotes import (
    Keynote,
    KeynoteError,
    KeynoteRef,
    KeynoteRegister,
    draw_tags,
    keynote_list,
    refs_in,
)
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.errors import ICTDesignError


def _reg():
    return (KeynoteRegister()
            .add("T1", "Bond the cable tray to the TGB.", "27 05 26")
            .add("T2", "Fire-stop the sleeve after the cables are pulled.")
            .add("T10", "Label both ends of every cable."))  # fmt: skip


def _texts(items):
    out = []
    for it in items:
        if isinstance(it, Group):
            out += _texts(it.items)
        elif isinstance(it, Text):
            out.append(it.text)
    return out


def test_add_refuses_repeated_keys_and_texts():
    reg = _reg()
    assert reg.keys() == ["T1", "T2", "T10"] and len(reg) == 3 and "T2" in reg
    with pytest.raises(KeynoteError, match="already in the register"):
        reg.add("T1", "Something else.")
    with pytest.raises(KeynoteError, match="use T1"):
        reg.add("T4", "  bond the CABLE tray to the TGB. ")
    with pytest.raises(KeynoteError, match="out of form"):
        reg.add("T 4", "Spaces aren't keys.")
    with pytest.raises(KeynoteError, match="needs text"):
        reg.add("T4", "  ")
    assert reg.find("Label both ends of every cable.") == "T10" and reg.find("New.") == ""
    with pytest.raises(KeynoteError, match="No keynote"):
        reg.get("T9")


def test_edit_rename_remove_and_sort():
    reg = _reg().edit("T2", spec="27 05 28")
    assert reg.get("T2").spec == "27 05 28" and reg.keys() == ["T1", "T2", "T10"]
    with pytest.raises(KeynoteError, match="already says"):
        reg.edit("T2", text="Bond the cable tray to the TGB.")
    assert reg.rename("T2", "T3").keys() == ["T1", "T3", "T10"]
    with pytest.raises(KeynoteError, match="already in the register"):
        reg.rename("T2", "T1")
    assert reg.remove("T1").keys() == ["T2", "T10"]
    assert KeynoteRegister((Keynote("T10", "a"), Keynote("T2", "b"))).sorted().keys() == [
        "T2", "T10"]  # fmt: skip


def test_merge_reuses_notes_already_said():
    other = KeynoteRegister().add("A1", "Label both ends of every cable.").add("A2", "New note.")
    merged, keys = _reg().merge(other)
    assert keys == {"A1": "T10", "A2": "A2"} and merged.keys()[-1] == "A2"


def test_check_finds_what_a_file_can_hold():
    reg = KeynoteRegister((Keynote("T1", "Same."), Keynote("T1", "Other."),
                           Keynote("T2", "same. "), Keynote("bad key", "x"),
                           Keynote("T3", "")))  # fmt: skip
    kinds = sorted(p.kind for p in reg.check())
    assert kinds == ["keynote-duplicate", "keynote-duplicate", "keynote-empty", "keynote-key"]
    assert _reg().check() == []


def test_register_round_trips_through_toml():
    reg = _reg().add("T4", 'Quote "this" and a backslash \\ ok.')
    text = reg.dumps()
    assert '[[keynote]]\nkey = "T1"\ntext = "Bond the cable tray to the TGB."' in text
    assert KeynoteRegister.loads(text) == reg
    assert KeynoteRegister.loads("") == KeynoteRegister()


def test_model_parts_name_their_keynotes():
    d = Drawing().add(
        Rect(0, 0, 100, 10, meta=Meta(data=(("keynote", "T1, T2"),))),
        Group((Rect(200, 0, 20, 20), Rect(220, 0, 20, 20)), meta=Meta(data=(("keynote", "T10"),))),
        Rect(0, 50, 10, 10),
    )
    refs = refs_in(d)
    assert [(r.key, r.at) for r in refs] == [("T1", (50, 5)), ("T2", (50, 5)), ("T10", (220, 10))]


def test_tags_sit_clear_of_each_other_with_leaders_when_placed_away():
    refs = [KeynoteRef("T1", (10, 10)), KeynoteRef("T2", (10, 10)),
            KeynoteRef("T10", (50, 50), tag_at=(80, 80))]  # fmt: skip
    shapes = draw_tags(refs, lambda x, y: (x, y))
    assert [s.text for s in shapes if isinstance(s, Text)] == ["T10", "T1", "T2"]
    assert all(getattr(s, "width", 1) >= 0.18 for s in shapes if not isinstance(s, Text))
    assert keynote_list(_reg(), ["T10", "T1", "T9"]) == [_reg().get("T1"), _reg().get("T10")]


def test_a_tag_with_text_writes_its_note_beside_it():
    refs = [KeynoteRef("T1", (10, 10)), KeynoteRef("T2", (50, 50), tag_at=(80, 80), text=True)]
    notes = {"T1": "Bond it.", "T2": "Fire-stop the sleeve after the cables are pulled."}
    shapes = draw_tags(refs, lambda x, y: (x, y), notes=notes)
    texts = [s for s in shapes if isinstance(s, Text)]
    assert [t.text for t in texts] == [
        "T2",
        "T1",
        "Fire-stop the sleeve after the\ncables are pulled.",
    ]
    note, tag = texts[-1], texts[0]
    assert note.anchor == "start" and note.x > tag.x and note.y == tag.y
    plain = draw_tags(
        [KeynoteRef("T2", (50, 50), tag_at=(80, 80))], lambda x, y: (x, y), notes=notes
    )
    assert [s.text for s in plain if isinstance(s, Text)] == ["T2"]


def test_a_sheet_writes_a_keynote_text_from_the_register():
    page = _set(
        _reg(), refs=[KeynoteRef("T2", (6000, 4000), tag_at=(7000, 5000), text=True)], model=False
    ).pages()[0]
    assert "Fire-stop the sleeve after the\ncables are pulled." in _texts(page.items)


def _set(reg=None, refs=(), model=True):
    plan = Drawing().add(Rect(0, 0, 12000, 8000, stroke="#000"),
                         Rect(1000, 1000, 8000, 300, stroke="#000",
                              meta=Meta(data=(("keynote", "T1"),))))  # fmt: skip
    detail = Drawing().add(Rect(0, 0, 1500, 1500, stroke="#000"))
    return SheetSet(Project("Demo"), [
        Sheet("T-101", "Plan", [View(plan, (40, 40, 500, 400), "1:50", "Plan", "1",
                                     keynotes=tuple(refs), model_keynotes=model)]),
        Sheet("T-501", "Details", [View(detail, (40, 40, 300, 300), "1:10", "Detail", "2",
                                        keynotes=(KeynoteRef("T2", (750, 750)),))]),
    ], cover=False, index_number="", keynotes=reg)  # fmt: skip


def test_each_sheet_lists_only_the_keynotes_it_tags():
    ss = _set(_reg(), [KeynoteRef("T2", (5000, 5000))])
    assert ss.keynote_usage() == {"T1": ["T-101"], "T2": ["T-101", "T-501"], "T10": []}
    assert ss.unused_keynotes() == ["T10"]
    plan, detail = ss.pages()
    assert "KEYNOTES" in _texts(plan.items)
    assert "Bond the cable tray to the TGB. (Section 27 05 26)" in _texts(plan.items)
    assert "Label both ends of every cable." not in _texts(plan.items)
    assert "Bond the cable tray to the TGB. (Section 27 05 26)" not in _texts(detail.items)
    assert not any(n == "T1" for n in ss.sheet_keynotes(ss.sheets[1]))
    assert "T1" not in ss.sheet_keynotes(_set(_reg(), model=False).sheets[0])


def test_check_reports_unknown_and_unused_keynotes():
    ss = _set(_reg(), [KeynoteRef("T9", (5000, 5000))])
    probs = {(p.kind, p.severity, p.refs) for p in ss.check()}
    assert ("keynote", "error", ("T-101",)) in probs
    assert ("keynote-unused", "warning", ("T10",)) in probs
    assert not [p for p in _set(None).check() if p.kind == "keynote-unused"]
    assert {p.kind for p in _set(None).check()} == {"keynote"}  # tags with no register


def test_rename_moves_the_tags_with_the_key():
    ss = _set(_reg(), [KeynoteRef("T2", (5000, 5000))])
    ss.rename_keynote("T2", "T5")
    assert ss.keynotes is not None and "T5" in ss.keynotes
    assert ss.keynote_usage()["T5"] == ["T-101", "T-501"]
    ss.rename_keynote("T1", "T6")  # the plan's tray still names T1 in the design
    assert [p.refs for p in ss.check() if p.kind == "keynote"] == [("T-101",)]


def test_a_set_frames_its_keynote_tags_and_list_in_one_shape():
    from ictdesign.draw import Polygon

    def frames(shape):
        ss = _set(_reg(), refs=[KeynoteRef("T2", (6000, 4000))], model=False)
        ss.keynote_shape = shape
        items = ss.pages()[0].items
        out = []

        def walk(xs):
            for it in xs:
                if isinstance(it, Group):
                    walk(it.items)
                elif isinstance(it, Polygon) and it.layer.startswith("notes"):
                    out.append(len(it.points))

        walk(items)
        return out

    assert frames("hexagon") and set(frames("hexagon")) == {6}
    assert frames("diamond") and set(frames("diamond")) == {4}
    with pytest.raises(ICTDesignError):
        SheetSet(Project("Demo"), [], keynote_shape="star")
