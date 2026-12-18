"""Integrity checks on PDFs (#739): each change ``tamper`` makes is found, untouched sheets
give nothing, and the generator is deterministic."""

import json

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from ictdesign.markups import EDITS, MarkupError, check_integrity, tamper
from ictdesign.markups.integrity import _revisions


def _kinds(t, **kw):
    return [f.kind for f in check_integrity(t.pdf, **kw)]


def test_same_seed_same_bytes():
    a, b = tamper(11), tamper(11)
    assert a.pdf == b.pdf and a.to_json() == b.to_json()
    key = json.loads(a.to_json())
    assert key["producer"] == "ictdesign.dev" and "CC BY 4.0" in key["notice"]
    assert [e["kind"] for e in key["edits"]] == [e.kind for e in a.edits]


def test_untouched_sheets_give_nothing():
    for seed in (1, 2, 3):
        t = tamper(seed, kinds=())
        assert t.pdf == t.marked
        assert check_integrity(t.pdf, clean=t.clean) == []


@pytest.mark.parametrize(("kind", "expect"), [
    ("redaction-pending", "redaction-pending"),
    ("redaction-leak", "redaction-leak"),
    ("white-out", "white-out"),
    ("covering-markup", "covering-markup"),
    ("hidden-layer", "hidden-layer"),
    ("pasted-form", "pasted-copy"),
    ("pasted-raster", "raster-patch"),
    ("backdated", "metadata"),
])  # fmt: skip
def test_each_change_is_found_from_the_file_alone(kind, expect):
    t = tamper(3, kinds=(kind,))
    found = check_integrity(t.pdf, part_map=False)
    assert expect in [f.kind for f in found]
    [e] = t.edits
    if e.box_mm is not None:
        f = next(f for f in found if f.kind == expect)
        assert f.box_mm is not None
        assert abs(f.box_mm[0] - e.box_mm[0]) < 3 and abs(f.box_mm[1] - e.box_mm[1]) < 3


def test_leaked_redaction_names_the_text_underneath():
    t = tamper(3, kinds=("redaction-leak",))
    [f] = check_integrity(t.pdf, part_map=False)
    assert f.detail == "A dark box covers text still in the file: A02."
    assert t.edits[0].part == "rack-A02"


def test_inline_paste_needs_the_part_map():
    t = tamper(3, kinds=("pasted-inline",))
    assert "pasted-copy" not in _kinds(t, part_map=False)
    [f] = [f for f in check_integrity(t.pdf) if f.kind == "pasted-copy"]
    src = dict(f.evidence)["source_mm"]
    x, y = (float(v) for v in src.split(","))
    # the pasted copy points back at the rack it came from (its box less the 2 mm margin)
    assert abs(x - t.edits[0].source_mm[0] - 2) < 2 and abs(y - t.edits[0].source_mm[1] - 2) < 2


def test_proper_redaction_shows_only_its_box_without_the_clean_copy():
    t = tamper(3, kinds=("redaction-applied",))
    [f] = check_integrity(t.pdf, part_map=False)
    assert f.kind == "redaction-applied" and "black box" in f.detail
    assert abs(f.box_mm[0] - t.edits[0].box_mm[0]) < 1  # type: ignore[index]
    assert "part-hidden" in _kinds(t)
    assert "removed-content" in _kinds(t, part_map=False, clean=t.clean)


def test_redaction_residue_in_title_and_bookmarks():
    t = tamper(3, kinds=("redaction-title",))
    assert [e.kind for e in t.edits] == ["redaction-title", "redaction-title",
                                         "redaction-residue"]  # fmt: skip
    found = check_integrity(t.pdf, part_map=False, clean=t.clean)
    where = {dict(f.evidence)["text"]: dict(f.evidence)["where"] for f in found
             if f.kind == "redaction-residue"}  # fmt: skip
    assert where == {"Synthetic telecom room 3": "document Title",
                     "TELECOM ROOM PLAN": "bookmarks"}  # fmt: skip
    # without the clean copy there is nothing to search for
    assert "redaction-residue" not in _kinds(t, part_map=False)


def test_redaction_residue_in_the_part_map():
    t = tamper(3, kinds=("redaction-applied",))
    [f] = [f for f in check_integrity(t.pdf, clean=t.clean) if f.kind == "redaction-residue"]
    assert dict(f.evidence) == {"text": "A02", "where": "attachment ictdesign-parts.json"}


def test_white_flattened_text_boxes_are_not_applied_redactions():
    """Text boxes draw a filled and stroked box with text: not a redaction's bare box."""
    for seed in range(6):
        t = tamper(seed, kinds=())
        assert "redaction-applied" not in _kinds(t, part_map=False)


def test_snapshot_stamp_is_a_pasted_copy():
    t = tamper(3, kinds=("pasted-stamp",))
    [f] = check_integrity(t.pdf, part_map=False)
    ev = dict(f.evidence)
    assert f.kind == "pasted-copy" and ev["markup"] == "Stamp" and ev["subject"] == "Snapshot"
    assert f.detail.endswith("in a Snapshot markup.")


def test_edit_after_signing_and_its_revision():
    t = tamper(3, kinds=("edited-after-signing",))
    assert len(_revisions(t.pdf)) == 2
    kinds = _kinds(t, part_map=False)
    assert {"edited-after-signing", "revision", "white-out"} <= set(kinds)
    f = next(f for f in check_integrity(t.pdf) if f.kind == "edited-after-signing")
    assert dict(f.evidence)["pages changed"] == "1"


def test_hand_calculated_byte_range():
    """The stand-in signature's byte range skips exactly its /Contents value."""
    t = tamper(3, kinds=("edited-after-signing",))
    signed = t.pdf[: _revisions(t.pdf)[0]]
    i = signed.index(b"/ByteRange")
    a, b, c, d = (int(v) for v in signed[i : i + 80].split(b"[")[1].split(b"]")[0].split())
    assert a == 0 and signed[b : b + 1] == b"<" and signed[c - 1 : c] == b">"
    assert c + d == len(signed)


def test_unknown_change():
    with pytest.raises(MarkupError, match="Unknown change"):
        tamper(1, kinds=("nope",))
    assert len(EDITS) == 14


def test_docstrings():
    import doctest
    import importlib

    for name in ("integrity", "tamper", "seal"):
        module = importlib.import_module(f"ictdesign.markups.{name}")
        assert doctest.testmod(module).failed == 0


def test_seal_holds_on_untouched_marked_sheets():
    from ictdesign.markups import read_part_map, synth
    from ictdesign.markups.seal import check_seal

    for seed in (1, 4, 9):
        s = synth(seed)
        pm = read_part_map(s.pdf)
        assert all(len(p.seal) == 64 and p.objects > 0 for p in pm.pages)
        assert all(q.seal for p in pm.pages for q in p.parts)
        assert check_seal(s.pdf, pm) == []


@pytest.mark.parametrize("kind", ["redaction-leak", "white-out", "redaction-applied"])
def test_seal_names_the_changed_part(kind):
    t = tamper(3, kinds=(kind,))
    found = check_integrity(t.pdf)
    broken = [f for f in found if f.kind == "seal-broken"]
    changed = [f for f in found if f.kind == "part-changed"]
    assert len(broken) == 1 and broken[0].box_mm is None
    part = dict(changed[0].evidence)["part"]
    assert part in broken[0].detail and changed[0].box_mm is not None


def test_seal_ignores_live_markups_and_dates():
    for kind in ("covering-markup", "backdated"):
        t = tamper(3, kinds=(kind,))
        assert "seal-broken" not in _kinds(t)


def test_sealed_map_round_trips_and_compares_equal():
    from ictdesign.draw.partmap import PartMap
    from ictdesign.markups import read_part_map

    pm = read_part_map(tamper(2, kinds=()).pdf)
    again = PartMap.from_json(pm.to_json())
    assert again == pm
    assert [p.seal for p in again.pages] == [p.seal for p in pm.pages]
    assert [q.seal for p in again.pages for q in p.parts] == [
        q.seal for p in pm.pages for q in p.parts
    ]


def test_mask_hides_leaked_text():
    t = tamper(3, kinds=("redaction-leak",))
    plain = next(f for f in check_integrity(t.pdf) if f.kind == "redaction-leak")
    masked = next(f for f in check_integrity(t.pdf, mask=True) if f.kind == "redaction-leak")
    text = dict(plain.evidence)["text"]
    assert text in plain.detail and text not in masked.detail
    assert "masked" in masked.detail and dict(masked.evidence)["text"] == "[masked]"
