"""Equations set from the drawing's own text and lines (``draw.equations``, #430)."""

import pytest

from ictdesign.draw import Line, Polyline, Text, to_svg
from ictdesign.draw.equations import (
    Aligned,
    Equation,
    EquationError,
    Frac,
    Op,
    Paren,
    Row,
    Sqrt,
    Sub,
    Sup,
    Sym,
    Unit,
    from_sympy,
    log10,
    worked,
)
from ictdesign.draw.text import CAP_HEIGHT, DESCENT, text_width

CASES = {
    "sum": Row(Sub("L", "total"), Op("="), Sub("L", "fiber"), Op("+"), Sub("N", "c"), Op("×"),
               Sub("L", "c")),
    "frac": Row(Sub("V", "drop"), Op("="), Frac(Row("2", Op("×"), "ρ", Op("×"), "ℓ"), "A")),
    "log": Row("P", Op("="), "10", Op("×"), log10(Frac(Sub("P", "mW"), Unit("1", "mW")))),
    "power": Row("FSPL", Op("="), Sup(Paren(Frac(Row("4", "π", "d"), "λ")), "2")),
    "root": Row(Sub("I", "rms"), Op("="), Sqrt(Frac("P", "R"))),
    "nested": Frac(Frac("a", "b"), Sup(Sub("x", "i"), "2")),
}  # fmt: skip


def _extents(shapes) -> tuple[float, float, float, float]:
    """The ink each shape covers: text by its measured width, capitals and descent."""
    xs: list[float] = []
    ys: list[float] = []
    for s in shapes:
        if isinstance(s, Text):
            assert s.valign == "baseline" and s.anchor == "start"
            xs += [s.x, s.x + text_width(s.text, s.size)]
            ys += [s.y - CAP_HEIGHT * s.size, s.y + DESCENT * s.size]
        elif isinstance(s, Line):
            xs += [s.x1, s.x2]
            ys += [s.y1, s.y2]
        else:
            xs += [p[0] for p in s.points]
            ys += [p[1] for p in s.points]
    return min(xs), min(ys), max(xs), max(ys)


@pytest.mark.parametrize("name", list(CASES))
def test_an_equation_draws_inside_its_measured_extents(name):
    e = Equation(CASES[name], size=5)
    x0, y0, x1, y1 = _extents(e.draw(10, 20))
    eps = 1e-9
    assert x0 >= 10 - eps and y0 >= 20 - eps
    assert x1 <= 10 + e.width + eps and y1 <= 20 + e.height + eps


def test_the_same_equation_gives_the_same_svg():
    a = to_svg(Equation(CASES["power"]).drawing(1))
    assert a == to_svg(Equation(CASES["power"]).drawing(1))


def test_a_fraction_centers_its_parts_on_a_bar_at_the_axis():
    e = Equation(Frac("1", "1234"), size=10)
    shapes = e.draw(0, 0)
    bar = next(s for s in shapes if isinstance(s, Line))
    num, den = (s for s in shapes if isinstance(s, Text))
    mid = (bar.x1 + bar.x2) / 2
    assert num.x + text_width("1", 10) / 2 == pytest.approx(mid)
    assert den.x + text_width("1234", 10) / 2 == pytest.approx(mid)
    assert num.y < bar.y1 < den.y
    assert e.baseline - bar.y1 == pytest.approx(3.2)  # the axis, 0.32 em above the baseline


def test_scripts_are_smaller_and_off_the_baseline():
    sub = [s for s in Equation(Sub("L", "c"), size=10).draw(0, 0) if isinstance(s, Text)]
    sup = [s for s in Equation(Sup("x", "2"), size=10).draw(0, 0) if isinstance(s, Text)]
    assert sub[1].size == sup[1].size == 7.0
    assert sub[1].y > sub[0].y and sup[1].y < sup[0].y


def test_tall_parentheses_and_roots_are_drawn_as_lines():
    tall = Equation(Paren(Frac("a", "b"))).draw(0, 0)
    assert sum(1 for s in tall if not isinstance(s, (Text, Line))) == 2
    short = Equation(Paren(Row("a", Op("+"), "b"))).draw(0, 0)
    texts = [s.text for s in short if isinstance(s, Text)]
    assert (texts[0], texts[-1]) == ("(", ")")
    assert any(isinstance(s, Polyline) for s in Equation(Sqrt("x")).draw(0, 0))


def test_an_equation_reads_aloud_for_alt_text():
    assert Equation(CASES["sum"]).alt == "L sub total equals L sub fiber plus N sub c times L sub c"
    assert Equation(CASES["root"]).alt == "I sub rms equals the square root of P over R"
    assert Equation(Sup("x", "3")).alt == "x cubed"
    assert Equation(Frac(Row("a", Op("+"), "b"), "c")).alt == "open a plus b close over c"
    assert Equation(Sym("Δ", say="delta")).alt == "delta"
    d = Equation(CASES["frac"]).drawing()
    assert d.desc == d.title == Equation(CASES["frac"]).alt


def test_worked_lines_up_on_the_equals_signs():
    w = worked(Sub("L", "fiber"), Row("α", Op("×"), "ℓ"),
               Row(Unit("0.4", "dB/km"), Op("×"), Unit("2.5", "km")), Unit("1.0", "dB"),
               size=5)  # fmt: skip
    equals = [s for s in w.draw(0, 0) if isinstance(s, Text) and s.text == "="]
    assert len(equals) == 3 and len({round(s.x, 9) for s in equals}) == 1
    assert w.alt.startswith("L sub fiber equals α times ℓ; equals 0.4 dB/km times 2.5 km")
    assert w.height > 3 * 5 * (CAP_HEIGHT + DESCENT)


def test_a_unit_follows_its_value_after_a_thin_space():
    a, b = (s for s in Equation(Unit("0.4", "dB/km"), size=10).draw(0, 0))
    assert b.x - (a.x + text_width("0.4", 10)) == pytest.approx(1.7)


def test_bad_input_is_refused():
    with pytest.raises(EquationError):
        Sym("two\nlines")
    with pytest.raises(EquationError):
        Equation(Sym("x"), size=0)
    with pytest.raises(EquationError):
        Row(object())
    with pytest.raises(EquationError):
        Aligned(())


def test_from_sympy_sets_sums_products_powers_roots_and_equalities():
    sympy = pytest.importorskip("sympy")
    a, b, ell, r = sympy.symbols("alpha b ell R")
    P = sympy.Symbol("P_out")
    assert Equation(from_sympy(sympy.Eq(sympy.Symbol("L_fiber"), a * ell))).alt == (
        "L sub fiber equals α times ell"
    )
    assert Equation(from_sympy(sympy.sqrt(P / r))).alt == "the square root of P sub out over R"
    assert Equation(from_sympy(a - b)).alt == "α minus b"
    assert Equation(from_sympy(1 / r)).alt == "1 over R"
    assert Equation(from_sympy(sympy.Rational(1, 2) * b)).alt == "b over 2"
    assert Equation(from_sympy((a + b) ** 2)).alt == "open α plus b close squared"
    assert Equation(from_sympy(sympy.log(b))).alt == "ln open b close"
    assert Equation(from_sympy(a, names={"alpha": Unit("0.4", "dB/km")})).alt == "0.4 dB/km"
    assert Equation(from_sympy(-a * b)).alt == "− α times b"


def test_from_sympy_refuses_what_it_cant_set():
    sympy = pytest.importorskip("sympy")
    with pytest.raises(EquationError):
        from_sympy(sympy.Integral(sympy.Symbol("x"), sympy.Symbol("x")))
