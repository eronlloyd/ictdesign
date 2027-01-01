'''A project's equipment spreadsheet held against the catalog: every value that disagrees, is
missing or has no part, for a person to decide (#1041).

``read_equipment`` reads a CSV file or an Excel workbook (``.xlsx``). It finds the columns by their
headings and takes each unit from the heading or the cell. It never guesses a unit: a number
without one is reported and left out.

>>> sheet = read_equipment("""Model,Qty,Height (U),Weight (lb),Power (W)
... "Server, 2U",12,2,55,800
... "Patch panel, 24-port copper, 1U",4,1,,
... Storage shelf 60,2,4,210,1.2 kW
... """)
>>> [(item.name, item.quantity, item.values) for item in sheet.items][2]
('Storage shelf 60', 2, {'height_u': 4.0, 'weight_kg': 95.254, 'load_w': 1200.0})

``compare`` matches the rows to the catalog, by slug, part number or exact name, and lists what
differs. A value agrees when the catalog's rounds to what the sheet says, so 2.6 lb agrees with
1.2 kg:

>>> found = compare(sheet)
>>> for d in found.differences:
...     print(d)
Server, 2U: weight_kg is 24.948 in the sheet and 27 in the catalog (row 2)
Server, 2U: load_w is 800 in the sheet and 1400 in the catalog (row 2)
Patch panel, 24-port copper, 1U: weight_kg is missing in the sheet and 1.2 in the catalog (row 3)
Patch panel, 24-port copper, 1U: load_w is missing in both (row 3)
>>> [item.name for item in found.unmatched]
['Storage shelf 60']

Nothing is changed by itself. ``Comparison.to_csv`` writes the list with an empty ``decision``
column, ``read_decisions`` reads it back, and ``Comparison.decided`` gives the project's own version
of each part, with the sheet and its row in its ``source``:

>>> text = found.to_csv().replace("row 2,", "row 2,sheet").replace("row 4,", "row 4,add")
>>> parts = found.decided(read_decisions(text))
>>> parts["server-2u"].weight_kg, parts["storage-shelf-60"].u_height
(24.948, 4.0)
'''

from __future__ import annotations

import csv
import io
import math
import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from difflib import get_close_matches
from pathlib import Path
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError
from ..problems import Problem
from .netbox import slugify
from .rack_equipment import Equipment, equipment_items
from .racks import DeviceType, device_types

__all__ = ["FIELDS", "Comparison", "Difference", "EquipmentSheet", "SheetError", "SheetItem",
           "compare", "read_decisions", "read_equipment"]  # fmt: skip

Part = Equipment | DeviceType
FIELDS = ("height_u", "height_mm", "width_mm", "depth_mm", "weight_kg", "load_w")
"""What a sheet can say about a part, in the library's units."""
COLUMNS = ("part", "name", "field", "sheet", "catalog", "what", "rows", "decision")
_RU_MM = 44.45
_MAX_BYTES = 64 * 1024 * 1024  # a sheet unpacked: more than any equipment list
_MAX_COLUMNS = 16384  # what Excel allows

# What a heading may be called, without its unit.
_HEADINGS = {
    "name": ("name", "model", "description", "device", "device type", "equipment", "item",
             "product"),
    "part": ("part", "part number", "part no", "part #", "slug", "sku", "catalog number"),
    "quantity": ("quantity", "qty", "count"),
    "height": ("height", "u height", "rack units", "rack unit", "ru", "u", "size"),
    "width": ("width",),
    "depth": ("depth",),
    "weight": ("weight", "mass"),
    "load": ("power", "load", "power draw", "maximum draw", "max power", "maximum power",
             "power consumption", "watts", "kw"),
}  # fmt: skip
# Each unit: the measures it is for, the field it is read into and its factor.
_LENGTHS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "inch": 25.4, "inches": 25.4,
            '"': 25.4, "ft": 304.8}  # fmt: skip
_UNITS: dict[str, dict[str, tuple[str, float]]] = {
    **{m: {u: (f"{m}_mm", f) for u, f in _LENGTHS.items()} for m in ("height", "width", "depth")},
    "weight": {"kg": ("weight_kg", 1.0), "g": ("weight_kg", 0.001), "lb": ("weight_kg", 0.45359237),
               "lbs": ("weight_kg", 0.45359237)},
    "load": {"w": ("load_w", 1.0), "watt": ("load_w", 1.0), "watts": ("load_w", 1.0),
             "kw": ("load_w", 1000.0)},
}  # fmt: skip
_UNITS["height"] |= dict.fromkeys(("u", "ru", "rack units", "rack unit"), ("height_u", 1.0))
_EMPTY = ("", "-", "–", "—", "?", "n/a", "na", "tbd", "tbc", "unknown", "none")
_NUMBER = re.compile(r"^([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[+-]?\.\d+)\s*(.*)$")


class SheetError(ICTDesignError):
    """A spreadsheet or a list of decisions that can't be read."""


@dataclass(frozen=True, slots=True)
class SheetItem:
    """A row of the spreadsheet: its ``row`` number as the spreadsheet shows it, the ``name`` and
    ``part`` number it gives, the ``quantity``, and its ``values`` by field in the library's
    units. ``within`` is how far each may be off by the digits it was written with."""

    row: int
    name: str
    part: str = ""
    quantity: int = 1
    values: Mapping[str, float] = field(default_factory=dict)
    within: Mapping[str, float] = field(default_factory=dict)

    @property
    def label(self) -> str:
        """Its name, or its part number when it has none."""
        return self.name or self.part


@dataclass(frozen=True, slots=True)
class EquipmentSheet:
    """A spreadsheet read: its ``items``, the ``fields`` its columns give, the headings that were
    not read (``ignored``), and the ``problems`` of cells that could not be."""

    items: tuple[SheetItem, ...]
    fields: tuple[str, ...]
    ignored: tuple[str, ...] = ()
    problems: tuple[Problem, ...] = ()
    name: str = "spreadsheet"


@dataclass(frozen=True, slots=True)
class Difference:
    """One value of a part that the sheet and the catalog don't agree on. ``what`` is
    ``differs``, ``not in the catalog``, ``not in the sheet``, ``in neither`` or, when rows of the
    sheet give the same part two values, ``rows disagree``. ``rows`` are the sheet's, and the
    values are in the unit that ``field`` names."""

    slug: str
    name: str
    field: str
    sheet_value: float | None
    catalog_value: float | None
    what: str
    rows: tuple[int, ...]

    def __str__(self) -> str:
        where = f"(row{'s' if len(self.rows) > 1 else ''} {', '.join(map(str, self.rows))})"
        if self.what == "rows disagree":
            return f"{self.name}: {self.field} is not the same in every row of the sheet {where}"
        if self.what == "in neither":
            return f"{self.name}: {self.field} is missing in both {where}"
        a, b = ("missing" if v is None else f"{v:g}" if v < 1e5 else f"{v:.0f}"
                for v in (_shown(self.sheet_value), _shown(self.catalog_value)))  # fmt: skip
        return f"{self.name}: {self.field} is {a} in the sheet and {b} in the catalog {where}"


@dataclass(frozen=True, slots=True)
class Comparison:
    """A spreadsheet beside the catalog: the catalog's part of each row (``matched``, by row), the
    ``differences``, the rows of no part (``unmatched``) and the catalog names nearest to each
    (``suggestions``, by row)."""

    sheet: EquipmentSheet
    matched: Mapping[int, Part]
    differences: tuple[Difference, ...]
    unmatched: tuple[SheetItem, ...] = ()
    suggestions: Mapping[int, tuple[str, ...]] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        """How many of each catalog part the sheet asks for, by slug."""
        out: Counter[str] = Counter()
        for item in self.sheet.items:
            if part := self.matched.get(item.row):
                out[part.slug] += item.quantity
        return dict(out)

    def check(self) -> list[Problem]:
        """Everything a person has to look at, as problems: cells that could not be read
        (``cell``, ``unit``), rows of no part (``part``) and values that don't agree
        (``value``, a warning when one side only leaves it out)."""
        out = list(self.sheet.problems)
        for item in self.unmatched:
            near = self.suggestions.get(item.row, ())
            hint = f" The nearest: {'; '.join(near)}." if near else ""
            out.append(Problem("part", f"Row {item.row}: {item.label} is not in the "
                               f"catalog.{hint}", (item.row,), "warning"))  # fmt: skip
        out += [Problem("value", f"{d}.", d.rows,
                        "error" if d.what in ("differs", "rows disagree") else "warning")
                for d in self.differences]  # fmt: skip
        return out

    def to_csv(self) -> str:
        """The differences and the rows of no part as CSV, with an empty ``decision`` column for a
        person to fill in: ``sheet`` or ``catalog`` for a value, ``add`` for a new part. A text
        that a spreadsheet would run as a formula gets an apostrophe in front."""
        out = io.StringIO()
        write = csv.writer(out, lineterminator="\n").writerow
        write(COLUMNS)
        for d in self.differences:
            write([_safe(d.slug), _safe(d.name), d.field, _text(d.sheet_value),
                   _text(d.catalog_value), d.what, _rows(d.rows), ""])  # fmt: skip
        for item in self.unmatched:
            write([_safe(_own_slug(item)), _safe(item.label), "part", "", "", "not in the catalog",
                   _rows((item.row,)), ""])  # fmt: skip
        return out.getvalue()

    def undecided(self, decisions: Mapping[tuple[str, str], str]) -> list[str]:
        """What ``decisions`` says nothing about, as sentences; empty when all is decided."""
        left = [str(d) for d in self.differences if (d.slug, d.field) not in decisions
                and d.what != "in neither"]  # fmt: skip
        return left + [f"{i.label} is not in the catalog (row {i.row})" for i in self.unmatched
                       if (_own_slug(i), "part") not in decisions]  # fmt: skip

    def decided(self, decisions: Mapping[tuple[str, str], str]) -> dict[str, Part]:
        """The project's own version of every part that a decision changes or adds, by slug. The
        catalog's own parts stay as they are.

        Parameters
        ----------
        decisions
            ``sheet`` or ``catalog`` by part and field, or ``add`` by part and ``part``, as
            ``read_decisions`` gives them. What is left out keeps the catalog's value:
            ``undecided`` lists it.

        Returns
        -------
        dict[str, Equipment | DeviceType]
            The parts, to use in racks and to save with the project.

        Raises
        ------
        SheetError
            A decision is for something that isn't in this comparison, or can't be done: the sheet
            has no value or two, or its height is in rack units and the part needs millimeters.
        """
        known = {(d.slug, d.field): d for d in self.differences}
        new = {(_own_slug(i), "part"): i for i in self.unmatched}
        if strange := [k for k in decisions if k not in known and k not in new]:
            slug, name = strange[0]
            raise SheetError(f"There is no difference in {name} of {slug} to decide.")
        by_slug = {p.slug: p for p in self.matched.values()}
        out: dict[str, Part] = {}
        for (slug, name), choice in decisions.items():
            if (slug, name) in new:
                if choice != "add":
                    raise SheetError(f"{slug}: decide “add”, or leave it empty. To match it to a "
                                     "part of the catalog, give compare its name in "
                                     "aliases.")  # fmt: skip
                out[slug] = self._added(new[slug, name])
                continue
            if choice not in ("sheet", "catalog"):
                raise SheetError(f"{slug}, {name}: decide “sheet” or “catalog”, not “{choice}”.")
            if choice == "sheet":
                part = out.get(slug, by_slug[slug])
                out[slug] = self._taken(part, known[slug, name])
        return out

    def _taken(self, part: Part, d: Difference) -> Part:
        if d.sheet_value is None:
            raise SheetError(f"{d.name}: the sheet has no single {d.field} to take (rows "
                             f"{', '.join(map(str, d.rows))}).")  # fmt: skip
        source = f"{part.source} {d.field} from {self.sheet.name}, {_rows(d.rows)}.".strip()
        if isinstance(part, DeviceType):
            named = {"height_u": "u_height", "load_w": "maximum_draw"}.get(d.field, d.field)
        elif d.field == "height_u":
            raise SheetError(f"{d.name}: give its height in mm, not in rack units: the catalog "
                             "draws it at its size.")  # fmt: skip
        else:
            named = d.field
        return replace(part, **{named: d.sheet_value, "source": source})  # type: ignore[arg-type]

    def _added(self, item: SheetItem) -> DeviceType:
        v = item.values
        height = v.get("height_u")
        if height is None and "height_mm" in v:
            height = _units(v["height_mm"])
        if height is None:
            raise SheetError(f"{item.label} (row {item.row}) has no height: a new part needs one.")
        return DeviceType(item.label, height, depth_mm=v.get("depth_mm"),
                          weight_kg=v.get("weight_kg"), maximum_draw=v.get("load_w"),
                          part_number=item.part, slug=_own_slug(item),
                          source=f"{self.sheet.name}, row {item.row}")  # fmt: skip


def _shown(v: float | None) -> float | None:
    return None if v is None else round(v, 3)


def _text(v: float | None) -> str:
    return "" if v is None else f"{round(v, 3):.10g}"


def _rows(rows: Sequence[int]) -> str:
    return f"row{'s' if len(rows) > 1 else ''} {' '.join(map(str, rows))}"


def _safe(text: str) -> str:
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _own_slug(item: SheetItem) -> str:
    return slugify(item.part or item.name)


def _units(height_mm: float) -> float:
    return float(math.ceil(round(height_mm / _RU_MM, 6)))


# --- reading --------------------------------------------------------------------------------


def read_equipment(source: str | bytes | Path, *, headings: Mapping[str, str] | None = None,
                   sheet: str = "", name: str = "") -> EquipmentSheet:  # fmt: skip
    """Read an equipment list from a spreadsheet.

    The first row with a heading for the name or part number is the heading row. A cell with no
    value (empty, ``TBD``, ``n/a``, a dash) is missing. Cells that can't be read are left out and
    named in ``problems``.

    Parameters
    ----------
    source
        A path to a ``.csv`` or ``.xlsx`` file, the text of a CSV file, or the bytes of either.
    headings
        Your own headings, when they aren't recognized: the heading as written, and what it is,
        with its unit when that isn't in the cells: ``{"Mass loaded": "weight (kg)"}``.
    sheet
        The worksheet of a workbook; its first when left out.
    name
        What to call the file in sources and messages; the path's name by default.

    Returns
    -------
    EquipmentSheet
        The rows with a name or part number.

    Raises
    ------
    SheetError
        The file is no CSV or workbook, has no such worksheet, or no heading for a name.
    """
    if isinstance(source, Path):
        name = name or source.name
        source = source.read_bytes()
    if isinstance(source, bytes) and source[:4] != b"PK\x03\x04":
        try:
            source = source.decode("utf-8")
        except UnicodeDecodeError as e:
            raise SheetError("The file is no workbook, and no CSV in UTF-8.") from e
    comma = False
    if isinstance(source, bytes):
        table = list(_workbook_rows(source, sheet))
    else:
        source = source.lstrip("\ufeff")
        comma = _separator(source) == ";"  # where a comma is the decimal mark
        table = list(_csv_rows(source))
    own = {_plain(k): v for k, v in (headings or {}).items()}
    after = 0
    for _, cells in table:
        after += 1
        columns = [_column(own.get(_plain(c), c)) for c in cells]
        if any(c and c[0] in ("name", "part") for c in columns):
            break
    else:
        raise SheetError("No column is headed Name, Model or Part number: say which one is, in "
                         "headings.")  # fmt: skip
    kinds = [c[0] for c in columns if c]
    if twice := [k for k, n in Counter(kinds).items() if n > 1]:
        raise SheetError(f"Two columns give the {twice[0]}: name the other something else, in "
                         "headings.")  # fmt: skip
    items, problems = [], []
    seen: dict[str, None] = {}
    for number, row in table[after:]:
        item, wrong = _item(number, row, columns, comma)
        problems += wrong
        if item:
            items.append(item)
            seen |= dict.fromkeys(item.values)
    given = [f for c in columns if c and c[0] in _UNITS
             for f in ([_UNITS[c[0]][c[1]][0]] if c[1] else
                       [f for f in seen if f.startswith(c[0])])]  # fmt: skip
    return EquipmentSheet(tuple(items), tuple(dict.fromkeys([*given, *seen])),
                          tuple(h.strip() for h, c in zip(cells, columns, strict=True)
                                if h.strip() and not c),
                          tuple(problems), name or "spreadsheet")  # fmt: skip


def _plain(text: str) -> str:
    return " ".join(text.replace("_", " ").casefold().split())


def _column(heading: str) -> tuple[str, str] | None:
    """What a heading stands for and the unit it gives, "" for none; None when it is unknown."""
    text = _plain(heading)
    unit = ""
    if m := re.fullmatch(r"(.*?)\s*[(\[](.+?)[)\]]", text):
        text, unit = m[1], m[2].strip().rstrip(".")
    elif (words := text.rsplit(" ", 1))[-1] in {u for v in _UNITS.values() for u in v} and len(
        words
    ) == 2:
        text, unit = (text, "") if any(text in names for names in _HEADINGS.values()) else words
    for kind, names in _HEADINGS.items():
        if text in names:
            units = _UNITS.get(kind, {})
            if not unit and text in units:  # a column headed U, kW or Watts
                unit = text
            if kind == "height" and not unit and text == "u height":
                unit = "u"
            return (kind, unit) if not unit or unit in units else None
    return None


def _item(number: int, row: Sequence[str], columns: Sequence[tuple[str, str] | None],
          comma: bool) -> tuple[SheetItem | None, list[Problem]]:  # fmt: skip
    text = {"name": "", "part": ""}
    values: dict[str, float] = {}
    within: dict[str, float] = {}
    wrong: list[Problem] = []
    quantity = 1
    for cell, column in zip(row, columns, strict=False):
        if column is None:
            continue
        kind, unit = column
        cell = cell.strip()
        if kind in text:
            text[kind] = " ".join(cell.split())
            continue
        if cell.casefold() in _EMPTY:
            if kind == "quantity":
                wrong.append(Problem("cell", f"Row {number}: no quantity, so it counts as 1.",
                                     (number,), "warning"))  # fmt: skip
            continue
        if comma and "." not in cell:
            cell = cell.replace(",", ".")
        m = _NUMBER.match(cell)
        if not m:
            wrong.append(Problem("cell", f"Row {number}: {kind} “{cell}” is no number.", (number,)))
            continue
        digits, said = m[1].replace(",", ""), _plain(m[2]).rstrip(".")
        if kind == "quantity":
            count = float(digits)
            if count != int(count) or count < 0 or said not in ("", "ea", "each"):
                wrong.append(Problem("cell", f"Row {number}: quantity “{cell}” is no count.",
                                     (number,)))  # fmt: skip
            else:
                quantity = int(count)
            continue
        units = _UNITS[kind]
        if said and said not in units:
            wrong.append(Problem("unit", f"Row {number}: {kind} “{cell}” is in no unit known "
                                 f"here: use {', '.join(units)}.", (number,)))  # fmt: skip
            continue
        if not (said or unit):
            wrong.append(Problem("unit", f"Row {number}: {kind} “{cell}” has no unit: put it in "
                                 "the heading or the cell.", (number,)))  # fmt: skip
            continue
        name, factor = units[said or unit]
        value = float(digits) * factor
        if value < 0 or (value == 0 and kind != "load" and name != "height_u"):
            wrong.append(Problem("cell", f"Row {number}: {kind} “{cell}” must be over 0.",
                                 (number,)))  # fmt: skip
            continue
        values[name] = round(value, 3)
        places = len(digits.partition(".")[2])
        within[name] = 0.5 * 10**-places * factor
    if not (text["name"] or text["part"]):
        return None, []  # a blank row, a total or a note
    return SheetItem(number, text["name"], text["part"], quantity, values, within), wrong


def _separator(text: str) -> str:
    """What is between the cells: a comma, semicolon or tab, whichever the first line has most."""
    first = text.partition("\n")[0]
    return max(",;\t", key=first.count)


def _csv_rows(text: str) -> Iterator[tuple[int, list[str]]]:
    """Each row with its number as a spreadsheet counts them."""
    try:
        yield from enumerate(csv.reader(io.StringIO(text), delimiter=_separator(text)), 1)
    except csv.Error as e:
        raise SheetError(f"The CSV can't be read: {e}.") from e


_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_PACKAGE = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _workbook_rows(data: bytes, sheet: str) -> Iterator[tuple[int, list[str]]]:
    """The rows of a worksheet, as Office Open XML (ECMA-376) stores them."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > _MAX_BYTES:
                raise SheetError("The workbook is too large: more than 64 MB unpacked.")
            sheets = {s.get("name", ""): s.get(_LINK, "")
                      for s in _xml(z, "xl/workbook.xml").iter(f"{_MAIN}sheet")}  # fmt: skip
            if not sheets:
                raise SheetError("The workbook has no worksheet.")
            if sheet and sheet not in sheets:
                raise SheetError(f"No worksheet “{sheet}”: it has {', '.join(sheets)}.")
            links = _xml(z, "xl/_rels/workbook.xml.rels").iter(f"{_PACKAGE}Relationship")
            files = {k.get("Id"): k.get("Target", "") for k in links}
            target = files.get(sheets[sheet or next(iter(sheets))], "")
            path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                shared = ["".join(t.text or "" for t in _runs(s))
                          for s in _xml(z, "xl/sharedStrings.xml").iter(f"{_MAIN}si")]  # fmt: skip
            found = _xml(z, path)
    except (zipfile.BadZipFile, zlib.error, ET.ParseError, KeyError, OSError, EOFError,
            NotImplementedError, RuntimeError) as e:  # fmt: skip
        raise SheetError("The workbook can't be read: save it as .xlsx or .csv again.") from e
    try:
        rows = [(int(row.get("r", n)), _cells(row, shared))
                for n, row in enumerate(found.iter(f"{_MAIN}row"), 1)]  # fmt: skip
    except (ValueError, IndexError) as e:
        raise SheetError("The worksheet has a cell that can't be read: save it again.") from e
    yield from rows


def _xml(z: zipfile.ZipFile, path: str) -> ET.Element:
    data = z.read(path)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:  # never in a workbook; entities can explode
        raise SheetError("The workbook holds a document type, which no workbook has.")
    return ET.fromstring(data)


def _runs(s: ET.Element) -> Iterator[ET.Element]:
    """The text of a string, without the reading aids (rPh) of Japanese text."""
    for child in s:
        if child.tag == f"{_MAIN}t":
            yield child
        elif child.tag == f"{_MAIN}r":
            yield from child.iter(f"{_MAIN}t")


def _cells(row: ET.Element, shared: Sequence[str]) -> list[str]:
    out: list[str] = []
    for c in row.iter(f"{_MAIN}c"):
        letters = re.match(r"[A-Z]+", c.get("r", ""))
        at = len(out)
        if letters:
            at = 0
            for ch in letters[0]:
                at = at * 26 + ord(ch) - 64
            at -= 1
        if at >= _MAX_COLUMNS:
            raise SheetError("The worksheet has a cell past the last column Excel allows.")
        out += [""] * (at + 1 - len(out))
        kind, v = c.get("t", "n"), c.find(f"{_MAIN}v")
        text = v.text or "" if v is not None else ""
        if kind == "s" and text:
            text = shared[int(text)]
        elif kind == "inlineStr" and (inline := c.find(f"{_MAIN}is")) is not None:
            text = "".join(t.text or "" for t in _runs(inline))
        elif kind == "n" and text:  # 20.7 is stored as 20.699999999999999
            text = f"{float(text):.12g}"
            text = f"{float(text):f}".rstrip("0").rstrip(".") if "e" in text else text
        out[at] = text
    return out


# --- comparing ------------------------------------------------------------------------------


def _key(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _value(part: Part, name: str) -> float | None:
    """The catalog's value of a field, as the sheet would give it."""
    if isinstance(part, DeviceType):
        held = {"height_u": part.u_height, "height_mm": part.u_height, "depth_mm": part.depth_mm,
                "weight_kg": part.weight_kg, "load_w": part.maximum_draw}  # fmt: skip
        return held.get(name)
    if name == "height_u":
        return None if part.height_mm is None else _units(part.height_mm)
    found: float | None = getattr(part, name)
    return found


def _agrees(item: SheetItem, name: str, have: float) -> bool:
    return abs(item.values[name] - have) <= item.within.get(name, 0.0) + 0.0015


def compare(sheet: EquipmentSheet, catalog: Iterable[Part] | None = None, *,
            aliases: Mapping[str, str] | None = None,
            design: Mapping[str, int] | None = None) -> Comparison:  # fmt: skip
    """Hold a spreadsheet against the catalog.

    Parameters
    ----------
    sheet
        What ``read_equipment`` read.
    catalog
        The parts to compare with. By default ``rack_equipment.equipment_items`` and
        ``racks.device_types``.
    aliases
        The catalog slug of a name or part number the sheet uses: ``{"Dell R750": "server-2u"}``.
    design
        How many of each part a design has, by slug, to compare with the sheet's quantities, in
        field ``quantity``.

    Returns
    -------
    Comparison
        The matches, the differences and the rows of no part.

    Raises
    ------
    SheetError
        An alias names a slug that isn't in the catalog.
    """
    if catalog is None:
        catalog = (*equipment_items().values(), *device_types().values())
    parts: list[Part] = list(catalog)
    by_slug = {p.slug: p for p in parts}
    named: dict[str, dict[str, Part]] = {}
    for p in parts:
        for text in (p.slug, p.name if isinstance(p, Equipment) else p.model,
                     "" if isinstance(p, Equipment) else p.part_number):  # fmt: skip
            if text:
                named.setdefault(_key(text), {})[p.slug] = p
    for alias, slug in (aliases or {}).items():
        if slug not in by_slug:
            raise SheetError(f"“{alias}” stands for “{slug}”, which is not in the catalog.")
        named[_key(alias)] = {slug: by_slug[slug]}

    matched: dict[int, Part] = {}
    unmatched, near = [], {}
    labels = {(p.name if isinstance(p, Equipment) else p.model): p.slug for p in parts}
    for item in sheet.items:
        hits = [named.get(_key(t), {}) for t in (item.part, item.name) if t]
        one = next((h for h in hits if len(h) == 1), None)
        if one:
            matched[item.row] = next(iter(one.values()))
            continue
        unmatched.append(item)
        several = next((h for h in hits if h), {})
        close = get_close_matches(item.label, labels, 3, 0.5)
        near[item.row] = tuple(several) or tuple(f"{n} ({labels[n]})" for n in close)

    groups: dict[str, list[SheetItem]] = {}
    for item in sheet.items:
        if item.row in matched:
            groups.setdefault(matched[item.row].slug, []).append(item)
    found: list[Difference] = []
    for slug, items in groups.items():
        for name in sheet.fields:
            d = _difference(by_slug[slug], name, items)
            if d:
                found.append(d)
    if design is not None:
        found += _quantities(by_slug, groups, design)
    return Comparison(sheet, matched, tuple(found), tuple(unmatched), near)


def _label(part: Part) -> str:
    return part.name if isinstance(part, Equipment) else part.model


def _difference(part: Part, name: str, items: Sequence[SheetItem]) -> Difference | None:
    if isinstance(part, DeviceType) and name == "width_mm":
        return None  # a device type is as wide as its rack's rails
    have = _value(part, name)
    if isinstance(part, DeviceType) and name == "height_mm":
        # A device type has whole or half units: compare what the height takes up.
        name = "height_u"
        items = [replace(i, values={**i.values, name: _units(i.values["height_mm"])})
                 if "height_mm" in i.values else i for i in items]  # fmt: skip
    given = [i for i in items if name in i.values]
    rows = tuple(i.row for i in (given or items))

    def made(what: str, value: float | None) -> Difference:
        return Difference(part.slug, _label(part), name, value, have, what, rows)

    if not given:
        return made("in neither" if have is None else "not in the sheet", None)
    first = given[0]
    if any(abs(i.values[name] - first.values[name])
           > max(i.within.get(name, 0), first.within.get(name, 0)) for i in given):  # fmt: skip
        return made("rows disagree", None)
    if have is None:
        return made("not in the catalog", first.values[name])
    if all(_agrees(i, name, have) for i in given):
        return None
    return made("differs", first.values[name])


def _quantities(by_slug: Mapping[str, Part], groups: Mapping[str, Sequence[SheetItem]],
                design: Mapping[str, int]) -> list[Difference]:  # fmt: skip
    out = []
    for slug in dict.fromkeys([*groups, *design]):
        asked, has = sum(i.quantity for i in groups.get(slug, ())), design.get(slug, 0)
        if asked != has:
            name = _label(by_slug[slug]) if slug in by_slug else slug
            out.append(Difference(slug, name, "quantity", asked, has, "differs",
                                  tuple(i.row for i in groups.get(slug, ()))))  # fmt: skip
    return out


def read_decisions(text: str) -> dict[tuple[str, str], str]:
    """The decisions a person wrote in the file that ``Comparison.to_csv`` made.

    Parameters
    ----------
    text
        The file's text.

    Returns
    -------
    dict[tuple[str, str], str]
        ``sheet``, ``catalog`` or ``add`` by part and field. Empty ones are left out.

    Raises
    ------
    SheetError
        A column is missing, or a decision is another word.
    """
    table = [row for _, row in _csv_rows(text.lstrip("\ufeff")) if any(c.strip() for c in row)]
    head = [c.strip() for c in table[0]] if table else []
    if missing := [c for c in ("part", "field", "decision") if c not in head]:
        raise SheetError(f"The decisions have no column {', '.join(missing)}.")
    out: dict[tuple[str, str], str] = {}
    for row in table[1:]:
        cell = dict(zip(head, (c.strip() for c in row), strict=False))
        choice = cell.get("decision", "").casefold()
        if not choice:
            continue
        if choice not in ("sheet", "catalog", "add"):
            raise SheetError(f"{cell['part']}, {cell['field']}: decide sheet, catalog or add, not "
                             f"“{choice}”.")  # fmt: skip
        out[cell["part"].removeprefix("'"), cell["field"]] = choice
    return out
