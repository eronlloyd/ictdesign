"""Optical loss budget and optical power budget, using ITU-T terminology.

Terms follow ITU-T G.957 / G.959.1 / G.984.2 and the system-design guidance in G.Sup39:

* Reference points: **S** (just after the transmitter's optical connector) and **R** (just
  before the receiver's); the *optical path* is everything between them.
* **Mean launched power** (``P_min`` .. ``P_max``) at S, **receiver sensitivity** (``S_rx``, the
  minimum mean received power) and **receiver overload** (``P_ovl``, the maximum) at R.
* **Attenuation** of the optical path, in dB. The *attenuation range* a system supports is
  ``A_min = P_max - P_ovl`` to ``A_max = P_min - S_rx - P_pen - M``, with ``P_pen`` the maximum
  optical path penalty and ``M`` a margin.
* **Link loss**, the worst-case sum for a planned link (the link attenuation of G.Sup39, less its
  margin): ``A = alpha * L + n_s * a_s + n_c * a_c + A_other`` with ``alpha`` the fiber
  attenuation coefficient (dB/km), ``L`` the length, and ``a_s`` / ``a_c`` the mean splice and
  connector attenuations.
* **Cable margin** ``M_c``: what the design keeps for repairs and aging. A link works when its
  loss is within ``A_max``. Whether it also keeps the margin is a separate answer.

``PowerInput.from_loss`` checks a link's loss against a pair of transceivers:

>>> loss = calculate_loss(LossInput(1310, length_km=6, connector_count=4, splice_count=2))
>>> power = calculate_power(PowerInput.from_loss("10gbase-lr", loss))
>>> round(loss.nominal_db, 2), round(power.max_attenuation_db, 2), power.passes
(4.6, 6.2, True)
>>> round(power.sensitivity_margin_db, 2), power.design_margin_db, power.keeps_margin
(1.6, 3.0, False)

The pairs of transceivers it knows are ``POWER_PRESETS``:

>>> print(", ".join(POWER_PRESETS))  # doctest: +NORMALIZE_WHITESPACE
gpon-b-plus, gpon-b-plus-up, gpon-c-plus, gpon-c-plus-up, xgs-pon-n1, xgs-pon-n1-up, xgs-pon-n2,
xgs-pon-n2-up, xgs-pon-e1, xgs-pon-e1-up, xgs-pon-e2, xgs-pon-e2-up, 1000base-lx,
1000base-bx10-d, 1000base-bx10-u, 1000base-zx, 10gbase-lr, 10gbase-er, 10gbase-zr, custom

They are not the list of ``optical.interfaces``, whose transceivers also carry the dispersion,
DGD and OSNR they tolerate, for a longer or an amplified link.

The defaults below are planning values, not figures from a Recommendation: take the numbers
that apply to your fiber, components and equipment from their datasheets. The equipment-class
presets for PON classes (GPON B+ and C+, ITU-T G.984.2; XGS-PON N1 to E2, ITU-T G.9807.1) are
read from ``data/pon.toml``, as the Recommendations tabulate them; the Ethernet presets are
typical figures for common optics (vendor datasheets): check each against the module used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..errors import ICTDesignError
from ..precision import at_least, fmt, within
from .components import PLANNING_CONNECTION_DB, PLANNING_SPLICE_DB, pon_splitters
from .media import FiberError, fiber


class OpticalError(ICTDesignError):
    """Raised when optical budget inputs are out of range or inconsistent."""


def require_range(value: float, what: str, low: float, high: float) -> float:
    """Return ``value`` if it is a finite number from ``low`` to ``high``, else raise.

    Parameters
    ----------
    value
        The value.
    what
        What it is, for the message.
    low
        The lowest it may be.
    high
        The highest it may be.

    Returns
    -------
    float
        The value.

    Raises
    ------
    OpticalError
        The value is not a finite number in the range.
    """
    if not math.isfinite(value) or not low <= value <= high:
        raise OpticalError(f"{what.capitalize()} must be between {low:g} and {high:g}.")
    return value


def g(value: float) -> str:
    """A number as a budget prints it: rounded to four places, with no trailing zeros.

    Parameters
    ----------
    value
        The number.

    Returns
    -------
    str
        The text.

    Examples
    --------
    >>> g(0.75), g(3.0), g(1.23456)
    ('0.75', '3', '1.2346')
    """
    return f"{round(value, 4):g}"


# --- optical loss budget -----------------------------------------------------------------------

# Planning attenuation coefficients for single-mode fiber (ITU-T G.652.D class), dB/km. Cable
# maxima in vendor datasheets run about 0.36-0.40 at 1310 nm and 0.22-0.28 at 1550 nm.
# 1270 nm (the XGS-PON upstream) takes the G.652.D maximum from 1310 to 1625 nm plus the
# 0.07 dB/km G.652 adds to extend that range down to 1260 nm (G.652 (08/2024), Table 2,
# Note 2); 1577 nm (the XG-PON and XGS-PON downstream) takes the 1490 nm planning value.
WAVELENGTHS = {
    1270: ("1270 nm (O-band, XGS-PON upstream)", 0.47),
    1310: ("1310 nm (O-band)", 0.40),
    1490: ("1490 nm", 0.30),
    1550: ("1550 nm (C-band)", 0.28),
    1577: ("1577 nm (XGS-PON downstream)", 0.30),
    1625: ("1625 nm (L-band)", 0.30),
}
DEFAULT_MARGIN_DB = 3.0  # cable margin M_c
# The most a PON splitter may lose per path, dB: ITU-T G.671 clause 6.6, WR1 (1260 to 1625 nm),
# normal reach, from data/components.toml. optical.components.pon_splitter() gives the minimum,
# the extended reach and WR2 (to 1660 nm) too.
SPLITTERS = {"none": 0.0} | {
    s.slug: s.il_db(1490)[1] for s in sorted(pon_splitters(), key=lambda s: (s.inputs, s.outputs))
}


@dataclass(frozen=True, slots=True)
class LossInput:
    """A planned link. ``None`` coefficients and losses take the planning values above."""

    wavelength_nm: int
    length_km: float = 0.0
    attenuation_db_per_km: float | None = None
    connector_count: int = 0
    connector_loss_db: float | None = None
    splice_count: int = 0
    splice_loss_db: float | None = None
    splitter: str = "none"
    other_loss_db: float = 0.0
    margin_db: float = DEFAULT_MARGIN_DB
    budget_db: float | None = None  # attenuation available from the power budget, if known
    fiber: str = ""  # an optical.media category; its maximum coefficient replaces the default

    def __post_init__(self):
        if self.wavelength_nm not in WAVELENGTHS:
            raise OpticalError(
                f"“{self.wavelength_nm}” is not a supported wavelength "
                f"(use {', '.join(map(str, WAVELENGTHS))})."
            )
        if self.splitter not in SPLITTERS:
            raise OpticalError(
                f"“{self.splitter}” is not a supported splitter (use {', '.join(SPLITTERS)})."
            )
        require_range(self.length_km, "fiber length (km)", 0, 500)
        if self.fiber:
            try:
                fiber(self.fiber).attenuation_db_per_km(self.wavelength_nm)
            except FiberError as e:
                raise OpticalError(str(e)) from None
        if self.attenuation_db_per_km is not None:
            require_range(self.attenuation_db_per_km, "attenuation coefficient (dB/km)", 0.01, 5)
        require_range(self.connector_count, "connector count", 0, 200)
        if self.connector_loss_db is not None:
            require_range(self.connector_loss_db, "connector loss (dB)", 0, 5)
        require_range(self.splice_count, "splice count", 0, 2000)
        if self.splice_loss_db is not None:
            require_range(self.splice_loss_db, "splice loss (dB)", 0, 5)
        require_range(self.other_loss_db, "other loss (dB)", 0, 100)
        require_range(self.margin_db, "margin (dB)", 0, 30)
        if self.budget_db is not None:
            require_range(self.budget_db, "available budget (dB)", 0.1, 100)


@dataclass(frozen=True, slots=True)
class LossItem:
    """One row of a loss budget: what it is (fiber, connectors, splices, splitter or other),
    its label, quantity and unit, and its loss in dB."""

    key: Literal["fiber", "connectors", "splices", "splitter", "other"]
    label: str
    quantity: str
    unit: str
    loss_db: float


@dataclass(frozen=True, slots=True)
class LossResult:
    """A link's loss budget: the input, a row for each kind of loss, and the fiber's
    attenuation used, with the nominal and maximum loss as properties."""

    inp: LossInput
    items: tuple[LossItem, ...]
    attenuation_db_per_km: float

    tool_name = "Optical loss budget calculator"

    def __str__(self) -> str:
        return (f"{self.title}: {fmt(self.nominal_db, 'db')} of loss, "
                f"{g(self.margin_db)} dB of margin to keep")  # fmt: skip

    @property
    def title(self) -> str:
        return f"{WAVELENGTHS[self.inp.wavelength_nm][0]} link, {g(self.inp.length_km)} km"

    @property
    def nominal_db(self) -> float:
        """The link's own loss, without the margin: what a transceiver's budget is compared
        with."""
        return sum(item.loss_db for item in self.items)

    @property
    def margin_db(self) -> float:
        return self.inp.margin_db

    @property
    def total_db(self) -> float:
        """The link's loss and the cable margin together. To find whether a link works, compare
        ``nominal_db`` instead: the margin is kept, not lost."""
        return self.nominal_db + self.margin_db

    @property
    def budget_db(self) -> float | None:
        return self.inp.budget_db

    @property
    def passes(self) -> bool:
        """Whether the link's own loss is within the budget."""
        return self.budget_db is None or within(self.nominal_db, self.budget_db)

    @property
    def keeps_margin(self) -> bool:
        """Whether the budget also covers the cable margin on top of the link's loss."""
        return self.budget_db is None or within(self.total_db, self.budget_db)

    @property
    def remaining_db(self) -> float | None:
        """What the link's own loss leaves of the budget."""
        return None if self.budget_db is None else self.budget_db - self.nominal_db

    @property
    def used_pct(self) -> float | None:
        """The share of the budget that the link's own loss takes."""
        return None if self.budget_db is None else self.nominal_db / self.budget_db * 100

    @property
    def formula(self) -> str:
        i = self.inp
        connector = PLANNING_CONNECTION_DB if i.connector_loss_db is None else i.connector_loss_db
        splice = i.splice_loss_db if i.splice_loss_db is not None else PLANNING_SPLICE_DB
        return (
            f"A = α·L + n_s·a_s + n_c·a_c + A_other + M_c = "
            f"{g(self.attenuation_db_per_km)}×{g(i.length_km)} + "
            f"{i.splice_count}×{g(splice)} + "
            f"{i.connector_count}×{g(connector)} + "
            f"{g(SPLITTERS[i.splitter] + i.other_loss_db)} + {g(i.margin_db)} = "
            f"{fmt(self.total_db, 'db')}"
        )

    @property
    def note(self) -> str:
        return (
            "Terms follow ITU-T G.957/G.959.1 and G.Sup39: the optical path runs from reference "
            "point S to R, and its attenuation is the fiber attenuation (coefficient × length) "
            "plus splice, connector and other component attenuation. A cable margin is kept on "
            "top of that loss, and isn't part of it. "
            "Attenuation coefficient, connector, splice and splitter figures are planning "
            "values; replace them with the figures from your fiber, component and equipment "
            "datasheets and the standard you are designing to."
        )


def calculate_loss(inp: LossInput) -> LossResult:
    """The loss budget of a link.

    Parameters
    ----------
    inp
        The link: length, wavelength, fiber, connections, splices and any splitter or other
        loss. Attenuation, connection and splice losses not given take the planning values.

    Returns
    -------
    LossResult
    """
    if inp.attenuation_db_per_km is not None:
        alpha = inp.attenuation_db_per_km
    elif inp.fiber:
        alpha = fiber(inp.fiber).attenuation_db_per_km(inp.wavelength_nm)
    else:
        alpha = WAVELENGTHS[inp.wavelength_nm][1]
    conn = inp.connector_loss_db if inp.connector_loss_db is not None else PLANNING_CONNECTION_DB
    splice = inp.splice_loss_db if inp.splice_loss_db is not None else PLANNING_SPLICE_DB
    items = [
        LossItem(
            "fiber", "Fiber", f"{g(inp.length_km)} km", f"{g(alpha)} dB/km", alpha * inp.length_km
        ),
        LossItem(
            "connectors",
            "Connectors (mated pairs)",
            str(inp.connector_count),
            f"{g(conn)} dB",
            conn * inp.connector_count,
        ),
        LossItem(
            "splices",
            "Splices",
            str(inp.splice_count),
            f"{g(splice)} dB",
            splice * inp.splice_count,
        ),  # fmt: skip
    ]
    if inp.splitter != "none":
        items.append(
            LossItem(
                "splitter",
                f"Splitter {inp.splitter.replace('x', ':')}",
                "1",
                f"{g(SPLITTERS[inp.splitter])} dB",
                SPLITTERS[inp.splitter],
            )
        )
    if inp.other_loss_db:
        items.append(LossItem("other", "Other components", "", "", inp.other_loss_db))
    if all(item.loss_db == 0 for item in items):
        raise OpticalError("Add a fiber length or at least one component.")
    return LossResult(inp, tuple(items), alpha)


# --- optical power budget ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PowerPreset:
    """An equipment class for a power budget, from the standard that defines it: launch power
    range, receiver sensitivity and overload, path penalty, margin, the attenuation range it
    specifies, its family and its transmitter's wavelength. ``POWER_PRESETS`` holds them."""

    label: str
    launch_power_min_dbm: float  # mean launched power at S
    launch_power_max_dbm: float
    rx_sensitivity_dbm: float  # minimum mean received power at R
    rx_overload_dbm: float  # maximum mean received power at R
    path_penalty_db: float = 0.0  # maximum optical path penalty
    margin_db: float = 0.0  # system margin
    attenuation_range_db: tuple[float, float] | None = None  # range the class specifies
    family: str = ""
    wavelength_nm: int | None = None  # the transmitter's nominal wavelength


ETHERNET = "Ethernet optics (typical module datasheet values)"
OTHER = "Other"
# The IEEE 802.3 / module values below are typical figures from vendor datasheets (average
# launched power, sensitivity, overload); products vary, so confirm them against the module's
# datasheet and the clause it is built to.
POWER_PRESETS = {
    "1000base-lx": PowerPreset(
        "1000BASE-LX, 1310 nm, 10 km", -9.5, -3, -19, -3, family=ETHERNET, wavelength_nm=1310
    ),
    "1000base-bx10-d": PowerPreset(
        "1000BASE-BX10-D, 1490 nm (downstream), 10 km",
        -9,
        -3,
        -19.5,
        -3,
        family=ETHERNET,
        wavelength_nm=1490,
    ),
    "1000base-bx10-u": PowerPreset(
        "1000BASE-BX10-U, 1310 nm (upstream), 10 km",
        -9,
        -3,
        -19.5,
        -3,
        family=ETHERNET,
        wavelength_nm=1310,
    ),
    "1000base-zx": PowerPreset(
        "1000BASE-ZX, 1550 nm, 70 km", 0, 5, -22.5, -3, family=ETHERNET, wavelength_nm=1550
    ),
    "10gbase-lr": PowerPreset(
        "10GBASE-LR, 1310 nm, 10 km", -8.2, 0.5, -14.4, 0.5, family=ETHERNET, wavelength_nm=1310
    ),
    "10gbase-er": PowerPreset(
        "10GBASE-ER, 1550 nm, 40 km", -4.7, 4, -15.8, -1, family=ETHERNET, wavelength_nm=1550
    ),
    "10gbase-zr": PowerPreset(
        "10GBASE-ZR, 1550 nm, 80 km", 0, 4, -24, -7, family=ETHERNET, wavelength_nm=1550
    ),
    "custom": PowerPreset("Custom equipment", 0, 3, -20, -3, family=OTHER),
}


def _pon_presets() -> dict[str, PowerPreset]:
    """A preset for each direction of every PON class in ``data/pon.toml``: ``<class>`` is the
    downstream (OLT to ONU), ``<class>-up`` the upstream (ONU to OLT)."""
    from ..data import by_slug, rows

    systems = by_slug("pon", "system")
    out = {}
    for r in rows("pon", "class"):
        s = systems[r["system"]]
        family = f"{s['recommendation']} {s['name']}"
        rng = (r["min_loss_db"], r["max_loss_db"])
        down_nm, up_nm = s["downstream_nm"], r.get("upstream_nm", s["upstream_nm"])
        name = f"{s['name']} class {r['name']}"
        out[r["slug"]] = PowerPreset(
            f"{name} downstream, {_nominal_nm(down_nm)} nm",
            r["olt_launch_min_dbm"], r["olt_launch_max_dbm"], r["onu_sensitivity_dbm"],
            r["onu_overload_dbm"], path_penalty_db=r["downstream_penalty_db"],
            attenuation_range_db=rng, family=family, wavelength_nm=_nominal_nm(down_nm),
        )  # fmt: skip
        out[f"{r['slug']}-up"] = PowerPreset(
            f"{name} upstream, {_nominal_nm(up_nm)} nm",
            r["onu_launch_min_dbm"], r["onu_launch_max_dbm"], r["olt_sensitivity_dbm"],
            r["olt_overload_dbm"], path_penalty_db=r["upstream_penalty_db"],
            attenuation_range_db=rng, family=family, wavelength_nm=_nominal_nm(up_nm),
        )  # fmt: skip
    return out


def _nominal_nm(band) -> int:
    """The nominal wavelength of a band: the one of ``WAVELENGTHS`` inside it nearest its
    middle, else its middle."""
    low, high = band
    middle = (low + high) / 2
    inside = [nm for nm in WAVELENGTHS if low <= nm <= high]
    return min(inside, key=lambda nm: abs(nm - middle)) if inside else round(middle)


POWER_PRESETS = {**_pon_presets(), **POWER_PRESETS}


@dataclass(frozen=True, slots=True)
class PowerInput:
    """Equipment figures at reference points S and R, and the planned path attenuation: the
    link's own loss, without a cable margin. ``design_margin_db`` is the margin the design wants
    to keep; it never makes a link fail (``PowerResult.keeps_margin``)."""

    preset: str
    launch_power_min_dbm: float
    launch_power_max_dbm: float
    rx_sensitivity_dbm: float
    rx_overload_dbm: float
    path_penalty_db: float = 0.0
    margin_db: float = 0.0
    attenuation_max_db: float | None = None  # worst-case (largest) path attenuation
    attenuation_min_db: float | None = None  # best-case (smallest); defaults to the maximum
    design_margin_db: float = 0.0  # the cable margin to keep, reported apart from the verdict

    def __post_init__(self):
        if self.preset not in POWER_PRESETS:
            raise OpticalError(
                f"“{self.preset}” is not a supported equipment preset "
                f"(use {', '.join(POWER_PRESETS)})."
            )
        require_range(self.launch_power_min_dbm, "minimum mean launched power (dBm)", -60, 30)
        require_range(self.launch_power_max_dbm, "maximum mean launched power (dBm)", -60, 30)
        require_range(self.rx_sensitivity_dbm, "receiver sensitivity (dBm)", -70, 30)
        require_range(self.rx_overload_dbm, "receiver overload (dBm)", -70, 30)
        require_range(self.path_penalty_db, "maximum optical path penalty (dB)", 0, 20)
        require_range(self.margin_db, "margin (dB)", 0, 30)
        require_range(self.design_margin_db, "design margin (dB)", 0, 30)
        if self.attenuation_max_db is not None:
            require_range(self.attenuation_max_db, "path attenuation (dB)", 0, 100)
        if self.attenuation_min_db is not None:
            require_range(self.attenuation_min_db, "minimum path attenuation (dB)", 0, 100)
        if self.launch_power_min_dbm > self.launch_power_max_dbm:
            raise OpticalError("Minimum mean launched power cannot exceed the maximum.")
        if self.rx_overload_dbm <= self.rx_sensitivity_dbm:
            raise OpticalError("Receiver overload must be higher than receiver sensitivity.")
        if (
            self.attenuation_max_db is not None
            and self.attenuation_min_db is not None
            and self.attenuation_min_db > self.attenuation_max_db
        ):
            raise OpticalError("Minimum path attenuation cannot exceed the maximum.")

    @classmethod
    def from_preset(cls, preset: str, **overrides: float | None) -> PowerInput:
        """The preset's figures, with any given (not ``None``) values in their place."""
        base = POWER_PRESETS.get(preset)
        if base is None:
            raise OpticalError(
                f"“{preset}” is not a supported equipment preset (use {', '.join(POWER_PRESETS)})."
            )
        values = {
            "launch_power_min_dbm": base.launch_power_min_dbm,
            "launch_power_max_dbm": base.launch_power_max_dbm,
            "rx_sensitivity_dbm": base.rx_sensitivity_dbm,
            "rx_overload_dbm": base.rx_overload_dbm,
            "path_penalty_db": base.path_penalty_db,
            "margin_db": base.margin_db,
        }
        values.update({key: value for key, value in overrides.items() if value is not None})
        return cls(preset=preset, **values)

    @classmethod
    def from_loss(cls, preset: str, loss: LossResult, **overrides: float | None) -> PowerInput:
        """The preset's figures against a loss budget: the link's own loss (``nominal_db``) as
        the path attenuation, and its margin as the design margin to keep. Any given (not
        ``None``) values go in place of these."""
        link: dict[str, float | None] = {
            "attenuation_max_db": loss.nominal_db,
            "design_margin_db": loss.margin_db,
        }
        link.update({key: value for key, value in overrides.items() if value is not None})
        return cls.from_preset(preset, **link)


@dataclass(frozen=True, slots=True)
class PowerResult:
    """A power budget: the input and its preset, with the power at the receiver, the margin
    and whether the link works as properties."""

    inp: PowerInput

    tool_name = "Optical power budget calculator"

    def __str__(self) -> str:
        allows = f"allows {fmt(self.max_attenuation_db, 'db')}"
        left = self.sensitivity_margin_db
        if left is None:  # no link to compare it with, so no verdict
            return f"{self.title}: {allows}"
        said = "works" if self.passes else "does not work"
        return f"{self.title}: {said}, {allows}, {fmt(left, 'db')} left at the receiver"

    @property
    def preset(self) -> PowerPreset:
        return POWER_PRESETS[self.inp.preset]

    @property
    def title(self) -> str:
        return self.preset.label

    @property
    def max_attenuation_db(self) -> float:
        """Largest attenuation the link may have: P_min - S_rx - P_pen - M."""
        i = self.inp
        return i.launch_power_min_dbm - i.rx_sensitivity_dbm - i.path_penalty_db - i.margin_db

    @property
    def min_attenuation_db(self) -> float:
        """Smallest attenuation that keeps the receiver out of overload: P_max - P_ovl."""
        return self.inp.launch_power_max_dbm - self.inp.rx_overload_dbm

    @property
    def range_valid(self) -> bool:
        return at_least(self.max_attenuation_db, self.min_attenuation_db)

    @property
    def has_link(self) -> bool:
        return self.inp.attenuation_max_db is not None

    @property
    def best_attenuation_db(self) -> float | None:
        i = self.inp
        if i.attenuation_max_db is None:
            return None
        return i.attenuation_max_db if i.attenuation_min_db is None else i.attenuation_min_db

    @property
    def rx_power_min_dbm(self) -> float | None:
        """Lowest mean received power at R: P_min - A_max."""
        i = self.inp
        return (
            None if i.attenuation_max_db is None else i.launch_power_min_dbm - i.attenuation_max_db
        )

    @property
    def rx_power_max_dbm(self) -> float | None:
        """Highest mean received power at R: P_max - A_min."""
        best = self.best_attenuation_db
        return None if best is None else self.inp.launch_power_max_dbm - best

    @property
    def sensitivity_margin_db(self) -> float | None:
        """Margin above receiver sensitivity at worst case, after the path penalty."""
        if self.rx_power_min_dbm is None:
            return None
        return self.rx_power_min_dbm - self.inp.path_penalty_db - self.inp.rx_sensitivity_dbm

    @property
    def overload_headroom_db(self) -> float | None:
        """How far the highest received power is below the receiver overload."""
        if self.rx_power_max_dbm is None:
            return None
        return self.inp.rx_overload_dbm - self.rx_power_max_dbm

    @property
    def too_lossy(self) -> bool:
        margin = self.sensitivity_margin_db
        return margin is not None and not at_least(margin, self.inp.margin_db)

    @property
    def overloaded(self) -> bool:
        headroom = self.overload_headroom_db
        return headroom is not None and not at_least(headroom, 0.0)

    @property
    def passes(self) -> bool:
        if not self.range_valid:
            return False
        return not (self.too_lossy or self.overloaded)

    @property
    def design_margin_db(self) -> float:
        return self.inp.design_margin_db

    @property
    def keeps_margin(self) -> bool:
        """Whether the link works and still has the design margin left at the receiver."""
        left = self.sensitivity_margin_db
        want = self.inp.margin_db + self.inp.design_margin_db
        return self.passes and (left is None or at_least(left, want))

    @property
    def used_pct(self) -> float | None:
        if self.inp.attenuation_max_db is None or self.max_attenuation_db <= 0:
            return None
        return self.inp.attenuation_max_db / self.max_attenuation_db * 100

    @property
    def problem(self) -> str | None:
        if not self.range_valid:
            return (
                "These equipment values leave no usable attenuation range: the transmitter's "
                "lowest launched power minus penalty and margin is too weak to stay above the "
                "receiver sensitivity at the attenuation needed to stay below overload."
            )
        if self.too_lossy:
            return (
                "The path attenuation exceeds the power budget: the receiver would see too "
                "little power."
            )
        if self.overloaded:
            return (
                "The path attenuation is below the minimum: the receiver would be overloaded. "
                "Add an attenuator."
            )
        return None

    @property
    def note(self) -> str:
        return (
            "Terms follow ITU-T G.957/G.959.1/G.984.2: mean launched power at reference point S, "
            "receiver sensitivity and overload at R, maximum optical path penalty, and the "
            "attenuation range between them. Enter the figures for your equipment's optics class "
            "from its datasheet or the Recommendation. The PON presets are the values tabulated "
            "in G.984.2 (GPON) and G.9807.1 (XGS-PON), path penalty included. The Ethernet "
            "presets are typical module datasheet figures. "
            "The path attenuation is the link's own loss, without the cable margin."
        )


def calculate_power(inp: PowerInput) -> PowerResult:
    """The power budget of a link for an equipment preset.

    Parameters
    ----------
    inp
        The preset, the link's loss and any margin or penalty given.

    Returns
    -------
    PowerResult
    """
    return PowerResult(inp)
