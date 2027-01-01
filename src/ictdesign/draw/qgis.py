"""Label rules from a QGIS style file: ``read_qml`` turns the labeling of a ``.qml``, as QGIS saves
it from a layer's properties, into label rules (``draw.label_rules``), and says what it left behind.

>>> qml = '''<qgis version="3.34" labelsEnabled="1"><labeling type="rule-based"><rules>
...   <rule description="Big conduit" filter="&quot;diameter&quot; &gt; 100"><settings>
...     <text-style fieldName="name || ' ' || diameter" isExpression="1" fontSize="8"
...                 fontSizeUnit="Point" textColor="200,30,30,255"/>
...     <placement placement="2" priority="7"/>
...   </settings></rule></rules></labeling></qgis>'''
>>> found = read_qml(qml, scale=50, rename={"diameter": "width_mm"})
>>> rule = found.rules[0]
>>> rule.name, rule.when, rule.text, rule.place, rule.priority
('Big conduit', 'width_mm > 100', "name || ' ' || width_mm", 'along', 7)
>>> round(rule.size), rule.style.color
(141, '#c81e1e')
>>> found.notes
()

**What carries over**: single labels and rule-based ones, nested and ``ELSE`` rules, scale limits, a
field or an expression as the text, the number of decimals, the text's size and color and both from
data, the buffer as a halo, a rectangle or an ellipse behind the text, whether the label goes along,
in or round its part, its priority, repeated labels, callouts and whether it is shown.

**What doesn't** is in ``notes``, one line for each thing and the rule it was in: fonts (drawings
have the library's own), shadows, offsets, settings from data other than those above, and
expressions with functions this library doesn't have (``draw.expressions``). A rule whose text or
condition can't be written here is left out, rather than label the wrong parts.

**Sizes on paper**: QGIS has text in points or millimeters on the page. Give the ``scale`` of your
sheet, 50 for 1:50, to have them in the drawing's millimeters. Without it the labels take the
drawing's own text size. Lengths in map units are read as meters.

**Names of fields**: your GIS has its own names for what ``spaces.attributes`` calls ``width_mm``.
``rename`` pairs them.

The file is read as untrusted: one over ``MAX_BYTES`` is refused, and so is one that defines
entities.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError
from .expressions import ExpressionError, parse
from .label_rules import LabelRule, Place
from .shapes import Style, TextBackground

__all__ = ["MAX_BYTES", "QgisError", "QgisLabels", "expression", "read_qml"]

MAX_BYTES = 16 * 1024 * 1024
_MM = {"Point": 25.4 / 72, "MM": 1.0, "Inch": 25.4}  # on the page
_MAP_MM = {"MapUnit": 1000.0, "RenderMetersInMapUnits": 1000.0}  # on the ground, in meters
_PLACES: dict[int, tuple[Place, str]] = {
    0: ("around", ""), 1: ("inside", ""), 2: ("along", ""),
    3: ("along", "text curved along a line is straight here"), 4: ("inside", ""),
    5: ("inside", ""), 6: ("around", ""),
    7: ("along", "text curved round an outline is straight here"), 8: ("around", ""),
}  # fmt: skip
_CASES = {1: "upper", 2: "lower"}  # Qt's capitalization


class QgisError(ICTDesignError, ValueError):
    """A file that isn't a QGIS style, or an expression that can't be written here."""


@dataclass(frozen=True, slots=True)
class QgisLabels:
    """What ``read_qml`` found: the label ``rules``, and ``notes`` on what didn't carry over."""

    rules: tuple[LabelRule, ...] = ()
    notes: tuple[str, ...] = ()


# --- expressions ------------------------------------------------------------------------------

_TOKEN = re.compile(
    r"""(?P<space>\s+|--[^\n]*|/\*.*?\*/)
      | (?P<number>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
      | (?P<string>'(?:[^'\\]|\\.|'')*')
      | (?P<field>"(?:[^"]|"")*")
      | (?P<variable>[@$][A-Za-z_]\w*)
      | (?P<name>[^\W\d]\w*)
      | (?P<op>\|\||<=|>=|<>|!=|[-+*/%=<>(),])""",
    re.VERBOSE | re.DOTALL,
)
_ESCAPES = {"n": "\n", "t": "\t"}
_WORDS = frozenset({"and", "or", "not", "in", "is", "null", "true", "false"})
_RENAMED = {"to_real": "to_number"}
_LITERAL = re.compile(r"(?:'(?:[^']|'')*'|[\d.]+)\Z")
_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _word(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _name(text: str, rename: Mapping[str, str]) -> str:
    """A field's name as an expression writes it."""
    text = rename.get(text, text)
    if _PLAIN.match(text) and text.lower() not in _WORDS:
        return text
    return '"' + text.replace('"', '""') + '"'


class _Reader:
    """Writes a QGIS expression in this library's terms, a word at a time."""

    def __init__(self, text: str, rename: Mapping[str, str]) -> None:
        self.text, self.rename, self.at = text, rename, 0
        self.tokens: list[tuple[str, str]] = []
        at = 0
        while at < len(text):
            m = _TOKEN.match(text, at)
            if m is None:
                raise QgisError(f"{text!r}: {text[at]!r} isn't known here.")
            at = m.end()
            if m.lastgroup != "space":
                self.tokens.append((str(m.lastgroup), m.group()))

    def _next(self) -> tuple[str, str]:
        return self.tokens[self.at] if self.at < len(self.tokens) else ("end", "")

    def _is(self, *words: str) -> bool:
        kind, text = self._next()
        return kind == "name" and text.lower() in words

    def _called(self) -> bool:
        """Whether an opening bracket follows the word at hand."""
        return self.tokens[self.at + 1 : self.at + 2] == [("op", "(")]

    def until(self, *stops: str) -> str:
        """The text up to one of some words, or to the bracket or comma that ends this part."""
        out: list[str] = []
        depth = 0
        while self.at < len(self.tokens):
            kind, text = self._next()
            if depth == 0 and (text in (")", ",") or self._is(*stops)):
                break
            if kind == "name" and text.lower() == "case":
                out.append(self._case())
                continue
            if kind == "name" and text.lower() == "concat" and self._called():
                out.append(self._concat())
                continue
            self.at += 1
            depth += {"(": 1, ")": -1}.get(text, 0) if kind == "op" else 0
            out.append(self._one(kind, text))
        return _joined(out)

    def _one(self, kind: str, text: str) -> str:
        if kind == "string":
            said = re.sub(r"\\(.)|''", lambda m: "'" if m[1] is None else _ESCAPES.get(m[1], m[1]),
                          text[1:-1], flags=re.DOTALL)  # fmt: skip
            return _word(said)
        if kind == "field":
            return _name(text[1:-1].replace('""', '"'), self.rename)
        if kind == "variable":
            if text == "@map_scale":
                return "$scale"
            raise QgisError(f"{self.text!r}: {text} isn't known here.")
        if kind == "name":
            low = text.lower()
            if low in _WORDS:
                return low
            if self._next() == ("op", "("):
                return _RENAMED.get(low, low)
            return _name(text, self.rename)
        return text

    def _concat(self) -> str:
        """``concat(a, b)``, which is ``a || b`` with an empty text for each null."""
        self.at += 2
        parts = []
        while True:
            part = self.until()
            parts.append(part if _LITERAL.match(part) else f"coalesce({part}, '')")
            _, text = self._next()
            self.at += 1
            if text != ",":
                break
        if text != ")":
            raise QgisError(f"{self.text!r}: a bracket isn't closed.")
        said = " || ".join(parts)
        return said if self._alone(said) else f"({said})"

    def _alone(self, said: str) -> bool:
        return self.at >= len(self.tokens) and self.tokens[0][1].lower() == "concat"

    def _case(self) -> str:
        """``CASE WHEN a THEN b ELSE c END``, which is ``if(a, b, c)``."""
        self.at += 1
        pairs = []
        while self._is("when"):
            self.at += 1
            test = self.until("then")
            self._take("then")
            pairs.append((test, self.until("when", "else", "end")))
        other = "null"
        if self._is("else"):
            self.at += 1
            other = self.until("end")
        self._take("end")
        if not pairs:
            raise QgisError(f"{self.text!r}: a CASE has no WHEN.")
        for test, value in reversed(pairs):
            other = f"if({test}, {value}, {other})"
        return other

    def _take(self, word: str) -> None:
        if not self._is(word):
            raise QgisError(f"{self.text!r}: {word.upper()} is missing.")
        self.at += 1


def _joined(words: Sequence[str]) -> str:
    out = ""
    for n, w in enumerate(words):
        close = w in (",", ")") or not out or out.endswith("(")
        last = words[n - 1] if n else ""
        call = w == "(" and bool(_PLAIN.match(last)) and last.lower() not in _WORDS
        out += w if close or call else f" {w}"
    return out


def expression(text: str, rename: Mapping[str, str] | None = None) -> str:
    """A QGIS expression in this library's terms (``draw.expressions``).

    >>> expression("CASE WHEN \\"dia\\" >= 100 THEN 'large' ELSE 'small' END", {"dia": "width_mm"})
    "if(width_mm >= 100, 'large', 'small')"

    Parameters
    ----------
    text
        The expression, as QGIS writes it.
    rename
        The library's name for a field, by the name QGIS has for it.

    Returns
    -------
    str
        The same expression for a rule or a style here.

    Raises
    ------
    QgisError
        It uses something that isn't known here, such as a function of the geometry.
    """
    reader = _Reader(text, rename or {})
    try:
        out = reader.until()
        if reader.at < len(reader.tokens):
            raise QgisError(f"{text!r}: nothing opens the {reader.tokens[reader.at][1]!r}.")
        parse(out)
    except ExpressionError as e:
        raise QgisError(f"{text!r}: {e}") from None
    except RecursionError:
        raise QgisError("An expression nested too deep to read.") from None
    return out


# --- the file -----------------------------------------------------------------------------------


def _root(source: str | bytes | Path) -> ET.Element:
    if isinstance(source, Path):
        if source.stat().st_size > MAX_BYTES:
            raise QgisError(f"{source.name} is over {MAX_BYTES // 1024**2} MB; it is not read.")
        source = source.read_bytes()
    data = source.encode() if isinstance(source, str) else source
    if len(data) > MAX_BYTES:
        raise QgisError(f"The file is over {MAX_BYTES // 1024**2} MB; it is not read.")
    if b"<!ENTITY" in data.replace(b"\x00", b""):
        raise QgisError("The file defines entities, which no QGIS style needs; it is not read.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise QgisError(f"The file is not XML: {e}.") from None
    if root.tag != "qgis":
        raise QgisError(f"The file is not a QGIS style: it starts with <{root.tag}>, not <qgis>.")
    return root


def _number(e: ET.Element | None, key: str, default: float = 0.0) -> float:
    try:
        return float(e.get(key, default)) if e is not None else default
    except ValueError:
        return default


def _on(e: ET.Element | None, key: str, default: bool = False) -> bool:
    value = e.get(key) if e is not None else None
    return default if value is None else value.lower() in ("1", "true")


def _color(text: str | None) -> str | None:
    """``200,30,30,255``, with more after it from newer versions, as a hex color."""
    m = re.match(r"(\d+),(\d+),(\d+)", text or "")
    return "#" + "".join(f"{min(int(v), 255):02x}" for v in m.groups()) if m else None


def _data(settings: ET.Element) -> Iterator[tuple[str, str]]:
    """The settings that come from data: each one's name, and its expression."""
    for box in (settings, settings.find("text-style")):
        props = (
            box.find("dd_properties/Option/Option[@name='properties']") if box is not None else None
        )
        for p in props if props is not None else ():
            said = {o.get("name"): o.get("value", "") for o in p}
            if said.get("active") != "true":
                continue
            if said.get("expression"):
                yield p.get("name", ""), str(said["expression"])
            elif said.get("field"):
                yield p.get("name", ""), '"' + str(said["field"]).replace('"', '""') + '"'


@dataclass(slots=True)
class _File:
    scale: float | None
    rename: Mapping[str, str]
    rules: list[LabelRule] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def note(self, name: str, said: str) -> None:
        line = f"{name}: {said}"
        if line not in self.notes:
            self.notes.append(line)

    def write(self, text: str) -> str:
        return expression(text, self.rename)

    def length(self, name: str, what: str, value: float, unit: str) -> float | None:
        """A length of the file in the drawing's millimeters, or None with a note."""
        if unit in _MAP_MM:
            return value * _MAP_MM[unit]
        if unit not in _MM:
            self.note(name, f"{what} in {unit or 'an unknown unit'}, which has no size on paper")
        elif self.scale is None:
            self.note(name, f"{what} is a size on paper: give the scale of your sheet to have it")
        else:
            return value * _MM[unit] * self.scale
        return None

    def walk(self, rules: ET.Element, parent: str, above: str) -> None:
        """The rules under one, each with what has to hold for those above it."""
        level = [r for r in rules.findall("rule") if _on(r, "active", True)]
        for r in rules.findall("rule"):
            if r not in level:
                self.note(r.get("description") or parent or "a rule", "turned off, so left out")
        tests: list[str | None] = []
        for r in level:
            if (text := r.get("filter", "")).strip().upper() == "ELSE":
                continue
            try:
                tests.append(self.write(text) if text else "true")
            except QgisError:
                tests.append(None)
        for n, r in enumerate(level, 1):
            name = r.get("description") or f"{parent or 'rule'} {n}".strip()
            text = r.get("filter", "")
            try:
                if text.strip().upper() != "ELSE":
                    test = self.write(text) if text else ""
                elif None in tests:
                    raise QgisError("it is for the parts no other rule is for, and one of those "
                                    "can't be written here")  # fmt: skip
                else:
                    test = " and ".join(f"not coalesce({t}, false)" for t in tests)
            except QgisError as e:
                self.note(name, f"left out, with the rules under it: {e}")
                continue
            test = _both(test, _scales(_number(r, "scalemindenom"), _number(r, "scalemaxdenom")))
            test = _both(above, test)
            if (settings := r.find("settings")) is not None:
                self.add(settings, name, test)
            self.walk(r, name, test)

    def add(self, settings: ET.Element, name: str, when: str) -> None:
        """One rule's settings, as a label rule."""
        look, place = settings.find("text-style"), settings.find("placement")
        render, form = settings.find("rendering"), settings.find("text-format")
        if not _on(render, "drawLabels", True):
            self.note(name, "only keeps other labels off its parts, so left out")
            return
        said = look.get("fieldName", "") if look is not None else ""
        if not said:
            self.note(name, "left out: it has no text")
            return
        given = dict(_data(settings))
        try:
            text = (self.write(said) if _on(look, "isExpression")
                    else _name(said, self.rename))  # fmt: skip
            if "Show" in given:
                when = _both(when, self.write(given.pop("Show")))
        except QgisError as e:
            self.note(name, f"left out: {e}")
            return
        if _on(form, "formatNumbers"):
            text = f"round({text}, {_number(form, 'decimals'):g})"
        case = int(_number(look, "capitalization"))
        if case in _CASES:
            text = f"{_CASES[case]}({text})"
        elif case:
            self.note(name, "small capitals or title case")
        if _on(render, "scaleVisibility"):
            when = _both(when, _scales(_number(render, "scaleMin"), _number(render, "scaleMax")))
        code = int(_number(place, "placement"))
        where, other = _PLACES.get(code, ("auto", f"placement {code} isn't known here"))
        if other:
            self.note(name, other)
        callout = settings.find("callout")
        points = callout is not None and callout.find(
            ".//Option[@name='enabled'][@value='1']") is not None  # fmt: skip
        repeat = _number(place, "repeatDistance")
        every = (self.length(name, "repeat distance", repeat,
                             place.get("repeatDistanceUnits", "MM"))
                 if place is not None and repeat > 0 else None)  # fmt: skip
        size, color = self._size(name, look, given), self._data_color(name, given)
        self._left(name, settings, given)
        names = {r.name for r in self.rules}
        free = next(f for n in range(1, len(names) + 2)
                    if (f := name if n == 1 else f"{name} ({n})") not in names)  # fmt: skip
        self.rules.append(LabelRule(
            free, text, when=when, size=size, style=self._style(name, settings), color=color,
            place=where, priority=int(_number(place, "priority", 5)),
            callout=points, repeat=every))  # fmt: skip

    def _size(self, name: str, look: ET.Element | None, given: dict[str, str]
              ) -> float | str | None:  # fmt: skip
        unit = look.get("fontSizeUnit", "Point") if look is not None else "Point"
        text = given.pop("Size", "")
        value = _number(look, "fontSize")
        k = self.length(name, "text size", 1.0, unit) if text or value > 0 else None
        if k is None:
            return None
        if text:
            try:
                return f"({self.write(text)}) * {k:g}"
            except QgisError as e:
                self.note(name, f"text size from data: {e}")
        return round(value * k, 3) if value > 0 else None

    def _data_color(self, name: str, given: dict[str, str]) -> str:
        if not (text := given.pop("Color", "")):
            return ""
        text = re.sub(r"'(\d+,\d+,\d+(?:,\d+)?)'", lambda m: f"'{_color(m[1])}'", text)
        try:
            return self.write(text)
        except QgisError as e:
            self.note(name, f"color from data: {e}")
            return ""

    def _style(self, name: str, settings: ET.Element) -> Style:
        """The colors of the text, of what is round it and of what is behind it."""
        look = settings.find("text-style")
        buffer, shape = (settings.find(f"text-style/{t}") for t in ("text-buffer", "background"))
        halo, reach = None, None
        if _on(buffer, "bufferDraw") and buffer is not None:
            halo = _color(buffer.get("bufferColor"))
            reach = self.length(name, "buffer", _number(buffer, "bufferSize", 1.0),
                                buffer.get("bufferSizeUnits", "MM"))  # fmt: skip
        behind = None
        if _on(shape, "shapeDraw") and shape is not None:
            kind = int(_number(shape, "shapeType"))
            if kind > 3:
                self.note(name, "an image or a marker behind the text")
            else:
                wide = _number(shape, "shapeBorderWidth")
                line = (self.length(name, "the line round the text's shape", wide,
                                    shape.get("shapeBorderWidthUnit", "MM"))
                        if wide > 0 else None)  # fmt: skip
                behind = TextBackground(
                    "ellipse" if kind > 1 else "round" if _number(shape, "shapeRadiiX") else "rect",
                    fill=_color(shape.get("shapeFillColor")) or "#ffffff",
                    stroke=_color(shape.get("shapeBorderColor")) if wide > 0 else None,
                    width=line)  # fmt: skip
        return Style(color=_color(look.get("textColor")) if look is not None else None,
                     halo=halo, halo_width=reach, background=behind)  # fmt: skip

    def _left(self, name: str, settings: ET.Element, given: Mapping[str, str]) -> None:
        """Notes on what a rule here has no place for."""
        look, place = settings.find("text-style"), settings.find("placement")
        render, form = settings.find("rendering"), settings.find("text-format")
        if look is not None and (font := look.get("fontFamily")):
            style = look.get("namedStyle", "").replace("Regular", "")
            self.note(name, f"the font, {font} {style}".rstrip())
        if _on(settings.find("text-style/shadow"), "shadowDraw"):
            self.note(name, "the shadow")
        if min(_number(look, "textOpacity", 1.0), 1.0) < 1.0:
            self.note(name, "see-through text")
        if form is not None and form.get("wrapChar"):
            self.note(name, f"new lines at each {form.get('wrapChar')!r}")
        if _number(form, "autoWrapLength") > 0:
            self.note(name, "text wrapped at a length")
        if _number(place, "dist") or _number(place, "xOffset") or _number(place, "yOffset"):
            self.note(name, "the distance from the part")
        if _on(render, "mergeLines"):
            self.note(name, "lines merged to share a label: use per, such as per='system'")
        if _number(render, "minFeatureSize") > 0:
            self.note(name, "no labels on small parts")
        for key in given:
            self.note(name, f"{key} from data")


def _both(a: str, b: str) -> str:
    """Two conditions that both have to hold."""
    if not a or not b:
        return a or b
    return " and ".join(f"({t})" if re.search(r"\bor\b", t) else t for t in (a, b))


def _scales(low: float, high: float) -> str:
    """Between two scales, 1:low and 1:high, either 0 for no limit. A drawing of no given scale has
    every label."""
    limits = [f"$scale >= {low:g}"] if low > 0 else []
    limits += [f"$scale <= {high:g}"] if high > 0 else []
    return f"$scale is null or {' and '.join(limits)}" if limits else ""


def read_qml(source: str | bytes | Path, *, scale: float | None = None,
             rename: Mapping[str, str] | None = None) -> QgisLabels:  # fmt: skip
    """The label rules of a QGIS style file, for ``draw.label_rules`` and style sheets.

    Parameters
    ----------
    source
        The ``.qml``: a path, or what is in it.
    scale
        The scale of the sheet, 50 for 1:50: text sizes and buffers in points and millimeters
        then have the same size on paper as in QGIS.
    rename
        The library's name for a field, by the name the GIS layer has for it.

    Returns
    -------
    QgisLabels
        The rules, and a note for each thing that didn't carry over.

    Raises
    ------
    QgisError
        The file is no QGIS style, or can't be read, or ``scale`` isn't over 0.
    """
    if scale is not None and scale <= 0:
        raise QgisError(f"scale is over 0, 50 for 1:50, not {scale:g}.")
    root = _root(source)
    out = _File(scale, rename or {})
    labeling = root.find("labeling")
    kind = labeling.get("type", "") if labeling is not None else ""
    if labeling is None:
        out.notes.append("the file has no labels")
    elif kind == "rule-based":
        if (rules := labeling.find("rules")) is not None:
            try:
                out.walk(rules, "", "")
            except RecursionError:
                raise QgisError("Rules nested too deep to read.") from None
    elif kind == "simple" and (settings := labeling.find("settings")) is not None:
        out.add(settings, "labels", "")
    else:
        out.notes.append(f"labels of the kind {kind!r} aren't read")
    if root.get("labelsEnabled") == "0":
        out.notes.append("the layer's labels are turned off in QGIS, but its rules are read")
    return QgisLabels(tuple(out.rules), tuple(out.notes))
