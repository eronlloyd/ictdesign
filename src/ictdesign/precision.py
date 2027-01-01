"""The engine's precision policy: how numbers are held, the tolerance each kind of comparison
uses, the digits each output keeps, and how results are reported (#497).

**Held.** Every quantity is a 64-bit float in the unit its name carries (``length_mm``,
``loss_db``), metric first (``units``). Nothing is rounded inside a calculation: a result is
rounded only where it is written out or shown, and a check compares the unrounded value with its
limit.

The routing engine (``ictdesign.routing``) is the one exception: it holds lengths in whole
millimeters, so that ties between routes are exact and the same layout always gives the same
route (#534).

**Compared.** Three tolerances, each for one kind of question:

* ``EPS`` (1e-9, relative to the limit, absolute below 1): float noise. A computed value
  within it of a limit is at the limit, so a fill that comes out at 40.000000000001 % of a
  40 % limit passes. Use ``within``, ``at_least`` and ``close``, and
  ``round_up`` and ``round_down`` to count whole parts.
* ``COINCIDENT_MM`` (1e-6 mm, a nanometer): two points this close are one point, in plans,
  routes, solids and drawings (``spaces``, ``pathways.routing``, ``draw``). Where geometry is
  snapped, as wall openings, door swings, route crossings and section hits are, it is rounded to
  ``GEOMETRY_DIGITS`` decimals of a millimeter (a micron), so that the same points compare equal.
  Clash detection (#492) uses the same tolerance: two solids clash when they overlap by more than
  ``COINCIDENT_MM``, so parts that only touch do not.
* ``DIFF_TOLERANCE`` (0.01 drawing units, 10 µm in a drawing in mm): two drawn shapes this close
  are the same shape to ``draw.diff``.

**Written.** Each output keeps enough digits that rounding never shows and the same design
always gives the same bytes:

========================  =========================  ===============================
Output                    Keeps                      Constant
========================  =========================  ===============================
SVG coordinates           4 decimals of a unit       ``SVG_DIGITS``
Stored drawings (JSON)    6 decimals of a unit       ``STORE_DIGITS``
IFC coordinates           0.001 mm                   ``IFC_DIGITS``
IFC model context         1e-5 (its ``Precision``)   ``IFC_CONTEXT_PRECISION``
PDF (reportlab)           its own: 6 decimals of a   (none)
                          point, 7 significant
DXF (ezdxf)               the full float             (none)
========================  =========================  ===============================

**Reported.** A quantity shown to a person, in a problem message, a schedule or a reference
sheet, is rounded to the decimals its unit calls for (``REPORT_DECIMALS``, read from the unit at
the end of its name by ``decimals``): loss in dB to 0.01, power in dBm to 0.1, fill in percent to
0.1, length in mm to 0.1, in m to 0.01, in km to 0.001. ``fmt`` writes it with its unit,
without trailing zeros.
These follow what the library's reports already show most often; they are provisional until
checked against what the cited standards report (#497).

>>> within(40.000000000001, 40.0), within(40.01, 40.0)
(True, False)
>>> decimals("loss_db"), fmt(3.14159, "loss_db"), fmt(37.26, "fill_pct")
(2, '3.14 dB', '37.3 %')
"""

import math

EPS = 1e-9  # float noise: relative to the limit, absolute below 1
COINCIDENT_MM = 1e-6  # two points this close are one point
DIFF_TOLERANCE = 0.01  # drawing units: shapes this close are the same shape to draw.diff
PARALLEL = 1e-12  # a cross product this small means two directions are parallel
UPRIGHT_TOLERANCE = 1e-7  # an IFC axis this close to upright stands upright: a cosine

SVG_DIGITS = 4  # decimals of a drawing unit in SVG coordinates
STORE_DIGITS = 6  # decimals of a drawing unit in stored drawings (draw.store)
IFC_DIGITS = 3  # decimals of a millimeter in IFC coordinates
GEOMETRY_DIGITS = 3  # decimals of a millimeter plan and section geometry snaps to (a micron)
IFC_CONTEXT_PRECISION = 1.0e-5  # IfcGeometricRepresentationContext.Precision
IDS_TOLERANCE = 1e-6  # of an equal number, relative and absolute: IDS 1.0, tolerance

# Decimals a quantity is reported to, by the unit suffix of its name (units in names).
REPORT_DECIMALS: dict[str, int] = {
    "mm": 1,
    "mm2": 1,
    "m": 2,
    "km": 3,
    "nm": 2,
    "ghz": 1,
    "thz": 5,
    "db": 2,
    "dbm": 1,
    "pct": 1,
    "w": 1,
    "kw": 2,
    "a": 2,
    "v": 1,
    "kg": 1,
    "n": 0,
    "deg": 1,
}

# How a unit suffix is written after the number.
UNIT_TEXT: dict[str, str] = {
    "mm": "mm", "mm2": "mm²", "m": "m", "km": "km", "nm": "nm", "ghz": "GHz", "thz": "THz",
    "db": "dB", "dbm": "dBm", "pct": "%", "w": "W", "kw": "kW", "a": "A", "v": "V", "kg": "kg",
    "n": "N", "deg": "°",
}  # fmt: skip


def _slack(limit: float, eps: float) -> float:
    return eps * max(1.0, abs(limit))


def within(value: float, limit: float, eps: float = EPS) -> bool:
    """Whether ``value`` is at most ``limit``, float noise forgiven: a maximum check."""
    return value <= limit + _slack(limit, eps)


def at_least(value: float, minimum: float, eps: float = EPS) -> bool:
    """Whether ``value`` is at least ``minimum``, float noise forgiven: a minimum check."""
    return value >= minimum - _slack(minimum, eps)


def close(a: float, b: float, eps: float = EPS) -> bool:
    """Whether ``a`` and ``b`` are the same value but for float noise."""
    return math.isclose(a, b, rel_tol=eps, abs_tol=eps)


def round_up(value: float) -> int:
    """The least whole number that covers ``value``, float noise forgiven: how many modules,
    supports or steps it takes.

    >>> round_up(3.0000000001), round_up(3.01)
    (3, 4)
    """
    return math.ceil(value - EPS)


def round_down(value: float) -> int:
    """The most whole steps that fit in ``value``, float noise forgiven.

    >>> round_down(2.9999999999), round_down(2.99)
    (3, 2)
    """
    return math.floor(value + EPS)


def coincident(p: tuple[float, ...], q: tuple[float, ...], tol_mm: float = COINCIDENT_MM) -> bool:
    """Whether two points (in mm) are one point."""
    return math.dist(p, q) <= tol_mm


def snap(value_mm: float) -> float:
    """``value_mm`` rounded to ``GEOMETRY_DIGITS`` decimals of a millimeter, as snapped geometry
    is held.

    >>> snap(1234.56789)
    1234.568
    """
    return round(value_mm, GEOMETRY_DIGITS)


def unit_of(name: str) -> str:
    """The unit suffix of a quantity's name (``"loss_db"`` is ``"db"``), or ``""`` when the
    name ends in no unit the policy knows."""
    tail = name.rsplit("_", 1)[-1].lower() if "_" in name else name.lower()
    return tail if tail in REPORT_DECIMALS else ""


def decimals(name: str) -> int:
    """The decimals a quantity named ``name`` is reported to; 2 when its unit is unknown."""
    return REPORT_DECIMALS.get(unit_of(name), 2)


def reported(value: float, name: str) -> float:
    """``value`` rounded as a quantity named ``name`` is reported."""
    return round(value, decimals(name)) + 0.0


def fmt(value: float, name: str, unit: bool = True, commas: bool = False, *,
        places: int | None = None) -> str:  # fmt: skip
    """``value`` written as a quantity named ``name`` is reported, with its unit after it
    (``"3.14 dB"``) unless ``unit`` is false. It is rounded to the decimals its unit calls for
    and written without trailing zeros, so a computed value reads like the limit beside it.
    ``commas`` groups the thousands, for sheets and reports. ``places`` rounds to other decimals
    than the unit's, such as a fill to a whole percent on a crowded plan.

    >>> fmt(87.6, "fill_pct", places=0)
    '88 %'
    >>> fmt(6800.0, "mass_kg", commas=True)
    '6,800 kg'
    >>> fmt(5200.0, "load_w"), fmt(160, "load_kw"), fmt(5.6364, "drop_pct"), fmt(0.4, "loss_db")
    ('5200 W', '160 kW', '5.6 %', '0.4 dB')
    """
    digits = decimals(name) if places is None else places
    text = f"{round(value, digits) + 0.0:{',' if commas else ''}.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    u = UNIT_TEXT.get(unit_of(name), "")
    if not unit or not u:
        return text
    return f"{text}{u}" if u == "°" else f"{text} {u}"
