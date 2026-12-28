"""Synthetic marked-up sheets and their answer key (#444 phase 4, #717 phase 4)."""

import json

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("reportlab")

from ictdesign.markups import (
    KINDS,
    MarkupError,
    find_flattened,
    locate,
    read_markups,
    read_part_map,
    synth,
)
from ictdesign.markups.synth import FORMAT, INTENTS, VERSION


@pytest.fixture(scope="module")
def sheet():
    return synth(7)


def test_same_seed_same_bytes_and_labels():
    a, b = synth(3), synth(3)
    assert a.pdf == b.pdf and a.clean == b.clean and a.to_json() == b.to_json()
    assert synth(4).pdf != a.pdf


def test_labels_are_well_formed(sheet):
    assert sheet.seed == 7 and sheet.version == VERSION
    assert [m.number for m in sheet.labels] == list(range(1, len(sheet.labels) + 1))
    ids = {p.id for p in sheet.part_map.pages[0].parts}
    for m in sheet.labels:
        assert m.kind in KINDS
        assert (m.intent in INTENTS) if m.text else m.intent == ""
        assert m.part == "" or m.part in ids
        assert m.box_mm[2] > 0 and m.box_mm[3] > 0
    assert sum(m.flattened for m in sheet.labels) == round(len(sheet.labels) * 0.25)


def test_live_markups_read_back_as_labeled(sheet):
    live = [m for m in sheet.labels if not m.flattened]
    got = read_markups(sheet.pdf)
    assert [(g.kind, g.text, g.author) for g in got] == [(m.kind, m.text, m.author) for m in live]
    for g, m in zip(got, live, strict=True):
        assert g.box_mm == pytest.approx(m.box_mm, abs=0.75)  # a note keeps a 1 pt border
        assert g.status == m.status
        assert g.sheet == "T-101"


def test_each_live_markup_about_a_part_locates_to_it(sheet):
    pm = read_part_map(sheet.pdf)
    live = [m for m in sheet.labels if not m.flattened]
    for g, m in zip(read_markups(sheet.pdf), live, strict=True):
        if m.part:
            assert locate(g, pm).part == m.part, m


def test_flattened_markups_are_burned_in_and_found(sheet):
    flat = [m for m in sheet.labels if m.flattened]
    found = find_flattened(sheet.pdf, sheet.clean)
    assert read_markups(sheet.clean) == []
    for m in flat:  # every flattened markup falls in a region found
        x, y, w, h = m.box_mm
        cx, cy = x + w / 2, y + h / 2
        assert any(f.box_mm[0] - 2 <= cx <= f.box_mm[0] + f.box_mm[2] + 2
                   and f.box_mm[1] - 2 <= cy <= f.box_mm[1] + f.box_mm[3] + 2
                   for f in found), m  # fmt: skip


def test_json_answer_key(sheet):
    key = json.loads(sheet.to_json())
    assert key["format"] == FORMAT and key["seed"] == 7 and key["producer"] == "ictdesign.dev"
    assert key["notice"].startswith("©") and key["notice"].endswith("ictdesign.dev · CC BY 4.0")
    assert len(key["markups"]) == len(sheet.labels)
    kinds = {p["kind"] for p in key["pages"][0]["parts"]}
    assert {"rack", "tray", "backboard", "busbar", "door"} <= kinds


def test_shares_and_counts():
    s = synth(5, markups=8, flattened=0, blank=1.0, general=0)
    assert len(s.labels) == 8 and not any(m.flattened for m in s.labels)
    assert all(m.part for m in s.labels)
    assert all(m.text == "" for m in s.labels if m.kind in ("cloud", "rectangle", "ellipse",
                                                              "highlight"))  # fmt: skip
    assert len(synth(5, markups=0).labels) == 0
    with pytest.raises(MarkupError):
        synth(1, flattened=1.5)
    with pytest.raises(MarkupError):
        synth(1, markups=-1)


def test_quantities_match_the_text():
    for seed in range(6):
        for m in synth(seed).labels:
            if m.quantity_mm is not None:
                assert f"{m.quantity_mm:.0f} mm" in m.text


def test_arrows_and_pen_strokes_say_nothing_and_find_their_part():
    s = synth(3, markups=12, flattened=0.25, general=0, drawn=1.0)
    assert {m.kind for m in s.labels} == {"arrow", "pen"} and all(m.part for m in s.labels)
    assert not any(m.text or m.intent for m in s.labels)
    live = [m for m in s.labels if not m.flattened]
    found = read_markups(s.pdf)
    assert [(m.kind, m.text) for m in found] == [(m.kind, "") for m in live]
    for m, label in zip(found, live, strict=True):
        if m.kind == "arrow":
            assert label.part in [p for p, _ in locate(m, s.part_map).parts]
    assert synth(3, drawn=0.0).pdf == synth(3).pdf
