"""Style files: a drawing's look kept apart from the drawing, saved, shared and applied to any
drawing, as a QGIS ``.qml`` style is applied to any layer.

The code that makes a drawing says *what* each part is (its ``Meta`` kind and data: a tray
with ``fill_pct``, a cable with its ``service``); a ``StyleSheet`` says *how* it looks:

* ``styles``: named styles, as ``Drawing.styles`` holds them, laid over the drawing's own
  (a style file can change only a stroke and keep the rest);
* ``renderers``: each picks the parts it ``applies`` to by an expression
  (``draw.expressions``) and gives each a style by its data:

  - ``Single``: one style for all of them;
  - ``Categorized``: a style for each value of an expression (``service``: fiber, copper,
    power), with a ``default`` for the rest;
  - ``Graduated``: a style for each range of a number (``fill_pct`` from 0 to 40, 40 to 50,
    50 and over); ``Graduated.from_breaks`` builds the ranges and their colors from a ramp;
  - ``RuleBased``: rules, each a condition and a style; every rule that holds is drawn, in
    order (an overlay rule can add a marker over a base rule), and an ``otherwise`` rule
    when none does, as QGIS's rule-based renderer does.

  A rule, category or range may also compute style values from the part's data, ``data``:
  ``{"width": "0.4 + cables / 14"}``.

A style's name may be a pattern (``"rail-*"``, ``"*"``: ``fnmatch`` patterns): a drawing style
that no style names exactly takes the first pattern that matches its name, so one entry
restyles a family of styles a drawing makes for each material (put the narrower patterns
first). ``merge = "replace"`` puts the sheet's styles in place of the drawing's instead of
laying them over. A sheet's ``colors`` filter,
``"grayscale"``, turns every color of the restyled drawing gray, its parts' own colors too.

``apply_style(drawing, sheet)`` gives the drawing restyled: the sheet's styles laid over its
own, and each part a renderer applies to given the style it chooses, under a name of the
renderer's (``"fill.Over 50 %"``). A part with no ``Meta`` of its own takes the one of the
group it is in. A component placed with ``Use`` is styled by each placement's own ``Meta``, in a
copy that placements with the same look share. A part's own colors and widths still win over a
style's, as they always do; a style with a ``symbol`` replaces them. ``legend(sheet, x, y)`` draws
a legend from the same renderers, so a legend can't disagree with the drawing.

Style files are TOML (``load_style``, ``loads_style``, ``dumps_style``, ``save_style``), with
the header every ictdesign file carries (``format = "ictdesign.style"`` and a ``schema``), so a
newer file is refused rather than misread::

    [style]
    format = "ictdesign.style"
    schema = 1
    name = "Tray fill review"
    source = "ictdesign.dev"

    [styles.tray]
    symbol = [{ type = "line", stroke = "#6b5a17", width = 4.2 },
              { type = "line", stroke = "#f3d36b", width = 3.4 }]

    [[renderers]]
    name = "fill"
    type = "graduated"
    applies = "kind = 'tray'"
    value = "fill_pct"
    ranges = [{ lower = 0, upper = 40, label = "Under 40 %", style = { stroke = "#2f855a" } },
              { lower = 40, label = "40 % and over", style = { stroke = "#c53030" } }]

>>> from ictdesign.draw import Drawing, Meta, Polyline
>>> sheet = loads_style('''
... [style]
... name = "Services"
... schema = 1
... [[renderers]]
... name = "service"
... type = "categorized"
... value = "service"
... categories = [{ value = "fiber", style = { stroke = "#00b8c7" } },
...               { value = "copper", style = { stroke = "#2e66d9" } }]
... ''')
>>> d = Drawing().add(Polyline(((0, 0), (10, 0)), meta=Meta.of("C1", "cable", service="fiber")))
>>> styled = apply_style(d, sheet)
>>> styled.items[0].style, styled.style(styled.items[0]).stroke
('service.fiber', '#00b8c7')
"""

from __future__ import annotations

import fnmatch
import itertools
import math
import re
import tomllib
import typing
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from .._reading import toml
from ..errors import ICTDesignError
from .drawing import Drawing
from .expressions import ExpressionError, joined, parse, truthy
from .labels import scale_label
from .shapes import (
    Arc,
    Circle,
    Component,
    Curve,
    Group,
    Hatch,
    Line,
    Material,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    TextBackground,
    TextShadow,
    Use,
)
from .symbols import (
    ArrowLine,
    CrossOut,
    DropShadow,
    Generator,
    GradientFill,
    HashLine,
    LinePatternFill,
    MarkerLine,
    OuterGlow,
    PointPatternFill,
    ShapeburstFill,
    SimpleFill,
    SimpleLine,
    SimpleMarker,
    scale_symbol,
)

if typing.TYPE_CHECKING:
    from .label_rules import LabelRule

__all__ = [
    "FORMAT", "SCHEMA", "Categorized", "Graduated", "Range", "Rule", "RuleBased", "Single",
    "builtin_style", "builtin_styles", "gray", "highlight", "material_of",
    "StyleFileError", "StyleSheet", "apply_style", "dumps_style", "legend", "legend_entries",
    "load_style", "loads_style", "ramp", "save_style", "style_to_data", "style_from_data",
]  # fmt: skip

FORMAT = "ictdesign.style"  # the header a style file carries, with its schema (0.7 and later)
SCHEMA = 1  # the style file format this library writes and reads
UNITS = ("drawing", "stroke")  # what a style's lengths are in: see StyleSheet
COLORS = ("", "grayscale")  # color filters a sheet can apply: see StyleSheet
_MERGES = ("over", "replace")  # how a sheet's styles meet the drawing's: see StyleSheet
_PATTERN = re.compile(r"[*?\[]")
SEP = "."  # between a renderer's name and its rule's, in the style names it adds
_NO_STYLE = Style()
_SHAPES = (Rect, Circle, Polygon, Polyline, Curve, Arc, Line, Text)
_DATA_FIELDS = ("fill", "stroke", "width", "color", "opacity", "linetype", "layer", "visible")


class StyleFileError(ICTDesignError):
    """A style file, or a style sheet, that can't be read or used: it says where and why."""


# --- the model ----------------------------------------------------------------------------------


def _check_data(data: tuple[tuple[str, str], ...], where: str) -> None:
    for name, text in data:
        if name not in _DATA_FIELDS:
            raise StyleFileError(f"{where}: data can set {', '.join(_DATA_FIELDS)}, not "
                                 f"{name!r}.")  # fmt: skip
        try:
            parse(text)
        except ExpressionError as e:
            raise StyleFileError(f"{where}: data {name}: {e}") from None


@dataclass(frozen=True, slots=True)
class Rule:
    """A style for the parts where ``when`` (an expression) holds; an empty ``when`` always
    holds. ``otherwise`` makes it the rule drawn when no other rule of its renderer holds.
    ``style`` is a ``Style``, or the name of one in the sheet's or the drawing's styles.
    ``data`` computes style values from the part's data, by field: ``(("width",
    "0.4 + cables / 14"),)``. ``label`` is what the legend says (the ``name`` when empty)."""

    name: str
    style: Style | str = _NO_STYLE
    when: str = ""
    otherwise: bool = False
    label: str = ""
    data: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not self.name:
            raise StyleFileError("A rule needs a name.")
        if self.when:
            parse(self.when)
        _check_data(self.data, f"Rule {self.name!r}")


@dataclass(frozen=True, slots=True)
class Range:
    """A style for the parts whose value is at least ``lower`` and below ``upper`` (None for
    no bound), with its legend ``label`` and computed ``data`` as a ``Rule`` has."""

    lower: float | None
    upper: float | None
    style: Style | str = _NO_STYLE
    label: str = ""
    data: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if self.lower is not None and self.upper is not None and self.upper <= self.lower:
            raise StyleFileError(f"A range's upper bound ({self.upper}) must be above its "
                                 f"lower ({self.lower}).")  # fmt: skip
        _check_data(self.data, f"Range {self.lower} to {self.upper}")

    @property
    def name(self) -> str:
        """The range as its style name says it: ``"40-50"``, ``"50-"``, ``"-40"``."""
        return f"{_num(self.lower) if self.lower is not None else ''}-" + (
            _num(self.upper) if self.upper is not None else "")  # fmt: skip


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else repr(float(v))


@dataclass(frozen=True, slots=True)
class Single:
    """One style for every part the renderer applies to."""

    name: str
    style: Style | str
    applies: str = ""
    label: str = ""
    data: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        _check_renderer(self)
        _check_data(self.data, f"Renderer {self.name!r}")

    def as_rules(self) -> tuple[Rule, ...]:
        """The renderer as rules, as every renderer can be given."""
        return (Rule("all", self.style, label=self.label or self.name, data=self.data),)


@dataclass(frozen=True, slots=True)
class Categorized:
    """A style for each value of ``value`` (an expression, often just a field's name), as
    ``Rule``\\s named by the value, and a ``default`` for any other value (None leaves those
    parts as they are)."""

    name: str
    value: str
    categories: tuple[Rule, ...]
    applies: str = ""
    default: Style | str | None = None

    def __post_init__(self):
        _check_renderer(self)
        parse(self.value)

    def as_rules(self) -> tuple[Rule, ...]:
        """The renderer as rules: one per category, then the default."""
        out = [replace(c, when=f"({self.value}) = {_literal(c.name)}") for c in self.categories]
        if self.default is not None:
            out.append(Rule("other", self.default, otherwise=True, label="Other"))
        return tuple(out)


@dataclass(frozen=True, slots=True)
class Graduated:
    """A style for each ``Range`` of ``value``, a number from the part's data; a part whose
    value is in no range (or null) is left as it is."""

    name: str
    value: str
    ranges: tuple[Range, ...]
    applies: str = ""

    def __post_init__(self):
        _check_renderer(self)
        parse(self.value)

    def as_rules(self) -> tuple[Rule, ...]:
        """The renderer as rules: one per range."""
        out = []
        for r in self.ranges:
            v = f"({self.value})"
            terms = [f"{v} >= {_num(r.lower)}" if r.lower is not None else "",
                     f"{v} < {_num(r.upper)}" if r.upper is not None else ""]  # fmt: skip
            when = " and ".join(t for t in terms if t) or f"({self.value}) is not null"
            out.append(Rule(r.name, r.style, when, label=r.label or r.name.replace("-", " to "),
                            data=r.data))  # fmt: skip
        return tuple(out)

    @staticmethod
    def from_breaks(name: str, value: str, breaks: tuple[float, ...], colors: tuple[str, ...],
                    *, applies: str = "", base: Style = _NO_STYLE, paint: str = "stroke",
                    unit: str = "") -> Graduated:  # fmt: skip
        """Ranges between successive ``breaks``, colored along ``colors`` (a ramp, see
        ``ramp``) and painted on ``base``'s ``paint``: ``"stroke"``, ``"fill"`` or
        ``"both"``.

        Parameters
        ----------
        name
            The renderer's name.
        value
            The expression giving each part's number.
        breaks
            The range bounds, rising: n + 1 of them for n ranges.
        colors
            The ramp's colors, spread over the ranges.
        applies
            Which parts the renderer applies to.
        base
            The style each range's color is painted on.
        paint
            What the color paints.
        unit
            Written after each number in the labels (``" %"``).

        Returns
        -------
        Graduated
            The renderer.

        Examples
        --------
        >>> g = Graduated.from_breaks("fill", "fill_pct", (0, 40, 50, 100),
        ...                           ("#2f855a", "#d69e2e", "#c53030"), unit=" %")
        >>> [(r.name, r.style.stroke, r.label) for r in g.ranges]  # doctest: +NORMALIZE_WHITESPACE
        [('0-40', '#2f855a', '0 to 40 %'), ('40-50', '#d69e2e', '40 to 50 %'),
         ('50-100', '#c53030', '50 to 100 %')]
        """
        if len(breaks) < 2 or any(b <= a for a, b in itertools.pairwise(breaks)):
            raise StyleFileError(f"Breaks must rise, two or more of them, not {breaks!r}.")
        if paint not in ("stroke", "fill", "both"):
            raise StyleFileError(f"paint is stroke, fill or both, not {paint!r}.")
        n = len(breaks) - 1
        ranges = []
        for i, (lo, hi) in enumerate(itertools.pairwise(breaks)):
            c = ramp(colors, i / (n - 1) if n > 1 else 0.0)
            stroke = c if paint in ("stroke", "both") else base.stroke
            fill = c if paint in ("fill", "both") else base.fill
            look = replace(base, stroke=stroke, fill=fill)
            ranges.append(Range(lo, hi, look, f"{_num(lo)} to {_num(hi)}{unit}"))
        return Graduated(name, value, tuple(ranges), applies)


@dataclass(frozen=True, slots=True)
class RuleBased:
    """Rules, each a condition and a style: every rule that holds for a part is drawn, in
    order, each as a copy of the part; the ``otherwise`` rules when none holds."""

    name: str
    rules: tuple[Rule, ...]
    applies: str = ""

    def __post_init__(self):
        _check_renderer(self)

    def as_rules(self) -> tuple[Rule, ...]:
        """The rules."""
        return self.rules


Renderer = Single | Categorized | Graduated | RuleBased


def _check_renderer(r) -> None:
    if not r.name or SEP in r.name:
        raise StyleFileError(f"A renderer needs a name without {SEP!r}, not {r.name!r}.")
    if r.applies:
        parse(r.applies)


def _literal(v: str) -> str:
    n = _number_text(v)
    return n if n is not None else "'" + v.replace("'", "''") + "'"


def _number_text(v: str) -> str | None:
    return v if re.fullmatch(r"-?\d+(\.\d+)?", v) else None


@dataclass(frozen=True, slots=True)
class StyleSheet:
    """A style file's content: its ``name``, the ``schema`` it is written in, where it comes
    from (``source``), a ``description``, named ``styles`` and ``renderers``.

    ``units`` says what its lengths (widths, dash patterns, offsets, marker sizes and
    intervals) are in: ``"drawing"``, the drawing's own units, or ``"stroke"``, multiples of
    the drawing's line width (``Drawing.stroke``), so one style suits a detail drawn at 0.35
    and a floor plan drawn full size at 6: a width of 0.5 is half the drawing's line.

    ``colors`` filters every color of the restyled drawing: ``""`` keeps them,
    ``"grayscale"`` turns each to the gray of its lightness, for a monochrome print.
    ``renderers_merge`` is how the style a renderer chooses meets the part's own: ``"replace"``
    puts it in its place, ``"over"`` lays it over, so a rule that only sets a fill keeps the
    part's outline.
    ``labels`` are the rules for what gets a label and what it says (``draw.label_rules``), as
    QGIS keeps a layer's labels in its style. ``clear_labels`` names the labels drawn by the
    library that go to make room for them: by layer, such as ``pathways/labels``, or
    ``*/labels`` for every one, or by the style they are written in, such as ``rack-label``.

    ``merge`` is how the sheet's styles meet the drawing's of the same name: ``"over"`` lays
    them over (what they leave unset stays), ``"replace"`` puts them in their place."""

    name: str
    styles: Mapping[str, Style] = field(default_factory=dict)
    renderers: tuple[Renderer, ...] = ()
    source: str = ""
    description: str = ""
    schema: int = SCHEMA
    units: str = "drawing"
    colors: str = ""
    merge: str = "over"
    labels: tuple[LabelRule, ...] = ()  # which parts get a label, and what it says
    clear_labels: tuple[str, ...] = ()  # the library's own labels that make room for those
    renderers_merge: str = "replace"  # how a rule's style meets the part's own

    def __post_init__(self):
        if self.merge not in _MERGES:
            raise StyleFileError(f"merge is over or replace, not {self.merge!r}.")
        if self.renderers_merge not in _MERGES:
            raise StyleFileError(
                f"renderers_merge is over or replace, not {self.renderers_merge!r}."
            )
        if self.units not in UNITS:
            raise StyleFileError(f"units is one of {', '.join(UNITS)}, not {self.units!r}.")
        if self.colors not in COLORS:
            raise StyleFileError(f'colors is "grayscale" or empty, not {self.colors!r}.')
        names = [r.name for r in self.renderers]
        if len(set(names)) != len(names):
            raise StyleFileError(f"Two renderers share a name in {self.name!r}.")

    def relabeled(self, *rules: LabelRule, off: Sequence[str] = ()) -> StyleSheet:
        """This sheet with other label rules, to change one of a plan's labels and keep the rest.

        >>> from ictdesign.draw.label_rules import LabelRule
        >>> own = builtin_style("plan-labels")
        >>> [r.name for r in own.labels]
        ['rack-label', 'space-label', 'keepout-label', 'pathway-label']
        >>> mine = own.relabeled(LabelRule("rack-label", "units || 'U'", when="part = 'rack'"),
        ...                      off=["keepout-label"])
        >>> [(r.name, r.text) for r in mine.labels][0]
        ('rack-label', "units || 'U'")
        >>> len(mine.labels)
        3

        Parameters
        ----------
        *rules
            Each takes the place of the rule with its name. One with a new name comes last.
        off
            Names of rules to drop. What ``clear_labels`` clears stays cleared, so a plan's own
            label isn't drawn either.

        Returns
        -------
        StyleSheet
            The new sheet.

        Raises
        ------
        StyleFileError
            ``off`` names a rule the sheet doesn't have.
        """
        held = {r.name: r for r in self.labels}
        if unknown := [n for n in off if n not in held]:
            raise StyleFileError(f"{self.name!r} has no label rule {unknown[0]!r}, only "
                                 f"{', '.join(held) or 'none'}.")  # fmt: skip
        held |= {r.name: r for r in rules}
        return replace(self, labels=tuple(r for n, r in held.items() if n not in off))


# --- applying --------------------------------------------------------------------------------


def _style_of(look: Style | str, sheet: StyleSheet, drawing: Drawing, where: str) -> Style:
    if isinstance(look, Style):
        return look
    found = sheet.styles.get(look) or drawing.styles.get(look)
    if found is None:
        raise StyleFileError(f"{where} names style {look!r}, which neither the style sheet nor "
                             "the drawing has.")  # fmt: skip
    return found


def _with_data(s: Style, data, record, k: float = 1.0) -> Style:
    """``s`` with its data-defined values worked out for one part."""
    values: dict = {}
    for name, text in data:
        v = parse(text).evaluate(record)
        if v is None:
            continue
        if name in ("width", "opacity"):
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise StyleFileError(f"{name} = {text!r} gave {v!r}, not a number.") from None
            if not math.isfinite(v):
                continue
            if name == "width":
                v *= k
        elif name == "visible":
            v = truthy(v)
        else:
            v = str(v)
        values[name] = v
    return replace(s, **values)


def _sized(s: Style | str, k: float):
    """A style's lengths times ``k``: its width, dash pattern, symbol and label lengths."""
    if k == 1.0 or isinstance(s, str):
        return s
    s = replace(s, width=None if s.width is None else s.width * k,
                pattern=s.pattern and tuple(v * k for v in s.pattern),
                symbol=s.symbol and scale_symbol(s.symbol, k))  # fmt: skip
    return scale_label(s, k)


def _sized_renderer(r, k: float):
    if k == 1.0:
        return r
    if isinstance(r, Single):
        return replace(r, style=_sized(r.style, k))
    if isinstance(r, Categorized):
        default = None if r.default is None else _sized(r.default, k)
        cats = tuple(replace(c, style=_sized(c.style, k)) for c in r.categories)
        return replace(r, categories=cats, default=default)
    if isinstance(r, Graduated):
        return replace(r, ranges=tuple(replace(g, style=_sized(g.style, k)) for g in r.ranges))
    return replace(r, rules=tuple(replace(x, style=_sized(x.style, k)) for x in r.rules))


def apply_style(drawing: Drawing, sheet: StyleSheet,
                data: Mapping[str, Mapping[str, object]] | None = None, *,
                scale: float | None = None) -> Drawing:  # fmt: skip
    """A copy of ``drawing`` in the look of ``sheet``: its styles laid over the drawing's, and
    each part a renderer applies to given the style that renderer chooses.

    A component placed with ``Use`` is styled by the data of each placement, as a group is:
    placements that come out alike share one copy of it, named ``"<component>-look-<n>"``.

    Parameters
    ----------
    drawing
        The drawing; it is left unchanged.
    sheet
        The style sheet.
    data
        More attributes for the rules to test, by a part's id: those of a layout are
        ``spaces.attributes.attributes(layout)``.
    scale
        The scale the drawing is for, 50 at 1:50, for label rules that ask for ``$scale``.

    Returns
    -------
    Drawing
        The restyled drawing, with the labels its ``labels`` rules ask for.

    Raises
    ------
    StyleFileError
        If a rule names a style that neither has.
    """
    k = drawing.stroke if sheet.units == "stroke" else 1.0
    sized = {name: _sized(s, k) for name, s in sheet.styles.items()}
    sheet = replace(sheet, styles=sized, renderers=tuple(_sized_renderer(r, k)
                                                         for r in sheet.renderers))  # fmt: skip
    styles = dict(drawing.styles)
    over = sheet.merge == "over"
    patterns = []
    for name, s in sheet.styles.items():
        if _PATTERN.search(name):
            patterns.append((name, s))
            continue
        styles[name] = s.over(drawing.styles[name]) if over and name in drawing.styles else s
    for name in drawing.styles:
        if name in sheet.styles:
            continue
        for pattern, s in patterns:
            if fnmatch.fnmatchcase(name, pattern):
                styles[name] = s.over(styles[name]) if over else s
                break

    def named(name: str, look: Style) -> str:
        """The name ``look`` is kept under: another when an earlier sheet's rule took this one."""
        n, free = 1, name
        while free in styles and styles[free] != look:
            n += 1
            free = f"{name}~{n}"
        styles[free] = look
        return free

    plans = []  # (renderer, applies, [(rule, test, style name, style)])
    for r in sheet.renderers:
        entries = []
        for rule in r.as_rules():
            name = f"{r.name}{SEP}{rule.name}"
            name = named(name, _style_of(rule.style, sheet, drawing, f"Rule {name!r}"))
            entries.append((rule, parse(rule.when) if rule.when else None, name))
        plans.append((parse(r.applies) if r.applies else None, entries))
    computed: dict[Style, str] = {}
    names = {c.name for c in drawing.components()}
    looks: dict[Component, Component] = {}  # each look of a component, by what it holds
    laid = sheet.renderers_merge == "over"

    def restyle(it, record) -> list:
        worn = styles.get(it.style)
        if laid and (it.layer or (worn and worn.layer) or "").endswith("labels"):
            return [it]  # the box behind a label isn't the part
        for applies, entries in plans:
            if applies is not None and not applies.test(record):
                continue
            hits = [
                e for e in entries if not e[0].otherwise and (e[1] is None or e[1].test(record))
            ]
            if not hits:
                hits = [e for e in entries if e[0].otherwise]
            if not hits:
                continue
            out = []
            for rule, _test, name in hits:
                if rule.data:
                    look = _with_data(styles[name], rule.data, record, k)
                    if look != styles[name]:
                        if look not in computed:
                            computed[look] = named(f"{name}#{len(computed) + 1}", look)
                        name = computed[look]
                if laid and worn is not None:
                    look = styles[name].over(worn)
                    if look not in computed:
                        computed[look] = named(f"{name}#{len(computed) + 1}", look)
                    name = computed[look]
                out.append(replace(it, style=name))
            return out
        return [it]

    def in_look(c: Component, record) -> Component:
        """A component as the rules draw it for one placement: itself when none applies, else a
        copy that every placement with the same look shares."""
        items = tuple(walk(c.items, record))
        if items == c.items:
            return c
        look = Component(c.name, items, c.title)
        if look not in looks:
            n = 1
            while f"{c.name}-look-{n}" in names:
                n += 1
            names.add(f"{c.name}-look-{n}")
            looks[look] = replace(look, name=f"{c.name}-look-{n}")
        return looks[look]

    def walk(items, record) -> list:
        out: list = []
        for it in items:
            meta = getattr(it, "meta", None)
            mine = joined(meta, data) if isinstance(meta, Meta) and meta else record
            if isinstance(it, Group):
                out.append(replace(it, items=tuple(walk(it.items, mine))))
            elif isinstance(it, Use):
                c = in_look(it.component, mine)
                out.append(it if c is it.component else replace(it, component=c))
            elif isinstance(it, _SHAPES) and mine is not None:
                out.extend(restyle(it, mine))
            else:
                out.append(it)
        return out

    out = replace(drawing, items=walk(drawing.items, None), styles=styles)
    if sheet.labels or sheet.clear_labels:
        from .label_rules import label

        out = label(out, sheet.labels, data, scale=scale, clear=sheet.clear_labels)
    return _grayscale(out) if sheet.colors == "grayscale" else out


def highlight(drawing: Drawing, when: str, style: Style,
              data: Mapping[str, Mapping[str, object]] | None = None) -> Drawing:  # fmt: skip
    """A drawing with one rule applied: the parts a condition holds for, in a style laid over their
    own.

    >>> from ictdesign.draw import Drawing, Meta, Rect
    >>> d = Drawing().add(Rect(0, 0, 9, 1, meta=Meta.of("T-1", "tray", fill_pct=62)))
    >>> red = highlight(d, "fill_pct > 40", Style(fill="#ffc9c9"))
    >>> red.styles[red.items[0].style].fill
    '#ffc9c9'

    Parameters
    ----------
    drawing
        The drawing. It is left unchanged.
    when
        The condition, an expression over a part's attributes (``draw.expressions``).
    style
        The style.
    data
        More attributes, by a part's id (``spaces.attributes.attributes``).

    Returns
    -------
    Drawing
        The restyled drawing.

    Raises
    ------
    StyleFileError
        The condition isn't an expression.
    """
    rule = RuleBased("highlight", (Rule("on", style, when),))
    return apply_style(
        drawing, StyleSheet("Highlight", renderers=(rule,), renderers_merge="over"), data
    )


_COLOR_FIELDS = frozenset({"fill", "stroke", "color", "halo", "start", "end", "edges"})


def gray(color: str) -> str:
    """A CSS hex color as the gray of its lightness (Rec. 709 luma), as a monochrome print
    shows it.

    Parameters
    ----------
    color
        The color.

    Returns
    -------
    str
        The gray.

    Examples
    --------
    >>> gray("#c53030"), gray("#ffffff"), gray("#00b8c7")
    ('#505050', '#ffffff', '#929292')
    """
    r, g, b = _rgb(color)
    v = round(0.2126 * r + 0.7152 * g + 0.0722 * b)
    return f"#{v:02x}{v:02x}{v:02x}"


def _grayed(obj):
    if isinstance(obj, tuple):
        return tuple(_grayed(v) for v in obj)
    if isinstance(obj, list):
        return [_grayed(v) for v in obj]
    if not hasattr(obj, "__dataclass_fields__") or isinstance(obj, Meta):
        return obj
    changes = {}
    for f in fields(obj):
        v = getattr(obj, f.name)
        if f.name in _COLOR_FIELDS and isinstance(v, str) and re.fullmatch(
                r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}", v):  # fmt: skip
            changes[f.name] = gray(v)
        elif isinstance(v, tuple | list) or hasattr(v, "__dataclass_fields__"):
            new = _grayed(v)
            if new is not v and new != v:
                changes[f.name] = new
    return replace(obj, **changes) if changes else obj


def _grayscale(drawing: Drawing) -> Drawing:
    return replace(drawing, items=[_grayed(it) for it in drawing.items],
                   styles={n: _grayed(s) for n, s in drawing.styles.items()})  # fmt: skip


def material_of(sheet: StyleSheet, record: Mapping[str, object]) -> Material | None:
    """The 3D material ``sheet`` gives a part, by its ``record`` (the fields an expression
    reads: ``kind`` and the rest): the first renderer that applies to it and has a rule that
    holds (its ``otherwise`` rules when none does) whose style has a ``material``; else the
    material of the sheet's style named by the part's ``kind``; else None. This is how one
    style file colors ``ifc.view.model_view`` and the IFC writer's surface styles.

    Parameters
    ----------
    sheet
        The style sheet.
    record
        The part's fields.

    Returns
    -------
    Material or None
        The material, or None when the sheet gives the part none.

    Examples
    --------
    >>> sheet = loads_style('''
    ... [style]
    ... name = "Trays"
    ... [styles.telecom-carrier]
    ... material = { color = "#d69e2e" }
    ... [[renderers]]
    ... type = "categorized"
    ... name = "Phase"
    ... value = "phase"
    ... categories = [{ value = "existing", style = { material = { color = "#bbbbbb" } } }]
    ... ''')
    >>> material_of(sheet, {"kind": "telecom-carrier"}).color
    '#d69e2e'
    >>> material_of(sheet, {"kind": "telecom-carrier", "phase": "existing"}).color
    '#bbbbbb'
    >>> material_of(sheet, {"kind": "rack"}) is None
    True
    """
    for r in sheet.renderers:
        if r.applies and not parse(r.applies).test(record):
            continue
        rules = r.as_rules()
        hits = [u for u in rules if not u.otherwise and (not u.when or parse(u.when).test(record))]
        for rule in hits or [u for u in rules if u.otherwise]:
            look = rule.style if isinstance(rule.style, Style) else sheet.styles.get(rule.style)
            if look is not None and look.material is not None:
                return look.material
    own = sheet.styles.get(str(record.get("kind", "")))
    return own.material if own is not None else None


# --- legends ---------------------------------------------------------------------------------


def legend_entries(sheet: StyleSheet) -> list[tuple[str, str, str]]:
    """What a legend of ``sheet`` shows, in order: each renderer's name, then each of its
    rules' label and the style name ``apply_style`` gives it.

    Parameters
    ----------
    sheet
        The style sheet.

    Returns
    -------
    list[tuple[str, str, str]]
        (renderer, label, style name) for every rule.
    """
    return [(r.name, rule.label or rule.name, f"{r.name}{SEP}{rule.name}")
            for r in sheet.renderers for rule in r.as_rules()]  # fmt: skip


def legend(sheet: StyleSheet, drawing: Drawing, x: float, y: float, *, size: float = 2.5,
           titles: bool = True, color: str = "#0b0b0b") -> list:  # fmt: skip
    """A legend of the renderers of ``sheet`` at (``x``, ``y``), its top-left corner: a
    sample of each rule's style and its label, under each renderer's name. Add it to the
    drawing ``apply_style`` gave, which has the styles it names; a sample is a line for a
    style of lines and a box for one with a fill.

    Parameters
    ----------
    sheet
        The style sheet.
    drawing
        The drawing ``apply_style`` gave.
    x, y
        The legend's top-left corner.
    size
        The text size; samples and spacing follow it.
    titles
        Whether to write each renderer's name over its entries.
    color
        The text's color: a light one for a legend on a dark page.

    Returns
    -------
    list
        The legend's shapes.
    """
    out: list = []
    row = size * 2.0
    w, h = size * 5, size * 1.2
    at = y
    last = None
    for renderer, label, name in legend_entries(sheet):
        if titles and renderer != last:
            out.append(Text(x, at + size * 0.5, renderer, size, anchor="start",
                            valign="middle", color=color))  # fmt: skip
            at += row
            last = renderer
        s = drawing.styles.get(name, Style())
        filled = s.fill is not None or any(isinstance(layer, SimpleFill)
                                           for layer in (s.symbol or ()))  # fmt: skip
        mid = at + size * 0.5
        if filled:
            out.append(Rect(x, mid - h / 2, w, h, style=name))
        else:
            out.append(Line(x, mid, x + w, mid, style=name))
        out.append(Text(x + w + size, mid, label, size, anchor="start", valign="middle",
                        color=color))  # fmt: skip
        at += row
    return out


def ramp(colors: tuple[str, ...] | list[str], t: float) -> str:
    """The color at ``t`` (0 to 1) along a ramp through ``colors``, evenly spaced, mixed in
    sRGB.

    Parameters
    ----------
    colors
        The ramp's colors, ``#rrggbb``.
    t
        Where along it, 0 (the first) to 1 (the last).

    Returns
    -------
    str
        The color, ``#rrggbb``.

    Examples
    --------
    >>> ramp(("#000000", "#ffffff"), 0.5), ramp(("#2f855a", "#d69e2e", "#c53030"), 1)
    ('#808080', '#c53030')
    """
    if not colors:
        raise StyleFileError("A ramp needs at least one color.")
    if len(colors) == 1:
        return colors[0]
    t = min(max(t, 0.0), 1.0) * (len(colors) - 1)
    i = min(int(t), len(colors) - 2)
    f = t - i
    a, b = (_rgb(c) for c in (colors[i], colors[i + 1]))
    return "#" + "".join(
        f"{math.floor(p + (q - p) * f + 0.5):02x}" for p, q in zip(a, b, strict=True)
    )


def _rgb(c: str) -> tuple[int, int, int]:
    h = c.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        raise StyleFileError(f"A ramp's colors are #rrggbb, not {c!r}.")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# --- reading -----------------------------------------------------------------------------------

_STYLE_KEYS = {f.name for f in fields(Style)}
_LAYER_TYPES = {"line": SimpleLine, "fill": SimpleFill, "marker-line": MarkerLine,
                "hash-line": HashLine, "arrow-line": ArrowLine, "cross-out": CrossOut,
                "line-pattern-fill": LinePatternFill, "point-pattern-fill": PointPatternFill,
                "gradient-fill": GradientFill, "shapeburst-fill": ShapeburstFill,
                "marker": SimpleMarker, "generator": Generator, "drop-shadow": DropShadow,
                "outer-glow": OuterGlow}  # fmt: skip
_TYPE_NAMES = {kind: name for name, kind in _LAYER_TYPES.items()}


def _check_keys(table: Mapping, allowed: set[str], where: str) -> None:
    extra = sorted(set(table) - allowed)
    if extra:
        raise StyleFileError(f"{where}: unknown key {extra[0]!r}; use "
                             f"{', '.join(sorted(allowed))}.")  # fmt: skip


def _layer(table: Mapping, where: str):
    if not isinstance(table, Mapping) or "type" not in table:
        raise StyleFileError(f"{where}: a symbol layer is a table with a type "
                             f"({', '.join(_LAYER_TYPES)}).")  # fmt: skip
    kind = _LAYER_TYPES.get(table["type"])
    if kind is None:
        raise StyleFileError(f"{where}: no symbol layer type {table['type']!r}; use "
                             f"{', '.join(_LAYER_TYPES)}.")  # fmt: skip
    args = {k: v for k, v in table.items() if k != "type"}
    _check_keys(args, {f.name for f in fields(kind)}, where)
    if "pattern" in args:
        args["pattern"] = tuple(args["pattern"])
    if kind is Generator and "symbol" in args:
        args["symbol"] = tuple(_layer(t, f"{where}.symbol[{i}]")
                               for i, t in enumerate(args["symbol"]))  # fmt: skip
    try:
        return kind(**args)
    except (TypeError, ICTDesignError) as e:
        raise StyleFileError(f"{where}: {e}") from None


def _style(value, where: str) -> Style | str:
    if isinstance(value, str):
        return value
    if not isinstance(value, Mapping):
        raise StyleFileError(f"{where}: a style is a table or the name of one.")
    _check_keys(value, _STYLE_KEYS, where)
    args = dict(value)
    if "hatch" in args:
        h = args["hatch"]
        if not isinstance(h, Mapping):
            raise StyleFileError(f"{where}: hatch is a table (pattern, scale, angle, color).")
        _check_keys(h, {f.name for f in fields(Hatch)}, f"{where}.hatch")
        args["hatch"] = Hatch(**h)
    for key, kind in (("background", TextBackground), ("shadow", TextShadow),
                      ("material", Material)):  # fmt: skip
        if key in args:
            t = args[key]
            if not isinstance(t, Mapping):
                raise StyleFileError(f"{where}: {key} is a table "
                                     f"({', '.join(f.name for f in fields(kind))}).")  # fmt: skip
            _check_keys(t, {f.name for f in fields(kind)}, f"{where}.{key}")
            try:
                args[key] = kind(**t)
            except ICTDesignError as e:
                raise StyleFileError(f"{where}.{key}: {e}") from None
    if "pattern" in args:
        args["pattern"] = tuple(args["pattern"])
    if "scales" in args:
        sc = args["scales"]
        if not (isinstance(sc, list) and len(sc) == 2 and all(isinstance(v, int | float)
                                                              for v in sc)):  # fmt: skip
            raise StyleFileError(f"{where}: scales is two numbers, [a, b] for 1:a to 1:b.")
        args["scales"] = tuple(sc)
    if "symbol" in args:
        args["symbol"] = tuple(_layer(t, f"{where}.symbol[{i}]")
                               for i, t in enumerate(args["symbol"]))  # fmt: skip
    try:
        return Style(**args)
    except TypeError as e:
        raise StyleFileError(f"{where}: {e}") from None


def _data(value, where: str) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if not isinstance(value, Mapping) or not all(isinstance(v, str) for v in value.values()):
        raise StyleFileError(f"{where}: data is a table of style field = expression.")
    return tuple(value.items())


def _renderer(t: Mapping, i: int) -> Renderer:
    where = f"renderers[{i}]"
    if not isinstance(t, Mapping):
        raise StyleFileError(f"{where}: a renderer is a table.")
    kind = t.get("type", "")
    name = t.get("name", "")
    where = f"Renderer {name!r}" if name else where
    common = {"name", "type", "applies"}
    try:
        if kind == "single":
            _check_keys(t, common | {"style", "label", "data"}, where)
            return Single(name, _style(t.get("style", {}), where), t.get("applies", ""),
                          t.get("label", ""), _data(t.get("data"), where))  # fmt: skip
        if kind == "categorized":
            _check_keys(t, common | {"value", "categories", "default"}, where)
            cats = []
            for j, c in enumerate(t.get("categories", ())):
                w = f"{where} categories[{j}]"
                _check_keys(c, {"value", "label", "style", "data"}, w)
                value = c.get("value")
                if isinstance(value, bool) or not isinstance(value, str | int | float):
                    raise StyleFileError(f"{w}: value is a string or a number.")
                cats.append(Rule(_num(value) if not isinstance(value, str) else value,
                                 _style(c.get("style", {}), w), label=c.get("label", ""),
                                 data=_data(c.get("data"), w)))  # fmt: skip
            default = t.get("default")
            return Categorized(name, t["value"], tuple(cats), t.get("applies", ""),
                               None if default is None else _style(default, where))  # fmt: skip
        if kind == "graduated":
            _check_keys(t, common | {"value", "ranges"}, where)
            ranges = []
            for j, r in enumerate(t.get("ranges", ())):
                w = f"{where} ranges[{j}]"
                _check_keys(r, {"lower", "upper", "label", "style", "data"}, w)
                ranges.append(Range(r.get("lower"), r.get("upper"), _style(r.get("style", {}), w),
                                    r.get("label", ""), _data(r.get("data"), w)))  # fmt: skip
            return Graduated(name, t["value"], tuple(ranges), t.get("applies", ""))
        if kind == "rule-based":
            _check_keys(t, common | {"rules"}, where)
            rules = []
            for j, r in enumerate(t.get("rules", ())):
                w = f"{where} rules[{j}]"
                _check_keys(r, {"name", "when", "otherwise", "label", "style", "data"}, w)
                rules.append(Rule(r.get("name", ""), _style(r.get("style", {}), w),
                                  r.get("when", ""), r.get("otherwise", False),
                                  r.get("label", ""), _data(r.get("data"), w)))  # fmt: skip
            return RuleBased(name, tuple(rules), t.get("applies", ""))
    except KeyError as e:
        raise StyleFileError(f"{where}: missing {e.args[0]!r}.") from None
    except ExpressionError as e:
        raise StyleFileError(f"{where}: {e}") from None
    raise StyleFileError(f"{where}: type is single, categorized, graduated or rule-based, not "
                         f"{kind!r}.")  # fmt: skip


def loads_style(text: str) -> StyleSheet:
    """A style sheet from the text of a style file (TOML).

    Parameters
    ----------
    text
        The file's text.

    Returns
    -------
    StyleSheet
        The style sheet.

    Raises
    ------
    StyleFileError
        If it isn't a style file this library can read, saying where and why.
    """
    try:
        data = toml(text)
    except tomllib.TOMLDecodeError as e:
        raise StyleFileError(f"Not TOML: {e}") from None
    _check_keys(data, {"style", "styles", "renderers", "labels"}, "The file")
    head = data.get("style")
    if not isinstance(head, Mapping) or "name" not in head:
        raise StyleFileError("A style file starts with a [style] table that has a name.")
    _check_keys(head, {"format", "name", "schema", "source", "description", "units", "colors",
                       "merge", "clear_labels",
                       "renderers_merge"}, "[style]")  # fmt: skip
    if head.get("format", FORMAT) != FORMAT:  # files before 0.7 have none
        raise StyleFileError(f"[style] format is {head['format']!r}; a style file's is {FORMAT!r}.")
    schema = head.get("schema", SCHEMA)
    if not isinstance(schema, int) or schema > SCHEMA or schema < 1:
        raise StyleFileError(f"This style file is schema {schema!r}; this library reads "
                             f"schema {SCHEMA}. A newer one needs a newer ictdesign.")  # fmt: skip
    styles = {n: _style(s, f"[styles.{n}]") for n, s in data.get("styles", {}).items()}
    for n, s in styles.items():
        if isinstance(s, str):
            raise StyleFileError(f"[styles.{n}] is a table, not the name {s!r}.")
    renderers = tuple(_renderer(r, i) for i, r in enumerate(data.get("renderers", ())))
    units = head.get("units", "drawing")
    labels = tuple(_label_rule(r, i) for i, r in enumerate(data.get("labels", ())))
    return StyleSheet(head["name"], styles, renderers, head.get("source", ""),  # type: ignore[arg-type]
                      head.get("description", ""), schema, units,
                      head.get("colors", ""), head.get("merge", "over"), labels,
                      tuple(head.get("clear_labels", ())),
                      head.get("renderers_merge", "replace"))  # fmt: skip


def builtin_styles() -> tuple[str, ...]:
    """The names of the style files that come with the library, for ``builtin_style``.

    Returns
    -------
    tuple[str, ...]
        The names.

    Examples
    --------
    >>> "phases" in builtin_styles()
    True
    """
    from importlib import resources

    folder = resources.files("ictdesign.data").joinpath("styles")
    return tuple(sorted(p.name.removesuffix(".toml") for p in folder.iterdir()
                        if p.name.endswith(".toml")))  # fmt: skip


def builtin_style(name: str) -> StyleSheet:
    """A style file that comes with the library, by name; ``builtin_styles()`` lists them.

    * ``"phases"``: project phases by each part's ``phase`` data, as construction drawings
      tell them apart: ``new`` (or ``proposed``) keeps its own look; ``existing`` (to remain)
      is drawn light gray and thin, with a pale fill; ``demolition`` (``demolish``,
      ``remove``, ``existing-remove``, ``existing to be removed``) is dashed, with crosses
      along lines and an X across areas. A part without a phase is left as it is. In 3D,
      existing work is light gray and work to be removed see-through.
    * ``"tray-fill"``: trays (``kind = 'tray'``) shaded by their ``fill_pct``: under 40 %,
      40 to 50 %, 50 % and over.
    * ``"colorblind"``: the tray fill plan's status colors (``pathways.routing.fill_plan``)
      in blue, orange and vermilion, which colorblind readers tell apart.
    * ``"monochrome"``: every color as the gray of its lightness, for monochrome prints.
    * ``"revit"``: cable trays as Revit's default types draw them in plan at fine detail,
      by style name patterns (``pathways.detail.pathway_plan(look="revit")`` uses it).
    * ``"ifc"``: the surface colors of IFC models and model views, by element style
      (``ifc.model.STYLES`` is read from it).

    Parameters
    ----------
    name
        The style's name.

    Returns
    -------
    StyleSheet
        The style sheet.

    Raises
    ------
    StyleFileError
        If there is none of that name.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Meta, Rect
    >>> d = Drawing().add(Rect(0, 0, 600, 1200, meta=Meta.of("A01", "rack", phase="existing")))
    >>> apply_style(d, builtin_style("phases")).items[0].style
    'Phase.existing'
    """
    from importlib import resources

    if name not in builtin_styles():
        raise StyleFileError(f"No built-in style {name!r}; use one of "
                             f"{', '.join(builtin_styles())}.")  # fmt: skip
    folder = resources.files("ictdesign.data").joinpath("styles")
    return loads_style(folder.joinpath(f"{name}.toml").read_text(encoding="utf-8"))


def load_style(path: str | Path) -> StyleSheet:
    """A style sheet from a style file.

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    StyleSheet
        The style sheet.
    """
    return loads_style(Path(path).read_text(encoding="utf-8"))


# --- writing -----------------------------------------------------------------------------------


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return _num(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(v, list | tuple):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    if isinstance(v, Mapping):
        return "{ " + ", ".join(f"{_key(k)} = {_toml(x)}" for k, x in v.items()) + " }"
    raise StyleFileError(f"Can't write a {type(v).__name__} to a style file.")


def _key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _toml(k)


def _table(obj, skip: tuple[str, ...] = ()) -> dict:
    """A dataclass's fields that are not at their default, as a style file writes them."""
    out: dict = {}
    for f in fields(obj):
        v = getattr(obj, f.name)
        if f.name in skip or v is None or v == f.default:
            continue
        if isinstance(v, Hatch | TextBackground | TextShadow | Material):
            v = _table(v)
        elif f.name == "symbol":
            v = [{"type": _TYPE_NAMES[type(x)], **_table(x)} for x in v]
        out[f.name] = list(v) if isinstance(v, tuple) else v
    return out


def style_to_data(style: Style) -> dict:
    """A style as a style file writes it: the fields not at their default, its symbol's layers
    each with its ``type``. ``style_from_data`` reads it back.

    Parameters
    ----------
    style
        The style.

    Returns
    -------
    dict
        The style as data.

    Examples
    --------
    >>> from ictdesign.draw.symbols import SimpleLine
    >>> style_to_data(Style(stroke="#6b5a17", symbol=(SimpleLine("#6b5a17", 4),)))
    {'stroke': '#6b5a17', 'symbol': [{'type': 'line', 'stroke': '#6b5a17', 'width': 4}]}
    """
    return _table(style)


def style_from_data(data: Mapping, where: str = "style") -> Style:
    """A style from ``style_to_data``'s data, or a style file's table.

    Parameters
    ----------
    data
        The style as data.
    where
        What it is, to start an error's message with.

    Returns
    -------
    Style
        The style.

    Raises
    ------
    StyleFileError
        A key is unknown or a value is wrong.

    Examples
    --------
    >>> s = style_from_data({"stroke": "#6b5a17", "width": 0.5})
    >>> s.stroke, s.width
    ('#6b5a17', 0.5)
    """
    if not isinstance(data, Mapping):
        raise StyleFileError(f"{where}: a style is a table of its fields.")
    return typing.cast(Style, _style(data, where))


def _style_value(s: Style | str):
    return s if isinstance(s, str) else _table(s)


def _rule_table(rule, extra: dict) -> dict:
    out = dict(extra)
    if rule.label:
        out["label"] = rule.label
    out["style"] = _style_value(rule.style)
    if rule.data:
        out["data"] = dict(rule.data)
    return out


def dumps_style(sheet: StyleSheet) -> str:
    """The text of a style file (TOML) for ``sheet``, which ``loads_style`` reads back to an
    equal sheet.

    Parameters
    ----------
    sheet
        The style sheet.

    Returns
    -------
    str
        The file's text.
    """
    lines = ["[style]", f"format = {_toml(FORMAT)}", f"schema = {sheet.schema}",
             f"name = {_toml(sheet.name)}"]  # fmt: skip
    if sheet.source:
        lines.append(f"source = {_toml(sheet.source)}")
    if sheet.description:
        lines.append(f"description = {_toml(sheet.description)}")
    if sheet.units != "drawing":
        lines.append(f"units = {_toml(sheet.units)}")
    if sheet.colors:
        lines.append(f"colors = {_toml(sheet.colors)}")
    if sheet.merge != "over":
        lines.append(f"merge = {_toml(sheet.merge)}")
    if sheet.renderers_merge != "replace":
        lines.append(f"renderers_merge = {_toml(sheet.renderers_merge)}")
    if sheet.clear_labels:
        lines.append(f"clear_labels = {_toml(sheet.clear_labels)}")
    for name, s in sheet.styles.items():
        lines += ["", f"[styles.{_key(name)}]"]
        lines += [f"{k} = {_toml(v)}" for k, v in _table(s).items()]
    for r in sheet.renderers:
        lines += ["", "[[renderers]]", f"name = {_toml(r.name)}"]
        kind = {Single: "single", Categorized: "categorized", Graduated: "graduated",
                RuleBased: "rule-based"}[type(r)]  # fmt: skip
        lines.append(f"type = {_toml(kind)}")
        if r.applies:
            lines.append(f"applies = {_toml(r.applies)}")
        if isinstance(r, Single):
            if r.label:
                lines.append(f"label = {_toml(r.label)}")
            lines.append(f"style = {_toml(_style_value(r.style))}")
            if r.data:
                lines.append(f"data = {_toml(dict(r.data))}")
            continue
        if isinstance(r, Categorized | Graduated):
            lines.append(f"value = {_toml(r.value)}")
        if isinstance(r, Categorized):
            if r.default is not None:
                lines.append(f"default = {_toml(_style_value(r.default))}")
            items = [_rule_table(c, {"value": _number_or_text(c.name)}) for c in r.categories]
            key = "categories"
        elif isinstance(r, Graduated):
            items = []
            for g in r.ranges:
                bounds = {k: v for k, v in (("lower", g.lower), ("upper", g.upper))
                          if v is not None}  # fmt: skip
                items.append(_rule_table(g, bounds))
            key = "ranges"
        else:
            items = []
            for rule in r.rules:
                head: dict = {"name": rule.name}
                if rule.when:
                    head["when"] = rule.when
                if rule.otherwise:
                    head["otherwise"] = True
                items.append(_rule_table(rule, head))
            key = "rules"
        for item in items:
            lines += ["", f"[[renderers.{key}]]"] + [f"{_key(k)} = {_toml(v)}"
                                                     for k, v in item.items()]  # fmt: skip
    for lr in sheet.labels:
        lines += ["", "[[labels]]"]
        for f in fields(lr):
            value = getattr(lr, f.name)
            if value != f.default:
                said = _style_value(value) if f.name == "style" else value
                lines.append(f"{f.name} = {_toml(said)}")
    return "\n".join(lines) + "\n"


def _label_rule(table: object, i: int) -> LabelRule:
    """A ``[[labels]]`` table of a style file."""
    from .label_rules import LabelRule, LabelRuleError

    where = f"[[labels]] {i + 1}"
    if not isinstance(table, Mapping) or not {"name", "text"} <= set(table):
        raise StyleFileError(f"{where} is a table with a name and a text.")
    _check_keys(table, {f.name for f in fields(LabelRule)}, where)
    look = table.get("style")
    try:
        return LabelRule(**{**table, "style": None if look is None else _style(look, where)})
    except LabelRuleError as e:
        raise StyleFileError(f"{where}: {e}") from None


def _number_or_text(v: str):
    n = _number_text(v)
    if n is None:
        return v
    f = float(n)
    return int(f) if f.is_integer() and "." not in n else f


def save_style(sheet: StyleSheet, path: str | Path) -> Path:
    """Write ``sheet`` as a style file.

    Parameters
    ----------
    sheet
        The style sheet.
    path
        Where to write it.

    Returns
    -------
    Path
        The file written.
    """
    p = Path(path)
    p.write_text(dumps_style(sheet), encoding="utf-8")
    return p
