"""A hall's file that extends another, and the file and line of every mistake (Z2 to Z4, #994)."""

import io
import json
import tomllib

import pytest

from ictdesign.cli import main
from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
from ictdesign.planning.floor.hall_file import example_texts, load, loads, write_example
from ictdesign.planning.floor.hall_source import lines_of
from ictdesign.planning.floor.rules import RuleError

HEAD = 'format = "ictdesign.hall-layout"\nschema = 1\n'
HALL, RULES = example_texts()


@pytest.fixture
def folder(tmp_path):
    write_example(tmp_path)
    return tmp_path


def variation(folder, text, base="hall.toml", name="other.toml"):
    path = folder / name
    path.write_text(f'{HEAD}extends = "{base}"\n{text}')
    return path


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main([*map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


# --- Z2: a file that extends another --------------------------------------------------------------


def test_z2_a_changed_value_plans_as_the_full_file_with_it(folder):
    path = variation(folder, "[pods]\nsus = 6\n")
    full = folder / "full.toml"
    full.write_text(HALL.replace("sus = 8 ", "sus = 6 ", 1))
    assert load(path) == load(full) != load(folder / "hall.toml")
    got = []
    for p in (path, full):
        code, out, _ = run("hall-plan", p, "--json", "--quiet")
        assert code == 0
        got.append(json.loads(out))
    assert got[0].pop("hall_files") == [str(path), str(folder / "hall.toml")]
    assert got[0] == got[1]


def test_z2_the_text_names_both_files(folder):
    _, out, _ = run("hall-plan", variation(folder, "[pods]\nsus = 6\n"), "--quiet")
    assert f"From {folder / 'other.toml'}, which extends {folder / 'hall.toml'}." in out


def test_z2_a_named_thing_changes_by_its_name_and_a_new_one_is_added(folder):
    path = variation(
        folder,
        """
[[assembly]]
name = "MPO trunk"
od_mm = 12.0
[[assembly]]
name = "LC cord"
build = "LC/UPC -> LC/UPC, OS2, 20 m"
od_mm = 3
[room]
column = [{name = "A2", x_mm = 20000}]
""",
    )
    was, now = load(folder / "hall.toml"), load(path)
    assert [a.name for a in now.assembly] == ["MPO cord", "MPO trunk", "LC cord"]
    assert (now.assembly[1].od_mm, now.assembly[1].build) == (12.0, was.assembly[1].build)
    assert [(c.name, c.x_mm) for c in now.room.column] == [
        ("A1", 12300), ("A2", 20000), ("A3", 37300)]  # fmt: skip
    assert now.room.door == was.room.door


def test_z2_a_list_with_no_names_takes_the_place_of_the_other(folder):
    path = variation(folder, '[[cable]]\nassembly = "MPO cord"\na = "GPU*"\nb = "NET"\n'
                             'quantity = 8\nwithin = "su"\n')  # fmt: skip
    assert [c.quantity for c in load(path).cable] == [8]


def test_z2_what_is_not_wanted_is_left_out(folder):
    path = variation(folder, 'leave_out = ["room.column.A2", "pods.network", "assembly.MPO cord"]')
    hall = load(path)
    assert [c.name for c in hall.room.column] == ["A1", "A3"]
    assert hall.pods.network == {}
    assert [a.name for a in hall.assembly] == ["MPO trunk"]
    assert hall.places["room.column[1].x_mm"][1] == lines_of(HALL)["room.column[2].x_mm"]


def test_z2_a_file_in_another_folder_brings_its_own_rules(folder):
    (folder / "north").mkdir()
    path = variation(folder / "north", 'name = "North"\n', base="../hall.toml")
    hall = load(path)
    assert hall.rules == "../rules.toml"
    assert hall.ruleset() == load(folder / "hall.toml").ruleset()
    third = variation(folder / "north", "[pods]\nmda = 6\n", base="other.toml", name="third.toml")
    assert (load(third).name, load(third).pods.mda, load(third).pods.sus) == ("North", 6, 8)
    assert len(load(third).files) == 3


# --- Z3: files that are missing or lead back ------------------------------------------------------


def test_z3_a_missing_file_is_named(folder):
    path = variation(folder, "", base="gone.toml")
    with pytest.raises(RuleError) as e:
        load(path)
    assert str(e.value) == f"{path}, line 3: extends: there is no file {folder / 'gone.toml'}."


def test_z3_a_file_that_leads_back_to_itself_is_named(folder):
    a = variation(folder, "", base="b.toml", name="a.toml")
    variation(folder, "", base="a.toml", name="b.toml")
    with pytest.raises(RuleError) as e:
        load(a)
    assert str(e.value) == f"{a} extends itself, by way of b.toml."


@pytest.mark.parametrize(("text", "says"), [
    ('leave_out = ["racking"]', "line 4: leave_out: hall.toml has no racking."),
    ('leave_out = ["room.column.A9"]', "line 4: leave_out: hall.toml has no room.column.A9."),
    ('leave_out = "racking"', "line 4: leave_out: it is a list of names"),
])  # fmt: skip
def test_z3_what_can_not_be_left_out_is_named(folder, text, says):
    with pytest.raises(RuleError) as e:
        load(variation(folder, text))
    assert says in str(e.value)


def test_text_alone_can_not_extend_a_file():
    with pytest.raises(RuleError, match="read it with load"):
        loads(HEAD + 'extends = "hall.toml"\n')
    with pytest.raises(RuleError, match="unknown field"):
        loads(HEAD + 'leave_out = ["racking"]\n')


# --- Z4: where a mistake is -----------------------------------------------------------------------


def line_of(text, what):
    return next(n for n, x in enumerate(text.splitlines(), 1) if what in x)


@pytest.mark.parametrize(("old", "new", "says"), [
    ("sus = 8 ", "suz = 8 ", "pods: unknown field(s) suz"),
    ("sus = 8 ", 'sus = "8" ', "pods.sus: expected a whole number"),
    ("length_mm = 50000 ", 'length_mm = "50 m" ', "room.length_mm: expected a number"),
    ("quantity = 144", "quantity = 0", "cable[1]: "),
    ("mdas = 2", "mdas = 2\nfolder = 1", "pods: unknown field(s) folder"),
])  # fmt: skip
def test_z4_a_mistake_is_said_with_its_file_and_line(folder, old, new, says):
    path = folder / "hall.toml"
    assert HALL.count(old) >= 1
    text = HALL.replace(old, new, 1)
    path.write_text(text)
    with pytest.raises(RuleError) as e:
        load(path).request()
    at = line_of(text, new.splitlines()[-1])
    if says == "cable[1]: ":  # the whole cable is wrong, so its first line is given
        at = max(n for n in range(at) if text.splitlines()[n - 1] == "[[cable]]")
    assert str(e.value).startswith(f"{path}, line {at}: {says}")
    code, _, err = run("hall-plan", path)
    assert code == 2
    assert f"{path}, line {at}: " in err


def test_z4_a_mistake_in_the_file_that_is_extended_names_that_file(folder):
    path = variation(folder, "[pods]\nmda = 6\n")
    text = HALL.replace("sus = 8 ", "sus = 8.5 ", 1)
    (folder / "hall.toml").write_text(text)
    with pytest.raises(RuleError) as e:
        load(path)
    at = f"{folder / 'hall.toml'}, line {line_of(text, 'sus = 8.5')}: pods.sus: "
    assert str(e.value).startswith(at)
    variation(folder, "[pods]\nsus = 8\nmda = -1.5\n")
    with pytest.raises(RuleError) as e:
        load(path)
    assert str(e.value).startswith(f"{path}, line 6: pods.mda: ")


def test_z4_a_missing_field_gives_the_line_of_its_table(folder):
    path = variation(folder, '[[assembly]]\nname = "New"\nod_mm = 3\n')
    with pytest.raises(RuleError) as e:
        load(path)
    assert str(e.value).startswith(f"{path}, line 4: assembly[2].build: missing")


def test_the_lines_of_toml_written_in_every_way():
    text = '''a.b = 1  # "x" = 2
"c d" = """
x = 3
"""
e = [1, [2,
  3], {f = "]", g.h = '}'}]   # ]
[t."u v"]
w = 2026-12-31 05:00:00
[[many]]
x = "a\\"b#"
[[many]]
[many.in]
y = \'\'\'z\'\'\'
[[many.deep]]
[[many.deep]]
z = -1.5e3
'''
    got = lines_of(text)
    assert got == {
        "a": 1, "a.b": 1, "c d": 2, "e": 5, "e[0]": 5, "e[1]": 5, "e[1][0]": 5, "e[1][1]": 6,
        "e[2]": 6, "e[2].f": 6, "e[2].g": 6, "e[2].g.h": 6, "t": 7, "t.u v": 7, "t.u v.w": 8,
        "many": 9, "many[0]": 9, "many[0].x": 10, "many[1]": 11, "many[1].in": 12,
        "many[1].in.y": 13, "many[1].deep": 14, "many[1].deep[0]": 14, "many[1].deep[1]": 15,
        "many[1].deep[1].z": 16,
    }  # fmt: skip


def test_every_value_of_a_brief_has_the_line_it_is_on():
    text = HallBrief(40_000, 30_000, doors=(BriefDoor("west", 800), BriefDoor("east", 27400)))
    for hall in (HALL, text.texts()["hall.toml"]):
        lines, at = hall.splitlines(), lines_of(hall)

        def every(v, under=""):
            for k, x in v.items() if isinstance(v, dict) else enumerate(v):
                name = f"{under}[{k}]" if isinstance(k, int) else f"{under}.{k}".lstrip(".")
                yield name, k
                if isinstance(x, dict | list):
                    yield from every(x, name)

        names = list(every(tomllib.loads(hall)))
        assert {n for n, _ in names} == set(at)
        assert all(k in lines[at[n] - 1] for n, k in names if isinstance(k, str))
