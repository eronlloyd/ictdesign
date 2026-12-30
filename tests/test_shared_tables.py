"""Catalog tables are shared by every caller, so none can change them (ictdesign._frozen)."""

import ast
import copy
import importlib
import json
import pickle
from pathlib import Path

import pytest

import ictdesign
from ictdesign import api, data
from ictdesign._frozen import ReadOnlyDict, ReadOnlyList, freeze
from ictdesign.spaces.racks import rack_types

ROOT = Path(ictdesign.__file__).parent


def _shared() -> list[tuple[str, str]]:
    """Every public function that keeps a dict or list for every caller."""
    found = []
    for path in sorted(ROOT.rglob("*.py")):
        module = ".".join(("ictdesign", *path.relative_to(ROOT).with_suffix("").parts))
        for f in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(f, ast.FunctionDef) or f.name.startswith("_") or not f.returns:
                continue
            cached = any(ast.unparse(d).split("(")[0].endswith("cache") for d in f.decorator_list)
            returns = ast.unparse(f.returns).strip("'\"")
            if cached and not f.args.args and returns.startswith(("dict", "list", "set")):
                found.append((module.removesuffix(".__init__"), f.name))
    return found


@pytest.mark.parametrize(("module", "name"), _shared())
def test_every_shared_table_is_read_only(module, name):
    table = getattr(importlib.import_module(module), name)()
    assert isinstance(table, ReadOnlyDict | ReadOnlyList)


def test_one_caller_cannot_change_a_catalog_for_the_others():
    before = len(rack_types())
    for change in (lambda t: t.clear(), lambda t: t.pop("generic-4-post-42u"),
                   lambda t: t.update(x=1), lambda t: t.setdefault("x", 1),
                   lambda t: t.__setitem__("x", 1), lambda t: t.__ior__({"x": 1})):  # fmt: skip
        with pytest.raises(TypeError, match="change a copy"):
            change(rack_types())
    assert len(rack_types()) == before == len(api.lookup("rack-types")["rows"])


def test_the_rows_of_a_data_file_are_read_only_at_every_depth():
    table = data.load("racks")
    with pytest.raises(TypeError):
        table["rack_type"].append({})
    with pytest.raises(TypeError):
        table["rack_type"][0]["name"] = "mine"


def test_a_table_is_still_a_dict():
    table = freeze({"a": [1, {"b": 2}], "c": (1, [2])})
    assert table == {"a": [1, {"b": 2}], "c": (1, [2])}
    assert json.loads(json.dumps(table)) == {"a": [1, {"b": 2}], "c": [1, [2]]}
    assert pickle.loads(pickle.dumps(table)) == table
    assert table | {"d": 1} == {**table, "d": 1}
    for mine in (table.copy(), dict(table), copy.deepcopy(table)):
        mine["x"] = 1
    deep = copy.deepcopy(table)
    deep["a"].append(3)
    assert "x" not in table and len(table["a"]) == 2
