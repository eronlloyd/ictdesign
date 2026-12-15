"""Expressions over a drawn item's data (draw.expressions, #540 step 1)."""

import doctest

import pytest

from ictdesign.draw import Meta
from ictdesign.draw import expressions as ex
from ictdesign.draw.expressions import ExpressionError, evaluate, parse


def test_doctests():
    assert doctest.testmod(ex).failed == 0


@pytest.mark.parametrize(
    ("text", "record", "value"),
    [
        # precedence: * before +, + before comparison, comparison before and, and before or
        ("1 + 2 * 3", {}, 7),
        ("(1 + 2) * 3", {}, 9),
        ("-2 * 3 + 1", {}, -5),
        ("1 + 1 = 2 and 2 > 1 or false", {}, True),
        ("false or true and false", {}, False),
        ("not 1 = 2", {}, True),
        # numbers held as strings compare and add as numbers (Meta data is text)
        ("fill_pct > 40", {"fill_pct": "41"}, True),
        ("fill_pct > 40", {"fill_pct": "9.5"}, False),
        ("cables + 1", {"cables": "84"}, 85),
        ("'10' = 10", {}, True),
        ("'abc' < 'abd'", {}, True),
        # text
        ("name || '-' || n", {"name": "T", "n": 12}, "T-12"),
        ("'it''s'", {}, "it's"),
        ('"fill %" >= 40', {"fill %": "40.0"}, True),
        ("upper(kind) || length(kind)", {"kind": "tray"}, "TRAY4"),
        # membership and null
        ("service in ('fiber', 'copper')", {"service": "copper"}, True),
        ("service not in ('fiber', 'copper')", {"service": "power"}, True),
        ("service in ('fiber')", {}, None),
        ("missing is null", {}, True),
        ("kind is not null", {"kind": "tray"}, True),
        ("missing + 1", {}, None),
        ("missing > 1", {}, None),
        ("missing > 1 or kind = 'tray'", {"kind": "tray"}, True),
        ("missing > 1 and kind = 'rack'", {"kind": "tray"}, False),
        ("coalesce(missing, label, 'none')", {"label": "A07"}, "A07"),
        ("1 / 0", {}, None),
        ("7 % 0", {}, None),
        # functions
        ("if(fill_pct > 50, 'over', 'ok')", {"fill_pct": 55}, "over"),
        ("if(missing, 'yes', 'no')", {}, "no"),
        ("min(3, '2', null, 5)", {}, 2),
        ("max(3, '2', 5)", {}, 5),
        ("abs(-4)", {}, 4),
        ("round(2.5)", {}, 3),
        ("round(-2.5)", {}, -3),
        ("round(1.005, 1)", {}, 1.0),
        ("floor(2.7) + ceil(2.1)", {}, 5),
        ("sqrt(16)", {}, 4.0),
        ("sqrt(-1)", {}, None),
        ("clamp(0, 120, 100)", {}, 100),
        ("scale_linear(150, 0, 100, 1, 3)", {}, 3.0),
        ("to_number('12.5') * 2", {}, 25.0),
        ("to_string(3) || 'U'", {}, "3U"),
        ("10 / 4", {}, 2.5),
        ("10 / 5", {}, 2),
    ],
)
def test_values(text, record, value):
    got = evaluate(text, record)
    assert got == value
    assert type(got) is type(value)


def test_hand_calculation_data_defined_width():
    # A tray of 84 cables drawn 0.4 + 84 / 14 = 6.4 mm wide; fill 40 % on a 0.25 to 2 mm ramp
    # over 0 to 100 % is 0.25 + 1.75 * 0.4 = 0.95 mm.
    assert evaluate("0.4 + cables / 14", {"cables": 84}) == pytest.approx(6.4)
    width = evaluate("scale_linear(fill_pct, 0, 100, 0.25, 2)", {"fill_pct": 40})
    assert width == pytest.approx(0.95)


def test_variables():
    assert evaluate("width_mm * $scale", {"width_mm": 300}, {"scale": 0.02}) == 6.0
    with pytest.raises(ExpressionError, match=r"No variable \$scale"):
        evaluate("$scale", {})


def test_meta_is_a_record():
    meta = Meta.of("T-12", "tray", fill_pct=41)
    assert parse("kind = 'tray' and fill_pct > 40").test(meta)
    assert evaluate("id", meta) == "T-12"


def test_fields():
    e = parse('if(a > 1, coalesce(b, "c d"), 0) or e in (f, 1) or g is null or $v')
    assert e.fields == {"a", "b", "c d", "e", "f", "g"}


def test_parsed_once_and_equal():
    assert parse("a + 1") is parse("a + 1")
    assert parse("a + 1") == ex.Expression("a + 1", parse("a + 1").tree)
    assert hash(parse("a + 1"))


def test_keywords_are_case_insensitive():
    assert evaluate("A > 1 AND B IS NOT NULL", {"A": 2, "B": 0}) is True


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("fill_pct >", "position 10: expected a value"),
        ("(1 + 2", "expected ')'"),
        ("1 2", "expected an operator or the end"),
        ("a ! b", "Can't read '! b' at position 2"),
        ("nope(1)", "no function 'nope'"),
        ("round()", "round() takes 1 to 2 arguments, not 0"),
        ("if(1, 2)", "if() takes 3 arguments, not 2"),
        ("x is 3", "expected 'null'"),
        ("'open", "Can't read"),
    ],
)
def test_errors_say_where(text, message):
    with pytest.raises(ExpressionError, match=message.replace("(", r"\(").replace(")", r"\)")):
        parse(text)


def test_no_eval_of_python():
    # Python syntax and attribute access aren't part of the language.
    for text in ("__import__('os')", "a.b", "[1]", "lambda: 1", "a ** 2"):
        with pytest.raises(ExpressionError):
            parse(text)


def test_field_values_must_be_plain():
    with pytest.raises(ExpressionError, match="not list"):
        evaluate("a", {"a": [1]})
