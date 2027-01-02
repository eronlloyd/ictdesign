"""Logos for title blocks: the ictdesign.dev logo, which the library's own examples show, and a
reader that makes a drawing of yours from an SVG file.

A sheet set's title block shows ``Project.logo`` above the designer's name. A project that names
no firm shows ``ictdesign_logo()`` there as an example; a firm puts its own in its place:

>>> from ictdesign.draw.logos import ictdesign_logo, read_logo
>>> from ictdesign.draw.sheets import Project
>>> mark = read_logo('<svg viewBox="0 0 30 10"><path fill="#a00" d="M0 0H30V10H0Z"/></svg>')
>>> project = Project("Example data center", firm="Example Design Group", logo=mark)
>>> project.logo.view
(0.0, 0.0, 30.0, 10.0)
>>> [round(v, 1) for v in ictdesign_logo().view[2:]]
[248.6, 70.8]

``read_logo`` reads filled and stroked ``path``, ``rect``, ``circle``, ``ellipse``, ``line``,
``polygon`` and ``polyline`` elements, in groups with transforms, in plain colors, dashed or
see-through, drawn once or again with ``<use>``, their looks their own or from a style sheet's
plain rules. That is what a logo exported with its text turned to outlines holds. What it can't
draw the same (text, pictures, gradients, clips and masks) it refuses, all of it named in one
error, instead of leaving it out. The result is vector shapes, so the logo is sharp in SVG, PDF
and DXF alike. ``draw.graphics.read_graphic`` reads any other artwork the same way.

The ictdesign logo and name are not covered by the library's license: use them in examples and
to credit the library, not as your own mark.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator
from functools import cache
from importlib.resources import files
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError
from .drawing import INK, Drawing
from .shapes import Hatch, Polygon, Polyline, Style
from .transform import IDENTITY, Transform

__all__ = ["LogoError", "ictdesign_logo", "read_logo"]

Point = tuple[float, float]
Ring = list[Point]

_ENDINGS = ("dev", "tools", "training", "")  # the three sites' logos, and the name alone
_ON_DARK = {"#0e2a47": "#ffffff", "#1b64be": "#6aaef5"}  # the logo's colors on a dark ground
_FLATNESS = 0.0003  # how far a curve's chords may stray, as a share of the logo's longer side

NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
TOKEN = re.compile(rf"[MmLlHhVvCcSsQqTtAaZz]|{NUMBER.pattern}")
_ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
COLORS = {"black": "#000000", "white": "#ffffff", "currentcolor": INK}
_PASSED = frozenset(
    ("title", "desc", "metadata", "defs", "namedview", "style", "symbol", "script")
)  # nothing to draw
SHAPES = frozenset(("path", "rect", "circle", "ellipse", "polygon", "polyline", "line"))
_GROUPS = frozenset(("g", "a", "use"))  # a link's target is left behind: a drawing has its own
_REFUSED = ("clip-path", "mask", "filter", "marker", "marker-start", "marker-mid", "marker-end")
_MOST = 200_000  # elements: a file of a few lines can use itself over and over
_SELECTOR = re.compile(r"(\*|[\w-]+)?([.#][\w-]+)?")  # a tag, a class or an id, or a tag with one


class LogoError(ICTDesignError):
    """A logo that can't be read, or an ending the ictdesign logo doesn't have."""


class _DrawError(ICTDesignError):
    """One thing in an SVG that can't be drawn the same: the reader goes on, to name them all."""


class _Look(NamedTuple):
    """What a group hands down to the shapes in it."""

    fill: str = "#000000"
    stroke: str = "none"
    width: float = 1.0
    rule: str = "nonzero"
    dash: str = "none"
    see: float = 1.0  # the fill's opacity


@cache
def _packaged(ending: str) -> str:
    name = f"static/ictdesign-{ending}.svg" if ending else "static/ictdesign.svg"
    return files(__package__).joinpath(name).read_text(encoding="utf-8")


def ictdesign_logo(ending: str = "dev", *, dark: bool = False) -> Drawing:
    """The ictdesign.dev logo, in navy and blue for white paper, or in white and light blue.

    Parameters
    ----------
    ending
        ``"tools"`` or ``"training"`` for those sites' logos; empty for the name with no ending.
    dark
        The logo's version for a navy or other dark ground.

    Raises
    ------
    LogoError
        For any other ending.
    """
    if ending not in _ENDINGS:
        raise LogoError(f"no ictdesign logo ends in {ending!r}: use one of "
                        f"{', '.join(repr(e) for e in _ENDINGS)}")  # fmt: skip
    svg = _packaged(ending)
    if dark:
        for ink, light in _ON_DARK.items():
            svg = svg.replace(ink, light)
    return read_logo(svg)


def read_logo(source: str | Path) -> Drawing:
    """A drawing of the logo in an SVG file.

    Parameters
    ----------
    source
        The file's path, or the SVG itself as text.

    Returns
    -------
    Drawing
        The logo's shapes, in the SVG's own units: a title block scales it to fit.

    Raises
    ------
    LogoError
        When the SVG doesn't parse, has no size or no shapes, or holds something a drawing
        can't show the same, such as text or a gradient.
    """
    text = source if isinstance(source, str) and "<" in source else _file(source)
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        text = re.sub(r"<!DOCTYPE[^>\[]*>", "", text)
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise LogoError("the SVG declares entities: export it as plain SVG")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise LogoError(f"this is not an SVG file: {exc}") from None
    if _tag(root) != "svg":
        raise LogoError(f"this is not an SVG file: it holds <{_tag(root)}>")
    view = _view(root)
    tolerance = max(view[2], view[3]) * _FLATNESS
    reader = _Reader(root, tolerance)
    try:
        items = list(reader.shapes(root, IDENTITY, _Look()))
    except RecursionError:
        raise LogoError("the SVG has groups nested too deep to read") from None
    if reader.problems:
        raise LogoError("; ".join(reader.problems))
    if not items:
        raise LogoError("the SVG has no shapes to draw")
    styles = dict(sorted(reader.styles.items()))
    return Drawing(view=view, stroke=0.0, title=_title(root), styles=styles).add(*items)


def _file(source: str | Path) -> str:
    try:
        return Path(source).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LogoError(f"can't read {source}: {exc}") from None


def _tag(el: ET.Element) -> str:
    return str(el.tag).rpartition("}")[2]


def _title(root: ET.Element) -> str:
    return next((el.text or "" for el in root if _tag(el) == "title"), "").strip()


def _view(root: ET.Element) -> tuple[float, float, float, float]:
    box = [float(v) for v in NUMBER.findall(root.get("viewBox", ""))]
    if len(box) != 4:
        size = [NUMBER.match(root.get(k, "")) for k in ("width", "height")]
        box = [0.0, 0.0, *(float(m.group()) for m in size if m)]
    if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
        raise LogoError("the SVG needs a viewBox, or a width and a height")
    return box[0], box[1], box[2], box[3]


def _color(value: str) -> str:
    v = value.strip().lower()
    v = COLORS.get(v, v)
    if m := re.fullmatch(r"rgb\((\d+),\s*(\d+),\s*(\d+)\)", v):
        v = "#" + "".join(f"{min(255, int(c)):02x}" for c in m.groups())
    if re.fullmatch(r"#[0-9a-f]{3}", v):
        v = "#" + "".join(c * 2 for c in v[1:])
    if v != "none" and not re.fullmatch(r"#[0-9a-f]{6}", v):
        raise _DrawError(f"can't draw the SVG's color {value!r}: use plain hex colors, such as "
                        "#1b64be")  # fmt: skip
    return v


def _look(props: dict[str, str], parent: _Look) -> _Look:
    width = NUMBER.match(props.get("stroke-width", ""))
    return _Look(
        _color(props["fill"]) if "fill" in props else parent.fill,
        _color(props["stroke"]) if "stroke" in props else parent.stroke,
        float(width.group()) if width else parent.width,
        props.get("fill-rule", parent.rule),
        props.get("stroke-dasharray", parent.dash),
        _share(props["fill-opacity"]) if "fill-opacity" in props else parent.see,
    )


def _transform(text: str) -> Transform:
    t = IDENTITY
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text):
        v = [float(n) for n in NUMBER.findall(args)]
        if name == "matrix" and len(v) == 6:
            t = t @ Transform(*v)
        elif name == "translate" and v:
            t = t @ Transform.translate(*v[:2])
        elif name == "scale" and v:
            t = t @ Transform.scale(*v[:2])
        elif name == "rotate" and v:
            t = t @ Transform.rotate(-v[0], *v[1:3])
        else:
            raise _DrawError(f"can't read the SVG's transform {name}({args})")
    return t


class _Reader:
    """One pass over an SVG: its style sheet, what ``<use>`` can name, and what can't be drawn."""

    def __init__(self, root: ET.Element, tolerance: float):
        self.tolerance = tolerance
        self.ids = {el.get("id"): el for el in root.iter() if el.get("id")}
        self.problems: dict[str, None] = {}  # in order, each once
        self.styles: dict[str, Style] = {}
        self.seen = 0
        sheets = "".join(el.text or "" for el in root.iter() if _tag(el) == "style")
        self.rules = self.sheet(sheets)

    def sheet(self, css: str) -> list[tuple[int, str, str, dict[str, str]]]:
        """A style sheet's rules, the ones that win last: how closely each fits, its tag, its
        class or id, and what it sets."""
        rules: list[tuple[int, str, str, dict[str, str]]] = []
        for head, body in re.findall(
            r"([^{}]+)\{([^{}]*)\}?", re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        ):
            for selector in head.split(","):
                name = selector.strip()
                m = _SELECTOR.fullmatch(name)
                if not m or not name:
                    self.problems[f"can't read the SVG's style rule {name!r}"] = None
                    continue
                tag, mark = m[1] or "*", m[2] or ""
                fits = (4 if mark[:1] == "#" else 2 if mark else 0) + (tag != "*")
                rules.append((fits, tag, mark, _declared(body)))
        return sorted(rules, key=lambda r: r[0])

    def props(self, el: ET.Element) -> dict[str, str]:
        """What is set on an element: its attributes, under its rules, under its own style."""
        out = {_local(k): v for k, v in el.attrib.items()}
        marks = {"", f"#{out.get('id', '')}", *(f".{c}" for c in out.get("class", "").split())}
        for _, tag, mark, body in self.rules:
            if tag in ("*", _tag(el)) and mark in marks:
                out |= body
        return out | _declared(out.pop("style", ""))

    def style(self, color: str, see: float) -> str:
        """The named style of a fill: solid in CAD too."""
        name = f"logo-{color.lstrip('#')}" + (f"-{see * 100:g}" if see < 1 else "")
        self.styles[name] = (Style(hatch=Hatch(), cad_color=True) if see >= 1
                             else Style(opacity=see, cad_color=True))  # fmt: skip
        return name

    def dashed(self, dash: str, scale: float) -> str:
        """The named style of a dashed line, or nothing for a solid one."""
        v = [float(n) * scale for n in NUMBER.findall(dash)]
        if not any(v):
            return ""
        pattern = tuple(v if len(v) % 2 == 0 else v * 2)
        name = "logo-dash-" + "-".join(f"{n:g}" for n in pattern)
        self.styles[name] = Style(pattern=pattern)
        return name

    def shapes(
        self, el: ET.Element, t: Transform, look: _Look, inside: bool = True
    ) -> Iterator[Polygon | Polyline]:
        """The polygons and lines of the elements in ``el``, or of itself, bottom to top."""
        children: Iterable[ET.Element] = el if inside else (el,)
        for child in children:
            self.seen += 1
            if self.seen > _MOST:
                raise LogoError(f"the SVG draws over {_MOST:,} elements: make it simpler")
            tag = _tag(child)
            if tag in _PASSED and inside:
                continue
            if tag not in _GROUPS and tag not in SHAPES and (tag != "symbol" or inside):
                hint = ": turn its text into outlines first" if tag == "text" else ""
                self.problems[f"can't draw the SVG's <{tag}>{hint}"] = None
                continue
            try:
                yield from self.one(child, tag, t, look)
            except _DrawError as exc:
                self.problems[str(exc)] = None

    def one(
        self, el: ET.Element, tag: str, t: Transform, look: _Look
    ) -> Iterator[Polygon | Polyline]:
        props = self.props(el)
        if props.get("display") == "none" or props.get("visibility") in ("hidden", "collapse"):
            return
        for key in _REFUSED:
            if props.get(key, "none").strip() != "none":
                raise _DrawError(f"can't draw the SVG's {key}")
        inner = t @ _transform(props.get("transform", ""))
        mine = _look(props, look)
        whole = _share(props.get("opacity", "1"))
        if tag not in SHAPES:
            if whole < 1:  # its shapes would show through each other
                raise _DrawError("can't draw the SVG's opacity of a group: set it on each shape")
            if tag == "symbol" and "viewBox" in props:
                raise _DrawError("can't draw the SVG's <symbol> with a viewBox")
            if tag != "use":
                yield from self.shapes(el, inner, mine)
                return
            name = props.get("href", "")
            used = self.ids.get(name[1:]) if name.startswith("#") else None
            if used is None:
                raise _DrawError(f"can't find what the SVG's <use> draws, {name!r}")
            at = Transform.translate(_size(props, "x"), _size(props, "y"))
            yield from self.shapes(used, inner @ at, mine, inside=False)
            return
        scale = math.sqrt(abs(inner.determinant)) or 1.0
        runs = [([inner.apply(*p) for p in ring], closed)
                for ring, closed in _outlines(tag, props, self.tolerance / scale)]  # fmt: skip
        see = mine.see * whole
        if mine.fill != "none" and tag != "line" and see > 0:
            style = self.style(mine.fill, see)
            for ring in _solid([r for r, _ in runs], evenodd=mine.rule == "evenodd"):
                yield Polygon(tuple(ring), fill=mine.fill, style=style)
        if mine.stroke != "none" and mine.width > 0:
            if whole * _share(props.get("stroke-opacity", "1")) < 1:
                raise _DrawError("can't draw the SVG's see-through lines: give them a solid color")
            style = self.dashed(mine.dash, scale)
            for ring, closed in runs:
                yield Polyline(tuple(ring + ring[:1] if closed else ring), stroke=mine.stroke,
                               width=mine.width * scale, style=style)  # fmt: skip


def _declared(text: str) -> dict[str, str]:
    """The properties a style attribute or a rule's body sets."""
    pairs = (part.partition(":") for part in text.split(";"))
    return {k.strip(): v.replace("!important", "").strip() for k, _, v in pairs if v}


def _share(text: str) -> float:
    """An opacity from 0 to 1, or as a percentage."""
    m = NUMBER.match(text.strip())
    v = float(m.group()) if m else 1.0
    return min(1.0, max(0.0, v / 100 if text.strip().endswith("%") else v))


def _size(props: dict[str, str], key: str) -> float:
    m = NUMBER.match(props.get(key, ""))
    return float(m.group()) if m else 0.0


def _local(name: str) -> str:
    return name.rpartition("}")[2]


def _outlines(tag: str, props: dict[str, str], tolerance: float) -> list[tuple[Ring, bool]]:
    """A shape's outlines as points, each with whether it is closed."""
    if tag == "path":
        return _path(props.get("d", ""), tolerance)
    if tag in ("polygon", "polyline"):
        v = [float(n) for n in NUMBER.findall(props.get("points", ""))]
        return [(list(zip(v[::2], v[1::2], strict=False)), tag == "polygon")]

    def size(key: str) -> float:
        return _size(props, key)

    if tag == "line":
        return [([(size("x1"), size("y1")), (size("x2"), size("y2"))], False)]
    if tag == "rect":
        x, y, w, h = (size(k) for k in ("x", "y", "width", "height"))
        rx = min(size("rx") or size("ry"), w / 2)
        ry = min(size("ry") or size("rx"), h / 2)
        if not rx:
            return [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
        a = f"a{rx} {ry} 0 0 1"
        return _path(f"M{x + rx} {y}h{w - 2 * rx}{a} {rx} {ry}v{h - 2 * ry}{a} {-rx} {ry}"
                     f"h{2 * rx - w}{a} {-rx} {-ry}v{2 * ry - h}{a} {rx} {-ry}z",
                     tolerance)  # fmt: skip
    cx, cy = size("cx"), size("cy")
    rx, ry = (size("r"), size("r")) if tag == "circle" else (size("rx"), size("ry"))
    a = f"a{rx} {ry} 0 0 1"
    return _path(f"M{cx - rx} {cy}{a} {2 * rx} 0{a} {-2 * rx} 0z", tolerance)


def _path(d: str, tolerance: float) -> list[tuple[Ring, bool]]:
    """The subpaths of an SVG path as points, its curves cut into chords."""
    runs: list[tuple[Ring, bool]] = []
    ring: Ring = []
    x = y = 0.0
    control: Point | None = None  # the last curve's second control point, for S and T
    before = ""
    for cmd, v in _commands(d):
        up = cmd.upper()
        if up == "Z":
            if ring:
                runs.append((ring, True))
                x, y = ring[0]
            ring, before = [], "Z"
            continue
        ox, oy = (x, y) if cmd.islower() else (0.0, 0.0)
        if up == "M":
            if len(ring) > 1:
                runs.append((ring, False))
            ring = []
        elif not ring:
            ring = [(x, y)]
        if up == "H":
            pts = [(ox + v[0], y)]
        elif up == "V":
            pts = [(x, oy + v[0])]
        elif up == "A":
            pts = _arc((x, y), v[:5], (ox + v[5], oy + v[6]), tolerance)
        else:
            pts = [(ox + v[i], oy + v[i + 1]) for i in range(0, len(v), 2)]
        if up in "CSQT":
            if up in "ST":
                follows = before in ("CS" if up == "S" else "QT") and control is not None
                pts.insert(0, (2 * x - control[0], 2 * y - control[1])
                           if follows and control else (x, y))  # fmt: skip
            control = pts[-2]
            pts = _bezier([(x, y), *pts], tolerance)
        ring += pts
        x, y = pts[-1]
        before = up
    if len(ring) > 1:
        runs.append((ring, False))
    return runs


def _commands(d: str) -> Iterator[tuple[str, list[float]]]:
    """The path's commands with their numbers, repeats written out."""
    tokens = TOKEN.findall(d)
    i, cmd = 0, ""
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        elif not cmd or cmd in "Zz":
            raise LogoError("the SVG's path is damaged: it has numbers with no command")
        n = _ARITY[cmd.upper()]
        if cmd.upper() == "A" and i + 4 < len(tokens):
            i = _split_flags(tokens, i)
        args = tokens[i : i + n]
        if len(args) < n or any(a.isalpha() for a in args):
            raise LogoError(f"the SVG's path is damaged: {cmd} needs {n} numbers")
        yield cmd, [float(a) for a in args]
        i += n
        if cmd in "Mm":
            cmd = "L" if cmd == "M" else "l"  # more points after a move are lines


def _split_flags(tokens: list[str], i: int) -> int:
    """An arc's two flags may be written with no space after them ("01.5" is 0, 1 and .5)."""
    for k in (i + 3, i + 4):
        if k < len(tokens) and len(tokens[k]) > 1 and tokens[k][0] in "01":
            tokens[k : k + 1] = [tokens[k][0], tokens[k][1:]]
    return i


def _bezier(p: list[Point], tolerance: float) -> list[Point]:
    """A quadratic or cubic curve's points after its first, close enough to the curve."""
    degree = len(p) - 1
    bend = max(math.hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1])
               for a, b, c in zip(p, p[1:], p[2:], strict=False))  # fmt: skip
    n = max(1, math.ceil(math.sqrt(degree * (degree - 1) * bend / (8 * tolerance))))
    out = []
    for k in range(1, n + 1):
        t, q = k / n, p
        while len(q) > 1:
            q = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1])
                 for a, b in pairwise(q)]  # fmt: skip
        out.append(q[0])
    return out


def _arc(start: Point, v: list[float], end: Point, tolerance: float) -> list[Point]:
    """An elliptical arc's points after its first (SVG 2, implementation notes on arcs)."""
    rx, ry, tilt, large, sweep = abs(v[0]), abs(v[1]), math.radians(v[2]), v[3], v[4]
    if not rx or not ry or start == end:
        return [end]
    cos, sin = math.cos(tilt), math.sin(tilt)
    hx, hy = (start[0] - end[0]) / 2, (start[1] - end[1]) / 2
    x1, y1 = cos * hx + sin * hy, cos * hy - sin * hx
    grow = math.sqrt(max(1.0, (x1 / rx) ** 2 + (y1 / ry) ** 2))
    rx, ry = rx * grow, ry * grow
    under = (rx * y1) ** 2 + (ry * x1) ** 2
    k = math.sqrt(max(0.0, (rx * ry) ** 2 - under) / under) * (1 if large != sweep else -1)
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    a0 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    turn = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx) - a0
    if sweep and turn < 0:
        turn += math.tau
    elif not sweep and turn > 0:
        turn -= math.tau
    step = 2 * math.acos(max(0.0, 1 - tolerance / max(rx, ry)))
    n = max(1, math.ceil(abs(turn) / step))
    mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
    out = []
    for i in range(1, n):
        a = a0 + turn * i / n
        px, py = cx1 + rx * math.cos(a), cy1 + ry * math.sin(a)
        out.append((mx + cos * px - sin * py, my + sin * px + cos * py))
    return [*out, end]


def _area(ring: Ring) -> float:
    return sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(ring, ring[1:] + ring[:1], strict=True)) / 2  # fmt: skip


def _inside(p: Point, ring: Ring) -> bool:
    hit = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (ay > p[1]) != (by > p[1]) and p[0] < ax + (p[1] - ay) * (bx - ax) / (by - ay):
            hit = not hit
    return hit


def _solid(rings: list[Ring], *, evenodd: bool) -> list[Ring]:
    """The filled outlines, each with its holes joined to it by a cut of no width, because a
    ``Polygon`` is one outline."""
    rings = [r for r in rings if len(r) > 2 and _area(r)]
    around = [[j for j, o in enumerate(rings)
               if j != i and abs(_area(o)) > abs(_area(r)) and _inside(r[0], o)]
              for i, r in enumerate(rings)]  # fmt: skip
    turn = [1 if evenodd or _area(r) > 0 else -1 for r in rings]

    def filled(count: int) -> bool:
        return bool(count % 2 if evenodd else count)

    holes: dict[int, list[Ring]] = {}
    for i, r in enumerate(rings):
        outer = sum(turn[j] for j in around[i])
        if not filled(outer) and filled(outer + turn[i]):
            holes.setdefault(i, [])
        elif filled(outer) and not filled(outer + turn[i]):
            owner = min((j for j in around[i] if not filled(sum(turn[k] for k in around[j]))),
                        key=lambda j: abs(_area(rings[j])))  # fmt: skip
            holes.setdefault(owner, []).append(r)
    return [_joined(rings[i], cut) for i, cut in sorted(holes.items())]


def _joined(ring: Ring, holes: list[Ring]) -> Ring:
    """``ring`` with each hole reached by the shortest cut from it, there and back."""
    left = [h if _area(h) * _area(ring) < 0 else h[::-1] for h in holes]
    while left:
        # The shortest cut from the outline to any hole can cross neither.
        _, k, i, j = min((math.dist(p, q), k, i, j) for k, h in enumerate(left)
                         for i, p in enumerate(ring) for j, q in enumerate(h))  # fmt: skip
        h = left.pop(k)
        ring = [*ring[: i + 1], *h[j:], *h[: j + 1], *ring[i:]]
    return ring
