"""Schedules as CSV text that say which part each row is about.

Every ``schedule_csv`` of the library writes its rows with ``csv_text``, which puts an ``Id``
column first: the part's key from ``spaces.keys``, the same as its ``data-id`` on a drawing and
its ``ICT_Id`` in an IFC model. Read the other columns by name.

>>> print(csv_text(("Tag", "Kind"), [("SBB-1", "SBB busbar")], ["busbar:SBB-1"]), end="")
Id,Tag,Kind
busbar:SBB-1,SBB-1,SBB busbar
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence

__all__ = ["ID", "csv_text"]

ID = "Id"  # the first column's heading


def csv_text(header: Sequence[str], rows: Iterable[Sequence[object]], ids: Iterable[str]) -> str:
    """A schedule as CSV text, with the id of the part each row is about in the first column.

    Parameters
    ----------
    header
        The other columns' headings.
    rows
        The rows, with a value for each heading.
    ids
        Each row's part, by its key from ``spaces.keys``.

    Returns
    -------
    str
        CSV text, one line a row.

    Raises
    ------
    ValueError
        There are more rows than ids, or fewer.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow((ID, *header))
    writer.writerows((key, *row) for key, row in zip(ids, rows, strict=True))
    return buffer.getvalue()
