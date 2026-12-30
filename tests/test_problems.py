"""One Problem type across the library (#128)."""

import ast
import importlib
import json
from pathlib import Path

import pytest

from ictdesign import problems
from ictdesign.network import topology
from ictdesign.spaces import floor, racks

SRC = Path(__file__).resolve().parent.parent / "src" / "ictdesign"


def _modules_with_a_problem_class() -> list[str]:
    found = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any(isinstance(n, ast.ClassDef) and n.name == "Problem" for n in tree.body):
            parts = path.relative_to(SRC.parent).with_suffix("").parts
            found.append(".".join(parts))
    return found


def test_every_problem_class_is_the_shared_one():
    names = _modules_with_a_problem_class()
    assert "ictdesign.problems" in names and len(names) > 10
    for name in names:
        cls = importlib.import_module(name).Problem
        assert issubclass(cls, problems.Problem), name


def test_the_shape_and_filters():
    e = problems.Problem("fill", "Conduit C1 is 45 % full; the limit is 40 %.", ("C1",))
    w = problems.Problem("grid", "Rack R3 is off the grid.", (2,), "warning", "TIA-942-C")
    assert e.is_error and not e.warning and w.warning and not w.is_error
    assert problems.errors([e, w]) == [e] and problems.warnings([e, w]) == [w]
    assert str(w) == "warning (grid): Rack R3 is off the grid."
    data = problems.as_dict(w)
    assert data == {"kind": "grid", "message": "Rack R3 is off the grid.", "refs": [2],
                    "severity": "warning", "source": "TIA-942-C"}  # fmt: skip
    assert json.loads(json.dumps(data)) == data


def test_a_subclass_keeps_its_own_fields_in_the_dict():
    from ictdesign.optical.otdr import Problem

    p = Problem("loss", "too much", (1,), position_m=120.5)
    assert problems.as_dict(p)["position_m"] == 120.5 and problems.as_dict(p)["refs"] == [1]


def test_warnings_by_kind_on_floors_and_racks():
    assert floor.Problem("grid", "x").warning and not floor.Problem("overlap", "x").warning
    assert racks.Problem("airflow", "x").warning and racks.Problem("overlap", "x").is_error


def test_report_about_finds_by_ref():
    p = topology.Problem("vlan", "x", ("A1-D1",))
    report = topology.TopologyReport({}, {}, (p,))
    assert report.about("A1-D1") == [p] and report.about("B") == []


def test_require_range():

    from ictdesign.optical.budget import OpticalError, require_range

    assert require_range(3.0, "margin (dB)", 0, 30) == 3.0
    with pytest.raises(OpticalError, match="Margin"):
        require_range(31, "margin (dB)", 0, 30)
