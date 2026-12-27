"""Equations set from the drawing's own text and lines (``draw.equations``, #430)."""

import pytest

from ictdesign.draw import Drawing, Line, Polygon, Text, to_svg
from ictdesign.draw import equations as eq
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
from ictdesign.draw.text import CAP_HEIGHT, MATH_FILE, font_of, text_width
from ictdesign.draw.truetype import font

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
    """The ink each shape covers: text by its measured width and its characters' own ink."""
    xs: list[float] = []
    ys: list[float] = []
    for s in shapes:
        if isinstance(s, Text):
            assert (s.valign, s.anchor, s.face) == ("baseline", "start", "math")
            xs += [s.x, s.x + text_width(s.text, s.size, face="math")]
            for ch in s.text:
                f = font(font_of(ch, "math"))
                _, bottom, _, top = f.ink(ch)
                ys += [s.y - top / f.em * s.size, s.y - bottom / f.em * s.size]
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
    assert num.x + text_width("1", 10, face="math") / 2 == pytest.approx(mid)
    assert den.x + text_width("1234", 10, face="math") / 2 == pytest.approx(mid)
    assert num.y < bar.y1 < den.y
    assert e.baseline - bar.y1 == pytest.approx(2.62)  # the font's axis height


def test_scripts_are_smaller_and_off_the_baseline():
    sub = [s for s in Equation(Sub("L", "c"), size=10).draw(0, 0) if isinstance(s, Text)]
    sup = [s for s in Equation(Sup("x", "2"), size=10).draw(0, 0) if isinstance(s, Text)]
    assert sub[1].size == sup[1].size == 6.5
    assert sub[1].y > sub[0].y and sup[1].y < sup[0].y


def test_tall_parentheses_and_roots_are_the_fonts_own_shapes():
    tall = Equation(Paren(Frac("a", "b"))).draw(0, 0)
    assert sum(1 for s in tall if not isinstance(s, (Text, Line))) == 2
    short = Equation(Paren(Row("a", Op("+"), "b"))).draw(0, 0)
    texts = [s.text for s in short if isinstance(s, Text)]
    assert (texts[0], texts[-1]) == ("(", ")")
    assert any(isinstance(s, Polygon) for s in Equation(Sqrt("x")).draw(0, 0))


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
    assert w.height > 3 * 5 * CAP_HEIGHT


def test_a_unit_follows_its_value_after_a_thin_space():
    a, b = (s for s in Equation(Unit("0.4", "dB/km"), size=10).draw(0, 0))
    assert b.x - (a.x + text_width("0.4", 10, face="math")) == pytest.approx(10 / 6)


def _drawn(expr) -> list[str]:
    return [s.text for s in Equation(expr).draw(0, 0) if isinstance(s, Text)]


def test_variables_are_italic_and_labels_numbers_units_and_constants_are_upright():
    assert _drawn(Row("V", Op("="), "2", "π", "ω", "h")) == ["𝑉", "=", "2", "π", "𝜔", "ℎ"]
    assert _drawn(Sub("L", "c")) == ["𝐿", "c"]  # a label: the loss of connectors
    assert _drawn(Sub("x", "i")) == ["𝑥", "𝑖"]  # an index
    assert _drawn(Unit("3", "m")) == ["3", "m"]
    assert _drawn(Sup(Sym("e", upright=True), "x")) == ["e", "𝑥"]


def test_a_functions_name_stands_clear_of_what_is_beside_it():
    def at(*parts):
        return [s.x for s in Equation(Row(*parts), size=18).draw(0, 0)]

    assert at("2", "ln", "x")[1] - at("2", "x")[1] == pytest.approx(3)
    assert at("ln", Paren("x"))[1] == pytest.approx(text_width("ln", 18, face="math"))


@pytest.mark.parametrize("content", ["x", Frac("a", "b"), Frac(Frac("a", "b"), Frac("c", "d"))])
def test_a_root_and_parentheses_grow_to_cover_what_they_hold(content):
    held = _extents(Equation(content, size=10).draw(0, 0))
    for node in (Sqrt(content), Paren(Row(content, Op("+"), Frac("1", "2")))):
        x0, y0, x1, y1 = _extents(Equation(node, size=10).draw(0, 0))
        assert y1 - y0 >= 0.92 * (held[3] - held[1]) and x1 - x0 > held[2] - held[0]


def test_a_shape_taller_than_the_fonts_tallest_is_stretched():
    tall = Frac("1", "2")
    for _ in range(6):
        tall = Frac(tall, "2")
    e = Equation(Sqrt(tall), size=10)
    sign = next(s for s in e.draw(0, 0) if isinstance(s, Polygon))
    ys = [y for _, y in sign.points]
    assert max(ys) - min(ys) >= e.height - 1e-6


def test_the_distances_are_the_fonts_own():
    f = pytest.importorskip("fontTools.ttLib").TTFont(MATH_FILE)
    c, variants = f["MATH"].table.MathConstants, f["MATH"].table.MathVariants
    assert c.ScriptPercentScaleDown / 100 == eq.SCRIPT
    for name, ours in (
        ("AxisHeight", eq.AXIS), ("FractionRuleThickness", eq.RULE),
        ("RadicalRuleThickness", eq.RULE), ("SubscriptShiftDown", eq.SUB_DROP),
        ("SubscriptTopMax", eq.SUB_TOP), ("SuperscriptShiftUp", eq.SUP_RISE),
        ("SuperscriptBaselineDropMax", eq.SUP_DROP), ("SpaceAfterScript", eq.AFTER_SCRIPT),
    ):  # fmt: skip
        assert getattr(c, name).Value / 1000 == pytest.approx(ours), name
    made = dict(zip(variants.VertGlyphCoverage.glyphs, variants.VertGlyphConstruction, strict=True))
    cmap = f.getBestCmap()
    for ch, ours in ("√", eq.RADICALS), ("(", eq.LEFT_PARENS), (")", eq.RIGHT_PARENS):
        records = made[cmap[ord(ch)]].MathGlyphVariantRecord
        assert tuple(f.getGlyphID(r.VariantGlyph) for r in records) == ours
    lean = f["MATH"].table.MathGlyphInfo.MathItalicsCorrectionInfo
    lean = dict(zip(lean.Coverage.glyphs, (v.Value for v in lean.ItalicsCorrection), strict=True))
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzαβγδεζηθικλμνξορστυφχψω":
        assert lean.get(cmap[ord(eq.italic(ch))], 0) / 1000 == eq.LEAN.get(ch, 0.0), ch


def test_a_formula_in_a_pdf_copies_and_is_found_as_it_reads():
    pypdf = pytest.importorskip("pypdf")
    pytest.importorskip("reportlab")
    import io

    from ictdesign.draw.pdf import pdf_file

    d: Drawing = Equation(Row(Sub("P", "out"), Op("="), "x"), size=10).drawing(5)
    text = pypdf.PdfReader(io.BytesIO(pdf_file(d))).pages[0].extract_text()
    assert "P" in text and "x" in text and "out" in text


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
