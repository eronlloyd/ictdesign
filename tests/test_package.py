"""One file for a design (``ictdesign.package``): the rules of docs/standards/format.md, by id."""

import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from ictdesign import cli, package, serialize
from ictdesign.design import Design, add_rack, place
from ictdesign.markups.design import (
    Anchor,
    DesignMarkup,
    DesignMarkupError,
    DesignMarkups,
    MarkupReply,
)
from ictdesign.package import MEDIA_TYPE, Package, PackageError, dumps, load, loads
from ictdesign.serialize import from_dict, json_schema, to_dict
from ictdesign.spaces import placing

ROOT = Path(__file__).resolve().parent.parent
TEXT = """
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from west wall, swings out
guide G1, 24 in from north wall, because the slab changes here
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in, because it's tight
  rear aligned with G1
  left 30 in from west wall, because the ladder comes down here
rack R2, generic-2-post-45u, facing south
  left 153.7 mm from R1 right
  front aligned with R1 front
panel P1, 20 in x 6 in, facing west
  rear 0 in from east wall
  center aligned with room center
keep R1 front 36 in from south wall
dropped R2 right 24 in from east wall, because the lift is gone
lock R1, because it is installed
"""


def a_design() -> Package:
    racks = add_rack(add_rack(Design("TR-1"), "R1", "generic-2-post-45u"), "R2",
                     "generic-2-post-45u")  # fmt: skip
    racks = place(racks, "R1", "patch-panel-24-1u", 45, name="PP-A")
    marks = DesignMarkups((
        DesignMarkup(1, "cloud", ((700, 580.5), (1500, 1020)), "Why “this”?", "Sam",
                     parts=({"kind": "item", "name": "R2"},), open=False,
                     anchors=(Anchor(("item", "R2"), 762, 609.6),),
                     replies=(MarkupReply("agent", "It clears the door."),)),
        DesignMarkup(3, "arrow", ((0, 0), (10, 10)), anchors=(None, None), rack="R1"),
    ), last=4)  # fmt: skip
    p = package.package("TR-1", placing.from_text(TEXT), racks, marks)
    return Package(p.name, p.records, {"photos/north wall.jpg": b"\xff\xd8", "notes.txt": b"hi"})


def zipped(changes: dict[str, bytes | None], compress=zipfile.ZIP_DEFLATED) -> bytes:
    """The design's file put together again by an ordinary zip program, with some changes."""
    with zipfile.ZipFile(io.BytesIO(dumps(a_design()))) as z:
        entries = {n: z.read(n) for n in reversed(z.namelist())}
    entries |= changes
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compress) as z:
        for name, data in entries.items():
            if data is not None:
                z.writestr(name, data)
    return out.getvalue()


# --- the package -----------------------------------------------------------------------------


def test_p1_a_file_and_a_folder_hold_the_same(tmp_path):
    p = a_design()
    package.save(p, tmp_path / "TR-1.ict")
    package.save_folder(p, tmp_path / "TR-1")
    (tmp_path / "TR-1" / ".DS_Store").write_bytes(b"x")
    (tmp_path / "TR-1" / ".git").mkdir()
    (tmp_path / "TR-1" / ".git" / "HEAD").write_bytes(b"x")
    assert load(tmp_path / "TR-1.ict") == load(tmp_path / "TR-1") == p
    assert dumps(load(tmp_path / "TR-1")) == (tmp_path / "TR-1.ict").read_bytes()
    with pytest.raises(PackageError, match="not empty"):
        package.save_folder(p, tmp_path / "TR-1")


def test_p2_and_p8_the_file_is_known_by_its_first_bytes_and_is_always_the_same():
    data = dumps(a_design())
    assert data[30:38] == b"mimetype" and data[38 : 38 + len(MEDIA_TYPE)] == MEDIA_TYPE.encode()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        assert names[:2] == ["mimetype", "ictdesign.toml"] and names[2:] == sorted(names[2:])
        assert {i.compress_type for i in z.infolist()} == {zipfile.ZIP_STORED}
        assert {i.date_time for i in z.infolist()} == {(1980, 1, 1, 0, 0, 0)}
    code = ("import sys, hashlib; sys.path.insert(0, 'tests'); import test_package as t;"
            "print(hashlib.sha256(t.dumps(t.a_design())).hexdigest())")  # fmt: skip
    runs = {
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                       check=True, env=os.environ | {"PYTHONHASHSEED": seed}).stdout
        for seed in ("1", "2")
    }  # fmt: skip
    assert len(runs) == 1


def test_the_files_of_a_package_make_it_again():
    files = package.contents(a_design())
    assert next(iter(files)) == "ictdesign.toml" and "mimetype" not in files
    assert package.from_contents(files) == a_design()
    with pytest.raises(PackageError, match="can't be the name"):
        package.from_contents(files | {"../x": b""})


def test_p8_a_package_zipped_by_another_program_opens():
    assert loads(zipped({})) == a_design() == loads(zipped({"mimetype": None}))


def test_p6_what_a_newer_library_wrote_is_kept():
    new = b'{"format": "ictdesign.hologram", "schema": 1, "a": 1}'
    p = loads(zipped({"new.ict.json": new}))
    assert p.unknown == ("new.ict.json",)
    assert loads(dumps(p)).files["new.ict.json"] == new


HEAD = b'format = "ictdesign.package"\nschema = 1\n'


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"mimetype": b"application/vnd.oasis.opendocument.text"}, "another kind"),
        ({"ictdesign.toml": None}, "no ictdesign.toml here"),
        ({"ictdesign.toml": b"\xff"}, "can't be read"),
        ({"ictdesign.toml": b'format = "other"'}, "not a package's"),
        ({"ictdesign.toml": HEAD.replace(b"1", b"2")}, "reads up to 1"),
        ({"ictdesign.toml": HEAD.replace(b"1", b"true")}, "version number"),
        ({"ictdesign.toml": HEAD + b"name = 3"}, "should be text"),
        ({"ictdesign.toml": HEAD + b'layers = ["a"]'}, "unknown field.*layers"),
        ({"a.ict.json": b"{}"}, "doesn't say its format"),
        ({"a.ict.json": b"[1]"}, "doesn't say its format"),
        ({"a.ict.json": b"nope"}, "a.ict.json"),
        ({"a.ict.json": b"[" * 100_000}, "deep"),
        ({"design.ict.json": b'{"format": "ictdesign.design", "schema": 9}'}, "reads up to 1"),
        ({"design.ict.json": b'{"format": "ictdesign.design", "x": 1}'}, "unknown field"),
        ({"../out.txt": b""}, "can't be the name"),
        ({"/etc/x": b""}, "can't be the name"),
        ({"a//b": b""}, "can't be the name"),
        ({"C:/x": b""}, "can't be the name"),
        ({"a/ b": b""}, "can't be the name"),
        ({"NOTES.txt": b""}, "Two files"),
        ({"notes.txt/a": b""}, "both a file and a folder"),
    ],
    ids=lambda v: next(iter(v)) if isinstance(v, dict) else v[:12],
)
def test_a_package_that_breaks_a_rule_is_refused(changes, why):
    with pytest.raises(PackageError, match=why):
        loads(zipped(changes))


def test_s2_a_reader_has_limits(monkeypatch):
    with pytest.raises(PackageError, match="unpacks to more"):
        loads(zipped({"big": b"0" * 200_000}), max_bytes=100_000)
    monkeypatch.setattr(package, "MAX_FILES", 3)
    with pytest.raises(PackageError, match="more than 3 files"):
        loads(dumps(a_design()))


def test_what_is_not_a_package_is_refused_in_words():
    whole = dumps(a_design())
    for data in (b"", b"hello", whole[:500], whole[:-40]):
        with pytest.raises(PackageError, match="not a package"):
            loads(data)
    damaged = whole.replace(b'"R1"', b'"R9"', 1)  # its checksum no longer fits
    with pytest.raises(PackageError, match="damaged"):
        loads(damaged)


def test_s4_a_folder_with_a_link_is_refused(tmp_path):
    package.save_folder(a_design(), tmp_path / "d")
    (tmp_path / "d" / "out").symlink_to(tmp_path)
    with pytest.raises(PackageError, match="is a link"):
        load(tmp_path / "d")


def test_a_package_that_could_not_be_read_back_is_not_made():
    with pytest.raises(PackageError, match="ends in"):
        Package("x", {"room.json": placing.from_text(TEXT)})
    with pytest.raises(PackageError, match="Two files"):
        Package("x", {}, {"ictdesign.toml": b""})
    with pytest.raises(PackageError, match="one line"):
        Package("a\nb")
    with pytest.raises(PackageError, match="Two models"):
        package.package("x", Design(), Design())
    for name in ('say "hi" \\ ', "tab\t", "\x7f", "Büro 🗄"):
        assert loads(dumps(Package(name))).name == name


def test_only_finds_the_one_record_of_a_model():
    p = a_design()
    assert p.only("design") == p.records["design.ict.json"]
    assert p.only("topology") is None
    two = Package("x", {"a.ict.json": Design("a"), "b.ict.json": Design("b")})
    with pytest.raises(PackageError, match=r"more than one design here: a.ict.json, b.ict.json"):
        two.only("design")


def test_d1_records_that_disagree_are_told():
    p = a_design()
    assert package.check(p) == []
    racks = add_rack(add_rack(Design("TR-1"), "R1", "generic-4-post-42u"), "R7",
                     "generic-2-post-45u")  # fmt: skip
    marks = DesignMarkups((DesignMarkup(1, "dot", ((0, 0),), rack="R8"),))
    found = package.check(package.package("TR-1", p.only("room-plan"), racks, marks))
    assert [x.kind for x in found] == ["rack-type", "rack-not-in-room", "markup-rack"]


# --- its records -----------------------------------------------------------------------------


def test_a_room_plan_reads_back_the_same():
    plan = placing.from_text(TEXT)
    data = json.loads(json.dumps(to_dict(plan)))
    assert from_dict(data) == plan
    assert placing.to_text(from_dict(data)) == placing.to_text(plan)
    moved = placing.place(placing.unlock(plan, "R1"), "R1", ["left 777.77 mm from west wall"])
    assert from_dict(to_dict(moved)).revision == moved.revision == 3


def broken(path: str, value) -> dict:
    data = json.loads(json.dumps(to_dict(placing.from_text(TEXT))))
    *way, last = [int(k) if k.isdigit() else k for k in path.split(".")]
    at = data
    for k in way:
        at = at[k]
    at[last] = value
    return data


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("items.0.facing", "up"),
        ("items.0.kind", "pillar"),
        ("items.0.rack_type", "no-such-rack"),
        ("items.0.clearance", "lots"),
        ("items.0.at", []),
        ("items.0.reason", "a\nbox B1, 1 in x 1 in"),
        ("items.0.at.0.edge", "top"),
        ("items.0.at.0.to", "R2"),
        ("items.1.name", "R1"),
        ("items.1.name", "R 2"),
        ("doors.0.wall", "roof"),
        ("doors.0.hinge", "north"),
        ("doors.0.from_wall", "north"),
        ("doors.0.swing", "up"),
        ("rules.0.item", "R9"),
        ("locks.0.name", "R9"),
        ("guides.0.at.to", "R9 "),
        ("name", "TR-1\nbox B1, 1 in x 1 in"),
        ("width_mm", -1),
        ("width_mm", "12 ft"),
    ],
)
def test_d2_a_room_plan_that_can_not_be_is_refused(path, value):
    with pytest.raises(serialize.SerializationError):
        from_dict(broken(path, value))


def test_a_room_with_a_problem_still_reads():
    plan = placing.keep(placing.from_text(TEXT), "R1 front 110 in from south wall")
    assert placing.check(plan) and from_dict(to_dict(plan)) == plan


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"points_mm": []}, "two points"),
        ({"points_mm": [[1, 2, 3], [4, 5]]}, "expected 2 items"),
        ({"kind": "smudge"}, "expected one of"),
        ({"number": 0}, "from 1"),
        ({"number": 3}, "Two markups are number 3"),
        ({"parts": [{"name": "R1"}]}, "needs its kind"),
        ({"anchors": [None, None]}, "up to 1 anchor"),
        ({"comment": {"a": 1}}, "expected text"),
        ({"replies": [3]}, "expected an object"),
    ],
)
def test_markups_that_can_not_be_are_refused(change, why):
    data = json.loads(json.dumps(to_dict(a_design().only("markups"))))
    data["markups"][0] |= change
    with pytest.raises(serialize.SerializationError, match=why):
        from_dict(data)


def test_the_number_of_a_deleted_markup_is_not_used_again():
    assert from_dict(to_dict(a_design().only("markups"))).last == 4
    assert DesignMarkups((DesignMarkup(7, "dot", ((0, 0),)),)).last == 7


# --- the standard says what the code does -------------------------------------------------------

PAGE = (ROOT / "docs/standards/format.md").read_text(encoding="utf-8")


def test_the_standard_names_every_model():
    table = PAGE.split("## 5. What a design holds")[1].split("**D-1")[0]
    named = set(re.findall(r"`([a-z-]+)`", table))
    assert named == set(serialize.MODELS) - {"hybrid"}  # deprecated


@pytest.mark.parametrize(
    ("section", "model"),
    [
        ("5.1", "room-plan"),
        ("5.2", "design"),
        ("5.3", "markups"),
        ("5.5", "sequence"),
        ("5.6", "tracker"),
        ("6.", "version"),
    ],
)
def test_the_standard_lists_every_field(section, model):
    """Its tables, and the sentences for the small ones, name each field of the schema, and mark
    the required ones."""
    text = re.split(r"^##", re.split(rf"^###? {section} ", PAGE, flags=re.M)[1], flags=re.M)[0]
    schema = json_schema(model)
    parts = [schema, *schema.get("$defs", {}).values()]
    fields = {f for d in parts for f in d["properties"]} - {"format", "schema"}
    assert fields <= set(re.findall(r"`([a-z_]+)`", text))
    rows = re.findall(r"^\| ((?:`\w+`(?:, )?)+) \|.*\| (required)? ?\|$", text, flags=re.M)
    listed = [(f, need) for names, need in rows for f in re.findall(r"`(\w+)`", names)]
    assert {f for f, _ in listed} <= fields
    needed = {f for d in parts for f in d.get("required", [])}
    assert {f for f, need in listed if need} <= needed


# --- the command line --------------------------------------------------------------------------


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    return cli.main([str(a) for a in args], out, err), out.getvalue(), err.getvalue()


def test_pack_and_unpack(tmp_path):
    file = tmp_path / "TR-1.ict"
    package.save(a_design(), file)
    code, out, _ = run("unpack", file)
    assert code == 0 and "room-plan.ict.json" in out
    assert (tmp_path / "TR-1" / "photos" / "north wall.jpg").exists()
    again = tmp_path / "again.ict"
    code, out, _ = run("pack", tmp_path / "TR-1", "-o", again, "--json")
    assert code == 0 and json.loads(out)["holds"]["notes.txt"] == "file"
    assert again.read_bytes() == file.read_bytes()
    assert run("unpack", file)[0] == 2  # the folder is there
    assert run("pack", tmp_path / "nowhere")[0] == 2
    assert run("pack", tmp_path)[0] == 2  # no manifest
    racks = add_rack(Design("x"), "R9", "generic-2-post-45u")
    package.save(package.package("x", placing.from_text(TEXT), racks), again)
    code, _, err = run("unpack", again)
    assert code == 1 and "R9" in err


def test_a_markup_only_said_to_be_closed_has_that_status():
    old = DesignMarkup(1, "dot", ((0, 0),), open=False)
    assert old.status == "closed"
    assert not DesignMarkup(1, "dot", ((0, 0),), status="declined").open
    assert DesignMarkup(1, "dot", ((0, 0),), status="done").open


def test_a_markup_is_on_a_rack_or_on_a_floor():
    with pytest.raises(DesignMarkupError, match="not both"):
        DesignMarkup(1, "dot", ((0, 0),), rack="R1", floor="Level 3")


def test_a_markup_is_measured():
    box = ((4000, 1000), (0, 4000))
    assert DesignMarkup(1, "rectangle", box).area_m2 == 12
    assert DesignMarkup(1, "rectangle", box).length_mm == 14_000
    ring = DesignMarkup(1, "ellipse", ((0, 0), (2000, 2000)))
    assert ring.length_mm == pytest.approx(2000 * 3.14159265)
    assert ring.area_m2 == pytest.approx(3.14159265)
    ell = ((0, 0), (4000, 0), (4000, 1000), (1000, 1000), (1000, 3000), (0, 3000))
    # An L of 4 m by 1 m and 1 m by 2 m.
    assert DesignMarkup(1, "polygon", ell).area_m2 == 6
    assert DesignMarkup(1, "polygon", ell).length_mm == 14_000
    assert DesignMarkup(1, "count", ell).length_mm == DesignMarkup(1, "line", box).area_m2 == 0


def test_a_markup_with_too_few_points_or_no_color_is_refused():
    for kind, points, more, why in (
        ("polygon", ((0, 0), (1, 1)), {}, "three points or more"),
        ("count", (), {}, "one point or more"),
        ("dot", ((0, 0),), {"color": "red"}, "not a color"),
        ("dot", ((0, 0),), {"opacity": 2}, "opacity"),
        ("line", ((0, 0), (1, 1)), {"weight": 0}, "weight"),
        ("line", ((0, 0), (1, 1)), {"anchors": (None, None)}, "anchor"),
    ):
        with pytest.raises(DesignMarkupError, match=why):
            DesignMarkup(1, kind, points, **more)
    assert DesignMarkup(1, "count", ((0, 0), (1, 1)), anchors=(None, None)).weight == 1
