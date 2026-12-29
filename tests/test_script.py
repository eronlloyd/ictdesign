"""A Python design file and what it makes, kept as versions in one package (script)."""

import pytest

from ictdesign import versions
from ictdesign.cli import main
from ictdesign.script import ScriptError, read

DESIGN = """from pathlib import Path
from ictdesign.cabling.horizontal import Outlet
from ictdesign.spaces.floor import Floor, Layout, rect
level = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)))
for n in range(1, {last}):
    level.outlets.append(Outlet(f"S{{n}}", 1000 * n, 1000))
Path("made.csv").write_text("written by the run")
"""


@pytest.fixture
def design(tmp_path):
    path = tmp_path / "library.py"
    path.write_text(DESIGN.format(last=3))
    (tmp_path / "rooms.toml").write_text("a = 1")
    (tmp_path / "made.csv").write_text("written by the run before")
    return path


def test_a_version_holds_the_design_and_the_files_it_was_written_in(design):
    p = versions.save(read(design), "C01")
    held = versions.at(p, "C01")
    assert sorted(held.files) == ["library.py", "rooms.toml"]  # not made.csv, which a run writes
    (level,) = held.records.values()
    assert [o.tag for o in level.outlets] == ["S1", "S2"]


def test_issue_change_compare_and_go_back(design, capsys):
    first = design.read_text()
    assert (
        main(["issue", str(design), "C01", "--purpose", "For review", "--date", "2027-01-04"]) == 0
    )
    design.write_text(DESIGN.format(last=4))
    capsys.readouterr()
    assert main(["diff", str(design)]) == 0
    said = capsys.readouterr().out
    assert "Outlet S3 is added." in said
    assert "library.py is different." in said
    design.write_text("level = Layout(")  # half typed
    assert main(["issue", str(design), "C02", "--purpose", "For review"]) == 2
    assert main(["restore", str(design), "C01"]) == 0
    assert design.read_text() == first
    p = read(design)
    assert versions.at(p, "Before restoring C01").files["library.py"] == b"level = Layout("
    assert not versions.check(p)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("x = 1", "it makes no layout"),
        ("1 / 0", "ZeroDivisionError"),
        (DESIGN.format(last=2).replace("level", "a") + "b = Layout(a.floor)", "it makes 2 layouts"),
    ],
)
def test_a_file_without_one_design_is_refused(design, text, said):
    design.write_text(text)
    with pytest.raises(ScriptError, match=said):
        read(design)
