"""Equations set from the drawing's own text and lines: fractions, subscripts, superscripts,
square roots, parentheses and units, laid out the way a textbook sets them, in IBM Plex Math
(``draw.text.MATH_FILE``) with the distances that font's own math table gives. An equation is
vector in SVG and PDF, draws as other text does in PNG, and is the same, byte for byte, every
time: no LaTeX, no system fonts and no font engine. Its extents are measured, so a sheet places
it from its ``width`` and ``height`` with a gap around it, like anything else.

Build an expression from ``Sym``, ``Op``, ``Row``, ``Frac``, ``Sub``, ``Sup``, ``Sqrt``,
``Paren`` and ``Unit``, or from a SymPy expression with ``from_sympy`` (SymPy is optional,
imported only there). ``Equation`` sets one, and ``Aligned`` sets several lines lined up on
their equals signs; ``worked`` sets a worked calculation: the formula, the values put in,
and the result. Every equation reads aloud for alt text (``Equation.alt``).

A letter on its own is a variable, set in italics; numbers, units, function names, words and
subscripts that are labels (``L`` sub ``c``) are upright, as ISO 80000-2 sets them, and so are π
and a ``Sym`` made with ``upright`` (the constant e, say).

>>> e = Equation(Row(Sub("L", "total"), Op("="), Frac(Sym("P"), Sym("A"))), size=5)
>>> e.alt
'L sub total equals P over A'
>>> round(e.width, 2), round(e.height, 2)
(21.8, 10.39)
>>> worked(Sub("L", "fiber"), Row(Sym("α"), Op("×"), Sym("ℓ")),
...        Row(Unit("0.4", "dB/km"), Op("×"), Unit("2", "km")), Unit("0.8", "dB")).alt
'L sub fiber equals α times ℓ; equals 0.4 dB/km times 2 km; equals 0.8 dB'

The result of a worked calculation is the caller's: give it from the library's model call,
never from evaluating the drawn expression, so a sheet can't show a number the library
wouldn't compute.
"""

from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any, Self

from ..errors import ICTDesignError
from .drawing import INK, Drawing
from .shapes import Line, Polygon, Text
from .text import CAP_HEIGHT, MATH_FILE, font_of, text_width
from .truetype import font

# Distances in ems. Those marked with a name are that value of IBM Plex Math's MATH table
# (OpenType, MathConstants), which a test reads back from the font.
SCRIPT = 0.65  # a subscript's or superscript's size, of its base's: ScriptPercentScaleDown
AXIS = 0.262  # where a fraction bar and a minus sit, above the baseline: AxisHeight
RULE = 0.066  # the weight of a fraction bar and a radical's: FractionRuleThickness
SUB_DROP = 0.2  # a subscript's baseline, below its base's: SubscriptShiftDown
SUB_TOP = 0.413  # the highest a subscript's top goes: SubscriptTopMax
SUP_RISE = 0.477  # a superscript's baseline, above its base's: SuperscriptShiftUp
SUP_DROP = 0.221  # how far below its base's top it may start: SuperscriptBaselineDropMax
AFTER_SCRIPT = 0.042  # space after a script: SpaceAfterScript
GAP = 0.178  # space between a fraction's bar and its parts
_NUM_RISE = 0.66  # the least a numerator's baseline rises
_DEN_DROP = 0.72  # the least a denominator's baseline drops
_ROOT_GAP = 0.131  # space between a radical's bar and what is under it
_THIN = 3 / 18  # a thin space: before a unit, and round a function's name
_BINARY = 4 / 18  # each side of an operator such as + and ×
_RELATION = 5 / 18  # each side of a relation such as =
_RELATIONS = frozenset("=≈≤≥<>≠≡∝→")
_FUNCTIONS = frozenset({"log", "ln", "exp", "sin", "cos", "tan", "min", "max"})
# The glyph numbers of the taller radicals and parentheses, shortest first: MathVariants.
RADICALS = (5222, *range(5898, 5910))
LEFT_PARENS = (3539, *range(3650, 4300, 59))
RIGHT_PARENS = (3540, *range(3651, 4301, 59))
# How far an italic letter leans past its width at the top: MathItalicsCorrectionInfo.
LEAN = {"C": 0.078, "E": 0.069, "F": 0.093, "H": 0.087, "I": 0.087, "J": 0.097, "K": 0.082,
        "M": 0.087, "N": 0.101, "S": 0.066, "T": 0.1, "U": 0.098, "V": 0.124, "W": 0.121,
        "X": 0.121, "Y": 0.123, "Z": 0.07, "d": 0.05, "f": 0.195, "i": 0.05, "j": 0.05,
        "l": 0.05, "v": 0.074, "w": 0.067, "y": 0.074, "ζ": 0.09, "ξ": 0.105, "σ": 0.053,
        "τ": 0.06, "χ": 0.056}  # fmt: skip

# How each operator reads aloud.
_SPOKEN = {"=": "equals", "+": "plus", "−": "minus", "-": "minus", "×": "times", "·": "times",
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
    return Text(x, y, s, size, color=color, anchor="start", valign="baseline", face="math")


def _box(s: str, size: float) -> Box:
    """The room a run of text takes: its width, and its ink above and below the baseline."""
    up = down = 0.0
    for ch in s:
        f = font(font_of(ch, "math"))
        _, bottom, _, top = f.ink(ch)
        up, down = max(up, top / f.em), max(down, -bottom / f.em)
    return Box(text_width(s, size, face="math"), up * size, down * size)


def italic(ch: str) -> str:
    """A letter as its italic among Unicode's mathematical letters, which a math font draws as
    a variable; anything else, and the constant π, as it is.

    Parameters
    ----------
    ch
        One character.

    Returns
    -------
    str
        The character to draw.

    Examples
    --------
    >>> italic("V"), italic("π"), italic("2")
    ('𝑉', 'π', '2')
    """
    if ch == "h":
        return "ℎ"  # Unicode keeps the italic h apart, as Planck's constant
    for first, last, at in (("A", "Z", 0x1D434), ("a", "z", 0x1D44E), ("α", "ω", 0x1D6FC)):
        if first <= ch <= last and ch != "π":
            return chr(at + ord(ch) - ord(first))
    return ch


@dataclass(frozen=True, slots=True)
class Sym(Node):
    """A run of text: a variable, a number or a function name. A single letter is set in
    italics unless ``upright``. ``say`` is how it reads aloud, when not as written."""

    text: str
    say: str = ""
    upright: bool = False

    def __post_init__(self):
        if "\n" in self.text:
            raise EquationError("A symbol is one line of text.")

    @property
    def _set(self) -> str:
        return italic(self.text) if len(self.text) == 1 and not self.upright else self.text

    def box(self, size: float) -> Box:
        return _box(self._set, size)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        return [_text(x, y, self._set, size, color)] if self.text else []

    def spoken(self) -> str:
        return self.say or self.text


@dataclass(frozen=True, slots=True)
class Op(Node):
    """An operator or relation (``=``, ``+``, ``−``, ``×``), with space either side: more
    round a relation, and half as much when ``tight``, as in a superscript."""

    text: str
    tight: bool = False

    @property
    def _space(self) -> float:
        return (_RELATION if self.text in _RELATIONS else _BINARY) * (0.5 if self.tight else 1.0)

    def box(self, size: float) -> Box:
        b = _box(self.text, size)
        return Box(b.width + 2 * self._space * size, b.ascent, b.descent)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        return [_text(x + self._space * size, y, self.text, size, color)]

    def spoken(self) -> str:
        return _SPOKEN.get(self.text, self.text)


def _is_function(n: Node) -> bool:
    n = n.base if isinstance(n, (Sub, Sup)) else n
    return isinstance(n, Sym) and n.text in _FUNCTIONS


def _script(n: Node, label: bool = False) -> Node:
    """A part as a script sets it: its operators close, and with ``label`` (a subscript) its
    single letters upright, but for the indexes i, j and k."""
    if isinstance(n, Row):
        return Row(*(_script(p, label) for p in n.parts))
    if isinstance(n, Op):
        return replace(n, tight=True)
    if label and isinstance(n, Sym) and n.text not in ("i", "j", "k"):
        return replace(n, upright=True)
    return n


@dataclass(frozen=True, slots=True, init=False)
class Row(Node):
    """Parts set one after another on a common baseline."""

    parts: tuple[Node, ...]

    def __init__(self, *parts: Node | str | float):
        object.__setattr__(self, "parts", tuple(node(p) for p in parts))

    def _spaces(self) -> list[float]:
        """The space before each part, in ems: a thin one between a function's name and what
        stands beside it, but an operator (which has its own) or a parenthesis after it."""
        out = [0.0] * len(self.parts)
        for i, (a, b) in enumerate(pairwise(self.parts), 1):
            if (_is_function(a) and not isinstance(b, (Op, Paren))) or (
                _is_function(b) and not isinstance(a, Op)
            ):
                out[i] = _THIN
        return out

    def box(self, size: float) -> Box:
        boxes = [p.box(size) for p in self.parts] or [Box(0.0, 0.0, 0.0)]
        return Box(sum(b.width for b in boxes) + sum(self._spaces()) * size,
                   max(b.ascent for b in boxes), max(b.descent for b in boxes))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        out: list = []
        for p, space in zip(self.parts, self._spaces(), strict=True):
            x += space * size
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

    def _shifts(self, n: Box, d: Box, size: float) -> tuple[float, float]:
        """How far the numerator's baseline rises and the denominator's drops."""
        clear = (RULE / 2 + GAP) * size
        return (max(_NUM_RISE * size, AXIS * size + clear + n.descent),
                max(_DEN_DROP * size, -AXIS * size + clear + d.ascent))  # fmt: skip

    def box(self, size: float) -> Box:
        n, d = self.num.box(size), self.den.box(size)
        up, down = self._shifts(n, d, size)
        return Box(max(n.width, d.width) + 2 * 0.16 * size, up + n.ascent, down + d.descent)

    def place(self, x: float, y: float, size: float, color: str) -> list:
        n, d, b = self.num.box(size), self.den.box(size), self.box(size)
        up, down = self._shifts(n, d, size)
        bar = y - AXIS * size
        return [
            Line(x + 0.06 * size, bar, x + b.width - 0.06 * size, bar, stroke=color,
                 width=RULE * size),
            *self.num.place(x + (b.width - n.width) / 2, y - up, size, color),
            *self.den.place(x + (b.width - d.width) / 2, y + down, size, color),
        ]  # fmt: skip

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
        object.__setattr__(self, "power", _script(node(power)))

    def _shift(self, size: float) -> float:
        return max(SUP_RISE * size, self.base.box(size).ascent - SUP_DROP * size)

    def _lean(self, size: float) -> float:
        """How far the power moves right to clear an italic base."""
        b = self.base
        return LEAN.get(b.text, 0.0) * size if isinstance(b, Sym) and not b.upright else 0.0

    def box(self, size: float) -> Box:
        b, p = self.base.box(size), self.power.box(size * SCRIPT)
        up = self._shift(size)
        return Box(b.width + self._lean(size) + p.width + AFTER_SCRIPT * size,
                   max(b.ascent, up + p.ascent), max(b.descent, p.descent - up))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        at = x + self.base.box(size).width + self._lean(size)
        return self.base.place(x, y, size, color) + self.power.place(
            at, y - self._shift(size), size * SCRIPT, color
        )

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
        object.__setattr__(self, "index", _script(node(index), label=True))

    def _drop(self, size: float) -> float:
        i = self.index.box(size * SCRIPT)
        deep = 0.0 if isinstance(self.base, Sym) else self.base.box(size).descent
        return max(SUB_DROP * size, i.ascent - SUB_TOP * size, deep)

    def box(self, size: float) -> Box:
        b, i = self.base.box(size), self.index.box(size * SCRIPT)
        drop = self._drop(size)
        return Box(b.width + i.width + AFTER_SCRIPT * size, max(b.ascent, i.ascent - drop),
                   max(b.descent, drop + i.descent))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        at = x + self.base.box(size).width
        return self.base.place(x, y, size, color) + self.index.place(
            at, y + self._drop(size), size * SCRIPT, color
        )

    def spoken(self) -> str:
        return f"{self.base.spoken()} sub {self.index.spoken()}"


@dataclass(frozen=True, slots=True)
class _Tall:
    """A radical or parenthesis drawn at least ``height`` tall: the font's own taller shape for
    it, stretched up when even the tallest is short of it. Lengths are in the drawing's units."""

    glyph: int
    size: float
    stretch: float
    width: float
    bottom: float  # of its ink, up from the glyph's own baseline
    top: float

    @classmethod
    def of(cls, glyphs: tuple[int, ...], height: float, size: float) -> Self:
        f = font(MATH_FILE)
        for g in glyphs:
            _, bottom, _, top = f.glyph_ink(g)
            if (top - bottom) / f.em * size >= height:
                break
        k = size / f.em
        stretch = max(1.0, height / ((top - bottom) * k))
        return cls(g, size, stretch, f.glyph_advance(g) * k, bottom * k * stretch,
                   top * k * stretch)  # fmt: skip

    def place(self, x: float, top: float, color: str) -> list:
        """Its outline, filled, with the top of its ink at ``top``, y down."""
        f = font(MATH_FILE)
        k = self.size / f.em
        return [
            Polygon(tuple((x + px * k, top + self.top - py * k * self.stretch) for px, py in c),
                    fill=color, stroke="none")
            for c in f.outline(self.glyph)
        ]  # fmt: skip


@dataclass(frozen=True, slots=True, init=False)
class Sqrt(Node):
    """The square root of ``content``, under a radical grown to its height."""

    content: Node

    def __init__(self, content: Node | str | float):
        object.__setattr__(self, "content", node(content))

    def _parts(self, size: float) -> tuple[Box, _Tall, float]:
        """What is under the bar, the radical, and how far the bar's top is above the baseline."""
        c = self.content.box(size)
        up = max(c.ascent, 0.72 * size) + (_ROOT_GAP + RULE) * size
        return c, _Tall.of(RADICALS, up + c.descent, size), up

    def box(self, size: float) -> Box:
        c, sign, up = self._parts(size)
        return Box(sign.width + c.width + 0.05 * size, up,
                   max(c.descent, sign.top - sign.bottom - up))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        c, sign, up = self._parts(size)
        at, bar = x + sign.width, y - up + RULE * size / 2
        return [
            *sign.place(x, y - up, color),
            Line(at - 0.01 * size, bar, at + c.width + 0.05 * size, bar, stroke=color,
                 width=RULE * size),
            *self.content.place(at, y, size, color),
        ]  # fmt: skip

    def spoken(self) -> str:
        return f"the square root of {_group(self.content)}"


@dataclass(frozen=True, slots=True, init=False)
class Paren(Node):
    """``content`` in parentheses grown to its height."""

    content: Node

    def __init__(self, content: Node | str | float):
        object.__setattr__(self, "content", node(content))

    def _parts(self, size: float) -> tuple[Box, _Tall | None, _Tall | None, float]:
        """What they hold, the two parentheses (none when the font's plain ones will do) and
        how far their ink's top is above the baseline: they are centered on the axis."""
        c, plain, axis = self.content.box(size), _box("(", size), AXIS * size
        if c.ascent <= plain.ascent * 1.05 and c.descent <= plain.descent * 1.05:
            return c, None, None, plain.ascent
        height = 2 * 0.92 * max(c.ascent - axis, c.descent + axis)
        left, right = (_Tall.of(g, height, size) for g in (LEFT_PARENS, RIGHT_PARENS))
        return c, left, right, axis + (left.top - left.bottom) / 2

    def box(self, size: float) -> Box:
        c, left, right, up = self._parts(size)
        if left is None or right is None:
            p = _box("(", size)
            return Box(c.width + 2 * p.width, max(c.ascent, p.ascent), max(c.descent, p.descent))
        return Box(left.width + c.width + right.width, max(c.ascent, up),
                   max(c.descent, left.top - left.bottom - up))  # fmt: skip

    def place(self, x: float, y: float, size: float, color: str) -> list:
        c, left, right, up = self._parts(size)
        if left is None or right is None:
            w = _box("(", size).width
            return [_text(x, y, "(", size, color), *self.content.place(x + w, y, size, color),
                    _text(x + w + c.width, y, ")", size, color)]  # fmt: skip
        inner = x + left.width
        return [*left.place(x, y - up, color), *self.content.place(inner, y, size, color),
                *right.place(inner + c.width, y - up, color)]  # fmt: skip

    def spoken(self) -> str:
        return f"open {self.content.spoken()} close"


@dataclass(frozen=True, slots=True)
class Unit(Node):
    """A quantity: ``value`` and its ``unit`` after a thin space (``0.4 dB/km``)."""

    value: str
    unit: str = ""

    def box(self, size: float) -> Box:
        v, u = _box(self.value, size), _box(self.unit, size)
        w = v.width + (_THIN * size + u.width if self.unit else 0.0)
        return Box(w, max(v.ascent, u.ascent), max(v.descent, u.descent))

    def place(self, x: float, y: float, size: float, color: str) -> list:
        out = [_text(x, y, self.value, size, color)]
        if self.unit:
            at = x + text_width(self.value, size, face="math") + _THIN * size
            out.append(_text(at, y, self.unit, size, color))
        return out

    def spoken(self) -> str:
        return f"{self.value} {self.unit}".strip()


def _strut(n: Node, size: float) -> Box:
    """An expression's box, at least as tall as a capital and a small descender, so lines of
    plain text keep one spacing."""
    b = n.box(size)
    return Box(b.width, max(b.ascent, CAP_HEIGHT * size), max(b.descent, 0.15 * size))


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
        return _strut(self.expr, self.size)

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
        rows = [_strut(Row(*r), s) for r in self.rows]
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


__all__ = ["AXIS", "GREEK", "RULE", "SCRIPT", "Aligned", "Box", "Equation", "EquationError", "Frac",
           "Node", "Op", "Paren", "Row", "Sqrt", "Sub", "Sup", "Sym", "Unit", "from_sympy",
           "italic", "log10", "node", "worked"]  # fmt: skip
