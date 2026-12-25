"""Equations set from the drawing's own text and lines: fractions, subscripts, superscripts,
square roots, parentheses and units, laid out the way a textbook sets them, in the one font
every output draws with (DejaVu Sans, ``draw.text``). An equation is vector in SVG and PDF,
draws as other text does in PNG, and is the same, byte for byte, every time: no LaTeX, no
system fonts and no font engine. Its extents are measured, so a sheet places it from its
``width`` and ``height`` with a gap around it, like anything else.

Build an expression from ``Sym``, ``Op``, ``Row``, ``Frac``, ``Sub``, ``Sup``, ``Sqrt``,
``Paren`` and ``Unit``, or from a SymPy expression with ``from_sympy`` (SymPy is optional,
imported only there). ``Equation`` sets one, and ``Aligned`` sets several lines lined up on
their equals signs; ``worked`` sets a worked calculation: the formula, the values put in,
and the result. Every equation reads aloud for alt text (``Equation.alt``).

Variables are set upright: the package carries no italic face.

>>> e = Equation(Row(Sub("L", "total"), Op("="), Frac(Sym("P"), Sym("A"))), size=5)
>>> e.alt
'L sub total equals P over A'
>>> round(e.width, 2), round(e.height, 2)
(23.79, 9.95)
>>> worked(Sub("L", "fiber"), Row(Sym("α"), Op("×"), Sym("ℓ")),
...        Row(Unit("0.4", "dB/km"), Op("×"), Unit("2", "km")), Unit("0.8", "dB")).alt
'L sub fiber equals α times ℓ; equals 0.4 dB/km times 2 km; equals 0.8 dB'

The result of a worked calculation is the caller's: give it from the library's model call,
never from evaluating the drawn expression, so a sheet can't show a number the library
wouldn't compute.
"""

from dataclasses import dataclass
from typing import Any

from ..errors import ICTDesignError
from .drawing import INK, Drawing
from .shapes import Curve, Line, Polyline, Text
from .text import CAP_HEIGHT, DESCENT, text_width

SCRIPT = 0.7  # a subscript's or superscript's size, of its base's
AXIS = 0.32  # the math axis, where a fraction bar and a minus sit, above the baseline (em)
GAP = 0.18  # space between a fraction's bar and its parts (em)
RULE = 0.06  # the weight of a fraction bar and a radical (em)
OP_SPACE = 0.28  # space each side of an operator (em)
THIN = 0.17  # a thin space, before a unit (em)

# How each operator reads aloud.
SPOKEN = {"=": "equals", "+": "plus", "−": "minus", "-": "minus", "×": "times", "·": "times",
          "/": "divided by", "≈": "is about", "≤": "is at most", "≥": "is at least",
          "<": "is less than", ">": "is more than", "±": "plus or minus"}  # fmt: skip


class EquationError(ICTDesignError, ValueError):
    """An expression that can't be set as an equation."""


@dataclass(frozen=True, slots=True)
class Box:
    """How much room a part takes, at the size it is set: across, and above and below its
    baseline."""

    width: float
    ascent: float
    descent: float

    @property
    def height(self) -> float:
        return self.ascent + self.descent


class Node:
    """A part of an expression: it measures itself (``box``), draws itself with its baseline
    at a point (``place``, y down) and reads itself aloud (``spoken``)."""

    def box(self, size: float) -> Box:
        raise NotImplementedError

    def place(self, x: float, y: float, size: float, color: str) -> list:
        raise NotImplementedError

    def spoken(self) -> str:
        raise NotImplementedError


def node(part: Node | str | float) -> Node:
    """A part as a ``Node``: a string or a number becomes a ``Sym``.

    Parameters
    ----------
    part
        A node, or a string or number.

    Returns
    -------
    Node
        The node.
    """
    if isinstance(part, Node):
        return part
    if isinstance(part, (str, int, float)):
        return Sym(str(part))
    raise EquationError(f"Can't set {part!r} in an equation.")


def _text(x: float, y: float, s: str, size: float, color: str) -> Text:
    return Text(x, y, s, size, color=color, anchor="start", valign="baseline")


@dataclass(frozen=True, slots=True)
class Sym(Node):
    """A run of text: a variable, a number or a function name. ``say`` is how it reads aloud,
    when not as written."""

    text: str
    say: str = ""

    def __post_init__(self):
        if "\n" in self.text:
            raise EquationError("A symbol is one line of text.")

    def box(self, size: float) -> Box:
        return Box(text_width(self.text, size), CAP_HEIGHT * size, DESCENT * size)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        return [_text(x, y, self.text, size, color)] if self.text else []

    def spoken(self) -> str:
        return self.say or self.text


@dataclass(frozen=True, slots=True)
class Op(Node):
    """An operator or relation (``=``, ``+``, ``−``, ``×``), with space either side."""

    text: str

    def box(self, size: float) -> Box:
        w = text_width(self.text, size) + 2 * OP_SPACE * size
        return Box(w, CAP_HEIGHT * size, DESCENT * size)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        return [_text(x + OP_SPACE * size, y, self.text, size, color)]

    def spoken(self) -> str:
        return SPOKEN.get(self.text, self.text)


@dataclass(frozen=True, slots=True, init=False)
class Row(Node):
    """Parts set one after another on a common baseline."""

    parts: tuple[Node, ...]

    def __init__(self, *parts: Node | str | float):
        object.__setattr__(self, "parts", tuple(node(p) for p in parts))

    def box(self, size: float) -> Box:
        boxes = [p.box(size) for p in self.parts] or [Box(0.0, 0.0, 0.0)]
        return Box(sum(b.width for b in boxes), max(b.ascent for b in boxes),
                   max(b.descent for b in boxes))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        out: list = []
        for p in self.parts:
            out += p.place(x, y, size, color)
            x += p.box(size).width
        return out

    def spoken(self) -> str:
        return " ".join(s for s in (p.spoken() for p in self.parts) if s)


@dataclass(frozen=True, slots=True, init=False)
class Frac(Node):
    """A fraction: ``num`` over ``den``, each centered on a bar at the math axis."""

    num: Node
    den: Node

    def __init__(self, num: Node | str | float, den: Node | str | float):
        object.__setattr__(self, "num", node(num))
        object.__setattr__(self, "den", node(den))

    def box(self, size: float) -> Box:
        n, d = self.num.box(size), self.den.box(size)
        w = max(n.width, d.width) + 2 * 0.12 * size
        up = AXIS * size + RULE * size / 2 + GAP * size + n.height
        down = -AXIS * size + RULE * size / 2 + GAP * size + d.height
        return Box(w, up, max(down, 0.0))

    def place(self, x: float, y: float, size: float, color: str) -> list:
        n, d, b = self.num.box(size), self.den.box(size), self.box(size)
        bar = y - AXIS * size
        half = RULE * size / 2
        out: list = [Line(x + 0.06 * size, bar, x + b.width - 0.06 * size, bar, stroke=color,
                          width=RULE * size)]  # fmt: skip
        out += self.num.place(x + (b.width - n.width) / 2, bar - half - GAP * size - n.descent,
                              size, color)  # fmt: skip
        out += self.den.place(x + (b.width - d.width) / 2, bar + half + GAP * size + d.ascent,
                              size, color)  # fmt: skip
        return out

    def spoken(self) -> str:
        return f"{_group(self.num)} over {_group(self.den)}"


def _group(n: Node) -> str:
    """How a part reads where it would need parentheses to be heard right."""
    s = n.spoken()
    return f"open {s} close" if isinstance(n, Row) and len(n.parts) > 1 else s


@dataclass(frozen=True, slots=True, init=False)
class Sup(Node):
    """``base`` raised to ``power``, set small and up."""

    base: Node
    power: Node

    def __init__(self, base: Node | str | float, power: Node | str | float):
        object.__setattr__(self, "base", node(base))
        object.__setattr__(self, "power", node(power))

    def _shift(self, size: float) -> float:
        b, p = self.base.box(size), self.power.box(size * SCRIPT)
        return max(0.42 * size, b.ascent - 0.55 * p.ascent)

    def box(self, size: float) -> Box:
        b, p = self.base.box(size), self.power.box(size * SCRIPT)
        return Box(b.width + p.width + 0.04 * size, max(b.ascent, self._shift(size) + p.ascent),
                   b.descent)  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        w = self.base.box(size).width
        return (self.base.place(x, y, size, color)
                + self.power.place(x + w + 0.04 * size, y - self._shift(size), size * SCRIPT,
                                   color))  # fmt: skip

    def spoken(self) -> str:
        p = self.power.spoken()
        b = _group(self.base)
        return {"2": f"{b} squared", "3": f"{b} cubed"}.get(p, f"{b} to the power {p}")


@dataclass(frozen=True, slots=True, init=False)
class Sub(Node):
    """``base`` with a subscript ``index``, set small and down: ``L`` sub ``total``."""

    base: Node
    index: Node

    def __init__(self, base: Node | str | float, index: Node | str | float):
        object.__setattr__(self, "base", node(base))
        object.__setattr__(self, "index", node(index))

    def _drop(self, size: float) -> float:
        return max(0.22 * size, self.base.box(size).descent - 0.1 * size)

    def box(self, size: float) -> Box:
        b, i = self.base.box(size), self.index.box(size * SCRIPT)
        return Box(b.width + i.width + 0.03 * size, b.ascent,
                   max(b.descent, self._drop(size) + i.descent))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        w = self.base.box(size).width
        return (self.base.place(x, y, size, color)
                + self.index.place(x + w + 0.03 * size, y + self._drop(size), size * SCRIPT,
                                   color))  # fmt: skip

    def spoken(self) -> str:
        return f"{self.base.spoken()} sub {self.index.spoken()}"


@dataclass(frozen=True, slots=True, init=False)
class Sqrt(Node):
    """The square root of ``content``, under a radical drawn as lines."""

    content: Node

    def __init__(self, content: Node | str | float):
        object.__setattr__(self, "content", node(content))

    def box(self, size: float) -> Box:
        c = self.content.box(size)
        return Box(c.width + 0.75 * size, c.ascent + 0.2 * size, c.descent + 0.05 * size)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        c, b = self.content.box(size), self.box(size)
        top = y - b.ascent + RULE * size / 2
        bottom = y + c.descent
        sign = (
            (x + 0.05 * size, y - 0.35 * size),
            (x + 0.2 * size, y - 0.42 * size),
            (x + 0.38 * size, bottom),
            (x + 0.62 * size, top),
            (x + b.width, top),
        )
        return [Polyline(sign, stroke=color, width=RULE * size)] + self.content.place(
            x + 0.68 * size, y, size, color
        )

    def spoken(self) -> str:
        return f"the square root of {_group(self.content)}"


def _paren(x: float, bow: float, top: float, mid: float, bottom: float) -> tuple:
    """A tall parenthesis as two Bezier pieces: ends at ``x``, the middle bowed by ``bow``."""
    return ((x, top), (x + bow, top + (mid - top) / 2), (x + bow, mid), (x + bow, mid),
            (x + bow, mid + (bottom - mid) / 2), (x, bottom), (x, bottom))  # fmt: skip


@dataclass(frozen=True, slots=True, init=False)
class Paren(Node):
    """``content`` in parentheses grown to its height."""

    content: Node

    def __init__(self, content: Node | str | float):
        object.__setattr__(self, "content", node(content))

    def _tall(self, size: float) -> bool:
        c = self.content.box(size)
        return c.ascent > CAP_HEIGHT * size * 1.05 or c.descent > DESCENT * size * 1.05

    def box(self, size: float) -> Box:
        c = self.content.box(size)
        if not self._tall(size):
            return Box(c.width + 2 * text_width("(", size), max(c.ascent, 0.76 * size),
                       max(c.descent, DESCENT * size))  # fmt: skip
        return Box(c.width + 0.9 * size, c.ascent + 0.08 * size, c.descent + 0.08 * size)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        c, b = self.content.box(size), self.box(size)
        if not self._tall(size):
            pw = text_width("(", size)
            return ([_text(x, y, "(", size, color)] + self.content.place(x + pw, y, size, color)
                    + [_text(x + pw + c.width, y, ")", size, color)])  # fmt: skip
        top, bottom = y - b.ascent, y + b.descent
        mid = (top + bottom) / 2
        lx, rx = x + 0.3 * size, x + b.width - 0.3 * size  # the ends; the middles bow out
        bow = 0.22 * size
        width = RULE * size * 1.2
        left = Curve(_paren(lx, -bow, top, mid, bottom), stroke=color, width=width)
        right = Curve(_paren(rx, bow, top, mid, bottom), stroke=color, width=width)
        return [left, right] + self.content.place(x + 0.45 * size, y, size, color)

    def spoken(self) -> str:
        return f"open {self.content.spoken()} close"


@dataclass(frozen=True, slots=True)
class Unit(Node):
    """A quantity: ``value`` and its ``unit`` after a thin space (``0.4 dB/km``)."""

    value: str
    unit: str = ""

    def box(self, size: float) -> Box:
        w = text_width(self.value, size)
        if self.unit:
            w += THIN * size + text_width(self.unit, size)
        return Box(w, CAP_HEIGHT * size, DESCENT * size)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        out = [_text(x, y, self.value, size, color)]
        if self.unit:
            out.append(_text(x + text_width(self.value, size) + THIN * size, y, self.unit, size,
                             color))  # fmt: skip
        return out

    def spoken(self) -> str:
        return f"{self.value} {self.unit}".strip()


@dataclass(frozen=True, slots=True)
class Equation:
    """An expression set at ``size`` (the em height, in drawing units) in ``color``: measured
    (``width``, ``height``, and ``baseline`` below its top) and drawn with its top left
    corner at a point (``draw``) or as a drawing of its own (``drawing``)."""

    expr: Node
    size: float = 4.0
    color: str = INK

    def __post_init__(self):
        object.__setattr__(self, "expr", node(self.expr))
        if self.size <= 0:
            raise EquationError("An equation's size is more than zero.")

    @property
    def _box(self) -> Box:
        return self.expr.box(self.size)

    @property
    def width(self) -> float:
        return self._box.width

    @property
    def height(self) -> float:
        return self._box.height

    @property
    def baseline(self) -> float:
        """How far the baseline is below the top."""
        return self._box.ascent

    @property
    def alt(self) -> str:
        """The equation as it reads aloud, for alt text."""
        return self.expr.spoken()

    def draw(self, x: float, y: float) -> list:
        """The equation's shapes, with its top left corner at (``x``, ``y``), y down."""
        return self.expr.place(x, y + self.baseline, self.size, self.color)

    def drawing(self, margin: float = 0.0) -> Drawing:
        """The equation as a drawing in millimeters, framed by its extents and ``margin``."""
        w, h = self.width + 2 * margin, self.height + 2 * margin
        return Drawing(view=(0.0, 0.0, w, h), units="mm", font=self.size, title=self.alt,
                       desc=self.alt).add(*self.draw(margin, margin))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Aligned:
    """Lines of equations lined up on their relations: each row is a left side (empty to
    carry on from the line above), a relation (``=`` by default) and a right side, with
    ``leading`` em of space between lines."""

    rows: tuple[tuple[Node, Node, Node], ...]
    size: float = 4.0
    color: str = INK
    leading: float = 0.6

    def __post_init__(self):
        if not self.rows:
            raise EquationError("Aligned equations need at least one row.")
        object.__setattr__(self, "rows", tuple(tuple(node(p) for p in r) for r in self.rows))

    def _measure(self) -> tuple[float, float, list[Box]]:
        s = self.size
        lefts = [r[0].box(s).width for r in self.rows]
        rels = [r[1].box(s).width for r in self.rows]
        rows = [Row(*r).box(s) for r in self.rows]
        return max(lefts), max(rels), rows

    @property
    def width(self) -> float:
        left, rel, _ = self._measure()
        return left + rel + max(r[2].box(self.size).width for r in self.rows)

    @property
    def height(self) -> float:
        _, _, rows = self._measure()
        return sum(b.height for b in rows) + self.leading * self.size * (len(rows) - 1)

    @property
    def alt(self) -> str:
        return "; ".join(Row(*r).spoken() for r in self.rows)

    def draw(self, x: float, y: float) -> list:
        """The lines' shapes, with the top left corner at (``x``, ``y``), y down."""
        left, rel, rows = self._measure()
        s = self.size
        out: list = []
        for (lhs, op, rhs), b in zip(self.rows, rows, strict=True):
            base = y + b.ascent
            out += lhs.place(x + left - lhs.box(s).width, base, s, self.color)
            out += op.place(x + left + (rel - op.box(s).width) / 2, base, s, self.color)
            out += rhs.place(x + left + rel, base, s, self.color)
            y += b.height + self.leading * s
        return out

    def drawing(self, margin: float = 0.0) -> Drawing:
        """The lines as a drawing in millimeters, framed by their extents and ``margin``."""
        w, h = self.width + 2 * margin, self.height + 2 * margin
        return Drawing(view=(0.0, 0.0, w, h), units="mm", font=self.size, title=self.alt,
                       desc=self.alt).add(*self.draw(margin, margin))  # fmt: skip


def worked(lhs: Node | str, formula: Node | str, values: Node | str, result: Node | str,
           *, size: float = 4.0, color: str = INK) -> Aligned:  # fmt: skip
    """A worked calculation on three lines lined up on their equals signs: ``lhs`` equals the
    ``formula``, then the formula with its ``values`` put in, then the ``result``. Give the
    result from the library's model call, not from the drawn expression.

    Parameters
    ----------
    lhs
        What is worked out, such as ``L``.
    formula
        The formula.
    values
        The formula with the values put in.
    result
        The result, from the library's own call.
    size
        The text size.
    color
        The text color.

    Returns
    -------
    Aligned
        The three lines, lined up on their equals signs.
    """
    eq = Op("=")
    blank = Sym("")
    return Aligned(((node(lhs), eq, node(formula)), (blank, eq, node(values)),
                    (blank, eq, node(result))), size=size, color=color)  # fmt: skip


GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "epsilon": "ε",
         "eta": "η", "theta": "θ", "lambda": "λ", "lamda": "λ", "mu": "μ", "pi": "π",
         "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω",
         "Omega": "Ω"}  # fmt: skip


def _symbol(name: str) -> Node:
    """A SymPy symbol's name as set: Greek names as letters, ``L_total`` as L sub total."""
    head, _, index = name.partition("_")
    base = Sym(GREEK.get(head, head))
    return Sub(base, Sym(GREEK.get(index, index))) if index else base


def _number(value) -> str:
    text = str(value)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace("-", "−")


def from_sympy(expr: Any, *, names: dict | None = None) -> Node:
    """A SymPy expression (or ``Eq``) as a ``Node``: sums and differences, products with
    their negative powers as a fraction, powers, square roots, the natural ``log`` (set as
    ln; set a base-10 log with ``log10``), function calls and numbers. ``names`` sets a
    symbol by its name as another node, a unit say (needs SymPy).

    Parameters
    ----------
    expr
        A SymPy expression or ``Eq``.
    names
        A symbol's name to the node to set it as.

    Returns
    -------
    Node
        The expression as a node.

    Examples
    --------
    >>> import sympy
    >>> a, l = sympy.symbols("alpha ell")
    >>> Equation(from_sympy(sympy.Eq(sympy.Symbol("L_fiber"), a * l))).alt
    'L sub fiber equals α times ell'
    """
    import sympy

    names = names or {}

    def conv(e, top: bool = True) -> Node:
        if isinstance(e, sympy.Equality):
            return Row(conv(e.lhs), Op("="), conv(e.rhs))
        if isinstance(e, sympy.Symbol):
            return names.get(e.name) or _symbol(e.name)
        if isinstance(e, sympy.Rational) and not isinstance(e, sympy.Integer):
            return Frac(_number(e.p), _number(e.q))
        if e.is_Number:
            return Sym(_number(e))
        if isinstance(e, sympy.Add):
            parts: list[Node] = []
            for i, t in enumerate(e.as_ordered_terms()):
                neg = t.could_extract_minus_sign()
                if i:
                    parts.append(Op("−" if neg else "+"))
                elif neg:
                    parts.append(Sym("−"))
                parts.append(conv(-t if neg else t, False))
            return Row(*parts) if top else Paren(Row(*parts))
        if isinstance(e, sympy.Mul):
            num, den = sympy.fraction(e)
            if den != 1:
                return Frac(conv(num), conv(den))
            factors = e.as_ordered_factors()
            if factors[0] == -1:
                return Row(Sym("−"), conv(sympy.Mul(*factors[1:]), False))
            out: list[Node] = []
            for i, f in enumerate(factors):
                if i:
                    out.append(Op("×"))
                out.append(conv(f, False))
            return Row(*out)
        if isinstance(e, sympy.Pow):
            base, exp = e.args
            if exp == sympy.Rational(1, 2):
                return Sqrt(conv(base))
            if exp.is_Number and exp < 0:
                return Frac("1", conv(base**-exp))
            b = conv(base, False)
            if isinstance(base, (sympy.Add, sympy.Mul, sympy.Pow)):
                b = Paren(conv(base))
            return Sup(b, conv(exp))
        if isinstance(e, sympy.log):
            return Row(Sym("ln"), Paren(conv(e.args[0])))
        if isinstance(e, sympy.Function):
            name = type(e).__name__
            args = [conv(a) for a in e.args]
            inner: list[Node] = []
            for i, a in enumerate(args):
                if i:
                    inner.append(Sym(", "))
                inner.append(a)
            return Row(Sym(name), Paren(Row(*inner)))
        raise EquationError(f"Can't set {e!r} (a {type(e).__name__}) as an equation yet.")

    return conv(sympy.sympify(expr))


def log10(arg: Node | str) -> Node:
    """log₁₀ of ``arg``: ``log`` with a subscript 10, and its argument in parentheses.

    Parameters
    ----------
    arg
        The argument.

    Returns
    -------
    Node
        The node.
    """
    return Row(Sub("log", "10"), Paren(node(arg)))


__all__ = ["AXIS", "GREEK", "SCRIPT", "Aligned", "Box", "Equation", "EquationError", "Frac",
           "Node", "Op", "Paren", "Row", "Sqrt", "Sub", "Sup", "Sym", "Unit", "from_sympy",
           "log10", "node", "worked"]  # fmt: skip
