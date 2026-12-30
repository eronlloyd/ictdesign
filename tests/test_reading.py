"""Bad files raise the library's own error, whatever is wrong with them (ictdesign._reading)."""

import importlib

import pytest

from ictdesign import api, provisions, references, serialize
from ictdesign._reading import MAX_DEPTH, json_data, toml
from ictdesign.cabling import catalog
from ictdesign.draw import expressions, keynotes, logos, partmap, store, styles
from ictdesign.errors import ICTDesignError


def _loads(module: str):
    return importlib.import_module(f"ictdesign.{module}").loads


TOML = {
    "references": references.loads,
    "provisions": provisions.loads,
    "case": _loads("planning.case"),
    "rules": _loads("planning.floor.rules"),
    "hall": _loads("planning.floor.hall_file"),
    "modules": _loads("modules.catalog"),
    "catalog": catalog.read,
    "styles": styles.loads_style,
    "keynotes": keynotes.KeynoteRegister.loads,
    "capacity": importlib.import_module("ictdesign.spaces.capacity").CapacityPlan.loads,
}
JSON = {
    "trace": _loads("cabling.trace"),
    "store": store.loads,
    "part map": partmap.PartMap.from_json,
    "serialize": serialize.loads,
}
DIGITS = "9" * 5000  # more than Python will turn into a number


@pytest.mark.parametrize("read", TOML.values(), ids=TOML)
@pytest.mark.parametrize("text", ["a = = 1", "a = " + "[" * 20_000, f"a = {DIGITS}",
                                  "a = " + "[" * 100 + "]" * 100])  # fmt: skip
def test_bad_toml_is_refused(read, text):
    with pytest.raises(ICTDesignError):
        read(text)


@pytest.mark.parametrize("read", JSON.values(), ids=JSON)
@pytest.mark.parametrize("text", ["{", "null", "[]", "[" * 100_000, f'{{"a": {DIGITS}}}',
                                  "[" * 100 + "]" * 100])  # fmt: skip
def test_bad_json_is_refused(read, text):
    with pytest.raises(ICTDesignError):
        read(text)


def test_an_agent_is_told_what_is_wrong_with_a_hall():
    said = api.hall_plan("a = " + "[" * 20_000, "x = 1")
    assert not said["ok"]
    assert "nested more than 64 deep" in said["problems"][0]["message"]


def test_data_may_be_as_deep_as_the_limit_and_no_deeper():
    def nested(n):
        return "[" * n + "]" * n

    assert json_data(nested(MAX_DEPTH), "x", ICTDesignError)
    assert toml("a = " + nested(MAX_DEPTH - 1))  # the file itself is one level
    with pytest.raises(ICTDesignError, match="deep"):
        json_data(nested(MAX_DEPTH + 1), "x", ICTDesignError)
    with pytest.raises(ValueError, match="deep"):
        toml("a = " + nested(MAX_DEPTH))


@pytest.mark.parametrize("text", ["(" * 20_000 + "1" + ")" * 20_000, "not " * 20_000 + "1",
                                  "+".join(["1"] * 50_000)])  # fmt: skip
def test_an_expression_nested_too_deep_is_refused(text):
    with pytest.raises(expressions.ExpressionError, match="too deep"):
        expressions.evaluate(text)


def test_a_logo_nested_too_deep_is_refused():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">'
    with pytest.raises(logos.LogoError, match="too deep"):
        logos.read_logo(svg + "<g>" * 5000 + '<path d="M0 0h1v1z"/>' + "</g>" * 5000 + "</svg>")
