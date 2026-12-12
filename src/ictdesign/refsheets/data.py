"""The data behind a reference sheet: a table of the items it shows (each pin, plug, class,
method or cable), each row with a stable id and the source of its values, so the same facts can
be referred to, linked and reused without the drawing.

A ``DataTable`` holds named, typed ``Field``\\ s (a unit in each quantity's name, as everywhere
in the library) and a row per item. ``ReferenceSheet.data`` carries a sheet's tables;
``ReferenceSheet.data_json`` and ``data_csv`` write them, and ``ReferenceSheet.item_sheet``
draws a one-page data sheet for one item. An item's path, ``<sheet>/<item>``, never changes
while the item is on the sheet, so a post or a page can link to it.

>>> t = DataTable("classes", "Power classes", "name",
...               (Field("name", "Class"), Field("pd_w", "Power at the device", "W")),
...               ({"id": "class-4", "name": "Class 4", "pd_w": 25.5, "source": "IEEE 802.3"},))
>>> t.ids()
['class-4']
>>> print(t.csv().decode(), end="")
id,name,pd_w,source
class-4,Class 4,25.5,IEEE 802.3
>>> t.text(t.rows[0], t.fields[1])
'25.5 W'
"""

import csv
import io
import re
from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import ICTDesignError

Value = str | int | float | bool | None
Row = Mapping[str, Value]  # an item: its id, its values and its source
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class DataSheetError(ICTDesignError, ValueError):
    """A sheet's data that can't be published as given."""


@dataclass(frozen=True, slots=True)
class Field:
    """A column of a data table: its ``name`` (with the unit in it, ``od_mm``), the ``label``
    a reader sees, and the ``unit`` printed after a value."""

    name: str
    label: str
    unit: str = ""


@dataclass(frozen=True, slots=True)
class DataTable:
    """The items of one kind on a sheet. Every row has an ``id`` (lowercase words joined by
    hyphens, unique on the sheet), a value or ``None`` for each field it has, and its
    ``source``; ``name_field`` names the field that titles an item."""

    name: str
    title: str
    name_field: str
    fields: tuple[Field, ...]
    rows: tuple[Row, ...]

    def __post_init__(self):
        names = [f.name for f in self.fields]
        if self.name_field not in names:
            raise DataSheetError(f"Table {self.name!r} has no field {self.name_field!r}.")
        known = {"id", "source", *names}
        for row in self.rows:
            rid = row.get("id")
            if not isinstance(rid, str) or not ID.fullmatch(rid):
                raise DataSheetError(f"Table {self.name!r}: {rid!r} is not an item id.")
            if not row.get("source"):
                raise DataSheetError(f"Table {self.name!r}: item {rid!r} has no source.")
            extra = set(row) - known
            if extra:
                raise DataSheetError(f"Table {self.name!r}: item {rid!r} has no field "
                                     f"{', '.join(sorted(extra))}.")  # fmt: skip
        ids = self.ids()
        if len(set(ids)) != len(ids):
            raise DataSheetError(f"Table {self.name!r} repeats an item id.")

    def ids(self) -> list[str]:
        """The items' ids, in the table's order."""
        return [str(r["id"]) for r in self.rows]

    def text(self, row: Row, f: Field) -> str:
        """A value as a reader sees it: a number with its unit, yes or no, or blank."""
        v = row.get(f.name)
        if v is None:
            return ""
        if isinstance(v, bool):
            return "Yes" if v else "No"
        if isinstance(v, float):
            v = f"{v:g}"
        return f"{v} {f.unit}" if f.unit else str(v)

    def csv(self) -> bytes:
        """The table as CSV: a header of field names, then a row per item with its id first
        and its source last; numbers as Python writes them, booleans as true or false."""
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["id", *(f.name for f in self.fields), "source"])
        for row in self.rows:
            cells = [row.get(k) for k in ("id", *(f.name for f in self.fields), "source")]
            w.writerow(["" if v is None else str(v).lower() if isinstance(v, bool) else v
                        for v in cells])  # fmt: skip
        return out.getvalue().encode()

    def as_dict(self, sheet: str) -> dict:
        """The table for JSON: its fields, and its items each with its ``path``."""
        return {
            "name": self.name,
            "title": self.title,
            "fields": [{"name": f.name, "label": f.label, "unit": f.unit} for f in self.fields],
            "items": [{"id": r["id"], "path": f"{sheet}/{r['id']}",
                       **{f.name: r[f.name] for f in self.fields if f.name in r},
                       "source": r["source"]} for r in self.rows],
        }  # fmt: skip
