"""The list of data rows that need validation, and writing the answers back."""

import tomllib
from dataclasses import replace
from importlib import resources

import pytest

from ictdesign import validation
from ictdesign.provisions import AUTHORITIES
from ictdesign.validation import Answer, ValidationError, apply, kind_of, pending

DATA = resources.files("ictdesign.data")
TRACK = "busway:support/track"


def item(name=TRACK):
    return next(i for i in pending() if i.id == name)


def answer(i, **kw):
    return Answer(i.id, i.fingerprint, **{"checked": "2027-01-04", **kw})


def marked(value):
    """How many sources say "needs validation", at any depth."""
    if isinstance(value, dict):
        own = "needs validation" in str(value.get("source", "")).lower()
        return own + sum(marked(v) for v in value.values())
    return sum(marked(v) for v in value) if isinstance(value, list) else 0


def test_every_marked_row_is_listed_once():
    items = pending()
    texts = validation._files()
    assert len(items) == sum(marked(tomllib.loads(t)) for t in texts.values()) > 1000
    assert len({i.id for i in items}) == len(items)


def test_item_points_at_its_row():
    i = item()
    line = DATA.joinpath("busway.toml").read_text(encoding="utf-8").splitlines()[i.line - 1]
    assert line == "[[support]]" and i.table == "support"
    assert i.fields == {"slug": "track", "span_in": 60, "section_ft": 13}
    assert "SL-709272" in i.source


def test_planner_rows_come_first():
    flags = [i.planner for i in pending()]
    assert flags == sorted(flags, reverse=True) and any(flags) and not all(flags)
    assert {f"{stem}.toml" for stem in validation._PLANNER} <= set(validation._files())


def test_every_kind_is_known_and_no_start_is_given_twice():
    slugs = [k.slug for k in validation.kinds()]
    assert len(set(slugs)) == len(slugs) and set(AUTHORITIES) <= set(slugs)
    starts = validation._starts()
    assert {kind for _, kind in starts} <= set(slugs)
    assert len({start for start, _ in starts}) == len(starts)


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("NFPA 70 (2023) Table 310.16, as Eaton gives it", "code"),
        ("nec 300.22(C)", "code"),
        ("City of Houston HITS 27 05 26; needs validation", "owner"),
        ("UFGS 27 05 26 (November 2025), Section 2.3.4.1", "specification"),
        ("ANSI/TIA-607, as in City of Houston HITS 27 05 26", "standard"),
        ("Our own practice", "practice"),
        ("Provisional: NVIDIA DGX SuperPOD reference architecture", "maker"),
        ("Provisional: AMD Helios, assumed", "practice"),
        ("A letter that cites NFPA 70", ""),
    ],
)
def test_kind_is_that_of_the_document_cited_first(source, kind):
    assert kind_of(source) == kind


def test_the_longest_start_that_fits_counts(monkeypatch):
    rows = [{"kind": "maker", "starts": ["ACME"]}, {"kind": "standard", "starts": ["Acme code"]}]
    monkeypatch.setattr(validation, "_data_rows", lambda *_: rows)
    found = validation._starts.__wrapped__()
    assert found == [("acme code", "standard"), ("acme", "maker")]


def test_nearly_every_row_has_a_kind():
    items = pending()
    assert all(i.kind == kind_of(i.source) for i in items)
    assert sum(not i.kind for i in items) < 0.05 * len(items)


def test_every_row_can_be_answered():
    items = pending()
    changed = apply(answer(i, where="page 4") for i in items)
    assert set(changed) == {i.file for i in items}
    assert sum(marked(tomllib.loads(t)) for t in changed.values()) == 0


def test_only_the_answered_lines_change():
    i = item()
    before = DATA.joinpath("busway.toml").read_text(encoding="utf-8").splitlines()
    after = apply([answer(i, fields={"span_in": 48.5})])["busway.toml"].splitlines()
    differ = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
    assert len(differ) == 2 and differ[0] == ("span_in = 60", "span_in = 48.5")
    assert "(checked 2027-01-04)" in differ[1][1]


def test_a_comment_after_a_value_stays(monkeypatch):
    text = (
        '[[a]]\nslug = "x"\nname = "one # two" # why\nw_mm = 5.30# as sold\n'
        'source = "S (needs validation)"\n'
    )
    monkeypatch.setattr(validation, "_files", lambda: {"a.toml": text})
    (i,) = pending()
    out = apply([answer(i, fields={"name": 'a "b"', "w_mm": 6})])["a.toml"]
    assert out.splitlines()[2:4] == ['name = "a \\"b\\"" # why', "w_mm = 6# as sold"]


def test_nested_rows_are_told_apart(monkeypatch):
    row = '[[a.b]]\nw_mm = {}\nsource = "S, needs validation"\n'
    text = f'[[a]]\nslug = "x"\n{row.format(1)}[[a]]\nslug = "y"\n{row.format(2)}{row.format(3)}'
    monkeypatch.setattr(validation, "_files", lambda: {"a.toml": text})
    assert [i.fields["w_mm"] for i in pending()] == [1, 2, 3]
    assert len({i.id for i in pending()}) == 3


def test_the_licensing_check_stays_open(monkeypatch):
    text = '[a]\nsource = "S (needs validation and the licensing check)"\n'
    monkeypatch.setattr(validation, "_files", lambda: {"a.toml": text})
    out = apply([answer(pending()[0], where="page 2")])["a.toml"]
    assert "(checked 2027-01-04, page 2; needs the licensing check)" in out


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"id": "busway:support/none"}, "not waiting"),
        ({"fingerprint": "sha256:0"}, "has changed"),
        ({"checked": "yesterday"}, "not a date"),
        ({"where": "needs validation"}, "where it was checked"),
        ({"fields": {"depth_in": 2}}, "no field depth_in"),
        ({"fields": {"span_in": "48"}}, "can't become"),
        ({"fields": {"span_in": True}}, "can't become"),
        ({"fields": {"span_in": float("nan")}}, "can't become"),
        ({"fields": {"source": "mine"}}, "by hand"),
    ],
)
def test_answers_that_are_refused(change, message):
    with pytest.raises(ValidationError, match=message):
        apply([replace(answer(item()), **change)])


def test_one_answer_for_each_row():
    with pytest.raises(ValidationError, match="answered 2 times"):
        apply([answer(item()), answer(item())])
