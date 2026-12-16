"""Provisions: records, the tree of points, coverage and the library's documents (#639)."""

from pathlib import Path

import pytest

from ictdesign.data import DataError
from ictdesign.problems import errors, warnings
from ictdesign.provisions import (
    COVERAGES,
    KINDS,
    Provision,
    check,
    document,
    documents,
    load,
    loads,
)

HEAD = """
[document]
slug = "std"
name = "A standard"
edition = "B"
source = "test"
"""


def doc(rows: str, head: str = HEAD):
    return loads(head + rows)


def row(point, kind="requirement", **extra):
    lines = [f'point = "{point}"', f'kind = "{kind}"', f'summary = "{point}"', 'source = "t"']
    for k, v in extra.items():
        lines.append(f"{k} = {v!r}".replace("'", '"') if isinstance(v, str) else f"{k} = {v}")
    return "\n[[provision]]\n" + "\n".join(lines) + "\n"


def test_a_clause_breaks_out_into_discrete_points():
    d = doc(row("9.3") + row("9.3/1") + row("9.3/1/a", coverage="covered", check="x")
            + row("9.3/1/b", "recommendation") + row("9.3/2", "permission"))  # fmt: skip
    assert [p.point for p in d.children("9.3")] == ["9.3/1", "9.3/2"]
    assert [p.point for p in d.leaves()] == ["9.3/1/a", "9.3/1/b", "9.3/2"]
    assert [d.depth(p) for p in d.walk()] == [0, 1, 2, 2, 1]
    assert d["9.3/1/b"].parent == "9.3/1"
    assert d["std:b/9.3/1/b"] is d["9.3/1/b"]  # by id too, edition in lower case
    assert d.id == "std:b" and d.edition == "B"


def test_kinds_set_verb_and_severity():
    found = {k: Provision("d", "1", "p", k, "s", "t") for k in KINDS}
    assert [found[k].verb for k in KINDS] == ["shall", "should", "may", ""]
    assert [found[k].severity for k in KINDS] == ["error", "warning", None, None]


def test_authority_comes_from_the_document_unless_a_row_says():
    d = doc(row("a") + row("b", authority="code"), HEAD + 'authority = "owner"\n')
    assert d["a"].authority == "owner" and d["b"].authority == "code"


def test_a_parents_coverage_comes_from_its_children():
    d = doc(row("p") + row("p/1", coverage="covered", check="x")
            + row("p/2", coverage="out-of-scope")  # fmt: skip
            + row("q") + row("q/1", coverage="covered", check="x") + row("q/2")
            + row("r") + row("r/1", coverage="out-of-scope"))  # fmt: skip
    assert d.coverage_of("p") == "covered"  # out of scope is left out
    assert d.coverage_of("q") == "partial"
    assert d.coverage_of("r") == "out-of-scope"
    assert d.coverage_of("q/2") == "not-covered"  # a point that gives none


def test_coverage_counts_discrete_points_only():
    d = doc(row("p") + row("p/1", coverage="covered", check="x") + row("p/2", "recommendation")
            + row("p/3", "recommendation", coverage="partial", check="x"))  # fmt: skip
    c = d.coverage()
    assert c.total("requirement") == 1 and c.total("recommendation") == 2
    assert str(c) == ("requirement: 1 of 1 covered\n"
                      "recommendation: 0 of 2 covered, 1 partial, 1 not covered")  # fmt: skip
    rows = d.coverage_rows()
    assert [r["depth"] for r in rows] == ["0", "1", "1", "1"]
    assert rows[0]["coverage"] == "partial" and rows[0]["id"] == "std:b/p"


@pytest.mark.parametrize(("rows", "fault"), [
    (row("a", "must"), "kind is one of"),
    (row("a") + row("a"), "given twice"),
    (row("a/b"), "parent “a”"),
    (row("a//b"), "single slashes"),
    (row("a", coverage="done"), "coverage is one of"),
    (row("a", combine="most"), "combine is one of"),
    (row("a", status="ok"), "status is one of"),
    (row("a", text="quoted"), "unknown key “text”"),
    ("", "no [[provision]] rows"),
])  # fmt: skip
def test_a_bad_file_is_refused_with_its_faults(rows, fault):
    with pytest.raises(DataError, match="can't be read") as e:
        doc(rows)
    assert fault in str(e.value)


def test_every_fault_is_listed_at_once():
    with pytest.raises(DataError) as e:
        loads('[document]\nslug = "s"\n' + row("a", "must") + row("b/c"))
    text = str(e.value)
    assert "no name" in text and "no edition" in text and "kind is one of" in text
    assert "parent “b”" in text


def test_not_a_document():
    with pytest.raises(DataError, match="not TOML"):
        loads("[document")
    with pytest.raises(DataError, match=r"no \[document\]"):
        loads(row("a"))


def test_check_finds_what_a_reviewer_should_look_at():
    d = doc(
        row("a", combine="n_of", n=3)
        + row("a/1")
        + row("a/2")
        + row("b", coverage="covered", check="x")
        + row("b/1")  # fmt: skip
        + row("c", coverage="covered")
        + row("d", "information", check="x")
    )
    found = check(d)
    assert [p.refs[0] for p in errors(found)] == ["std:b/a"]
    assert {p.refs[0] for p in warnings(found)} == {"std:b/b", "std:b/c", "std:b/d"}
    assert all(p.source == p.refs[0] for p in found)


def test_load_reads_a_projects_own_file(tmp_path: Path):
    f = tmp_path / "owner.toml"
    f.write_text(HEAD + row("a"), encoding="utf-8")
    assert load(f)["a"].id == "std:b/a"
    f.write_text("[document]\n", encoding="utf-8")
    with pytest.raises(DataError, match=r"owner\.toml"):
        load(f)


def test_unknown_document():
    with pytest.raises(DataError, match="there are nfpa-70"):
        document("nope")


@pytest.mark.parametrize("slug", documents())
def test_the_librarys_documents_read_and_pass_their_own_check(slug):
    d = document(slug)
    assert d.slug == slug and not check(d)
    for p in d:
        assert p.status == "proposed"  # until Eron reviews them
        assert p.source.strip() and p.summary.strip()
        assert d.coverage_of(p.point) in COVERAGES


def test_the_first_documents_mirror_the_rules_already_cited():
    assert {"nfpa-70", "tia-569"} <= set(documents())
    nec = document("nfpa-70")
    assert nec["working-space/depth"].clause == "110.26(A)(1)"
    assert nec.coverage_of("working-space") == "covered"
    assert document("tia-569")["pathways/power-separation"].severity == "warning"
