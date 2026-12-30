"""Provisions: records, the tree of points, coverage and the library's documents (#639)."""

import json
from pathlib import Path

import pytest

from ictdesign import provisions
from ictdesign.data import DataError
from ictdesign.problems import errors, warnings
from ictdesign.provisions import (
    COVERAGES,
    KINDS,
    OUTCOMES,
    Deviation,
    Provision,
    applies,
    assess,
    check,
    covering,
    document,
    documents,
    dumps,
    dumps_all,
    editions,
    from_dict,
    load,
    load_all,
    loads,
    loads_all,
    provision,
    resolves,
    results_from_findings,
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
        lines.append(f"{k} = {json.dumps(v)}" if isinstance(v, str) else f"{k} = {v}")
    return "\n[[provision]]\n" + "\n".join(lines) + "\n"


def test_a_clause_breaks_out_into_discrete_points():
    d = doc(row("9.3") + row("9.3/1") + row("9.3/1/a", coverage="covered", check="manual")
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
    d = doc(row("p") + row("p/1", coverage="covered", check="manual")
            + row("p/2", coverage="out-of-scope")  # fmt: skip
            + row("q") + row("q/1", coverage="covered", check="manual") + row("q/2")
            + row("r") + row("r/1", coverage="out-of-scope"))  # fmt: skip
    assert d.coverage_of("p") == "covered"  # out of scope is left out
    assert d.coverage_of("q") == "partial"
    assert d.coverage_of("r") == "out-of-scope"
    assert d.coverage_of("q/2") == "not-covered"  # a point that gives none


def test_coverage_counts_discrete_points_only():
    d = doc(row("p") + row("p/1", coverage="covered", check="manual") + row("p/2", "recommendation")
            + row("p/3", "recommendation", coverage="partial", check="manual"))  # fmt: skip
    c = d.coverage()
    assert c.total("requirement") == 1 and c.total("recommendation") == 2
    assert str(c) == ("requirements: 1 of 1 covered\n"
                      "recommendations: 0 of 2 covered, 1 partial, 1 not covered")  # fmt: skip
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
        + row("b", coverage="covered", check="manual")
        + row("b/1")  # fmt: skip
        + row("c", coverage="covered")
        + row("d", "information", check="manual")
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
    with pytest.raises(DataError, match="there are nesc, nfpa-70"):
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


# ---------------------------------------------------------------- phase 2: outcomes


def tree(combine="all", n=0):
    extra = {"combine": combine} | ({"n": n} if n else {})
    return doc(row("p", **extra) + row("p/1") + row("p/2") + row("p/3"))


@pytest.mark.parametrize(("combine", "n", "results", "expected"), [
    ("all", 0, {"p/1": True, "p/2": True, "p/3": True}, "met"),
    ("all", 0, {"p/1": True, "p/2": False, "p/3": True}, "missed"),
    ("all", 0, {"p/1": True, "p/2": None, "p/3": True}, "unknown"),
    ("all", 0, {"p/1": True, "p/2": True}, "unknown"),  # p/3 not given
    ("any", 0, {"p/1": False, "p/2": True, "p/3": False}, "met"),
    ("any", 0, {"p/1": False, "p/2": False, "p/3": False}, "missed"),
    ("any", 0, {"p/1": False, "p/2": False}, "unknown"),
    ("n_of", 2, {"p/1": True, "p/2": False, "p/3": True}, "met"),
    ("n_of", 2, {"p/1": True, "p/2": False, "p/3": False}, "missed"),
    ("n_of", 2, {"p/1": True, "p/2": False}, "unknown"),
])  # fmt: skip
def test_a_parent_combines_its_children(combine, n, results, expected):
    assert assess(tree(combine, n), results).outcome("p") == expected


def test_a_parents_own_result_wins_and_counts_as_one_point():
    a = assess(tree(), {"p": True})
    assert a.outcome("p") == "met" and a.outcome("p/1") == "unknown"
    assert [p.point for p in a.assessed()] == ["p"]
    assert str(a) == "requirements: 1 of 1 met"


def test_deviations_set_aside_what_is_missed_or_unknown():
    d = Deviation("p/2", "owner's choice", "Owner")
    a = assess(tree(), {"p/1": True, "p/2": False, "p/3": True}, deviations=[d])
    assert a.outcome("p/2") == "deviation" and a.outcome("p") == "deviation"
    [v] = a.problems()
    assert (v.kind, v.severity, v.source) == ("variance", "warning", "std:b/p/2")
    assert "owner's choice, accepted by Owner): a variance" in v.message
    # a provision that is met stays met
    assert assess(tree(), {"p/2": True}, deviations=[d]).outcome("p/2") == "met"


def test_missed_points_are_errors_or_warnings_by_kind():
    d = doc(row("a") + row("a/1") + row("a/2", "recommendation") + row("b", "information")
            + row("b/1", "recommendation", clause="4.2"))  # fmt: skip
    a = assess(d, {"a/1": False, "a/2": False, "b/1": False})
    found = [(p.source, p.severity) for p in a.problems()]
    assert found == [("std:b/a/1", "error"), ("std:b/a/2", "warning"), ("std:b/b/1", "warning")]
    assert "(4.2) is not met" in a.problems()[2].message
    assert str(a) == "requirements: 0 of 1 met, 1 missed\nrecommendations: 0 of 2 met, 2 missed"


def test_a_choice_that_fails_is_reported_once_at_the_parent():
    a = assess(tree("any"), {"p/1": False, "p/2": False, "p/3": False})
    assert [p.source for p in a.problems()] == ["std:b/p"]
    assert not assess(tree("any"), {"p/1": False, "p/2": True}).problems()


def test_applies_when_reads_the_designs_context():
    d = doc(
        row("p", applies_when="availability_class >= 3")
        + row("p/1")
        + row("q")
        + row("q/1", applies_when="space = 'computer-room'")
        + row("q/2")
    )
    a = assess(d, {"p/1": False, "q/2": True}, {"availability_class": 2, "space": "office"})
    assert a.outcome("p") == a.outcome("p/1") == "not-applicable"  # the parent's condition
    assert a.outcome("q/1") == "not-applicable" and a.outcome("q") == "met"
    assert not a.problems() and str(a) == "requirements: 1 of 1 met"
    assert applies(d["p"], {"availability_class": 4}) and not applies(d["p"], {})


def test_a_condition_that_cant_be_read_is_refused():
    with pytest.raises(DataError, match="applies_when can't be read"):
        doc(row("p", applies_when="availability_class >="))


def test_permissions_and_information_have_no_outcome():
    a = assess(doc(row("a", "permission") + row("b", "information") + row("b/1", "permission")))
    assert a.outcome("a") == a.outcome("b") == "no-outcome"
    assert not a.assessed() and str(a) == ""


def test_results_and_deviations_name_real_provisions():
    with pytest.raises(DataError, match="no provision “x”"):
        assess(tree(), {"x": True})
    with pytest.raises(DataError, match="no provision “y”"):
        assess(tree(), deviations=[Deviation("y", "r")])


def test_rows_give_every_outcome_in_walk_order():
    a = assess(tree(), {"std:b/p/1": True}, deviations=[Deviation("p/2", "why")])
    rows = a.rows()
    assert [r["outcome"] for r in rows] == ["unknown", "met", "deviation", "unknown"]
    assert rows[2]["deviation"] == "why" and {r["outcome"] for r in rows} <= set(OUTCOMES)


def test_hand_assessment_of_the_nec_file():
    # 110.26(A): depth and width met, height missed, so working space is missed and only
    # the height is reported; the communications rules are not yet known.
    nec = document("nfpa-70")
    a = assess(nec, {"working-space/depth": True, "working-space/width": True,
                     "working-space/height": False})  # fmt: skip
    assert [p.source for p in a.problems()] == ["nfpa-70:2023/working-space/height"]
    assert str(a) == "requirements: 2 of 8 met, 1 missed, 5 not yet known"


# ---------------------------------------------------------------- phase 3: checks


def test_check_names_resolve_to_the_library():
    assert resolves("manual") and resolves("routing.rules:keepout")
    assert resolves("spaces.clearances.working_space")
    assert not resolves("routing.rules:nope") and not resolves("spaces.clearances.nope")
    assert not resolves("nope.module") and not resolves("working_space")
    [p] = check(doc(row("a", check="spaces.nope")))
    assert (p.kind, p.severity) == ("check", "error") and "doesn't have" in p.message


def test_provisions_by_id():
    assert provision("tia-569:e/pathways/firestop").coverage == "partial"
    with pytest.raises(DataError, match="the library has nfpa-70:2023"):
        provision("nfpa-70:2020/working-space")
    with pytest.raises(DataError):
        provision("nfpa-70:2023/nope")


def _rows(name, table):
    from ictdesign.data import rows

    return rows(name, table)


def test_every_routing_rule_check_names_a_real_rule():
    # The rules don't list their provisions: that would change the routing stamps. Each
    # provision names its rule, and covering() finds them from the rule's side.
    slugs = {r["slug"] for r in _rows("routing_rules", "rule")}
    found = [p for s in documents() for p in document(s) if p.check.startswith("routing.rules:")]
    assert found and all(p.check.removeprefix("routing.rules:") in slugs for p in found)
    assert {p.id for p in covering("routing.rules:shared-with-power")} == {
        "nfpa-70:2023/communications/separate-from-power",
        "nfpa-70:2023/communications/fiber-separate-from-power",
    }


def test_working_space_rows_name_their_provisions():
    for r in _rows("clearances", "working_space"):
        for pid in r["provisions"]:
            assert provision(pid).check == "spaces.clearances.working_space"


class F:  # a routing.rules.Finding, as far as results_from_findings reads one
    def __init__(self, rule, action):
        self.rule, self.action = rule, action


def test_routing_findings_become_results():
    tia = document("tia-569")
    found = [F("keepout", "pruned"), F("power-separation", "penalty"), F("firestop", "problem")]
    r = results_from_findings(tia, found)
    assert r == {"pathways/clear-of-other-services": True, "pathways/lighting-separation": True,
                 "pathways/power-separation": False, "pathways/stacking-depth": True,
                 "pathways/firestop": False}  # fmt: skip
    assert results_from_findings(tia, [], rules=["keepout"]) == {
        "pathways/clear-of-other-services": True
    }
    a = assess(tia, r)
    assert [(p.source, p.severity) for p in a.problems()] == [
        ("tia-569:e/pathways/power-separation", "warning"),
        ("tia-569:e/pathways/firestop", "error")]  # fmt: skip


def test_real_routing_findings_feed_an_assessment():
    from ictdesign.routing import build, shortest
    from ictdesign.routing.catalog import fixture

    f = fixture("S3")  # a keep-out in the way: the route goes around it
    g = build(f.layout)
    rules = f.make_rules()
    route = shortest(g, f.a, f.b, rules=rules)
    findings = rules.pruned(g) + rules.check(route)
    a = assess(document("tia-569"), results_from_findings(document("tia-569"), findings))
    assert a.outcome("pathways/clear-of-other-services") == "met"


# ---------------------------------------------------------------- phase 4: sheets


def test_coverage_table_filters_and_writes_csv():
    from ictdesign.provisions import coverage_table

    nec = document("nfpa-70")
    t = coverage_table(nec)
    assert len(t.rows) == len(nec) and t.rows[0][:3] == (
        "working-space",
        "110.26(A)",
        "requirement",
    )
    assert t.notes[0] == "requirements: 7 of 8 covered, 1 partial"
    only = coverage_table(nec, kind="information")
    assert [r[0] for r in only.rows] == ["communications"]
    both = coverage_table(document("tia-569"), kind=["requirement", "recommendation"],
                          authority="standard", coverage=("covered",))  # fmt: skip
    assert [r[0] for r in both.rows] == [
        "pathways/clear-of-other-services",
        "pathways/lighting-separation",
        "pathways/power-separation",
        "pathways/stacking-depth",
    ]
    lines = t.csv().splitlines()
    assert lines[0] == "Point,Clause,Kind,Summary,Check,Coverage,Status" and len(lines) == 11


def test_assessment_table_shows_outcomes_and_deviations():
    from ictdesign.provisions import assessment_table

    tia = document("tia-569")
    a = assess(tia, {"pathways/power-separation": False},
               deviations=[Deviation("pathways/firestop", "sleeves reused")])  # fmt: skip
    t = assessment_table(a, title="T")
    by = {r[0]: r for r in t.rows}
    assert by["pathways/power-separation"][4] == "missed"
    assert by["pathways/firestop"][4:] == ("deviation", "sleeves reused")
    assert t.title == "T" and t.notes == str(a).splitlines()


def test_coverage_sheets_number_on_from_the_first():
    from ictdesign.draw.sheets import Project, SheetSet
    from ictdesign.provisions import coverage_sheets

    s = SheetSet(Project("P"), [], paper="ANSI A", cover=False, index_number="")
    big = doc(row("a") + "".join(row(f"a/{i}") for i in range(80)))
    sheets = coverage_sheets(s, big, "T-901")
    assert len(sheets) > 1
    assert [x.number for x in sheets] == [f"T-9{n:02d}" for n in range(1, len(sheets) + 1)]
    assert sum(len(x.tables[0][0].rows) for x in sheets) == 81
    assert sheets[1].tables[0][0].title.endswith("(continued)")


def test_not_applicable_points_and_their_children_skip_the_assessment():
    doc = document("nfpa-70")
    a = assess(doc, {"working-space/depth": False}, not_applicable=["working-space"])
    assert a.outcome("working-space") == "not-applicable"
    assert a.outcome("working-space/depth") == "not-applicable"


# Editions, releases and fingerprints


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    """The library's provisions folder, replaced by an invented standard in two editions."""
    from ictdesign import provisions

    def write(name, slug, edition, release=0):
        head = (f'[document]\nslug = "{slug}"\nname = "Invented"\nedition = "{edition}"\n'
                f'release = {release}\nsource = "test"\n')  # fmt: skip
        (tmp_path / name).write_text(head + row("aisle", check="manual"), encoding="utf-8")

    monkeypatch.setattr(provisions, "_folder", lambda: tmp_path)
    for cached in (provisions._data, provisions._read):
        cached.cache_clear()
    yield write
    for cached in (provisions._data, provisions._read):
        cached.cache_clear()


def test_a_document_has_several_editions(shelf):
    shelf("inv-100.2019.toml", "inv-100", "2019")
    shelf("inv-100.2024.toml", "inv-100", "2024")
    assert documents() == ["inv-100"]
    assert editions("inv-100") == ["2019", "2024"]
    assert document("inv-100", "2019").edition == "2019"
    assert provision("inv-100:2024/aisle").edition == "2024"
    assert provision("inv-100:2019/aisle").edition == "2019"
    with pytest.raises(DataError, match="there are 2019, 2024"):
        document("inv-100", "2014")
    with pytest.raises(DataError, match="name one"):  # no list says which is current
        document("inv-100")


def test_the_current_edition_is_the_default(shelf):
    shelf("nfpa-70.2023.toml", "nfpa-70", "2023")
    shelf("nfpa-70.2026.toml", "nfpa-70", "2026")
    assert document("nfpa-70").edition == "2026"  # data/references.toml says so
    assert [p.edition for p in covering("manual")] == ["2026"]


def test_load_all_reads_a_folder(shelf, tmp_path):
    shelf("b.toml", "inv-100", "2024", 2)
    shelf("a.toml", "inv-100", "2024", 1)
    shelf("c.toml", "inv-100", "2019", 4)
    assert [(d.edition, d.release) for d in load_all(tmp_path)] == [
        ("2019", 4), ("2024", 1), ("2024", 2)]  # fmt: skip
    shelf("d.toml", "inv-100", "2024", 2)
    with pytest.raises(DataError, match=r"b\.toml and d\.toml both hold inv-100:2024 release 2"):
        load_all(tmp_path)
    with pytest.raises(DataError, match="no folder"):
        load_all(tmp_path / "nowhere")


def test_one_file_holds_many_documents(tmp_path):
    """Every library document survives a trip through one file, and nothing about it changes."""
    docs = [document(slug, edition) for slug in documents() for edition in editions(slug)]
    text = dumps_all(docs)
    assert loads_all(text) == docs
    assert [d.fingerprint for d in loads_all(text)] == [d.fingerprint for d in docs]
    (tmp_path / "all.toml").write_text(text, encoding="utf-8")
    by_id = sorted(docs, key=lambda d: (d.slug, d.edition.lower(), d.release))
    assert load_all(tmp_path) == load_all(tmp_path / "all.toml") == by_id
    with pytest.raises(DataError, match="loads_all"):
        loads(text)
    assert loads_all(dumps(docs[0])) == [docs[0]]  # a file of one document reads the same way


def test_the_library_finds_documents_that_share_a_file(shelf, tmp_path):
    shelf("one.toml", "inv-100", "2019")
    shelf("two.toml", "inv-200", "2024")
    shelf("three.toml", "inv-100", "2024")
    text = dumps_all(load_all(tmp_path))
    for old in tmp_path.glob("*.toml"):
        old.unlink()
    (tmp_path / "standards.toml").write_text(text, encoding="utf-8")
    assert documents() == ["inv-100", "inv-200"]
    assert editions("inv-100") == ["2019", "2024"]
    assert provision("inv-200:2024/aisle").edition == "2024"


def test_a_file_of_many_documents_says_which_one_is_wrong():
    one = document("osha-1910-303")
    with pytest.raises(DataError, match="holds osha-1910-303:2007 release 0 twice"):
        loads_all(dumps_all([one, one]))
    with pytest.raises(DataError, match="document osha-1910-303 can't be read"):
        loads_all(dumps_all([one]).replace('kind = "requirement"', 'kind = "rule"'))
    with pytest.raises(DataError, match="unknown table “provision”"):
        loads_all('[[document]]\nslug = "a"\n\n[[provision]]\npoint = "b"\n')
    with pytest.raises(DataError, match="not a \\[\\[document"):
        loads_all("document = [1]")
    with pytest.raises(DataError, match="has no documents"):
        loads_all("document = []")
    with pytest.raises(DataError, match="no documents to write"):
        dumps_all([])


def test_the_fingerprint_follows_the_rows_not_the_layout():
    text = HEAD + row("aisle") + (
        '\n[[provision.value]]\nname = "width_mm"\nop = ">="\nvalue = 1300\n')  # fmt: skip
    a = loads(text)
    assert loads("# a comment\n" + text).fingerprint == a.fingerprint
    assert loads(text.replace("1300", "1300.0")).fingerprint == a.fingerprint
    assert loads(dumps(a)).fingerprint == a.fingerprint
    assert loads(text.replace("1300", "1301")).fingerprint != a.fingerprint
    assert loads(text.replace('edition = "B"', 'edition = "B"\nrelease = 1')).fingerprint != (
        a.fingerprint)  # fmt: skip


def test_release_and_page_round_trip_and_are_checked():
    text = HEAD.replace('edition = "B"', 'edition = "B"\nrelease = 3') + row("a", page="88")
    d = loads(text)
    assert (d.release, d["a"].page) == (3, "88")
    assert loads(dumps(d)) == d and from_dict(d.to_dict()) == d
    assert "release" not in doc(row("a")).to_dict()["document"]
    with pytest.raises(DataError, match="release is a whole number"):
        loads(text.replace("release = 3", "release = -1"))
    with pytest.raises(DataError, match="page is text"):
        loads(text.replace('"88"', "88"))


# --- exceptions, clause types and cases ----------------------------------------------------------

RULE = """
[document]
slug = "inv"
name = "An invented standard"
edition = "1"
source = "Written for this test"

[[provision]]
point = "room"
kind = "requirement"
summary = "Rooms"
applies_when = "staffed"
source = "1"

[[provision]]
point = "room/aisle"
kind = "requirement"
summary = "Aisles wide enough"
exceptions = "Small rooms"
except_when = "area_m2 < 10"
clause_type = "checkable"
source = "1.1"

[[provision.value]]
name = "width_mm"
op = ">="
value = 1200
when = "not raised_floor"

[[provision.value]]
name = "width_mm"
op = ">="
value = 1500
when = "raised_floor"

[[provision.value]]
name = "width_mm"
op = "<"
value = 3000

[[provision.case]]
name = "slab"
given = { staffed = true, area_m2 = 40.5, raised_floor = false, width_mm = 1200, "a b" = "x" }
expect = "met"
"""
ROOM = {"staffed": True, "area_m2": 40, "raised_floor": False, "width_mm": 1300}


@pytest.mark.parametrize(
    ("given", "outcome", "why", "at_limit"),
    [
        ({}, "met", "at least 1200 and less than 3000", ()),
        ({"width_mm": 1200}, "met", "1200", ("width_mm",)),
        ({"width_mm": 1199}, "missed", "at least 1200", ()),
        ({"width_mm": 3000}, "missed", "less than 3000", ("width_mm",)),
        ({"raised_floor": True}, "missed", "at least 1500", ()),
        ({"area_m2": 9}, "not-applicable", "excepted when area_m2 < 10", ()),
        ({"staffed": False}, "not-applicable", "applies only when staffed", ()),
        ({"staffed": None}, "unknown", "staffed is not given", ()),
        ({"area_m2": None}, "unknown", "area_m2 is not given", ()),
        ({"raised_floor": None}, "unknown", "raised_floor is not given", ()),
        ({"raised_floor": None, "width_mm": 3100}, "missed", "less than 3000", ()),
        ({"width_mm": None}, "unknown", "width_mm is not given", ()),
        ({"width_mm": "wide"}, "unknown", "not a number", ()),
    ],
)
def test_judge_works_out_an_outcome_and_never_passes_what_is_missing(given, outcome, why, at_limit):
    fields = {k: v for k, v in (ROOM | given).items() if v is not None}
    j = provisions.judge(loads(RULE), "room/aisle", fields)
    assert (j.outcome, j.at_limit) == (outcome, at_limit)
    assert why in j.why


def test_at_the_limit_is_said_of_the_quantity_that_decides():
    doc = document("osha-1910-303")
    panel = {"voltage_to_ground_v": 277, "equipment_width_mm": 600, "door_opening_deg": 90}
    got = [provisions.judge(doc, "working-space/width", panel | {"width_mm": w}).at_limit
           for w in (700, 762, 800)]  # fmt: skip
    assert got == [(), ("width_mm", "door_opening_deg"), ("door_opening_deg",)]


def test_two_limits_at_once_or_none_are_unknown():
    doc = loads(RULE.replace('when = "not raised_floor"', 'when = "width_mm > 0"'))
    j = provisions.judge(doc, "room/aisle", ROOM | {"raised_floor": True})
    assert j.outcome == "unknown"
    assert "1200, 1500" in j.why
    assert provisions.judge(doc, "room", ROOM).outcome == "unknown"


def test_a_number_for_other_cases_does_not_apply():
    doc = loads(RULE.replace("value = 3000", 'value = 3000\nwhen = "raised_floor"'))
    doc = loads(provisions.dumps(doc).replace('"not raised_floor"', '"raised_floor and false"'))
    assert provisions.judge(doc, "room/aisle", ROOM).outcome == "not-applicable"


def test_an_exception_takes_a_provision_out_of_an_assessment():
    doc = loads(RULE)
    a = provisions.assess(doc, {"room/aisle": False}, {"staffed": True, "area_m2": 9})
    assert a.outcome("room/aisle") == "not-applicable"
    a = provisions.assess(doc, {"room/aisle": False}, {"staffed": True})
    assert a.outcome("room/aisle") == "missed"  # an exception nobody claimed doesn't excuse it


def test_cases_and_exceptions_round_trip():
    doc = loads(RULE)
    assert loads(provisions.dumps(doc)) == doc
    assert provisions.from_dict(json.loads(json.dumps(doc.to_dict()))) == doc
    assert hash(doc["room/aisle"]) == hash(loads(RULE)["room/aisle"])
    plain = loads(RULE.split("[[provision.case]]")[0])
    assert plain.fingerprint != doc.fingerprint


@pytest.mark.parametrize(
    ("old", "new", "fault"),
    [
        ('expect = "met"', 'expect = "pass"', "expect is one of met"),
        ('expect = "met"', 'expect = "met"\nwhy = "x"', "unknown key “why”"),
        ("area_m2 = 40.5", "area_m2 = [1]", "area_m2 is a number, text"),
        ('"checkable"', '"easy"', "clause_type is one of"),
        ('"area_m2 < 10"', '"area_m2 <"', "except_when can't be read"),
    ],
)
def test_a_bad_case_or_exception_is_refused(old, new, fault):
    with pytest.raises(DataError, match=fault):
        loads(RULE.replace(old, new))
    with pytest.raises(DataError, match="no given"):
        loads(RULE.replace("given = {", "# {"))
