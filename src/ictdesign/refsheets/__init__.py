"""Reference sheets: ICT topics explained on one page, drawn from the library's models and
data, for the docs and for sharing.

Each sheet is a function that returns a ``ReferenceSheet`` (``refsheets.layout``): a title,
its drawing, alt text, notes and the sources of every value on it. The same library version
always draws a sheet the same way, byte for byte, so a sheet can be pinned in a test and
regenerated when its data improves; nothing on it is typed by hand. ``page(fmt)`` lays it out
on a social image size or a paper size from ``FORMATS``.

>>> sorted(SHEETS)
['connector-field-guide', 'fiber-cables', 'mpo-polarity', 'poe-at-a-glance', 'rj45-pinouts']
>>> sheet("rj45-pinouts").formats
('wide', 'letter', 'a4')
"""

from collections.abc import Callable

from .connectors import connector_field_guide
from .data import DataSheetError, DataTable, Field
from .fiber_cables import fiber_cables
from .layout import (
    CREDIT,
    FORMATS,
    LICENSE,
    LICENSE_URL,
    YEAR,
    Format,
    Problem,
    ReferenceSheet,
    ReferenceSheetError,
    credit,
    format_of,
    notice,
)
from .poe import poe_at_a_glance
from .polarity import mpo_polarity
from .rj45 import rj45_pinouts

SHEETS: dict[str, Callable[[], ReferenceSheet]] = {
    "rj45-pinouts": rj45_pinouts,
    "connector-field-guide": connector_field_guide,
    "poe-at-a-glance": poe_at_a_glance,
    "mpo-polarity": mpo_polarity,
    "fiber-cables": fiber_cables,
}


def sheet(slug: str) -> ReferenceSheet:
    """The sheet named ``slug``, drawn from the library as it is now."""
    try:
        return SHEETS[slug]()
    except KeyError:
        raise ReferenceSheetError(f"No sheet {slug!r}; use one of {', '.join(SHEETS)}.") from None


__all__ = [
    "CREDIT", "LICENSE", "LICENSE_URL", "YEAR", "credit", "notice",
    "FORMATS", "Format", "Problem", "ReferenceSheet", "ReferenceSheetError", "format_of",
    "DataTable", "Field", "DataSheetError",
    "SHEETS", "sheet", "connector_field_guide", "poe_at_a_glance", "mpo_polarity", "fiber_cables",
    "rj45_pinouts",
]  # fmt: skip
