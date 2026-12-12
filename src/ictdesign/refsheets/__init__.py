"""Reference sheets: ICT topics explained on one page, drawn from the library's models and
data, for the docs and for sharing.

Each sheet is a function that returns a ``ReferenceSheet`` (``refsheets.layout``): a title,
its drawing, alt text, notes and the sources of every value on it. The same library version
always draws a sheet the same way, byte for byte, so a sheet can be pinned in a test and
regenerated when its data improves; nothing on it is typed by hand. ``page(fmt)`` lays it out
on a social image size or a paper size from ``FORMATS``.

>>> sorted(SHEETS)
['rj45-pinouts']
>>> sheet("rj45-pinouts").formats
('wide', 'letter', 'a4')
"""

from collections.abc import Callable

from .layout import FORMATS, Format, Problem, ReferenceSheet, ReferenceSheetError, format_of
from .rj45 import rj45_pinouts

SHEETS: dict[str, Callable[[], ReferenceSheet]] = {
    "rj45-pinouts": rj45_pinouts,
}


def sheet(slug: str) -> ReferenceSheet:
    """The sheet named ``slug``, drawn from the library as it is now."""
    try:
        return SHEETS[slug]()
    except KeyError:
        raise ReferenceSheetError(f"No sheet {slug!r}; use one of {', '.join(SHEETS)}.") from None


__all__ = [
    "FORMATS", "Format", "Problem", "ReferenceSheet", "ReferenceSheetError", "format_of",
    "SHEETS", "sheet", "rj45_pinouts",
]  # fmt: skip
