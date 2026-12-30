"""Wavelength grids for WDM: where channels may sit, and whether a channel plan fits.

* DWDM, ITU-T G.694.1 (10/2020): every grid is anchored at 193.1 THz. A fixed grid puts
  channels at ``193.1 + n × spacing`` THz for a spacing of 12.5, 25, 50 or 100 GHz. The
  flexible grid puts a slot's center at ``193.1 + n × 0.00625`` THz and gives it a width of
  ``m × 12.5`` GHz (n an integer, m a positive integer).
* CWDM, ITU-T G.694.2 (12/2003): 18 nominal center wavelengths from 1271 nm to 1611 nm, 20 nm
  apart.
* Spectral bands O, E, S, C, L and U, as ITU-T G-series Supplement 39 names them.

Frequencies are in THz and wavelengths in nm (in vacuum), converted with c = 299 792 458 m/s.

>>> round(frequency_thz(0, 100), 4), round(frequency_thz(-1, 100), 4)
(193.1, 193.0)
>>> round(wavelength_nm(193.1), 2)
1552.52
>>> s = Slot(0, 4)  # 50 GHz wide, centered on 193.1 THz
>>> round(s.lower_thz, 3), round(s.upper_thz, 3)
(193.075, 193.125)
>>> slot_at(193.1375, 75)
Slot(n=6, m=6)
>>> band(1550)
'C'
>>> cwdm_channels()[:3]
(1271, 1291, 1311)
>>> len(fixed_grid(100, "C"))
42
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import fmt, round_down, round_up

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


LIGHT = 299_792_458.0  # m/s
ANCHOR_THZ = 193.1
FIXED_SPACINGS_GHZ = (12.5, 25.0, 50.0, 100.0)
_FLEX_CENTER_STEP_GHZ = 6.25
_FLEX_WIDTH_STEP_GHZ = 12.5
_CWDM_FIRST_NM = 1271
CWDM_SPACING_NM = 20
CWDM_COUNT = 18

# Spectral bands, (lower, upper) wavelength in nm (ITU-T G-series Supplement 39).
BANDS: dict[str, tuple[float, float]] = {
    "O": (1260.0, 1360.0),
    "E": (1360.0, 1460.0),
    "S": (1460.0, 1530.0),
    "C": (1530.0, 1565.0),
    "L": (1565.0, 1625.0),
    "U": (1625.0, 1675.0),
}

_TOL = 1e-6  # THz: half a megahertz, well below any grid step


class GridError(ICTDesignError):
    """A frequency, wavelength or slot that is not on its grid."""


def wavelength_nm(frequency_thz: float) -> float:
    """The vacuum wavelength of ``frequency_thz``.

    Parameters
    ----------
    frequency_thz
        The frequency.

    Returns
    -------
    float
        The wavelength, in nm.
    """
    if frequency_thz <= 0:
        raise GridError("A frequency must be positive.")
    return LIGHT / (frequency_thz * 1e12) * 1e9


def frequency_thz_at(wavelength_nm_: float) -> float:
    """The frequency of a vacuum wavelength in nm.

    Parameters
    ----------
    wavelength_nm_
        The wavelength.

    Returns
    -------
    float
        The frequency, in THz.
    """
    if wavelength_nm_ <= 0:
        raise GridError("A wavelength must be positive.")
    return LIGHT / (wavelength_nm_ * 1e-9) / 1e12


def spacing_nm(spacing_ghz: float, at_nm: float = 1550.0) -> float:
    """A frequency spacing expressed in nm near ``at_nm`` (Δλ ≈ λ²·Δf / c).

    Parameters
    ----------
    spacing_ghz
        The spacing.
    at_nm
        The wavelength it is near.

    Returns
    -------
    float
        The spacing, in nm.
    """
    return at_nm**2 * 1e-9 * spacing_ghz * 1e9 / LIGHT


def _check_spacing(spacing_ghz: float) -> None:
    if spacing_ghz not in FIXED_SPACINGS_GHZ:
        raise GridError(
            f"G.694.1 fixed grids have spacings of "
            f"{', '.join(f'{s:g}' for s in FIXED_SPACINGS_GHZ)} GHz, not {spacing_ghz:g}."
        )


def frequency_thz(n: int, spacing_ghz: float = 100.0) -> float:
    """Channel ``n`` of a G.694.1 fixed grid: ``193.1 + n × spacing``.

    Parameters
    ----------
    n
        The channel number.
    spacing_ghz
        The grid's spacing.

    Returns
    -------
    float
        The frequency, in THz.
    """
    _check_spacing(spacing_ghz)
    return ANCHOR_THZ + n * spacing_ghz / 1000


def channel_number(frequency_thz_: float, spacing_ghz: float = 100.0) -> int:
    """The n of a frequency on a fixed grid; raises GridError when it is off the grid.

    Parameters
    ----------
    frequency_thz_
        The frequency.
    spacing_ghz
        The grid's spacing.

    Returns
    -------
    int
        The channel number.

    Raises
    ------
    GridError
        The frequency is off the grid.
    """
    _check_spacing(spacing_ghz)
    n = round((frequency_thz_ - ANCHOR_THZ) * 1000 / spacing_ghz)
    if abs(frequency_thz(n, spacing_ghz) - frequency_thz_) > _TOL:
        raise GridError(f"{frequency_thz_:g} THz is not on the {spacing_ghz:g} GHz grid.")
    return n


def _band_thz(band_name: str) -> tuple[float, float]:
    try:
        lo_nm, hi_nm = BANDS[band_name.upper()]
    except KeyError:
        raise GridError(f"No band {band_name!r}; use one of {', '.join(BANDS)}.") from None
    return frequency_thz_at(hi_nm), frequency_thz_at(lo_nm)


def band(wavelength_nm_: float) -> str:
    """The spectral band holding a wavelength; a band edge belongs to the band above it.

    Parameters
    ----------
    wavelength_nm_
        The wavelength.

    Returns
    -------
    str
        The band's name.
    """
    for name, (lo, hi) in BANDS.items():
        if lo <= wavelength_nm_ < hi:
            return name
    raise GridError(f"{wavelength_nm_:g} nm is outside the O to U bands (1260 to 1675 nm).")


@keywords("lower_thz", "upper_thz")
def fixed_grid(spacing_ghz: float = 100.0, band_name: str = "C",
               *, lower_thz: float | None = None,
               upper_thz: float | None = None) -> tuple[float, ...]:  # fmt: skip
    """Every channel frequency of a fixed grid whose whole width, ``spacing_ghz``, fits in a
    band (or between ``lower_thz`` and ``upper_thz``), lowest frequency first.

    Parameters
    ----------
    spacing_ghz
        The grid's spacing.
    band_name
        The band.
    lower_thz
        The lowest frequency, instead of the band's.
    upper_thz
        The highest frequency, instead of the band's.

    Returns
    -------
    tuple[float, ...]
        The channel frequencies, in THz, lowest first.
    """
    _check_spacing(spacing_ghz)
    lo, hi = _band_thz(band_name)
    lo = lo if lower_thz is None else lower_thz
    hi = hi if upper_thz is None else upper_thz
    half = spacing_ghz / 2000
    first = round_up((lo + half - ANCHOR_THZ) * 1000 / spacing_ghz)
    last = round_down((hi - half - ANCHOR_THZ) * 1000 / spacing_ghz)
    return tuple(frequency_thz(n, spacing_ghz) for n in range(first, last + 1))


@dataclass(frozen=True, slots=True)
class Slot:
    """A G.694.1 flexible-grid frequency slot: center ``193.1 + n × 6.25 GHz``, width
    ``m × 12.5 GHz``."""

    n: int
    m: int

    def __post_init__(self):
        if self.m < 1:
            raise GridError("A slot's m must be at least 1 (12.5 GHz).")

    @property
    def center_thz(self) -> float:
        return ANCHOR_THZ + self.n * _FLEX_CENTER_STEP_GHZ / 1000

    @property
    def width_ghz(self) -> float:
        return self.m * _FLEX_WIDTH_STEP_GHZ

    @property
    def lower_thz(self) -> float:
        return self.center_thz - self.width_ghz / 2000

    @property
    def upper_thz(self) -> float:
        return self.center_thz + self.width_ghz / 2000

    @property
    def center_nm(self) -> float:
        return wavelength_nm(self.center_thz)

    def overlaps(self, other: Slot) -> bool:
        """Whether two slots share any spectrum (touching edges do not)."""
        return self.lower_thz < other.upper_thz - _TOL and other.lower_thz < self.upper_thz - _TOL


def slot_at(center_thz: float, width_ghz: float) -> Slot:
    """The flexible-grid slot with this center and width; raises GridError when either is not
    a whole number of grid steps.

    Parameters
    ----------
    center_thz
        The slot's center.
    width_ghz
        Its width.

    Returns
    -------
    Slot
        The slot.

    Raises
    ------
    GridError
        The center or width is not a whole number of grid steps.
    """
    n = round((center_thz - ANCHOR_THZ) * 1000 / _FLEX_CENTER_STEP_GHZ)
    m = round(width_ghz / _FLEX_WIDTH_STEP_GHZ)
    if abs(n * _FLEX_CENTER_STEP_GHZ / 1000 + ANCHOR_THZ - center_thz) > _TOL:
        raise GridError(f"A center of {center_thz:g} THz is not on the 6.25 GHz flexible grid.")
    if m < 1 or abs(m * _FLEX_WIDTH_STEP_GHZ - width_ghz) > 1e-6:
        raise GridError(f"A width of {width_ghz:g} GHz is not a multiple of 12.5 GHz.")
    return Slot(n, m)


def fixed_slot(n: int, spacing_ghz: float = 100.0) -> Slot:
    """Channel ``n`` of a fixed grid as the flexible-grid slot it occupies.

    Parameters
    ----------
    n
        The channel number.
    spacing_ghz
        The grid's spacing.

    Returns
    -------
    Slot
        The slot.
    """
    return slot_at(frequency_thz(n, spacing_ghz), spacing_ghz)


def cwdm_channels() -> tuple[int, ...]:
    """The 18 G.694.2 CWDM nominal center wavelengths, in nm."""
    return tuple(_CWDM_FIRST_NM + i * CWDM_SPACING_NM for i in range(CWDM_COUNT))


def cwdm_channel(wavelength_nm_: float) -> int:
    """The G.694.2 nominal center a wavelength belongs to, when it lies within half a spacing;
    raises GridError otherwise.

    Parameters
    ----------
    wavelength_nm_
        The wavelength.

    Returns
    -------
    int
        The nominal center, in nm.

    Raises
    ------
    GridError
        The wavelength is not within half a spacing of a center.
    """
    for c in cwdm_channels():
        if abs(wavelength_nm_ - c) < CWDM_SPACING_NM / 2:
            return c
    raise GridError(f"{wavelength_nm_:g} nm is outside the CWDM grid (1261 to 1621 nm).")


@keywords("lower_thz", "upper_thz")
def check_plan(
    slots: Sequence[Slot],
    band_name: str | None = "C",
    *,
    lower_thz: float | None = None,
    upper_thz: float | None = None,
) -> list[str]:
    """Problems with a DWDM channel plan: slots that overlap, or that fall outside the band
    (or the ``lower_thz``/``upper_thz`` limits). An empty list means the plan fits.

    Parameters
    ----------
    slots
        The plan's slots.
    band_name
        The band the plan must fit; None for no band.
    lower_thz
        The lowest frequency, instead of the band's.
    upper_thz
        The highest frequency, instead of the band's.

    Returns
    -------
    list[str]
        The problems, as sentences; empty when the plan fits.
    """
    slots = list(slots)
    lo = hi = None
    if band_name:
        lo, hi = _band_thz(band_name)
    lo = lo if lower_thz is None else lower_thz
    hi = hi if upper_thz is None else upper_thz
    where = f"the {band_name} band" if band_name and lower_thz is upper_thz is None else "limits"
    problems = []
    ordered = sorted(slots, key=lambda s: s.lower_thz)
    for a, b in combinations(ordered, 2):
        if a.overlaps(b):
            problems.append(
                f"Slots at {fmt(a.center_thz, 'center_thz', unit=False)} and "
                f"{fmt(b.center_thz, 'center_thz')} overlap."
            )
    for s in ordered:
        below = lo is not None and s.lower_thz < lo - _TOL
        above = hi is not None and s.upper_thz > hi + _TOL
        if below or above:
            problems.append(f"The slot at {fmt(s.center_thz, 'center_thz')} falls outside {where}.")
    return problems


# --- drawing --------------------------------------------------------------------------------


def plan_drawing(
    slots: Sequence[Slot],
    *,
    lower_thz: float | None = None,
    upper_thz: float | None = None,
    names: Sequence[str] = (),
    width_mm: float = 180.0,
    title: str = "",
) -> Drawing:
    """A DWDM channel plan as a spectrum chart, in mm: each slot as a block across the
    frequencies it takes, over the flexible grid's 6.25 GHz center steps and 12.5 GHz width
    steps, with frequency (THz) above and wavelength (nm) below. Where two slots overlap, the
    shared spectrum is hatched red, and a slot past the band (or the given limits) is drawn
    red, as ``check_plan`` reports them.

    ``lower_thz`` and ``upper_thz`` set the span shown, by default the plan and 25 GHz either
    side; ``names`` labels the slots in order, by default by their center and width.

    Parameters
    ----------
    slots
        The plan's slots.
    lower_thz
        The lowest frequency shown.
    upper_thz
        The highest frequency shown.
    names
        A label for each slot, in order.
    width_mm
        The chart's width.
    title
        The title.

    Returns
    -------
    Drawing
        The chart.

    Examples
    --------
    >>> d = plan_drawing([slot_at(193.1, 75), slot_at(193.15, 75)])
    >>> d.desc
    'Slots at 193.10000 and 193.15000 THz overlap.'
    """
    from ..draw import INK, MUTED, Drawing, Hatch, Line, Rect, Style, Text

    slots = list(slots)
    if not slots:
        raise GridError("Give at least one slot to draw.")
    pad = 0.025
    lo = lower_thz if lower_thz is not None else min(s.lower_thz for s in slots) - pad
    hi = upper_thz if upper_thz is not None else max(s.upper_thz for s in slots) + pad
    step = _FLEX_WIDTH_STEP_GHZ / 1000
    lo, hi = math.floor(lo / step + _TOL) * step, math.ceil(hi / step - _TOL) * step
    if hi <= lo:
        raise GridError("The span to draw is empty: give an upper frequency above the lower.")
    problems = check_plan(slots, lower_thz=lower_thz, upper_thz=upper_thz)
    blue, red = "#257de0", "#ec4647"  # draw.chart.PALETTE's first and last hues
    styles = {
        "slot": Style(fill="#d9e8fa", stroke=blue, width=0.35),
        "slot:fault": Style(fill="#fbdada", stroke=red, width=0.35),
        "overlap": Style(fill="#fbdada", stroke=red, width=0.3,
                         hatch=Hatch("ANSI31", 0.25, color=1)),
        "center": Style(stroke=blue, width=0.35),
        "fine": Style(stroke="#e6e4de", width=0.12),
        "coarse": Style(stroke="#cfcdc6", width=0.18),
        "axis": Style(stroke=INK, width=0.3),
        "label": Style(color=INK),
        "muted": Style(color=MUTED),
        "fault": Style(color=red),
    }  # fmt: skip
    left, top, band_h = 14.0, 12.0, 16.0
    bottom = top + band_h

    def x_at(thz: float) -> float:
        return left + (thz - lo) / (hi - lo) * width_mm

    head = title or f"Channel plan: {len(slots)} slot{'s' if len(slots) != 1 else ''}"
    d = Drawing(units="mm", stroke=0.3, font=2.4, title=head,
                desc=" ".join(problems) or "No slots overlap.", styles=styles)  # fmt: skip
    d.add(Text(left, 2.0, head, 3.0, anchor="start", style="label"))
    # The grid: a fine line at every 6.25 GHz center step, a heavier one every 12.5 GHz, and
    # a labeled tick wherever the span leaves room for one.
    n_lo = math.ceil((lo - ANCHOR_THZ) * 1000 / _FLEX_CENTER_STEP_GHZ - _TOL)
    n_hi = math.floor((hi - ANCHOR_THZ) * 1000 / _FLEX_CENTER_STEP_GHZ + _TOL)
    span_ghz = (hi - lo) * 1000
    label_every = next(g for g in (12.5, 25.0, 50.0, 100.0, 200.0, 500.0, 1000.0)
                       if span_ghz / g <= width_mm / 22)  # fmt: skip
    for n in range(n_lo, n_hi + 1):
        f = ANCHOR_THZ + n * _FLEX_CENTER_STEP_GHZ / 1000
        x = x_at(f)
        coarse = n % 2 == 0
        d.add(Line(x, top, x, bottom, style="coarse" if coarse else "fine"))
        ghz = round(n * _FLEX_CENTER_STEP_GHZ, 6)
        if abs(ghz / label_every - round(ghz / label_every)) < 1e-9:
            d.add(Line(x, top - 1.2, x, top, style="axis"))
            d.add(Line(x, bottom, x, bottom + 1.2, style="axis"))
            d.add(Text(x, top - 2.6, f"{f:.4f}".rstrip("0").rstrip("."), 2.2, style="muted"))
            d.add(Text(x, bottom + 2.8, f"{wavelength_nm(f):.2f}", 2.2, style="muted"))
    d.add(Line(left, top, left + width_mm, top, style="axis"))
    d.add(Line(left, bottom, left + width_mm, bottom, style="axis"))
    d.add(Text(left - 1.5, top - 2.6, "THz", 2.2, anchor="end", style="muted"))
    d.add(Text(left - 1.5, bottom + 2.8, "nm", 2.2, anchor="end", style="muted"))
    # The slots, then what overlaps, over them.
    ordered = sorted(range(len(slots)), key=lambda i: slots[i].lower_thz)
    b_lo, b_hi = _band_thz("C")
    b_lo = b_lo if lower_thz is None else lower_thz
    b_hi = b_hi if upper_thz is None else upper_thz
    for k, i in enumerate(ordered):
        s = slots[i]
        x0, x1 = x_at(max(s.lower_thz, lo)), x_at(min(s.upper_thz, hi))
        outside = s.lower_thz < b_lo - _TOL or s.upper_thz > b_hi + _TOL
        # Overlapping neighbors take alternate rows, so each one's edges stay visible.
        row = k % 2 if any(s.overlaps(t) for t in slots if t is not s) else 0
        y0 = top + 1.5 + row * (band_h - 3) / 2
        h = band_h - 3 if not any(s.overlaps(t) for t in slots if t is not s) else (
            band_h - 3) / 2  # fmt: skip
        name = names[i] if i < len(names) else f"{s.center_thz:.5f}".rstrip("0") + " THz"
        tip = f"{name}: n={s.n}, m={s.m}, {s.width_ghz:g} GHz, {fmt(s.center_nm, 'center_nm')}"
        d.add(Rect(x0, y0, x1 - x0, h, style="slot:fault" if outside else "slot", title=tip))
        if lo <= s.center_thz <= hi:  # the center, ticked at both edges of the block
            xc = x_at(s.center_thz)
            d.add(
                Line(xc, y0, xc, y0 + 1.5, style="center"),
                Line(xc, y0 + h - 1.5, xc, y0 + h, style="center"),
            )
        d.add(Text((x0 + x1) / 2, y0 + h / 2, f"{name}\n{s.width_ghz:g} GHz", 2.0,
                   style="fault" if outside else "label"))  # fmt: skip
    for a, b in combinations(slots, 2):
        if a.overlaps(b):
            o0, o1 = max(a.lower_thz, b.lower_thz, lo), min(a.upper_thz, b.upper_thz, hi)
            d.add(Rect(x_at(o0), top + 0.5, x_at(o1) - x_at(o0), band_h - 1, style="overlap",
                       title=f"Overlap: {(o1 - o0) * 1000:g} GHz"))  # fmt: skip
    y = bottom + 7.0
    for p in problems or ["No slots overlap, and every slot is in the band."]:
        d.add(Text(left, y, p, 2.4, anchor="start", style="fault" if problems else "muted"))
        y += 3.6
    return d.fit(3)
