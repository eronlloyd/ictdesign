"""Versions in a design's file (``ictdesign.versions``): the V rules of docs/standards/format.md."""

import hashlib
import io
import json
from dataclasses import replace

import pytest

from ictdesign import cli, design, package, serialize, versions
from ictdesign.design import Design, RackRef, add_rack, connect, move, place
from ictdesign.markups.design import DesignMarkup, DesignMarkups, MarkupReply
from ictdesign.package import Package
from ictdesign.spaces import placing
from ictdesign.versions import (
    Round,
    VersionError,
    at,
    check,
    diff,
    find,
    restore,
    round_note,
    rounds,
    save,
    unsaved,
)

ROOM = placing.from_text("""
room TR-1, 12 ft x 10 ft
rack R1, generic-2-post-45u, facing south
  rear 24 in from north wall
  left 30 in from west wall
""")
RACKS = place(add_rack(Design("TR-1"), "R1", "generic-2-post-45u"), "R1", "patch-panel-24-1u",
              45, name="PP-A")  # fmt: skip


def a_design() -> Package:
    p = package.package("TR-1", ROOM, RACKS, DesignMarkups((DesignMarkup(1, "dot", ((0, 0),)),)))
    newer = b'{"format": "ictdesign.future", "schema": 1, "b": 1.0, "a": 2}\n'
    return Package(p.name, p.records, {"photos/a.jpg": b"\xff\xd8", "future.ict.json": newer})


def names(p):
    return [v.name for v in versions.versions(p)]


def messages(old, new):
    return [c.message for c in diff(old, new)]


def with_file(p, path, data):
    files = {k: v for k, v in p.files.items() if k != path}
    return replace(p, files=files if data is None else {**files, path: data})


# --- saving and opening --------------------------------------------------------------------------


def test_a_version_covers_every_file_of_the_design_and_survives_the_file():
    p = save(a_design(), "A", date="2026-12-25", by="Sam", note="First")
    v = find(p, "A")
    assert v.files.keys() == {"room-plan.ict.json", "design.ict.json", "markups.ict.json",
                              "photos/a.jpg", "future.ict.json"}  # fmt: skip
    assert (v.kind, v.parent, v.revision.issued) == ("checkpoint", "", "2026-12-25")
    back = package.loads(package.dumps(p))
    assert back == p and at(back, "A") == a_design()
    assert back.only("room-plan") == ROOM  # the copies are not taken for the design
    assert back.unknown == ("future.ict.json",)


def test_saving_changes_nothing_of_the_design_and_keeps_each_file_once():
    p = a_design()
    one = save(p, "A")
    two = save(one, "B", purpose="For bid")
    before = package.contents(p)
    assert before.items() <= package.contents(two).items()
    assert len(two.files) == len(one.files)
    changed = save(two.replace(move(RACKS, "PP-A", 40)), "C")
    assert len(changed.files) == len(one.files) + 1
    assert list(changed.records)[-3:] == [f"versions/000{n}.ict.json" for n in (1, 2, 3)]


def test_hashes_are_what_another_program_would_work_out():
    p = save(a_design(), "A")
    v = find(p, "A")
    photo = hashlib.sha256(b"\xff\xd8").hexdigest()
    assert v.files["photos/a.jpg"] == f"sha256:{photo}"
    assert p.files[f"versions/objects/{photo}"] == b"\xff\xd8"
    text = b'{"a":2,"b":1,"format":"ictdesign.future","schema":1}'
    digest = hashlib.sha256(text).hexdigest()
    assert v.files["future.ict.json"] == f"sha256:{digest}"
    assert f"versions/objects/{digest}.json" in p.files


def test_unsaved_names_what_is_not_in_the_latest_version():
    p = a_design()
    assert len(unsaved(p)) == 5
    p = save(p, "A")
    assert unsaved(p) == ()
    p = with_file(p.replace(move(RACKS, "PP-A", 40)), "photos/a.jpg", None)
    assert unsaved(with_file(p, "new.txt", b"x")) == ("design.ict.json", "new.txt", "photos/a.jpg")


@pytest.mark.parametrize(
    ("name", "more", "why"),
    [
        (" ", {}, "name of 1 to 80"),
        ("x" * 81, {}, "name of 1 to 80"),
        ("a\nb", {}, "one line"),
        ("a", {}, "already"),
        ("B", {"purpose": "For fun"}, "not a purpose"),
        ("B", {"date": "yesterday"}, "not a date"),
        ("B", {"note": "x" * 3000}, "note under"),
    ],
)
def test_what_can_not_be_saved(name, more, why):
    with pytest.raises(VersionError, match=why):
        save(save(a_design(), "A"), name, **more)


def test_an_empty_design_has_nothing_to_save():
    with pytest.raises(VersionError, match="nothing"):
        save(Package("x"), "A")


# --- going back ----------------------------------------------------------------------------------


def test_restore_loses_nothing():
    p = save(a_design(), "A")
    edited = with_file(p.replace(move(RACKS, "PP-A", 40)), "new.txt", b"x")
    back = restore(edited, "A", date="2026-12-25", by="Sam")
    assert names(back) == ["A", "Before restoring A", "Restored from A"]
    assert back.only("design") == RACKS and "new.txt" not in back.files
    assert at(back, "Before restoring A").files["new.txt"] == b"x"
    assert not check(back) and not unsaved(back)
    again = restore(back, "A")  # nothing unsaved, and the name is taken
    assert names(again)[3:] == ["Restored from A (2)"]


def test_a_long_name_can_be_restored():
    p = save(a_design(), "x" * 80)
    assert len(names(restore(restore(p, "x" * 80), "x" * 80))) == 3


# --- what was changed afterwards -----------------------------------------------------------------


def test_a_changed_or_missing_copy_is_refused_and_saving_again_heals_it():
    p = save(a_design(), "A")
    where = next(k for k in p.files if k.startswith("versions/objects/") and k.endswith(".json"))
    for data, why in ((None, "missing"), (b"{}", "changed"), (b"\xff", "changed")):
        bad = with_file(p, where, data)
        with pytest.raises(VersionError, match=why):
            at(bad, "A")
        assert [x.kind for x in check(bad)] == ["version-copy"]
        assert not check(save(bad, "B"))


def test_a_copy_laid_out_another_way_is_the_same_copy():
    p = save(a_design(), "A")
    where = next(k for k in p.files if k.startswith("versions/objects/") and k.endswith(".json"))
    p = with_file(p, where, p.files[where].replace(b"\n", b"\r\n"))
    assert not check(p)


def test_a_version_changed_afterwards_breaks_the_chain():
    p = save(save(a_design(), "A"), "B")
    first = "versions/0001.ict.json"
    changed = replace(p.records[first], note="I never said that")
    bad = replace(p, records={**p.records, first: changed})
    assert [x.kind for x in check(bad)] == ["version-chain"]
    gone = replace(p, records={k: r for k, r in p.records.items() if k != first})
    assert [x.kind for x in check(gone)] == ["version-chain"]


@pytest.mark.parametrize(
    "path", ["ictdesign.toml", "versions/0001.ict.json", "Versions/x", "mimetype"]
)
def test_a_version_can_not_name_the_packages_own_files(path):
    data = {"format": "ictdesign.version", "schema": 1, "name": "A",
            "files": {path: "sha256:" + "0" * 64}}  # fmt: skip
    with pytest.raises(serialize.SerializationError, match="own files"):
        serialize.from_dict(data)


def test_a_version_that_names_a_file_outside_the_package_is_refused():
    p = save(a_design(), "A")
    v = find(p, "A")
    bad = replace(v, files={"../out.jpg": v.files["photos/a.jpg"]})
    with pytest.raises(VersionError, match="can't be"):
        at(replace(p, records={**p.records, "versions/0001.ict.json": bad}), "A")


# --- what changed, in words ----------------------------------------------------------------------


def test_diff_says_what_changed_in_each_part():
    marks = DesignMarkups((
        DesignMarkup(1, "dot", ((5, 0),), "Why?", open=False, replies=(MarkupReply("a", "b"),)),
        DesignMarkup(2, "dot", ((0, 0),), "Here"),
    ))  # fmt: skip
    old = a_design()
    new = old.replace(placing.place(ROOM, "R1", ["left 36 in from west wall"]))
    new = with_file(new.replace(move(RACKS, "PP-A", 40)).replace(marks), "photos/a.jpg", b"new")
    assert messages(old, with_file(new, "notes.txt", b"")) == [
        "R1 moves 6 in east.",
        "PP-A moves from U45 to U40 in rack R1.",
        "Markup 1 is closed.",
        "Markup 1 has 1 more reply.",
        "Markup 1 now says “Why?”.",
        "Markup 1 moves.",
        "Markup 2 is added: “Here”.",
        "notes.txt is added.",
        "photos/a.jpg is different.",
    ]
    assert "Markup 2 is deleted." in messages(new, old)
    assert messages(old, old) == []
    assert messages(old, save(old, "A")) == []


def test_an_edit_count_alone_is_no_difference_but_a_detail_is():
    old = a_design()
    assert messages(old, old.replace(replace(RACKS, revision=99))) == []
    marks = replace(old.only("markups"), last=9)
    assert messages(old, old.replace(marks)) == ["markups.ict.json is different in its details."]


def test_design_compare():
    d = connect(place(RACKS, "R1", "patch-panel-24-1u", 43, name="PP-B"), "PP-A 1 > PP-B 1")
    e = design.add_space(add_rack(d, "R2", "generic-2-post-45u"), "TR-1")
    r1, r2 = e.racks
    e = replace(
        e, name="New", cables=(),
        racks=(replace(r1, rack_type="generic-4-post-42u", power_budget_w=500.0, space="TR-1",
                       devices=r1.devices[1:]),
               replace(r2, devices=(replace(r1.devices[0], face="rear"),))),
    )  # fmt: skip
    assert [c.message for c in design.compare(d, e)] == [
        "The design is now named New.",
        "Space TR-1 is added.",
        "Rack R1 becomes a generic-4-post-42u.",
        "Rack R1 is now in TR-1.",
        "Rack R1's power budget is now 500 W.",
        "Rack R2 is added: generic-2-post-45u.",
        "PP-A moves from rack R1 to rack R2, U45 at the rear.",
        "Cable PP-A 1 > PP-B 1 is removed.",
    ]
    back = [c.message for c in design.compare(e, d)]
    assert {"Space TR-1 is removed.", "Rack R2 is removed.", "Rack R1 is now in no space.",
            "Rack R1's power budget is now no limit."} <= set(back)  # fmt: skip
    assert design.compare(d, d) == []


def test_two_unnamed_devices_in_one_place_are_told_apart():
    blank = design.DeviceRef("patch-panel-24-1u", None)
    one = Design(racks=(RackRef("R1", "generic-2-post-45u", devices=(blank,)),))
    two = Design(racks=(RackRef("R1", "generic-2-post-45u", devices=(blank, blank)),))
    assert [c.kind for c in design.compare(one, two)] == ["added"]


# --- canonical JSON (RFC 8785) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1e21, "1e+21"), (1e20, "100000000000000000000"), (1e-6, "0.000001"), (1.5e-7, "1.5e-7"),
        (-0.0, "0"), (40.0, "40"), (0.1, "0.1"), (1e-10, "1e-10"), (1e23, "1e+23"),
        (333333333.33333329, "333333333.3333333"), (True, "true"),
        ("\x0f\n\"é€", '"\\u000f\\n\\"é€"'),
        ({"\ufb33": 1, "\U0001f600": 2, "a": 3}, '{"a":3,"\U0001f600":2,"\ufb33":1}'),
    ],
)  # fmt: skip
def test_canonical_json_is_the_rfcs(value, text):
    assert serialize.canonical(value) == text


def test_canonical_json_has_no_nan():
    with pytest.raises(ValueError, match="nan"):
        serialize.canonical([float("nan")])


# --- the command line, on a file and on a folder -------------------------------------------------


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    return cli.main([str(a) for a in args], out, err), out.getvalue(), err.getvalue()


@pytest.mark.parametrize("form", ["file", "folder"])
def test_the_commands(tmp_path, form):
    path = tmp_path / ("TR-1.ict" if form == "file" else "TR-1")
    (package.save if form == "file" else package.save_folder)(a_design(), path)
    assert run("versions", path)[1] == "No versions yet.\n"
    assert run("diff", path)[0] == 2
    code, out, _ = run("checkpoint", path, "A", "--by", "Sam", "--date", "2026-12-01")
    assert (code, out) == (0, "Saved A  2026-12-01  Sam  checkpoint\n")
    p = with_file(package.load(path).replace(move(RACKS, "PP-A", 40)), "photos/a.jpg", None)
    package.update(p, path)
    assert run("versions", path)[1].endswith("Changed since A: design.ict.json, photos/a.jpg\n")
    assert run("issue", path, "C01", "--purpose", "For bid", "--date", "2026-12-02")[0] == 0
    assert run("issue", path, "C01", "--purpose", "For bid")[0] == 2
    code, out, _ = run("diff", path, "A", "C01", "--json")
    assert [c["item"] for c in json.loads(out)["changes"]] == ["PP-A", ""]
    assert run("diff", path)[1] == "From C01 to now: no changes\n"
    code, out, _ = run("restore", path, "A")
    assert (code, out) == (0, "The design is as it was in A. Saved: Restored from A\n")
    assert run("restore", path, "Z")[0] == 2
    p = package.load(path)
    assert at(p, "A") == a_design() and p.only("design") == RACKS
    first = json.loads(run("versions", path, "--json")[1])["versions"][0]
    assert first["id"] == find(p, "A").id and first["kind"] == "checkpoint"
    package.update(
        replace(p, records={k: r for k, r in p.records.items() if "0001" not in k}), path
    )
    code, _, err = run("versions", path)
    assert code == 1 and "doesn't follow" in err


def test_a_version_is_dated_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "0")
    package.save(a_design(), tmp_path / "a.ict")
    assert "1970-01-01" in run("checkpoint", tmp_path / "a.ict", "A")[1]


def test_update_leaves_alone_what_is_the_same(tmp_path):
    folder = tmp_path / "TR-1"
    package.save_folder(a_design(), folder)
    (folder / ".git").mkdir()
    (folder / ".git" / "HEAD").write_text("x")
    by_hand = (folder / "design.ict.json").read_text().replace("\n", "\n\n")
    (folder / "design.ict.json").write_text(by_hand)
    p = with_file(package.load(folder), "photos/a.jpg", None)
    package.update(with_file(p, "Photos", b"now a file"), folder)
    assert (folder / "design.ict.json").read_text() == by_hand
    assert (folder / ".git" / "HEAD").exists() and not (folder / "photos" / "a.jpg").exists()
    assert (folder / "Photos").read_bytes() == b"now a file"
    package.update(replace(p, name="New"), folder)
    assert package.load(folder).name == "New"


# --- rounds of markups ---------------------------------------------------------------------------


def marked(*markups: DesignMarkup):
    return a_design().replace(DesignMarkups(markups))


def dot(number: int, status: str = "open") -> DesignMarkup:
    return DesignMarkup(number, "dot", ((0, 0),), status=status)


def test_each_version_says_which_markups_it_raised_settled_and_opened_again():
    p = save(marked(dot(1), dot(2)), "C01")
    p = save(
        p.replace(DesignMarkups((dot(1, "closed"), dot(2, "done"), dot(3, "declined")))), "C02"
    )
    p = save(p.replace(DesignMarkups((dot(1), dot(2, "closed")))), "C03")
    assert rounds(p) == [
        Round("C01", raised=(1, 2)),
        Round("C02", raised=(3,), settled=(1, 3)),
        Round("C03", settled=(2,), reopened=(1,)),
    ]


def test_the_note_of_a_round_is_written_from_its_markups():
    assert round_note(marked(dot(1))) == "Raises markup 1."
    p = save(marked(dot(1), dot(2), dot(3), dot(4, "closed")), "C01")
    assert round_note(p) == ""
    now = (dot(1, "closed"), dot(2, "closed"), dot(3, "declined"), dot(4), dot(5), dot(6, "closed"))
    assert round_note(p.replace(DesignMarkups(now))) == (
        "Settles markups 1, 2, 3 and 6. Opens again 4. Raises 5."
    )


def test_a_round_whose_markups_were_changed_afterwards_is_refused():
    p = save(marked(dot(1)), "C01")
    path = next(k for k in p.files if b"ictdesign.markups" in p.files[k])
    broken = replace(p, files={**p.files, path: p.files[path].replace(b'"dot"', b'"pen"')})
    with pytest.raises(VersionError, match="missing or was changed"):
        rounds(broken)
    with pytest.raises(VersionError, match="missing or was changed"):
        round_note(broken)


def test_a_change_of_status_is_said():
    old = marked(dot(1), dot(2, "closed"))
    new = marked(dot(1, "waiting"), dot(2))
    assert messages(old, new) == ["Markup 1 is waiting for an answer.", "Markup 2 is opened again."]
