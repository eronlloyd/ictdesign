"""A sheet's title block, laid out in a file: its areas, their lines, texts, logo and fields.

A firm issues its drawings under its own title block. ``read_title_block`` reads the layout from a
TOML file, and ``draw.sheets.SheetSet(title_block=...)`` draws every sheet with it. The library's
own is written the same way (``standard_text``), so a copy of it is a place to start.

A block runs down the right edge of the sheet or along the bottom (``side``). It is a row of
``[[area]]``\\s with a line between them, from the top down or from left to right, and the ones with
``at = "end"`` are held at the far end. An area has a ``label`` and shows its parts, each
``[[area.part]]`` below the one before:

* a ``text``, with ``{names}`` in braces that the project and the sheet fill in, and any field of
  your own from ``Project.fields`` and ``Sheet.fields``;
* or, with ``show``, the ``"logo"``, the ``"stamps"``, the ``"revisions"``, a table of ``"fields"``,
  the ``"key-plan"`` or the ``"design-stamp"``.

Sizes are millimeters on paper and the same on every paper size. The block gets narrower on small
paper (``share``) and texts wrap to it. ``papers`` names the sizes a block is for, when it isn't for
all of them.

>>> block = loads_title_block(\"\"\"
... [title_block]
... name = "Example Co."
... size_mm = 60
...
... [[area]]
... label = "Job"
... [[area.part]]
... text = "{name} for {client}"
... required = true
... \"\"\")
>>> block.areas[0].parts[0].text
'{name} for {client}'
>>> standard().name
'ictdesign'
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from .._reading import toml
from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, fmt
from .drawing import INK, MUTED, Drawing
from .shapes import Circle, Group, Line, Meta, Polygon, Style, Text
from .stamp import SIZE_MM as STAMP_MM
from .stamp import DesignStamp
from .store import Revision
from .text import text_width, wrap

__all__ = [
    "NAMES",
    "Area",
    "Field",
    "Fill",
    "Laid",
    "Part",
    "TitleBlock",
    "TitleBlockError",
    "loads_title_block",
    "read_title_block",
    "standard",
    "standard_text",
]

FORMAT, SCHEMA = "ictdesign.title-block", 1
SHOWS = ("text", "logo", "stamps", "revisions", "fields", "key-plan", "design-stamp")
# what the braces of a text may name without a field of one's own
NAMES = ("name", "number", "client", "address", "firm", "firm_address", "issue", "date", "drawn",
         "checked", "approved", "division", "notice", "url", "sheet_number", "sheet_title", "page",
         "pages", "scale", "paper", "revision", "revision_date")  # fmt: skip
KEY_SHADE = "#b9b8b2"  # the part of the key plan a sheet shows
_LAYER = "frame"
_PAD_MM = 2.5  # left and right in an area
_LABEL_MM = 1.8  # the size of a label
_FAINT = "#c3c2b7"
_LEAST_KEY_PLAN_MM = 15.0  # a key plan is left out when it would be lower
_NAME = re.compile(r"\{(\w+)\}")

Box = tuple[float, float, float, float]


class TitleBlockError(ICTDesignError, ValueError):
    """A title block's file that can't be read, saying where and why."""


@dataclass(frozen=True, slots=True)
class Field:
    """A small label over a value: ``Field("Drawn", "{drawn}")``. With ``required``, the set's check
    reports it when it is empty."""

    label: str
    value: str
    required: bool = False


@dataclass(frozen=True, slots=True)
class Part:
    """One thing an area shows.

    ``show`` says what. ``gap_mm`` is from what is above to the text's baseline, or to the top of
    anything else, and ``y_mm`` puts it that far below the area's top instead. ``end_mm`` is left
    free below it. A text is ``size_mm`` high, its lines ``line_mm`` apart, at most ``lines`` of
    them. An empty text takes no room, or with ``blank_gap_mm`` that gap and a line. ``link`` is a
    web address, and neighbors with the same one are linked together.

    The other settings are for one kind of part: ``height_mm`` and ``width`` (a share of the area)
    for the most a logo, stamps or a key plan may take, ``rows`` for the fewest lines of the
    revision table, ``fields``, ``columns`` and ``row_mm`` for a table of fields."""

    show: str = "text"
    text: str = ""
    size_mm: float = 2.0
    line_mm: float | None = None
    lines: int | None = None
    upper: bool = False
    align: Literal["start", "middle", "end"] = "start"
    color: str = "ink"
    required: bool = False
    gap_mm: float | None = None
    blank_gap_mm: float | None = None
    y_mm: float | None = None
    end_mm: float = 0.0
    link: str = ""
    height_mm: float | None = None
    width: float = 0.75
    rows: int = 6
    fields: tuple[Field, ...] = ()
    columns: int = 2
    row_mm: float = 7.0


@dataclass(frozen=True, slots=True)
class Area:
    """An area of a title block: its ``label``, its ``parts``, and the line that ends it
    (``rule_mm`` wide, none at 0).

    ``at="end"`` holds it at the bottom of a block down the side, or at the right of one along the
    bottom. It is as high as its parts and ``end_mm`` more, or ``height_mm``. In a block along the
    bottom ``width_mm`` is its width, and the areas without one share what is left."""

    parts: tuple[Part, ...] = ()
    label: str = ""
    at: Literal["start", "end"] = "start"
    height_mm: float | None = None
    width_mm: float | None = None
    end_mm: float = 1.5
    rule_mm: float = 0.35


@dataclass(frozen=True, slots=True)
class Fill:
    """What a sheet puts in its title block: the ``values`` its texts name, and what is drawn."""

    values: Mapping[str, str]
    own: frozenset[str] = frozenset()  # the names of ``values`` that are fields of one's own
    logo: Drawing | None = None
    stamps: tuple[str, ...] = ()
    revisions: tuple[Revision, ...] = ()
    keyplan: Drawing | None = None
    key_rings: tuple[tuple[tuple[float, float], ...], ...] = ()  # shaded, in the key plan's units
    stamp: DesignStamp | None = None
    styles: dict[str, Style] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Laid:
    """A title block as drawn: its ``shapes``, and what is wrong with it as ``errors`` and
    ``warnings``."""

    shapes: tuple[Any, ...]
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TitleBlock:
    """The layout of a title block: its ``areas`` down the ``"right"`` edge or along the
    ``"bottom"``.

    It is ``size_mm`` wide (or high), and no more than ``share`` of the paper's width (or height).
    ``papers`` names the paper sizes it is for; every size when empty."""

    name: str
    areas: tuple[Area, ...]
    side: Literal["right", "bottom"] = "right"
    size_mm: float = 95.0
    share: float = 0.16
    papers: tuple[str, ...] = ()

    def strip_mm(self, paper_width_mm: float, paper_height_mm: float) -> float:
        """How wide (or, along the bottom, how high) it is on a paper.

        Parameters
        ----------
        paper_width_mm
            The paper's width.
        paper_height_mm
            Its height.

        Returns
        -------
        float
            The size.

        >>> standard().strip_mm(420, 297)
        67.2
        """
        across = paper_width_mm if self.side == "right" else paper_height_mm
        return min(self.size_mm, across * self.share)

    def draw(self, box: Box, fill: Fill) -> Laid:
        """The title block in ``box``.

        Parameters
        ----------
        box
            Where it goes: x, y, width and height, on the sheet.
        fill
            What the sheet puts in it.

        Returns
        -------
        Laid
            Its shapes, and what is wrong.
        """
        return _Layout(self, box, fill).laid()


# --- reading the file ------------------------------------------------------------------------


def standard_text() -> str:
    """The library's own title block as the text of a file, to copy and change.

    Returns
    -------
    str
        The TOML text.
    """
    return resources.files(__package__).joinpath("static/title-block.toml").read_text("utf-8")


@cache
def standard() -> TitleBlock:
    """The library's own title block, which a set has unless it is given another.

    Returns
    -------
    TitleBlock
        The layout.
    """
    return loads_title_block(standard_text())


def read_title_block(path: str | Path) -> TitleBlock:
    """A title block from its file.

    Parameters
    ----------
    path
        The TOML file.

    Returns
    -------
    TitleBlock
        The layout.

    Raises
    ------
    TitleBlockError
        If it isn't a title block this library can read, saying where and why.
    """
    return loads_title_block(Path(path).read_text("utf-8"))


def loads_title_block(text: str) -> TitleBlock:
    """A title block from the text of its file.

    Parameters
    ----------
    text
        The TOML text.

    Returns
    -------
    TitleBlock
        The layout.

    Raises
    ------
    TitleBlockError
        If it isn't a title block this library can read, saying where and why.
    """
    data = toml(text, "Not TOML", TitleBlockError)
    _known(data, {"title_block", "area"}, "The file")
    head = data.get("title_block")
    if not isinstance(head, dict) or not head.get("name"):
        raise TitleBlockError("A title block's file starts with a [title_block] that has a name.")
    head = dict(head)
    if (form := head.pop("format", FORMAT)) != FORMAT:
        raise TitleBlockError(f"[title_block] format is {form!r}; it should be {FORMAT!r}.")
    if (schema := head.pop("schema", SCHEMA)) != SCHEMA:
        raise TitleBlockError(f"This title block is schema {schema!r}; this library reads schema "
                              f"{SCHEMA}.")  # fmt: skip
    made: TitleBlock = _made(TitleBlock, {**head, "areas": ()}, "[title_block]")
    _one_of(made.side, ("right", "bottom"), "[title_block] side")
    if not 0 < made.share <= 0.5 or made.size_mm <= 0:
        raise TitleBlockError("[title_block] size_mm is more than 0, and share is up to 0.5.")
    areas = tuple(_area(a, f"Area {n}") for n, a in enumerate(_tables(data, "area", "The file"), 1))
    if not areas:
        raise TitleBlockError("A title block has at least one [[area]].")
    return replace(made, areas=areas)


def _area(data: dict[str, Any], where: str) -> Area:
    where += f" ({data['label']})" if data.get("label") else ""
    parts = tuple(_part(p, f"{where}, part {n}")
                  for n, p in enumerate(_tables(data, "part", where), 1))  # fmt: skip
    rest = {k: v for k, v in data.items() if k != "part"}
    made: Area = _made(Area, {**rest, "parts": parts}, where)
    _one_of(made.at, ("start", "end"), f"{where}: at")
    return made


_FOR = {"logo": {"height_mm", "width"}, "stamps": {"height_mm"}, "revisions": {"rows"},
        "fields": {"fields", "columns", "row_mm"}, "key-plan": {"height_mm"}, "design-stamp": set(),
        "text": {"text", "size_mm", "line_mm", "lines", "upper", "align", "color", "required",
                 "blank_gap_mm"}}  # fmt: skip


def _part(data: dict[str, Any], where: str) -> Part:
    show = data.get("show", "text")
    _one_of(show, SHOWS, f"{where}: show")
    _known(data, _FOR[show] | {"show", "gap_mm", "y_mm", "end_mm", "link"}, f"{where} ({show})")
    if show == "text" and not data.get("text"):
        raise TitleBlockError(f"{where} has no text, and no show that says what else it is.")
    cells = tuple(_made(Field, f, f"{where}, field {n}")
                  for n, f in enumerate(_tables(data, "fields", where), 1))  # fmt: skip
    if show == "fields" and not cells:
        raise TitleBlockError(f"{where} shows fields and has none.")
    made: Part = _made(Part, {**data, "fields": cells}, where)
    _one_of(made.align, ("start", "middle", "end"), f"{where}: align")
    if made.color not in ("ink", "muted") and not re.fullmatch(r"#[0-9a-fA-F]{6}", made.color):
        raise TitleBlockError(f'{where}: color is "ink", "muted" or like "#1b64be", not '
                              f"{made.color!r}.")  # fmt: skip
    if made.size_mm <= 0 or made.columns < 1 or not 0 < made.width <= 1:
        raise TitleBlockError(f"{where}: size_mm is more than 0, columns at least 1 and width a "
                              "share of the area, up to 1.")  # fmt: skip
    return made


def _tables(data: Mapping[str, Any], key: str, where: str) -> list[dict[str, Any]]:
    found = data.get(key, [])
    if not isinstance(found, list) or not all(isinstance(f, dict) for f in found):
        raise TitleBlockError(f"{where}: {key} is a list of tables.")
    return found


def _known(data: Mapping[str, Any], known: Iterable[str], where: str) -> None:
    if more := sorted(set(data) - set(known)):
        raise TitleBlockError(f"{where} has no setting {', '.join(more)}; it can have "
                              f"{', '.join(sorted(known))}.")  # fmt: skip


def _one_of(value: Any, known: tuple[str, ...], where: str) -> None:
    if value not in known:
        raise TitleBlockError(f"{where} is one of {', '.join(known)}, not {value!r}.")


def _made(kind: type[Any], data: Mapping[str, Any], where: str) -> Any:
    """``kind`` with its settings from a table, each of the type it has in the class."""
    hints = {f.name: str(f.type) for f in fields(kind)}
    _known(data, set(hints) - {"parts", "areas"} | (set(data) & {"parts", "areas"}), where)
    out: dict[str, Any] = {}
    for key, value in data.items():
        hint, right = hints[key], True
        if key == "papers":
            right = isinstance(value, list) and all(isinstance(v, str) for v in value)
            value = tuple(value) if right else value
        elif "bool" in hint:
            right = isinstance(value, bool)
        elif "float" in hint:
            right = isinstance(value, int | float) and not isinstance(value, bool)
        elif "int" in hint:
            right = isinstance(value, int) and not isinstance(value, bool) and value > 0
        elif "str" in hint or "Literal" in hint:
            right = isinstance(value, str | tuple)
        if not right:
            raise TitleBlockError(f"{where}: {key} can't be {value!r}.")
        out[key] = value
    try:
        return kind(**out)
    except TypeError:
        need = [f for f in ("label", "value") if f in hints and f not in out]
        raise TitleBlockError(f"{where} has no {' or '.join(need)}.") from None


# --- drawing it ------------------------------------------------------------------------------


@dataclass(slots=True)
class _Drawn:
    """An area drawn: its shapes, how far down it goes, and the lowest thing in it."""

    shapes: list[Any]
    end: float
    low: float
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class _Layout:
    def __init__(self, block: TitleBlock, box: Box, fill: Fill) -> None:
        self.block, self.box, self.fill = block, box, fill
        self.scale = (box[2] if block.side == "right" else box[3]) / block.size_mm

    def laid(self) -> Laid:
        shapes: list[Any] = []
        errors: list[str] = []
        warnings: list[str] = []
        x, y, w, h = self.box
        right = self.block.side == "right"
        edge = (x, y, x, y + h) if right else (x, y, x + w, y)
        shapes.append(Line(*edge, stroke=INK, width=0.7, layer=_LAYER))
        places = self._down() if right else self._along()
        used = [b[1] + b[3] if right else b[0] + b[2]
                for a, b in places if a.at == "start"]  # fmt: skip
        free = [b[1] if right else b[0] for a, b in places if a.at == "end"]
        over = max(used, default=0.0) - min([*free, y + h if right else x + w])
        if over > COINCIDENT_MM:
            errors.append(
                f"The title block needs {fmt(over, 'length_mm', places=0)} more than the sheet has."
            )
        for area, (ax, ay, aw, ah) in places:
            drawn = self._area(area, ax, ay, aw, ah)
            ends = area.at == "end"
            if right:
                yy = ay if ends else ay + ah
                line = Line(ax, yy, ax + aw, yy, stroke=INK, width=area.rule_mm, layer=_LAYER)
            else:
                xx = ax if ends else ax + aw
                line = Line(xx, ay, xx, ay + ah, stroke=INK, width=area.rule_mm, layer=_LAYER)
            ruled = [line] if area.rule_mm else []
            shapes += [*ruled, *drawn.shapes] if ends else [*drawn.shapes, *ruled]
            errors += drawn.errors
            warnings += drawn.warnings
            if (area.height_mm is not None or not right) and drawn.low > ay + ah + COINCIDENT_MM:
                errors.append(f"{_called(area)} needs {fmt(drawn.low - ay, 'length_mm', places=0)} "
                              f"and has {fmt(ah, 'length_mm', places=0)}.")  # fmt: skip
        return Laid(tuple(shapes), tuple(errors), tuple(warnings))

    def _here(self, area: Area) -> bool:
        """Whether the sheet has something for an area to show. One with only a key plan or a design
        stamp is left out without it, and so is one whose texts are all empty."""
        for p in area.parts:
            if p.show == "key-plan" and self.fill.keyplan is None:
                continue
            if p.show == "design-stamp" and self.fill.stamp is None:
                continue
            if p.show == "logo" and self.fill.logo is None:
                continue
            if p.show == "text" and not self._words(p.text) and p.blank_gap_mm is None:
                continue
            return True
        return not area.parts

    def _spare(self, area: Area) -> bool:
        """Whether an area is left out when the block has no room for it."""
        return any(p.show in ("key-plan", "design-stamp") for p in area.parts)

    def _down(self) -> list[tuple[Area, Box]]:
        """The areas one below the other, each as high as it needs to be."""
        x, y, w, h = self.box
        here = [a for a in self.block.areas if self._here(a)]
        need = {id(a): self._height(a, w) for a in here}
        room = h - sum(need[id(a)] for a in here if not self._spare(a))
        # a key plan is as low as it has to be, and other areas leave it the least it needs
        kept, waits = 0.0, {}
        for a in here:
            if any(p.show == "key-plan" for p in a.parts):
                tall = max(p.height_mm or 45.0 for p in a.parts if p.show == "key-plan")
                least = need[id(a)] - max(0.0, tall - _LEAST_KEY_PLAN_MM)
                if least <= room - kept:
                    kept += least
                    waits[id(a)] = least
                else:
                    need[id(a)] = 0.0
        room -= kept
        for a in here:
            if self._spare(a) and id(a) not in waits:
                if need[id(a)] > room + COINCIDENT_MM:
                    need[id(a)] = 0.0
                room -= need[id(a)]
        for a in here:
            if id(a) in waits:
                got = min(need[id(a)], waits[id(a)] + room)
                room -= got - waits[id(a)]
                need[id(a)] = got
        here = [a for a in here if need[id(a)] > 0]
        out, top = [], y
        for a in here:
            if a.at == "start":
                out.append((a, (x, top, w, need[id(a)])))
                top += need[id(a)]
        top = y + h - sum(need[id(a)] for a in here if a.at == "end")
        for a in here:
            if a.at == "end":
                out.append((a, (x, top, w, need[id(a)])))
                top += need[id(a)]
        return out

    def _along(self) -> list[tuple[Area, Box]]:
        """The areas side by side, each as high as the block."""
        x, y, w, h = self.box
        here = [a for a in self.block.areas if self._here(a)]
        given = sum(a.width_mm or 0.0 for a in here)
        open_ = [a for a in here if a.width_mm is None]
        each = max(0.0, w - given) / len(open_) if open_ else 0.0
        wide = [each if a.width_mm is None else a.width_mm for a in here]
        out, left = [], x
        for a, aw in zip(here, wide, strict=True):
            if a.at == "start":
                out.append((a, (left, y, aw, h)))
                left += aw
        left = x + w - sum(aw for a, aw in zip(here, wide, strict=True) if a.at == "end")
        for a, aw in zip(here, wide, strict=True):
            if a.at == "end":
                out.append((a, (left, y, aw, h)))
                left += aw
        return out

    def _height(self, area: Area, w: float) -> float:
        if area.height_mm is not None:
            return area.height_mm
        return self._area(area, 0.0, 0.0, w, None).end

    def _words(self, text: str) -> str:
        """A text with its names filled in; empty when every name in it is."""
        names = _NAME.findall(text)
        if names and not any(self.fill.values.get(n) for n in names):
            return ""
        return _NAME.sub(lambda m: self.fill.values.get(m[1], ""), text)

    def _missing(self, text: str, required: bool, what: str) -> tuple[list[str], list[str]]:
        """What is wrong with the names a text asks for: ones nobody gives, and empty ones."""
        names = list(dict.fromkeys(_NAME.findall(text)))
        unknown = [n for n in names if n not in self.fill.values]
        empty = [n for n in names if n in self.fill.values and not self.fill.values[n].strip()
                 and (required or n in self.fill.own)]  # fmt: skip
        errors = [f"{what} asks for {{{n}}}, which neither the project nor the "
                  "sheet gives." for n in unknown]  # fmt: skip
        return errors, [f"{what} is empty: {{{n}}} has no value." for n in empty]

    def _area(self, area: Area, x: float, y: float, w: float, h: float | None) -> _Drawn:
        """An area from ``y`` down. Its key plan takes what ``h`` leaves it."""
        out = _Drawn([], y, y)
        at = y
        left, room = x + _PAD_MM, w - 2 * _PAD_MM
        if area.label:
            at = y + 4.0
            out.shapes.append(Text(left, y + 3.5, area.label.upper(), _LABEL_MM, color=MUTED,
                                   anchor="start", layer=_LAYER))  # fmt: skip
        linked: list[Any] = []
        to, texts = "", False  # what is linked to, and whether a text is right above
        for p in area.parts:
            made: list[Any] = []
            link = self._words(p.link)
            if link != to:
                out.shapes += _linked(linked, to)
                linked, to = [], link
            if p.show == "text":
                at = self._text(p, area, made, out, left, y, at, room, x + w, texts)
                texts = texts or bool(self._words(p.text))
            else:
                top = y + p.y_mm if p.y_mm is not None else at + (p.gap_mm or 0.0)
                draw = getattr(self, "_" + p.show.replace("-", "_"))
                bottom = draw(p, area, made, out, x, top, w,
                              None if h is None else y + h - area.end_mm - p.end_mm)  # fmt: skip
                at = at if bottom is None else bottom + p.end_mm
                out.low = max(out.low, at if bottom is None else bottom)
                texts = texts and bottom is None
            if to:
                linked += made
            else:
                out.shapes += made
        out.shapes += _linked(linked, to)
        out.end = at + (area.end_mm if area.height_mm is None and h is None else 0.0)
        return out

    def _text(self, p: Part, area: Area, made: list[Any], out: _Drawn, left: float, y: float,
              at: float, room: float, edge: float, below_text: bool) -> float:  # fmt: skip
        words = self._words(p.text)
        errors, warnings = self._missing(p.text, p.required, _called(area))
        out.errors += errors
        out.warnings += warnings
        step = p.size_mm * 1.3 if p.line_mm is None else p.line_mm
        if not words:
            if p.blank_gap_mm is None:
                return at
            made.append(Text(left, at + p.blank_gap_mm, "", p.size_mm, color=INK, anchor="start",
                             layer=_LAYER))  # fmt: skip
            return at + p.blank_gap_mm + step
        gap = p.size_mm * (0.3 if below_text else 1.3) if p.gap_mm is None else p.gap_mm
        base = at + gap if p.y_mm is None else y + p.y_mm
        words = words.upper() if p.upper else words
        lines = [ln for part in words.split("\n") for ln in wrap(part, p.size_mm, room) or [""]]
        if p.lines is not None and len(lines) > p.lines:
            said = area.label.lower() or "text"
            out.errors.append(f"The {said} is too long for the title block, "
                              f"which shows its first {p.lines} lines.")  # fmt: skip
            lines = lines[: p.lines]
        x = {"start": left, "middle": left + room / 2, "end": left + room}[p.align]
        color = {"ink": INK, "muted": MUTED}.get(p.color, p.color)
        for ln in lines:
            if text_width(ln, p.size_mm) > room + _PAD_MM and edge < self.box[0] + self.box[2] - 1:
                out.errors.append(f"{_called(area)} is too narrow for “{ln}”.")
            made.append(Text(x, base, ln, p.size_mm, color=color, anchor=p.align, layer=_LAYER))
            out.low = max(out.low, base + p.size_mm * 0.25)
            base += step
        return base + p.end_mm

    # each of these draws one kind of part from ``y`` down and gives where it ends, or None when the
    # sheet has nothing for it

    def _logo(self, p: Part, area: Area, made: list[Any], out: _Drawn, x: float, y: float,
              w: float, bottom: float | None) -> float | None:  # fmt: skip
        from .sheets import View

        logo = self.fill.logo
        if logo is None:
            return None
        _, _, lw, lh = logo.view
        k = min((w - 2 * _PAD_MM) * p.width / lw, (p.height_mm or 16.0) * self.scale / lh)
        view = View(logo, (x + _PAD_MM, y, lw * k, lh * k), "NTS")
        shapes, _, _ = view.place("metric", self.fill.styles)
        firm = self.fill.values.get("firm", "")
        made.append(Group(tuple(replace(it, layer=_LAYER) for it in shapes),
                          title=logo.title or f"{firm} logo".strip()))  # fmt: skip
        return y + lh * k

    def _stamps(self, p: Part, area: Area, made: list[Any], out: _Drawn, x: float, y: float,
                w: float, bottom: float | None) -> float | None:  # fmt: skip
        h = min(p.height_mm or 40.0, w * 0.45)
        if self.block.side == "bottom" and bottom is not None:
            h = min(p.height_mm or 40.0, bottom - y)
        names = self.fill.stamps
        sw = w / max(1, len(names))
        for i, name in enumerate(names):
            sx = x + i * sw
            if i:
                made.append(Line(sx, y, sx, y + h, stroke=INK, width=0.25, layer=_LAYER))
            made += [Text(sx + sw / 2, y + 3.5, f"{name} STAMP", _LABEL_MM, color=MUTED,
                          layer=_LAYER),
                     Circle(sx + sw / 2, y + h / 2 + 2, min(sw, h) * 0.36, stroke=_FAINT,
                            width=0.18, dash=True, layer=_LAYER)]  # fmt: skip
        return y + h

    def _revisions(self, p: Part, area: Area, made: list[Any], out: _Drawn, x: float, y: float,
                   w: float, bottom: float | None) -> float | None:  # fmt: skip
        left = x + _PAD_MM
        cols = (8.0, 17.0, w - 2 * _PAD_MM - 25.0)
        for k, head in enumerate(("REV", "DATE", "DESCRIPTION")):
            made.append(Text(left + sum(cols[:k]), y + 1.2, head, _LABEL_MM, color=MUTED,
                             anchor="start", layer=_LAYER))  # fmt: skip
        y += 2.5
        shown = self.fill.revisions
        for i in range(max(p.rows, len(shown))):
            made.append(Line(left, y + 3.6, x + w - _PAD_MM, y + 3.6, stroke=_FAINT, width=0.13,
                             layer=_LAYER))  # fmt: skip
            for k, text in enumerate((shown[i].name, shown[i].issued, shown[i].note)
                                     if i < len(shown) else ()):  # fmt: skip
                if text_width(text, _LABEL_MM) > cols[k] - 1:
                    text = wrap(text, _LABEL_MM, cols[k] - 1)[0] + "…"
                made.append(Text(left + sum(cols[:k]), y + 2.4, text, _LABEL_MM, color=INK,
                                 anchor="start", layer=_LAYER))  # fmt: skip
            y += 3.6
        return y

    def _fields(self, p: Part, area: Area, made: list[Any], out: _Drawn, x: float, y: float,
                w: float, bottom: float | None) -> float | None:  # fmt: skip
        each = w / p.columns
        for i, f in enumerate(p.fields):
            cx, cy = x + i % p.columns * each + _PAD_MM, y + i // p.columns * p.row_mm
            words = self._words(f.value)
            what = f"The title block's field {f.label}"
            errors, warnings = self._missing(f.value, f.required, what)
            out.errors += errors
            out.warnings += warnings
            if text_width(words, 2.0) > each - _PAD_MM:
                out.errors.append(f"{what} has no room for “{words}”.")
            made += [Text(cx, cy + 2.6, f.label.upper(), _LABEL_MM, color=MUTED, anchor="start",
                          layer=_LAYER),
                     Text(cx, cy + 5.6, words, 2.0, color=INK, anchor="start",
                          layer=_LAYER)]  # fmt: skip
        return y + p.row_mm * -(-len(p.fields) // p.columns)

    def _design_stamp(self, p: Part, area: Area, made: list[Any], out: _Drawn, x: float, y: float,
                      w: float, bottom: float | None) -> float | None:  # fmt: skip
        if self.fill.stamp is None:
            return None
        made += self.fill.stamp.block(x + _PAD_MM, y, w - 2 * _PAD_MM, layer=_LAYER)
        return y + STAMP_MM

    def _key_plan(self, p: Part, area: Area, made: list[Any], out: _Drawn, x: float, y: float,
                  w: float, bottom: float | None) -> float | None:  # fmt: skip
        from .sheets import View

        plan = self.fill.keyplan
        if plan is None:
            return None
        h = p.height_mm or 45.0
        if bottom is not None:
            h = min(h, bottom - y)
            if h < _LEAST_KEY_PLAN_MM - COINCIDENT_MM:
                return None
        view = View(plan, (x + _PAD_MM, y, w - 2 * _PAD_MM, h), "NTS")
        items, _, _ = view.place("metric", {})
        at, _, _ = view.transform("metric")
        made += [Polygon(tuple(at.apply(*q) for q in ring), fill=KEY_SHADE, layer=_LAYER)
                 for ring in self.fill.key_rings]  # fmt: skip
        made += [replace(it, layer=_LAYER) if hasattr(it, "layer") else it for it in items]
        return y + h


def _called(area: Area) -> str:
    return f"The title block's area {area.label}" if area.label else "The title block"


def _linked(shapes: list[Any], link: str) -> list[Any]:
    """Shapes in a group that opens ``link``, named by the first text in it."""
    if not link or not shapes:
        return shapes
    said = next((s.text for s in shapes if isinstance(s, Text) and s.text), link)
    return [Group(tuple(shapes), title=said, meta=Meta(href=link))]
