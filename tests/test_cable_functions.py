"""Jacket colors by cable function, from OCP's cable color schema (#181)."""

import re

import pytest

from ictdesign.cabling.functions import function_color, function_colors
from ictdesign.errors import ICTDesignError


def test_every_function_has_a_color_a_ral_reference_and_a_source():
    rows = function_colors()
    assert list(rows) == ["a-side", "b-side", "management", "telephone", "non-redundant",
                          "crossover", "station-desk"]  # fmt: skip
    for f in rows.values():
        assert f.color and f.ral and "OCP" in f.source
        assert f.hex == "" or re.fullmatch(r"#[0-9a-f]{6}", f.hex)


def test_diverse_paths_are_red_and_blue():
    assert (function_color("a-side").color, function_color("b-side").color) == ("Red", "Blue")
    assert function_color("crossover").hex == ""  # the schema gives no RGB value


def test_an_unknown_function_names_the_known_ones():
    with pytest.raises(ICTDesignError, match="use one of a-side, b-side"):
        function_color("power")
