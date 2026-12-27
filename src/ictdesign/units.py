r"""Units: the library works in metric (mm, mm², m, kg/m, N); imperial is a translation layer.

Measured values are soft conversions with exact factors, rounded only for display.
Designations (trade sizes, bar sizes) are hard conversions, looked up in each module's tables.

A length can be typed in any unit: ``length_mm`` and ``length_m`` read one as people write it, so
no call needs an imperial twin, and ``length_text`` writes one for people to read. A number with
no unit is an error, since nothing says which unit it is in.

>>> length_mm("3' 6\""), length_mm("3 ft 6 in"), length_mm("900 mm"), length_m("150 ft")
(1066.8, 1066.8, 900.0, 45.72)
>>> length_text(1066.8), length_text(1066.8, "mm")
('3\'-6"', '1066.8 mm')
"""

import re
from fractions import Fraction

from .errors import ICTDesignError
from .precision import COINCIDENT_MM, fmt

MM_PER_IN = 25.4
M_PER_FT = 0.3048
KG_PER_LB = 0.45359237
STANDARD_GRAVITY = 9.80665  # m/s²
N_PER_LBF = KG_PER_LB * STANDARD_GRAVITY  # 4.4482216152605
KG_PER_M_PER_LB_PER_FT = KG_PER_LB / M_PER_FT
M3_PER_YD3 = (3 * M_PER_FT) ** 3
L_PER_US_GAL = 3.785411784

# A length as written: its unit's millimeters, exactly, and the words and marks for it.
_MM = {"mm": Fraction(1), "cm": Fraction(10), "m": Fraction(1000), "km": Fraction(1_000_000),
       "in": Fraction("25.4"), "ft": Fraction("304.8"), "yd": Fraction("914.4"),
       "mi": Fraction(1_609_344)}  # fmt: skip
_WORDS = {
    "mm": "mm|millimeters?", "cm": "cm|centimeters?", "m": "m|meters?", "km": "km|kilometers?",
    "yd": r"yd\.?|yards?", "mi": r"mi\.?|miles?",
}  # fmt: skip
_FT = r"(?:ft\.?|feet|foot|['′’])"
_IN = r"(?:in\.?|inch|inches|[\"″”])"
_NUMBER = r"(?:\d+[ -]\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+)"
_FEET_INCHES = re.compile(rf"(?:({_NUMBER})\s*{_FT}[ -]*)?(?:({_NUMBER})\s*{_IN})?")
_ONE_UNIT = re.compile(
    rf"({_NUMBER})\s*(?:" + "|".join(f"(?P<{u}>{w})" for u, w in _WORDS.items()) + ")"
)
LENGTH_TEXT_UNITS = ("ft-in", "mm")  # what length_text writes a length in


class UnitError(ICTDesignError):
    """A length that doesn't read, or a unit a length isn't written in."""


def _fraction(text: str) -> Fraction:
    try:
        return sum((Fraction(part) for part in re.split(r"[ -]", text)), Fraction(0))
    except ZeroDivisionError:
        raise UnitError(f"“{text}” divides by zero.") from None


def _read(text: str) -> tuple[Fraction, str]:
    """A length's number and the unit it is written in, exactly."""
    t = " ".join(text.split()).lower()
    if m := _ONE_UNIT.fullmatch(t):
        return _fraction(m[1]), next(u for u in _WORDS if m[u])
    m = _FEET_INCHES.fullmatch(t)
    if m and m[1] and m[2]:
        inches = _fraction(m[1]) * 12 + _fraction(m[2])
        feet = inches / 12
        return (feet, "ft") if (feet * 100).denominator == 1 else (inches, "in")
    if m and (m[1] or m[2]):
        return _fraction(m[1] or m[2]), "ft" if m[1] else "in"
    raise UnitError(f"“{text}” is not a length. Write a number and a unit: "
                    "3' 6\", 36 in or 1 m.")  # fmt: skip


def read_length(text: str) -> tuple[float, str]:
    r"""A length as people write it, in the unit it is written in: for a record that keeps its
    unit, as a cable's ``length`` and ``length_unit`` do.

    Parameters
    ----------
    text
        A number and its unit: ``mm``, ``cm``, ``m``, ``km``, ``in``, ``ft``, ``yd`` or ``mi``,
        the unit's name (``feet``), or the marks ``'`` and ``"``. Feet and inches may go
        together, and a number may be a fraction (``1 1/2 in``).

    Returns
    -------
    tuple[float, str]
        The number and the unit. Feet and inches together are in feet where two decimals hold
        them exactly, else in inches.

    Raises
    ------
    UnitError
        For text that isn't a length, a bare number included.

    Examples
    --------
    >>> read_length("85 m"), read_length("3 ft 6 in"), read_length("5' 7\"")
    ((85.0, 'm'), (3.5, 'ft'), (67.0, 'in'))
    """
    value, unit = _read(text)
    return float(value), unit


def length_mm(text: str) -> float:
    r"""A length as people write it, in any unit, in millimeters.

    Parameters
    ----------
    text
        The length, as ``read_length`` reads it.

    Returns
    -------
    float
        The length, in millimeters: the closest number to the exact conversion.

    Raises
    ------
    UnitError
        For text that isn't a length, a bare number included.

    Examples
    --------
    >>> [length_mm(t) for t in ("12 in", "6 feet", "3'-6 1/2\"", "2.5 m")]
    [304.8, 1828.8, 1079.5, 2500.0]
    >>> length_mm("36")
    Traceback (most recent call last):
        ...
    ictdesign.units.UnitError: “36” is not a length. Write a number and a unit: 3' 6", 36 in or 1 m.
    """
    value, unit = _read(text)
    return float(value * _MM[unit])


def length_m(text: str) -> float:
    """A length as people write it, in any unit, in meters.

    Parameters
    ----------
    text
        The length, as ``read_length`` reads it.

    Returns
    -------
    float
        The length, in meters.

    Raises
    ------
    UnitError
        For text that isn't a length, a bare number included.

    Examples
    --------
    >>> length_m("150 ft"), length_m("1/2 mi")
    (45.72, 804.672)
    """
    value, unit = _read(text)
    return float(value * _MM[unit] / 1000)


def length_text(value_mm: float, units: str = "ft-in", *, words: bool = False,
                denominator: int = 16, exact: bool = False) -> str:  # fmt: skip
    r"""A length for people to read, in feet and inches or in millimeters. ``length_mm`` reads
    back what it writes.

    Parameters
    ----------
    value_mm
        The length, in millimeters.
    units
        ``ft-in`` for feet and inches, or ``mm``.
    words
        Write ``42 in`` and ``12 ft 6 in``, with feet from 10 ft up, rather than the marks a
        drawing has (``3'-6"``).
    denominator
        The fraction of an inch to round to: 16 for the nearest 1/16.
    exact
        Write mm for a length that isn't on that fraction, rather than round it.

    Returns
    -------
    str
        The length.

    Raises
    ------
    UnitError
        For units that aren't one of ``LENGTH_TEXT_UNITS``.

    Examples
    --------
    >>> length_text(914.4), length_text(900), length_text(900, exact=True)
    ('3\'-0"', '2\'-11 7/16"', '900 mm')
    >>> length_text(1066.8, words=True), length_text(3810, words=True), length_text(900, "mm")
    ('42 in', '12 ft 6 in', '900 mm')
    """
    if units == "mm":
        return fmt(value_mm, "value_mm")
    if units not in LENGTH_TEXT_UNITS:
        raise UnitError(f"Lengths are written in {' or '.join(LENGTH_TEXT_UNITS)}, not {units!r}.")
    parts = round(abs(value_mm) / MM_PER_IN * denominator)
    if exact and abs(parts / denominator * MM_PER_IN - abs(value_mm)) > 1000 * COINCIDENT_MM:
        return f"{round(value_mm, 3):g} mm" if abs(value_mm) < 1e5 else f"{round(value_mm, 3)} mm"
    whole, over = divmod(parts, denominator)
    feet, inches = divmod(whole, 12) if whole >= (120 if words else 12) else (0, whole)
    part = str(Fraction(over, denominator)) if over else ""
    sign = "-" if value_mm < 0 and parts else ""
    if not words:
        number = " ".join(filter(None, (str(inches) if inches or feet or not part else "", part)))
        return f"{sign}{feet}'-{number}\"" if feet else f'{sign}{number}"'
    number = " ".join(filter(None, (str(inches) if inches or not (part or feet) else "", part)))
    return sign + " ".join(filter(None, (f"{feet} ft" if feet else "",
                                         f"{number} in" if number else "")))  # fmt: skip


def in_to_mm(value: float) -> float:
    """Inches to millimeters.

    Parameters
    ----------
    value
        The value, in inches.

    Returns
    -------
    float
        The value, in millimeters.
    """
    return value * MM_PER_IN


def mm_to_in(value: float) -> float:
    """Millimeters to inches.

    Parameters
    ----------
    value
        The value, in millimeters.

    Returns
    -------
    float
        The value, in inches.
    """
    return value / MM_PER_IN


def in2_to_mm2(value: float) -> float:
    """Square inches to square millimeters.

    Parameters
    ----------
    value
        The value, in square inches.

    Returns
    -------
    float
        The value, in square millimeters.
    """
    return value * MM_PER_IN**2


def mm2_to_in2(value: float) -> float:
    """Square millimeters to square inches.

    Parameters
    ----------
    value
        The value, in square millimeters.

    Returns
    -------
    float
        The value, in square inches.
    """
    return value / MM_PER_IN**2


def ft_to_m(value: float) -> float:
    """Feet to meters.

    Parameters
    ----------
    value
        The value, in feet.

    Returns
    -------
    float
        The value, in meters.
    """
    return value * M_PER_FT


def m_to_ft(value: float) -> float:
    """Meters to feet.

    Parameters
    ----------
    value
        The value, in meters.

    Returns
    -------
    float
        The value, in feet.
    """
    return value / M_PER_FT


def lb_per_ft_to_kg_per_m(value: float) -> float:
    """Pounds per foot to kilograms per meter.

    Parameters
    ----------
    value
        The value, in pounds per foot.

    Returns
    -------
    float
        The value, in kilograms per meter.
    """
    return value * KG_PER_M_PER_LB_PER_FT


def kg_per_m_to_lb_per_ft(value: float) -> float:
    """Kilograms per meter to pounds per foot.

    Parameters
    ----------
    value
        The value, in kilograms per meter.

    Returns
    -------
    float
        The value, in pounds per foot.
    """
    return value / KG_PER_M_PER_LB_PER_FT


def lbf_to_n(value: float) -> float:
    """Pounds-force to newtons.

    Parameters
    ----------
    value
        The value, in pounds-force.

    Returns
    -------
    float
        The value, in newtons.
    """
    return value * N_PER_LBF


def n_to_lbf(value: float) -> float:
    """Newtons to pounds-force.

    Parameters
    ----------
    value
        The value, in newtons.

    Returns
    -------
    float
        The value, in pounds-force.
    """
    return value / N_PER_LBF


def kg_to_lb(value: float) -> float:
    """Kilograms to pounds.

    Parameters
    ----------
    value
        The value, in kilograms.

    Returns
    -------
    float
        The value, in pounds.
    """
    return value / KG_PER_LB


def lb_to_kg(value: float) -> float:
    """Pounds to kilograms.

    Parameters
    ----------
    value
        The value, in pounds.

    Returns
    -------
    float
        The value, in kilograms.
    """
    return value * KG_PER_LB


def m3_to_yd3(value: float) -> float:
    """Cubic meters to cubic yards.

    Parameters
    ----------
    value
        The value, in cubic meters.

    Returns
    -------
    float
        The value, in cubic yards.
    """
    return value / M3_PER_YD3


def l_to_us_gal(value: float) -> float:
    """Liters to US gallons.

    Parameters
    ----------
    value
        The value, in liters.

    Returns
    -------
    float
        The value, in US gallons.
    """
    return value / L_PER_US_GAL


def cfm_to_m3_per_h(value: float) -> float:
    """Cubic feet per minute to cubic meters per hour.

    Parameters
    ----------
    value
        The value, in ft³/min.

    Returns
    -------
    float
        The value, in m³/h.
    """
    return value * 60 * M_PER_FT**3


def psf_to_pa(value: float) -> float:
    """Pounds-force per square foot to pascals (a wind pressure).

    Parameters
    ----------
    value
        The value, in lbf/ft².

    Returns
    -------
    float
        The value, in pascals.
    """
    return value * N_PER_LBF / M_PER_FT**2


def psi_to_mpa(value: float) -> float:
    """Pounds-force per square inch to megapascals (a stress or modulus).

    Parameters
    ----------
    value
        The value, in lbf/in².

    Returns
    -------
    float
        The value, in MPa (N/mm²).
    """
    return value * N_PER_LBF / MM_PER_IN**2


def f_to_c(value: float) -> float:
    """Degrees Fahrenheit to degrees Celsius.

    Parameters
    ----------
    value
        The temperature, °F.

    Returns
    -------
    float
        The temperature, °C.
    """
    return (value - 32) * 5 / 9


def c_to_f(value: float) -> float:
    """Degrees Celsius to degrees Fahrenheit.

    Parameters
    ----------
    value
        The temperature, °C.

    Returns
    -------
    float
        The temperature, °F.
    """
    return value * 9 / 5 + 32
