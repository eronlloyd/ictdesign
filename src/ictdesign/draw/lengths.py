"""Lengths on a sheet in another unit: a drawing's dimensions and a schedule's columns, made in
millimeters and shown in feet and inches, or the other way round.

A dimension (``shapes.Dim``) holds text, not a length, so ``dim_text`` changes only text it can
prove: a number that is the length the dimension is drawn at. ``1200``, ``1200 mm``,
``Pod: 12,000`` and ``3 × 600 = 1800`` change; a note such as ``18 m of cable`` on a diagram that
isn't to scale does not. ``SheetSet(units="ft-in")`` uses both for a whole set, and
``units="ft-in+mm"`` or ``"mm+ft-in"`` shows the two together, the first one first.

>>> from ictdesign.draw import Dim
>>> dim_text(Dim(0, 0, 1200, 0, "1200", 200), "ft-in")
'3\\'-11 1/4"'
>>> column_in_feet(["900", "2100"], "mm")
(['2\\'-11 7/16"', '6\\'-10 11/16"'], 'ft-in')
>>> dim_text(Dim(0, 0, 1200, 0, "1200", 200), "ft-in+mm")
'3\\'-11 1/4" (1200 mm)'
"""

import re

from ..precision import EPS
from ..units import MM_PER_IN, UnitError, length_mm, length_text, m_to_ft, mm_to_in, psf_to_pa
from .shapes import Dim

SHEET_UNITS = ("ft-in", "mm", "ft-in+mm", "mm+ft-in")  # what a sheet set shows lengths in

_NUM = r"\d[\d,]*(?:\.\d+)?"
_TOKEN = re.compile(rf"(?<![\w.,/])({_NUM})( ?mm\b)?(?![\w./]*\d)")
_REPEAT = re.compile(rf"(\d+) × ({_NUM}) = ({_NUM})(?: ?mm)?")
_CELL = re.compile(rf"{_NUM}(?: ?[×x–-] ?{_NUM})*")
_UNIT = re.compile(r"\d\s*(?:[a-zµ°%²]|['\"′″])", re.IGNORECASE)
_SECOND = re.compile(r"(.*\S)\s+(\([^()]*\)|\[[^\[\]]*\])")
_MEASURE = re.compile(rf"(?<![\w.,/×–-])({_NUM}) ?(kN/m²|mm|m²|m)(?![\w²³/·])")
_FEET = re.compile(r"\d\s*(?:ft\b|psf\b|'-?\d)")
_BLANK = ("", "-", "–", "—")


def _value(text: str) -> float:
    return float(text.replace(",", ""))


def _states(text: str, span_mm: float) -> bool:
    """Whether a number as written is ``span_mm``, to the decimals it is written to."""
    _, _, places = text.partition(".")
    return abs(_value(text) - span_mm) <= 0.5 * 10.0 ** -len(places) + EPS * max(span_mm, 1.0)


def unitless(text: str) -> bool:
    """Whether a dimension's text has a number and no unit after any of them.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    bool
        True for ``1200`` and ``3 × 600``, False for ``1200 mm``, ``3'-6"`` and ``varies``.

    >>> [unitless(t) for t in ("1200", "3 × 600", "1200 mm", "varies")]
    [True, True, False, False]
    """
    return any(c.isdigit() for c in text) and not _UNIT.search(text)


def dim_text(dim: Dim, units: str, drawn_in: str = "mm") -> str | None:
    """A dimension's text with its length in ``units``.

    Parameters
    ----------
    dim
        The dimension.
    units
        ``ft-in`` (to the nearest 1/16 in) or ``mm``; or both, ``ft-in+mm`` or ``mm+ft-in``,
        with the second in parentheses.
    drawn_in
        The drawing's own units, ``mm`` or ``in``.

    Returns
    -------
    str | None
        The text, or None when no number in it is known to be the length it is drawn at.

    >>> dim_text(Dim(0, 0, 1800, 0, "3 × 600 = 1800", 200), "ft-in")
    '3 × 1\\'-11 5/8" = 5\\'-10 7/8"'
    >>> dim_text(Dim(0, 0, 1066.8, 0, "3 ft 6 in", 200), "mm")
    '1066.8 mm'
    >>> dim_text(Dim(0, 0, 100, 0, "18 m of cable", 20), "ft-in") is None
    True
    >>> dim_text(Dim(0, 0, 1066.8, 0, "3 ft 6 in", 200), "mm+ft-in")
    '1067 mm (3\\'-6")'
    """
    if "+" in units:
        rows = dim_rows(dim, units, drawn_in)
        return rows and " ".join(rows)
    text, span_mm = dim.text.strip(), _span_mm(dim, drawn_in)
    try:
        stated_mm = length_mm(text)
    except UnitError:
        pass
    else:
        near = MM_PER_IN / 32 if not text.endswith("mm") else 0.5  # half of what each rounds to
        return length_text(span_mm, units) if abs(stated_mm - span_mm) <= near + EPS else None
    if drawn_in != "mm" or units == "mm":  # a bare number is already in mm
        return dim.text if units == "mm" and drawn_in == "mm" and _token(text, span_mm) else None
    m = _REPEAT.fullmatch(text)
    if m and _states(m[3], span_mm) and _states(m[3], int(m[1]) * _value(m[2])):
        return f"{m[1]} × {length_text(span_mm / int(m[1]), units)} = {length_text(span_mm, units)}"
    found = _token(text, span_mm)
    if found is None:
        return None
    return text[: found.start()] + length_text(span_mm, units) + text[found.end() :]


def dim_rows(dim: Dim, units: str, drawn_in: str = "mm") -> tuple[str, str] | None:
    """A dimension's text in both units, as two rows: the length in the first, then the other in
    parentheses. Millimeters keep the digits the dimension was drawn with; one drawn in feet or
    inches is given to the nearest mm, or 0.1 mm below 100 mm.

    Parameters
    ----------
    dim
        The dimension.
    units
        ``ft-in+mm`` or ``mm+ft-in``.
    drawn_in
        The drawing's own units, ``mm`` or ``in``.

    Returns
    -------
    tuple[str, str] | None
        The rows, or None when no number in it is known to be the length it is drawn at.

    >>> dim_rows(Dim(0, 0, 1800, 0, "3 × 600 = 1800", 200), "ft-in+mm")
    ('3 × 1\\'-11 5/8" = 5\\'-10 7/8"', '(3 × 600 = 1800 mm)')
    >>> dim_rows(Dim(0, 0, 12000, 0, "Pod: 12,000", 200), "mm+ft-in")
    ('Pod: 12,000 mm', '(39\\'-4 7/16")')
    """
    whole = dim_text(dim, "ft-in", drawn_in)
    if whole is None:
        return None
    text, span_mm = dim.text.strip(), _span_mm(dim, drawn_in)
    before = after = ""
    feet, metric = whole, f"{span_mm:.0f} mm" if span_mm >= 100 else f"{round(span_mm, 1):g} mm"
    if drawn_in == "mm":
        found = _token(text, span_mm)
        if found:
            before, after = text[: found.start()], text[found.end() :]
            feet, metric = length_text(span_mm, "ft-in"), f"{found[1]} mm"
        elif _REPEAT.fullmatch(text):
            metric = f"{text.removesuffix('mm').rstrip()} mm"
    first, second = (feet, metric) if units == "ft-in+mm" else (metric, feet)
    return f"{before}{first}{after}", f"({second})"


def text_in_units(text: str, units: str) -> str:
    """A text with the lengths, areas and floor loads it gives a unit for in ``units``. Meters
    given to the millimeter become feet and inches, other meters feet to the same decimals.

    Parameters
    ----------
    text
        The text.
    units
        One of ``SHEET_UNITS``; with both, the second follows in parentheses.

    Returns
    -------
    str
        The text: as it is when it gives none, or already gives feet.

    >>> text_in_units("Floor 200 m² · rated 7.2 kN/m² · ceiling 3000 mm", "ft-in")
    'Floor 2153 ft² · rated 150 psf · ceiling 9\\'-10 1/8"'
    >>> text_in_units("COLD AISLE · 1.829 m", "ft-in+mm")
    'COLD AISLE · 6\\'-0" (1.829 m)'
    >>> text_in_units("1310 nm over 10 m/s", "ft-in"), text_in_units("30 m²", "mm")
    ('1310 nm over 10 m/s', '30 m²')
    """
    if units == "mm" or _FEET.search(text):
        return text

    def one(m: re.Match) -> str:
        value, places, unit = _value(m[1]), len(m[1].partition(".")[2]), m[2]
        if unit == "mm" or (unit == "m" and places >= 3):
            new = _feet_inches(value * (1000 if unit == "m" else 1))
        elif unit == "kN/m²":
            new = f"{value * 1000 / psf_to_pa(1):.0f} psf"
        else:
            feet = m_to_ft(value) if unit == "m" else m_to_ft(m_to_ft(value))
            comma = "," if "," in m[1] else ""
            new = f"{feet:{comma}.{places}f} {unit.replace('m', 'ft')}"
        if "+" not in units:
            return new
        return f"{new} ({m[0]})" if units == "ft-in+mm" else f"{m[0]} ({new})"

    return _MEASURE.sub(one, text)


def both_units(text: str) -> tuple[str, str] | None:
    """A dimension's text cut before its second unit, when it gives one length twice: the second
    in parentheses or brackets and the same as the first to 1 %, as rounding leaves it.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    tuple[str, str] | None
        The two parts, or None for any other text.

    >>> both_units("3'-6\\" (1067 mm)")
    ('3\\'-6"', '(1067 mm)')
    >>> both_units("900 mm (typical)") is None, both_units("900 mm (24 in)") is None
    (True, True)
    """
    parts = second_part(text)
    if parts is None:
        return None
    try:
        first_mm, second_mm = length_mm(parts[0]), length_mm(parts[1][1:-1])
    except UnitError:
        return None
    return parts if abs(first_mm - second_mm) <= 0.01 * max(first_mm, second_mm) else None


def second_part(text: str) -> tuple[str, str] | None:
    """A text cut before the parentheses or brackets it ends with.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    tuple[str, str] | None
        The two parts, or None when it doesn't end with any.

    >>> second_part("900 (typical)"), second_part("900")
    (('900', '(typical)'), None)
    """
    m = _SECOND.fullmatch(text.strip())
    return (m[1], m[2]) if m else None


def _span_mm(dim: Dim, drawn_in: str) -> float:
    span = abs(dim.y2 - dim.y1 if dim.vertical else dim.x2 - dim.x1)
    return span * (MM_PER_IN if drawn_in == "in" else 1.0)


def _token(text: str, span_mm: float) -> re.Match | None:
    """The one number in a text, when it is the span; None when there are others."""
    found = list(_TOKEN.finditer(text))
    if len(found) != 1 or len(re.findall(r"\d[\d,.]*", text)) != 1:
        return None
    return found[0] if _states(found[0][1], span_mm) else None


def _feet_inches(value_mm: float) -> str:
    if 0 < value_mm < MM_PER_IN:
        return f'{mm_to_in(value_mm):.2f}"'
    return length_text(value_mm, "ft-in")


def column_in_feet(cells: list[str], unit: str) -> tuple[list[str], str] | None:
    """A schedule column's cells in feet and inches. Millimeters become feet and inches to the
    nearest 1/16, or hundredths of an inch below one inch (a cable's diameter); meters become
    feet and square meters square feet, to the decimals each cell has.

    Parameters
    ----------
    cells
        The column's cells.
    unit
        The unit they are in.

    Returns
    -------
    tuple[list[str], str] | None
        The cells and their new unit, or None to leave the column alone: another unit, or a cell
        that isn't blank, a number, a size (``600 × 1200``) or a range.

    >>> column_in_feet(["18.4", "600 × 1200", ""], "mm")
    (['0.72"', '1\\'-11 5/8" × 3\\'-11 1/4"', ''], 'ft-in')
    >>> column_in_feet(["30", "12.5"], "m"), column_in_feet(["12", "see note"], "m")
    ((['98', '41.0'], 'ft'), None)
    """
    if unit not in ("mm", "m", "m²"):
        return None
    if not all(c.strip() in _BLANK or _CELL.fullmatch(c.strip()) for c in cells):
        return None

    def one(m: re.Match) -> str:
        value, places = _value(m[0]), len(m[0].partition(".")[2])
        if unit == "mm":
            return _feet_inches(value)
        feet = m_to_ft(value) if unit == "m" else m_to_ft(m_to_ft(value))
        return f"{feet:,.{places}f}" if "," in m[0] else f"{feet:.{places}f}"

    new = [re.sub(_NUM, one, c) for c in cells]
    return new, {"mm": "ft-in", "m": "ft", "m²": "ft²"}[unit]
