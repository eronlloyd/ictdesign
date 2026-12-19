import json
import tomllib
from importlib import resources

import pytest

from ictdesign import data
from ictdesign.data import DataError, required, rows, value

DATA = resources.files(data)
# Every data file and every table of rows in it, found rather than listed, so a new file or
# table is checked without editing this test (docs/contributing.md#testing).
FILES = sorted(p.name.removesuffix(".toml") for p in DATA.iterdir() if p.name.endswith(".toml"))


def _tables(name):
    doc = tomllib.loads(DATA.joinpath(f"{name}.toml").read_text(encoding="utf-8"))
    return [
        k
        for k, v in doc.items()
        if isinstance(v, list) and v and all(isinstance(r, dict) for r in v)
    ]


TABLES = [(name, table) for name in FILES for table in _tables(name)]


def test_checks_name_keys_the_file_has():
    for name in FILES:
        keys = {k for _, table in TABLES if _ == name for row in rows(name, table) for k in row}
        for kind in ("zero", "signed"):
            for key, why in _checks(name, kind).items():
                assert key in keys and why.strip(), (name, kind, key)


def test_discovery_finds_the_data():
    assert {"cables", "fibers", "pens"} <= set(FILES)
    assert ("cables", "cable") in TABLES and ("pens", "layer") in TABLES


@pytest.mark.parametrize("name", FILES)
def test_every_file_parses_and_says_what_it_is(name):
    text = resources.files(data).joinpath(f"{name}.toml").read_text(encoding="utf-8")
    assert text.startswith("#")  # a header comment: what it holds, units, sources
    assert tomllib.loads(text)


@pytest.mark.parametrize(("name", "table"), TABLES)
def test_every_row_cites_a_source_and_slugs_are_unique(name, table):
    found = rows(name, table)
    assert all(row["source"].strip() for row in found)
    # A row is known by its slug; a table without slugs (sizes, ranges) has no repeated row.
    keys = [row.get("slug") or json.dumps(row, sort_keys=True) for row in found]
    assert len(keys) == len(set(keys))


def _checks(name: str, kind: str) -> dict[str, str]:
    """The numbers a data file lets be zero or negative (its ``[checks]`` table), and why."""
    doc = tomllib.loads(DATA.joinpath(f"{name}.toml").read_text(encoding="utf-8"))
    return doc.get("checks", {}).get(kind, {})


def test_numbers_are_positive():
    for name, table in TABLES:
        for row in rows(name, table):
            for key, v in row.items():
                if key.endswith(("_dbm", "_dbc", "_dbi")) or key.startswith("cd_min"):
                    continue  # powers, PIM, gains and dispersion limits may be negative
                if not isinstance(v, int | float) or isinstance(v, bool):
                    continue
                if key in _checks(name, "signed"):
                    continue
                if key in _checks(name, "zero"):
                    assert v >= 0, (name, table, key)
                else:
                    assert v > 0, (name, table, key)


def test_value_takes_one_unit_and_converts():
    assert value({"od_in": 1}, "od", data.LENGTH_MM) == 25.4
    assert value({"od_mm": 3}, "od", data.LENGTH_MM) == 3
    assert value({}, "od", data.LENGTH_MM) is None
    with pytest.raises(DataError):
        value({"od_in": 1, "od_mm": 25.4}, "od", data.LENGTH_MM)
    with pytest.raises(DataError):
        value({"od_in": "1"}, "od", data.LENGTH_MM)


def test_a_row_without_a_source_is_refused(monkeypatch):
    monkeypatch.setattr(data, "load", lambda name: {"x": [{"slug": "a"}]})
    with pytest.raises(DataError, match="no source"):
        rows("anything", "x")


def test_required_gives_the_quantity_in_its_metric_unit():
    assert required({"slug": "duct", "od_in": 2.0}, "od", {"mm": 1, "in": 25.4}) == 50.8


def test_required_names_the_row_and_quantity_when_missing():
    with pytest.raises(DataError, match=r"duct: give od \(in mm, in\)\."):
        required({"slug": "duct"}, "od", {"mm": 1, "in": 25.4})
