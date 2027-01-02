"""Expressions over a drawn item's data: the conditions and computed values of a style.

A style file decides how an item looks from what it is, so its rules and data-defined
values are written as expressions over the item's fields, in the manner of QGIS expressions:

* ``fill_pct > 40 and kind = 'tray'``: a rule's condition;
* ``0.4 + cables / 14``: a data-defined line width;
* ``name || ' ' || fill_pct || '%'``: a label's text.

The language is small and safe: an expression is parsed into a tree once and evaluated by
walking it, never by ``eval``, so a style file from anyone can be loaded. It has:

* **values**: numbers (``42``, ``0.5``, ``1e3``), strings in single quotes (``'tray'``, with
  ``''`` for a quote), ``true``, ``false`` and ``null``;
* **fields**: a bare name (``fill_pct``) or any name in double quotes (``"fill %"``), read from
  the record; a field the record lacks is ``null``;
* **variables**: ``$name``, given to ``evaluate`` by the caller (``$scale``);
* **operators**, loosest first: ``or``; ``and``; ``not``; comparisons ``=``, ``!=`` (or
  ``<>``), ``<``, ``<=``, ``>``, ``>=``, ``in (…)``, ``not in (…)``, ``is null``, ``is not
  null``; ``||`` (join as text); ``+`` and ``-``; ``*``, ``/`` and ``%``; unary ``-``;
* **functions**, listed by ``functions()``: ``if``, ``coalesce``, ``min``, ``max``,
  ``abs``, ``round``, ``floor``, ``ceil``, ``sqrt``, ``clamp``, ``scale_linear``,
  ``lower``, ``upper``, ``length``, ``to_number`` and ``to_string``.

Field values are often strings (``Meta`` data is), so arithmetic and comparison read a string
that holds a number as that number: ``'41' > 40`` is true. ``null`` passes through arithmetic
(``null + 1`` is ``null``), a comparison with it is ``null``, and ``null`` counts as false in a
condition; dividing by zero gives ``null`` rather than an error. ``round`` takes halves away
from zero, as a drafter would.

>>> e = parse("fill_pct > 40 and kind = 'tray'")
>>> e.evaluate({"kind": "tray", "fill_pct": "41"}), sorted(e.fields)
(True, ['fill_pct', 'kind'])
>>> evaluate("0.4 + cables / 14", {"cables": 84})
6.4
>>> evaluate("name || ' ' || fill_pct || '%'", {"name": "T-12", "fill_pct": 55})
'T-12 55%'
"""

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache

from ..errors import ICTDesignError
from .shapes import Meta

__all__ = ["UNDERLAY", "Expression", "ExpressionError", "evaluate", "functions", "joined",
           "meta_record", "parse", "truthy"]  # fmt: skip

Value = float | int | str | bool | None


class ExpressionError(ICTDesignError):
    """An expression that can't be parsed, or a function called the wrong way."""


# ------------------------------------------------------------------ the tokenizer

_TOKEN = re.compile(
    r"""\s*(?:
      (?P<number>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
    | (?P<string>'(?:[^']|'')*')
    | (?P<quoted>"(?:[^"]|"")*")
    | (?P<variable>\$[A-Za-z_][A-Za-z0-9_]*)
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<op>\|\||<=|>=|<>|!=|[-+*/%=<>(),])
    )""",
    re.VERBOSE,
)
_KEYWORDS = {"and", "or", "not", "in", "is", "null", "true", "false"}


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str  # number, string, field, variable, name, op, keyword, end
    text: str
    at: int  # its position in the source, for errors


def _tokens(text: str) -> list[_Token]:
    out, at = [], 0
    while at < len(text):
        if text[at:].isspace():
            break
        m = _TOKEN.match(text, at)
        if not m or m.end() == at:
            pos = at + len(text[at:]) - len(text[at:].lstrip())
            raise ExpressionError(f"Can't read {text[pos:pos + 12]!r} at position {pos} "
                                  f"of {text!r}.")  # fmt: skip
        kind = m.lastgroup
        assert kind is not None
        raw = m.group(kind)
        start = m.start(kind)
        if kind == "string":
            out.append(_Token("string", raw[1:-1].replace("''", "'"), start))
        elif kind == "quoted":
            out.append(_Token("field", raw[1:-1].replace('""', '"'), start))
        elif kind == "name" and raw.lower() in _KEYWORDS:
            out.append(_Token("keyword", raw.lower(), start))
        else:
            out.append(_Token(kind, raw, start))
        at = m.end()
    out.append(_Token("end", "", len(text)))
    return out


# ------------------------------------------------------------------ the tree
# Nodes are tuples, so a parsed expression is hashable and cheap to keep:
# ("lit", value) ("field", name) ("var", name) ("neg", a) ("not", a) ("bin", op, a, b)
# ("and", a, b) ("or", a, b) ("in", a, (items...), negated) ("isnull", a, negated)
# ("call", name, (args...))


class _Parser:
    def __init__(self, text: str):
        self.text = text
        self.toks = _tokens(text)
        self.i = 0

    def peek(self) -> _Token:
        return self.toks[self.i]

    def take(self) -> _Token:
        t = self.toks[self.i]
        self.i += 1
        return t

    def accept(self, kind: str, text: str) -> bool:
        t = self.peek()
        if t.kind == kind and t.text == text:
            self.i += 1
            return True
        return False

    def expect(self, kind: str, text: str) -> None:
        if not self.accept(kind, text):
            self.fail(f"expected {text!r}")

    def fail(self, what: str):
        t = self.peek()
        found = "the end" if t.kind == "end" else repr(t.text)
        raise ExpressionError(f"In {self.text!r} at position {t.at}: {what}, found {found}.")

    def parse(self):
        node = self.or_()
        if self.peek().kind != "end":
            self.fail("expected an operator or the end")
        return node

    def or_(self):
        a = self.and_()
        while self.accept("keyword", "or"):
            a = ("or", a, self.and_())
        return a

    def and_(self):
        a = self.not_()
        while self.accept("keyword", "and"):
            a = ("and", a, self.not_())
        return a

    def not_(self):
        if self.accept("keyword", "not"):
            return ("not", self.not_())
        return self.compare()

    def compare(self):
        a = self.concat()
        t = self.peek()
        if t.kind == "op" and t.text in ("=", "!=", "<>", "<", "<=", ">", ">="):
            self.take()
            op = "!=" if t.text == "<>" else t.text
            return ("bin", op, a, self.concat())
        if t.kind == "keyword" and t.text == "is":
            self.take()
            negated = self.accept("keyword", "not")
            self.expect("keyword", "null")
            return ("isnull", a, negated)
        negated = False
        if t.kind == "keyword" and t.text == "not" and self.toks[self.i + 1].text == "in":
            self.take()
            negated = True
        if self.accept("keyword", "in"):
            self.expect("op", "(")
            items = [self.concat()]
            while self.accept("op", ","):
                items.append(self.concat())
            self.expect("op", ")")
            return ("in", a, tuple(items), negated)
        return a

    def concat(self):
        a = self.additive()
        while self.accept("op", "||"):
            a = ("bin", "||", a, self.additive())
        return a

    def additive(self):
        a = self.term()
        while self.peek().kind == "op" and self.peek().text in "+-":
            a = ("bin", self.take().text, a, self.term())
        return a

    def term(self):
        a = self.unary()
        while self.peek().kind == "op" and self.peek().text in ("*", "/", "%"):
            a = ("bin", self.take().text, a, self.unary())
        return a

    def unary(self):
        if self.accept("op", "-"):
            return ("neg", self.unary())
        if self.accept("op", "+"):
            return self.unary()
        return self.atom()

    def atom(self):
        t = self.peek()
        if t.kind == "number":
            self.take()
            value = float(t.text)
            return ("lit", int(value) if value.is_integer() and re.fullmatch(r"\d+", t.text)
                    else value)  # fmt: skip
        if t.kind == "string":
            self.take()
            return ("lit", t.text)
        if t.kind == "keyword" and t.text in ("null", "true", "false"):
            self.take()
            return ("lit", {"null": None, "true": True, "false": False}[t.text])
        if t.kind == "field":
            self.take()
            return ("field", t.text)
        if t.kind == "variable":
            self.take()
            return ("var", t.text[1:])
        if t.kind == "name":
            self.take()
            if self.accept("op", "("):
                name = t.text.lower()
                if name not in _FUNCTIONS:
                    known = ", ".join(functions())
                    raise ExpressionError(
                        f"In {self.text!r} at position {t.at}: no function {t.text!r}; "
                        f"use one of {known}."
                    )
                args = []
                if not self.accept("op", ")"):
                    args.append(self.or_())
                    while self.accept("op", ","):
                        args.append(self.or_())
                    self.expect("op", ")")
                low, high = _FUNCTIONS[name][1]
                if not low <= len(args) <= (high if high >= 0 else len(args)):
                    raise ExpressionError(f"In {self.text!r}: {name}() takes "
                                          f"{_arity(low, high)}, not {len(args)}.")  # fmt: skip
                return ("call", name, tuple(args))
            return ("field", t.text)
        if self.accept("op", "("):
            node = self.or_()
            self.expect("op", ")")
            return node
        self.fail("expected a value, a field or '('")


def _arity(low: int, high: int) -> str:
    if low == high:
        return f"{low} argument{'s' if low != 1 else ''}"
    return f"at least {low} arguments" if high < 0 else f"{low} to {high} arguments"


# ------------------------------------------------------------------ values


def _number(v: Value) -> float | int | None:
    """``v`` as a number, or None when it is null or not a number."""
    if v is None or isinstance(v, bool):
        return None if v is None else int(v)
    if isinstance(v, int | float):
        return v
    try:
        f = float(v.strip())
    except ValueError:
        return None
    return int(f) if f.is_integer() and re.fullmatch(r"[+-]?\d+", v.strip()) else f


def _text(v: Value) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    return str(v)


def truthy(v: Value) -> bool:
    """Whether a value counts as true in a condition: ``null``, ``false``, zero and the empty
    string are false.

    Parameters
    ----------
    v
        A value an expression gave.

    Returns
    -------
    bool
        True when the value counts as true.

    Examples
    --------
    >>> truthy(None), truthy(0), truthy("tray"), truthy(False)
    (False, False, True, False)
    """
    return v is not None and v is not False and v != 0 and v != ""


def _compare(op: str, a: Value, b: Value) -> bool | None:
    if a is None or b is None:
        return None
    x, y = _number(a), _number(b)
    if x is not None and y is not None:
        a, b = x, y
    elif isinstance(a, str) or isinstance(b, str):
        a, b = _text(a), _text(b)
    if op == "=":
        return a == b
    if op == "!=":
        return a != b
    try:
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]  # type: ignore[operator]
    except TypeError:
        return None


def _arith(op: str, a: Value, b: Value) -> Value:
    if op == "||":
        return None if a is None or b is None else _text(a) + _text(b)
    x, y = _number(a), _number(b)
    if x is None or y is None:
        return None
    if op == "+":
        return x + y
    if op == "-":
        return x - y
    if op == "*":
        return x * y
    if y == 0:
        return None
    if op == "/":
        q = x / y
        return int(q) if q.is_integer() and isinstance(x, int) and isinstance(y, int) else q
    return x % y


def _round(v: Value, places: Value = 0) -> Value:
    x, n = _number(v), _number(places)
    if x is None or n is None:
        return None
    k = 10 ** int(n)
    r = math.copysign(math.floor(abs(x) * k + 0.5), x) / k
    return int(r) if int(n) <= 0 else r


def _clamp(low: Value, v: Value, high: Value) -> Value:
    lo, x, hi = _number(low), _number(v), _number(high)
    return None if lo is None or x is None or hi is None else min(max(x, lo), hi)


def _scale_linear(v: Value, d0: Value, d1: Value, r0: Value, r1: Value) -> Value:
    x, a, b, c, d = (_number(t) for t in (v, d0, d1, r0, r1))
    if x is None or a is None or b is None or c is None or d is None or a == b:
        return None
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return c + (d - c) * t


def _num1(f: Callable[[float], float]) -> Callable[[Value], Value]:
    def g(v: Value) -> Value:
        x = _number(v)
        if x is None or (f is math.sqrt and x < 0):
            return None
        r = f(x)
        return int(r) if isinstance(r, float) and r.is_integer() and f is not math.sqrt else r

    return g


def _extreme(pick: Callable) -> Callable[..., Value]:
    def g(*args: Value) -> Value:
        nums = [x for x in (_number(a) for a in args) if x is not None]
        return pick(nums) if nums else None

    return g


def _str1(f: Callable[[str], Value]) -> Callable[[Value], Value]:
    return lambda v: None if v is None else f(_text(v))


# name: (function, (fewest arguments, most or -1 for any)). ``if`` is evaluated lazily.
_FUNCTIONS: dict[str, tuple[Callable[..., Value] | None, tuple[int, int]]] = {
    "if": (None, (3, 3)),
    "coalesce": (lambda *a: next((x for x in a if x is not None), None), (1, -1)),
    "min": (_extreme(min), (1, -1)),
    "max": (_extreme(max), (1, -1)),
    "abs": (_num1(abs), (1, 1)),
    "round": (_round, (1, 2)),
    "floor": (_num1(math.floor), (1, 1)),
    "ceil": (_num1(math.ceil), (1, 1)),
    "sqrt": (_num1(math.sqrt), (1, 1)),
    "clamp": (_clamp, (3, 3)),
    "scale_linear": (_scale_linear, (5, 5)),
    "lower": (_str1(str.lower), (1, 1)),
    "upper": (_str1(str.upper), (1, 1)),
    "length": (_str1(len), (1, 1)),
    "to_number": (_number, (1, 1)),
    "to_string": (lambda v: None if v is None else _text(v), (1, 1)),
}


def functions() -> tuple[str, ...]:
    """The names of the functions an expression may call.

    Returns
    -------
    tuple[str, ...]
        The names, in the order the module's docstring lists them.

    Examples
    --------
    >>> functions()[:4]
    ('if', 'coalesce', 'min', 'max')
    """
    return tuple(_FUNCTIONS)


def _eval(node: tuple, record: Mapping[str, object], variables: Mapping[str, object]) -> Value:
    kind = node[0]
    if kind == "lit":
        return node[1]
    if kind == "field":
        return _value(record.get(node[1]))
    if kind == "var":
        if node[1] not in variables:
            given = ", ".join("$" + v for v in variables) or "none"
            raise ExpressionError(f"No variable ${node[1]}; the caller gives {given}.")
        return _value(variables[node[1]])
    if kind == "neg":
        x = _number(_eval(node[1], record, variables))
        return None if x is None else -x
    if kind == "not":
        v = _eval(node[1], record, variables)
        return None if v is None else not truthy(v)
    if kind == "and":
        a = _eval(node[1], record, variables)
        if a is not None and not truthy(a):
            return False
        b = _eval(node[2], record, variables)
        if b is not None and not truthy(b):
            return False
        return None if a is None or b is None else True
    if kind == "or":
        a = _eval(node[1], record, variables)
        if truthy(a):
            return True
        b = _eval(node[2], record, variables)
        if truthy(b):
            return True
        return None if a is None or b is None else False
    if kind == "bin":
        op, a, b = node[1], _eval(node[2], record, variables), _eval(node[3], record, variables)
        if op in ("=", "!=", "<", "<=", ">", ">="):
            return _compare(op, a, b)
        return _arith(op, a, b)
    if kind == "in":
        a = _eval(node[1], record, variables)
        if a is None:
            return None
        found = any(_compare("=", a, _eval(i, record, variables)) for i in node[2])
        return found != node[3]
    if kind == "isnull":
        return (_eval(node[1], record, variables) is None) != node[2]
    # a call
    name, args = node[1], node[2]
    if name == "if":
        cond = _eval(args[0], record, variables)
        return _eval(args[1] if truthy(cond) else args[2], record, variables)
    fn = _FUNCTIONS[name][0]
    assert fn is not None
    return fn(*(_eval(a, record, variables) for a in args))


def _value(v: object) -> Value:
    if v is None or isinstance(v, bool | int | float | str):
        return v
    raise ExpressionError(f"A field or variable must be a number, a string, a bool or None, "
                          f"not {type(v).__name__}.")  # fmt: skip


def _fields_of(node: tuple) -> set[str]:
    if node[0] == "field":
        return {node[1]}
    if node[0] in ("lit", "var"):
        return set()
    out: set[str] = set()
    for part in node[1:]:
        if not isinstance(part, tuple) or not part:
            continue
        if part[0] in _NODES:  # a node
            out |= _fields_of(part)
        else:  # a tuple of nodes: a call's arguments, an "in" list
            for p in part:
                out |= _fields_of(p)
    return out


_TOO_DEEP = "The expression is nested too deep, or too long, to evaluate."
_NODES = {"lit", "field", "var", "neg", "not", "bin", "and", "or", "in", "isnull", "call"}


@dataclass(frozen=True, slots=True)
class Expression:
    """A parsed expression: its source ``text`` and the tree it was parsed into. Make one with
    ``parse``; two expressions with the same text are equal.

    Examples
    --------
    >>> e = parse("if(fill_pct > 50, 'over', 'ok')")
    >>> e.evaluate({"fill_pct": 55}), e.evaluate({"fill_pct": 12}), e.evaluate({})
    ('over', 'ok', 'ok')
    """

    text: str
    tree: tuple

    @property
    def fields(self) -> frozenset[str]:
        """The fields the expression reads."""
        return frozenset(_fields_of(self.tree))

    def evaluate(self, record: Mapping[str, object] | Meta | None = None,
                 variables: Mapping[str, object] | None = None) -> Value:  # fmt: skip
        """The expression's value for one item.

        Parameters
        ----------
        record
            The item's fields, by name: a mapping, or a ``Meta`` (read by ``meta_record``).
        variables
            The values of ``$`` variables, by name without the ``$``.

        Returns
        -------
        float | int | str | bool | None
            The value; ``None`` is ``null``.

        Raises
        ------
        ExpressionError
            If it uses a variable not given.
        """
        if isinstance(record, Meta):
            record = meta_record(record)
        try:
            return _eval(self.tree, record or {}, variables or {})
        except RecursionError:
            raise ExpressionError(_TOO_DEEP) from None

    def test(self, record: Mapping[str, object] | Meta | None = None,
             variables: Mapping[str, object] | None = None) -> bool:  # fmt: skip
        """Whether the expression holds for one item, as a rule's condition: its value, with
        ``null`` counted as false (``truthy``).

        Parameters
        ----------
        record
            The item's fields, as ``evaluate`` takes them.
        variables
            The values of ``$`` variables.

        Returns
        -------
        bool
            True when it holds.
        """
        return truthy(self.evaluate(record, variables))


@lru_cache(maxsize=1024)
def parse(text: str) -> Expression:
    """Parse an expression once, to evaluate it for many items.

    Parameters
    ----------
    text
        The expression, as the module's docstring describes it.

    Returns
    -------
    Expression
        The parsed expression.

    Raises
    ------
    ExpressionError
        If it can't be parsed, saying where and what was expected.

    Examples
    --------
    >>> parse("service in ('fiber', 'copper')").evaluate({"service": "fiber"})
    True
    >>> try:
    ...     parse("fill_pct >")
    ... except ExpressionError as e:
    ...     print(e)
    In 'fill_pct >' at position 10: expected a value, a field or '(', found the end.
    """
    if not isinstance(text, str):
        raise ExpressionError(f"An expression is a string, not {type(text).__name__}.")
    try:
        return Expression(text, _Parser(text).parse())
    except RecursionError:
        raise ExpressionError(_TOO_DEEP) from None


def evaluate(text: str, record: Mapping[str, object] | Meta | None = None,
             variables: Mapping[str, object] | None = None) -> Value:  # fmt: skip
    """Parse an expression and evaluate it for one item.

    Parameters
    ----------
    text
        The expression.
    record
        The item's fields, as ``Expression.evaluate`` takes them.
    variables
        The values of ``$`` variables.

    Returns
    -------
    float | int | str | bool | None
        The value.

    Examples
    --------
    >>> evaluate("round(scale_linear(fill_pct, 0, 100, 0.25, 2), 2)", {"fill_pct": "40"})
    0.95
    """
    return parse(text).evaluate(record, variables)


UNDERLAY = "underlay"  # a part's ``drawn``, where a drawing shows its pieces over it


def joined(part: Meta | Mapping[str, object], data: Mapping[str, Mapping[str, object]] | None = None
           ) -> dict[str, object]:  # fmt: skip
    """A part's fields with those a table has for its id. The table's win, but for what the drawing
    says the part is: its ``id``, ``kind`` and ``state``. A shape that a drawing shows the part's
    pieces over (``drawn`` is ``underlay``) keeps to its own, so a rule finds the pieces.

    >>> joined(Meta.of("T-12", "tray"), {"T-12": {"kind": "segment", "fill_pct": 41}})
    {'id': 'T-12', 'kind': 'tray', 'state': '', 'fill_pct': 41}

    Parameters
    ----------
    part
        The part's meta, or its fields.
    data
        The table: attributes by id (``spaces.attributes``).

    Returns
    -------
    dict[str, object]
        The fields.
    """
    own: dict[str, object] = {**(meta_record(part) if isinstance(part, Meta) else part)}
    if own.get("drawn") == UNDERLAY:
        return own
    key = str(own.get("id", ""))
    if not data or not key or key not in data:
        return own
    kept = {k: v for k in ("id", "kind", "state") if (v := own.get(k))}
    return {**own, **data[key], **kept}


def meta_record(meta: Meta) -> dict[str, str]:
    """A part's ``Meta`` as the fields an expression reads: ``id``, ``kind``, ``state`` and
    each of its data, by key (data with the same name as one of the three win).

    Parameters
    ----------
    meta
        The part's meta.

    Returns
    -------
    dict[str, str]
        The fields.

    Examples
    --------
    >>> meta_record(Meta.of("T-12", "tray", fill_pct=41))
    {'id': 'T-12', 'kind': 'tray', 'state': '', 'fill_pct': '41'}
    """
    return {"id": meta.id, "kind": meta.kind, "state": meta.state, **dict(meta.data)}
