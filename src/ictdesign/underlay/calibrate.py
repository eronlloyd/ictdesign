"""Tying a PDF page to the site grid (#743, phase 2).

A ``Calibration`` maps page points (y up, as a PDF measures them) to the site grid (mm, x east
and y south, as ``spaces.site`` measures it) and back: a uniform scale, a turn and an offset,
with the page's y turned round to run south. It is made one of three ways:

* ``two_points``: two page points and where each is on the site, the way a CAD user aligns
  an underlay;
* ``fit``: three or more pairs, by least squares, with each pair's ``residuals_mm`` so a
  point picked wrong stands out;
* ``from_scale``: the sheet's scale (``read_scale`` finds it in the page's text, as
  ``1" = 40'`` or ``1:500``), one page point and where it is on the site, and how far the
  sheet is turned from north up;
* ``sheet_frame``: the sheet's scale alone, when there is no other model to tie to yet: the
  site grid's (0, 0) at the page's top left corner, north up the page.

>>> c = two_points((100, 700), (0, 0), (172, 700), (12192, 0))  # 72 pt = 1 in = 40 ft
>>> round(c.mm_per_pt, 3), round(c.rotation_deg, 6) + 0.0
(169.333, 0.0)
>>> [round(v) for v in c.to_site((100, 628))]
[0, 12192]
>>> [round(v, 3) for v in c.to_page((12192, 12192))]
[172.0, 628.0]
>>> read_scale(['SCALE: 1" = 40\\'-0"']).ratio
480.0
"""

import cmath
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..errors import ICTDesignError

__all__ = ["CalibrationError", "Calibration", "SheetScale", "two_points", "fit", "from_scale",
           "sheet_frame", "parse_scale", "read_scale"]  # fmt: skip

Point = tuple[float, float]
PT_MM = 25.4 / 72  # mm in a point


class CalibrationError(ICTDesignError):
    """Points that can't tie a page to the site, or a scale that can't be read."""


@dataclass(frozen=True, slots=True)
class Calibration:
    """A map from page points to the site grid: ``site = a · conj(page) + b`` in complex
    numbers, page y turned round to run south, so ``|a|`` is the mm per point and ``arg(a)``
    the turn. ``residuals_mm`` are the misfits of the pairs it was fitted to, in order."""

    a: complex
    b: complex
    residuals_mm: tuple[float, ...] = ()

    @property
    def mm_per_pt(self) -> float:
        """Site mm in one page point."""
        return abs(self.a)

    @property
    def ratio(self) -> float:
        """The sheet's scale as 1 : ratio (site mm in a paper mm)."""
        return abs(self.a) / PT_MM

    @property
    def rotation_deg(self) -> float:
        """How far the page is turned on the site, counter-clockwise as seen on the page."""
        return -math.degrees(cmath.phase(self.a))

    @property
    def rms_mm(self) -> float:
        """The root mean square of the residuals, 0 for an exact fit."""
        r = self.residuals_mm
        return math.sqrt(sum(v * v for v in r) / len(r)) if r else 0.0

    def to_site(self, point: Point) -> Point:
        """A page point on the site grid, mm."""
        w = self.a * complex(point[0], -point[1]) + self.b
        return (w.real, w.imag)

    def to_page(self, point: Point) -> Point:
        """A site grid point on the page, points (y up)."""
        z = (complex(*point) - self.b) / self.a
        return (z.real, -z.imag)

    def length_mm(self, length_pt: float) -> float:
        """A length on the page on the site, mm."""
        return length_pt * abs(self.a)

    def matrix(self) -> tuple[float, float, float, float, float, float]:
        """The site-to-page map as a PDF matrix ``(a, b, c, d, e, f)``: x' = a·x + c·y + e,
        y' = b·x + d·y + f, page points from site mm."""
        inv = 1 / self.a
        # z = inv · (w - b); page = (z.real, -z.imag)
        p, q = inv.real, inv.imag
        e = -inv * self.b
        return (p, -q, -q, -p, e.real, -e.imag)


def _solve(pairs: Sequence[tuple[Point, Point]]) -> Calibration:
    zs = [complex(p[0], -p[1]) for p, _ in pairs]
    ws = [complex(*s) for _, s in pairs]
    zm, wm = sum(zs) / len(zs), sum(ws) / len(ws)
    den = sum(abs(z - zm) ** 2 for z in zs)
    if den <= 0:
        raise CalibrationError("The page points are all the same point; pick points apart.")
    a = sum((w - wm) * (z - zm).conjugate() for z, w in zip(zs, ws, strict=True)) / den
    if abs(a) == 0:
        raise CalibrationError("The site points are all the same point; pick points apart.")
    b = wm - a * zm
    res = tuple(round(abs(a * z + b - w), 3) for z, w in zip(zs, ws, strict=True))
    return Calibration(a, b, res)


def two_points(page_a: Point, site_a: Point, page_b: Point, site_b: Point) -> Calibration:
    """The calibration that puts two page points on their site points.

    Parameters
    ----------
    page_a, page_b
        Two points on the page, points (y up).
    site_a, site_b
        Where they are on the site grid, mm.

    Returns
    -------
    Calibration
        The calibration, exact at both points.

    Raises
    ------
    CalibrationError
        If either pair's points are the same point.
    """
    return _solve([(page_a, site_a), (page_b, site_b)])


def fit(pairs: Iterable[tuple[Point, Point]]) -> Calibration:
    """The calibration that best fits three or more (page point, site point) pairs, by least
    squares, with each pair's misfit.

    Parameters
    ----------
    pairs
        The pairs: a page point (points, y up) and where it is on the site (mm).

    Returns
    -------
    Calibration
        The calibration and its residuals.

    Raises
    ------
    CalibrationError
        If there are fewer than two pairs, or the points are all one point.
    """
    pairs = list(pairs)
    if len(pairs) < 2:
        raise CalibrationError("A calibration needs two pairs of points or more.")
    return _solve(pairs)


@dataclass(frozen=True, slots=True)
class SheetScale:
    """A scale read from a sheet: ``1 : ratio`` and how it was written."""

    ratio: float
    label: str


_ENGINEERING = re.compile(r"1\s*(?:\"|”|IN\.?|INCH)\s*=\s*(\d+(?:\.\d+)?)\s*(?:'|’|FT\.?|FEET)"
                          r"(?:\s*-?\s*0\s*(?:\"|”))?", re.I)  # fmt: skip
_ARCHITECTURAL = re.compile(r"(\d+)(?:\s*/\s*(\d+))?\s*(?:\"|”)\s*=\s*1\s*(?:'|’)\s*-?\s*0?\s*"
                            r"(?:\"|”)?", re.I)  # fmt: skip
_METRIC = re.compile(r"\b1\s*:\s*(\d+(?:\.\d+)?)\b")


def parse_scale(text: str) -> SheetScale | None:
    """The scale a piece of text names: an engineering scale (``1" = 40'``), an architectural
    one (``1/8" = 1'-0"``) or a ratio (``1:500``), or None.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    SheetScale | None
        The scale.

    Examples
    --------
    >>> parse_scale("SCALE: 1\\" = 40'").ratio, parse_scale("1/8\\" = 1'-0\\"").ratio
    (480.0, 96.0)
    >>> parse_scale("SCALE 1:500").ratio, parse_scale("NOT TO SCALE")
    (500.0, None)
    """
    m = _ENGINEERING.search(text)
    if m:
        return SheetScale(float(m.group(1)) * 12, m.group(0).strip())
    m = _ARCHITECTURAL.search(text)
    if m:
        inches = float(m.group(1)) / float(m.group(2) or 1)
        if inches > 0:
            return SheetScale(12 / inches, m.group(0).strip())
    m = _METRIC.search(text)
    if m:
        return SheetScale(float(m.group(1)), m.group(0).strip())
    return None


def read_scale(texts: Iterable[str | object]) -> SheetScale:
    """The sheet's scale from its text (strings, or ``linework.Word``\\s): the scale named
    most often, the first named on a tie.

    Parameters
    ----------
    texts
        The page's text.

    Returns
    -------
    SheetScale
        The scale.

    Raises
    ------
    CalibrationError
        If no text names a scale, as on a scanned sheet.
    """
    found: dict[float, list[SheetScale]] = {}
    for t in texts:
        s = parse_scale(t if isinstance(t, str) else getattr(t, "text", ""))
        if s is not None:
            found.setdefault(s.ratio, []).append(s)
    if not found:
        raise CalibrationError("No text on the page names a scale; calibrate by two points.")
    best = max(found.values(), key=len)
    return best[0]


def from_scale(scale: SheetScale | float, page_point: Point, site_point: Point, *,
               rotation_deg: float = 0.0) -> Calibration:  # fmt: skip
    """The calibration from the sheet's scale and one point whose place on the site is known,
    the page turned ``rotation_deg`` counter-clockwise on the site (0: north up the page).

    Parameters
    ----------
    scale
        The sheet's scale, or its ratio.
    page_point
        A point on the page, points (y up).
    site_point
        Where it is on the site grid, mm.
    rotation_deg
        The page's turn on the site.

    Returns
    -------
    Calibration
        The calibration.
    """
    ratio = scale.ratio if isinstance(scale, SheetScale) else float(scale)
    if ratio <= 0:
        raise CalibrationError("A sheet not to scale can't be calibrated from its scale.")
    a = ratio * PT_MM * cmath.exp(complex(0, -math.radians(rotation_deg)))
    b = complex(*site_point) - a * complex(page_point[0], -page_point[1])
    return Calibration(a, b)


def sheet_frame(scale: SheetScale | float, page_size: tuple[float, float]) -> Calibration:
    """The calibration that makes the sheet its own site grid: its scale, (0, 0) at the
    page's top left corner, x east along the page and y south down it (north up the page).

    Parameters
    ----------
    scale
        The sheet's scale, or its ratio.
    page_size
        The page's width and height, points.

    Returns
    -------
    Calibration
        The calibration.

    Examples
    --------
    >>> c = sheet_frame(480, (2592, 1728))
    >>> [round(v) for v in c.to_site((72, 1728 - 72))]
    [12192, 12192]
    """
    return from_scale(scale, (0.0, page_size[1]), (0.0, 0.0))
