"""One Problem type across the library (#128)."""

import ast
import importlib
import json
from pathlib import Path

import pytest

from ictdesign import problems
from ictdesign.cabling import catalog, channels, connections, polarity, trace
from ictdesign.draw import sheets
from ictdesign.network import topology
from ictdesign.refsheets import layout
from ictdesign.spaces import backbone, bonding, floor, racks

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


@pytest.mark.parametrize(
    ("cls", "old"),
    [(channels.Problem, "items"), (connections.Problem, "cables"), (polarity.Problem, "parts"),
     (racks.Problem, "devices"), (floor.Problem, "racks")],
)  # fmt: skip
def test_old_index_field_names_still_work_and_warn(cls, old):
    with pytest.warns(DeprecationWarning, match=f"{old}.*refs"):
        p = cls("count", "x", **{old: (1, 2)})
    assert p.refs == (1, 2)
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert getattr(p, old) == (1, 2)


@pytest.mark.parametrize("module", [topology, backbone, bonding])
def test_concerns_is_the_first_ref(module):
    p = module.Problem("connect", "x", ("IDF-2",))
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert p.concerns == "IDF-2"
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert module.Problem("connect", "x").concerns == ""


def test_other_old_names():
    t = trace.Problem("R-2", "x")
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert t.rule == "R-2"
    s = sheets.Problem("scale", "x", ("E-101",))
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert s.sheet == "E-101"
    c = catalog.Problem("kit", "x", (3, "KIT-1"))
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert (c.table, c.row, c.sku) == ("kit", 3, "KIT-1")
    r = layout.Problem("text", "x", ("rj45-pinouts", "letter"))
    with pytest.warns(DeprecationWarning, match="goes in the next minor"):
        assert (r.sheet, r.format) == ("rj45-pinouts", "letter")


def test_warnings_by_kind_on_floors_and_racks():
    assert floor.Problem("grid", "x").warning and not floor.Problem("overlap", "x").warning
    assert racks.Problem("airflow", "x").warning and racks.Problem("overlap", "x").is_error


def test_report_about_finds_by_ref():
    p = topology.Problem("vlan", "x", ("A1-D1",))
    report = topology.TopologyReport({}, {}, (p,))
    assert report.about("A1-D1") == [p] and report.about("B") == []


def test_budget_check_is_now_require_range():
    import pytest

    from ictdesign.optical.budget import OpticalError, check, require_range

    assert require_range(3.0, "margin (dB)", 0, 30) == 3.0
    with pytest.raises(OpticalError, match="Margin"):
        require_range(31, "margin (dB)", 0, 30)
    with pytest.warns(DeprecationWarning, match="require_range"):
        assert check(3.0, "margin (dB)", 0, 30) == 3.0
