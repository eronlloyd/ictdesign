"""Which design an output was made from: the design's id in every kind of output.

A label file, a schedule, a NetBox import and a drawing made on different days look alike.
``stamped(output, design)`` writes the design's id in one of them, as ``ict-3f9a-12cd-88e0``
(``draw.stamp.DesignStamp.label``), and ``designs_of(output)`` reads it back, so two outputs with
the same id came from the same design. Any change to the design gives another id, so make the
outputs of one issue from one saved design.

| Output | Where the id goes |
|---|---|
| CSV text, from a ``schedule_csv`` or ``label_csv`` | The last column, ``Design`` |
| NetBox objects, from a ``to_netbox`` | Custom field ``design_id`` of each part, by ``part_id`` |
| A ``draw.Drawing`` | The metadata of its SVG (``dc:identifier``) and the keywords of its PDF |

A sheet set does it by itself when it has a ``stamp``, and prints the id in its title blocks too.

>>> from ictdesign.design import Design
>>> text = stamped("Id,Tag\\noutlet:101A,101A\\n", Design("Level 1"))
>>> text.splitlines()[0], designs_of(text) == designs_of(stamped("Id\\n1\\n", Design("Level 1")))
('Id,Tag,Design', True)
"""

from __future__ import annotations

import copy
import csv
import io
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .draw.drawing import Drawing
from .draw.stamp import DesignStamp, StampError, read_stamps
from .netbox import with_ids

__all__ = ["COLUMN", "DESIGN_ID", "designs_of", "stamped"]

COLUMN = "Design"  # the last column of a stamped CSV
DESIGN_ID = "design_id"  # the custom field of a stamped NetBox object
_SAYS = "The id of the design this was made from, as printed on its sheets"


def _label(design: Any) -> str:
    return (design if isinstance(design, DesignStamp) else DesignStamp.of(design)).label


def stamped[T: (str, Drawing, dict[str, Any])](output: T, design: Any) -> T:
    """A copy of an output that says which design it was made from.

    Parameters
    ----------
    output
        CSV text with a heading row, the NetBox objects of a ``to_netbox``, or a drawing. An id it
        has already is replaced.
    design
        The design: a model ``ictdesign.serialize`` writes, a list of them, or its ``DesignStamp``.

    Returns
    -------
    str, dict or Drawing
        The output with the design's id. NetBox objects also get their parts' ids
        (``netbox.with_ids``).

    Raises
    ------
    StampError
        The CSV text has no heading row, or the output is of another kind.

    Examples
    --------
    >>> from ictdesign.design import Design
    >>> made = stamped({"racks": [{"name": "A"}]}, Design("Level 1"))
    >>> sorted(made["racks"][0]["custom_fields"]), [f["name"] for f in made["custom_fields"]]
    (['design_id', 'part_id'], ['design_id', 'part_id'])
    """
    label = _label(design)
    if isinstance(output, str):
        return _csv(output, label)
    if isinstance(output, Drawing):
        out = copy.copy(output)
        out.about = {**output.about, "identifier": label}
        return out
    if isinstance(output, Mapping):
        return _netbox(output, label)
    raise StampError(f"Stamp CSV text, NetBox objects or a drawing, not {type(output).__name__}.")


def _csv(text: str, label: str) -> str:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or not rows[0] or text.lstrip().startswith("<"):
        raise StampError("This is not CSV text with a heading row.")
    if rows[0][-1] == COLUMN:
        rows = [row[:-1] for row in rows]
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([*rows[0], COLUMN])
    w.writerows([*row, label] for row in rows[1:] if row)
    return out.getvalue()


def _netbox(data: Mapping[str, Any], label: str) -> dict[str, Any]:
    out = with_ids(data)
    defined = [f for f in out.pop("custom_fields", []) if f["name"] != DESIGN_ID]
    for rows in out.values():
        for x in rows:
            if (x.get("custom_fields") or {}).get("part_id"):
                x["custom_fields"] = {**x["custom_fields"], DESIGN_ID: label}
    field = next((f for f in defined if f["name"] == "part_id"), None)
    if field is not None:
        defined.insert(0, {**field, "name": DESIGN_ID, "label": "Design", "description": _SAYS})
    return {**({"custom_fields": defined} if defined else {}), **out}


def designs_of(output: str | bytes | Path | Mapping[str, Any] | Drawing) -> list[str]:
    """The ids of the designs an output says it was made from, as printed.

    Parameters
    ----------
    output
        CSV text, NetBox objects, a drawing, or a file: the path or bytes of a CSV, SVG or PDF,
        or a scan of a stamped sheet.

    Returns
    -------
    list[str]
        Each id once. None when the output was not stamped, and several when it was put together
        from several.

    Examples
    --------
    >>> designs_of("Id,Tag\\noutlet:101A,101A\\n")
    []
    """
    if isinstance(output, Drawing):
        return [output.about["identifier"]] if output.about.get("identifier") else []
    if isinstance(output, Mapping):
        rows = (x for kind, made in output.items() if kind != "custom_fields" for x in made)
        found = ((x.get("custom_fields") or {}).get(DESIGN_ID) for x in rows)
        return list(dict.fromkeys(f for f in found if f))
    if isinstance(output, str) and "\n" not in output and not output.lstrip().startswith("<"):
        output = Path(output)
    if isinstance(output, Path) and output.suffix.lower() == ".csv":
        output = output.read_text(encoding="utf-8")
    if isinstance(output, str) and not output.lstrip().startswith("<"):
        lines = list(csv.reader(io.StringIO(output)))
        if not lines or not lines[0] or lines[0][-1] != COLUMN:
            return []
        return list(dict.fromkeys(line[-1] for line in lines[1:] if line and line[-1]))
    return list(dict.fromkeys(DesignStamp(s.id).label for s in read_stamps(output)))
