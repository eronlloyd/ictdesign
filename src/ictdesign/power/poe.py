"""Power over Ethernet calculations: whether each powered device (PD) gets its power over
its cable, whether a switch's PoE budget and power supply cover its ports, and whether the
cable bundles stay cool enough. The endpoints they work on, PSE types, power classes,
``Port`` and ``Switch``, are in ``copper.poe``; the data in ``data/poe.toml``. Part of #135,
moved here from ``copper.poe`` in #324.

**Cable loss.** The PSE must send more than the PD draws, because the cable's DC resistance
takes some. For a channel loop resistance ``R`` (one pair set out and one back, or two pair
sets in parallel for four-pair power) and the PSE's lowest voltage ``V``, the PSE power that
delivers ``P_PD`` is ``V·(V − √(V² − 4·R·P_PD)) / (2·R)`` (the 802.3bt overview's Eq. 5), and
the current is that power over ``V``. With the standard's worst-case channel this gives the
class table back:

>>> round(pse_power_w(25.5, 50, 12.5), 2), round(pse_power_w(71.3, 52, 6.25), 2)
(30.0, 90.04)

**Ports.** ``port()`` works a ``Port`` through over its real cable: gauge, length,
temperature and cords:

>>> r = port(Port("AP-1", pd_class=6, length_m=90, cord_m=5), "Type 3")
>>> r.passes, r.pairs, r.channel_ohm, r.pse_w, r.current_per_pair_set_a, r.cable_loss_w
(True, 4, 4.0, 56.02, 0.56, 5.02)
>>> for problem in port(Port("Cam-7", pd_class=5), "Type 2").failures:
...     print(problem)
A Type 2 PSE assigns classes up to 4, not 5.
Class 5 needs four-pair power; a Type 2 PSE powers two pairs.

**Switch budget.** ``budget()`` adds the ports up by class allocation, or by the power each
device draws over its own cable (``method="draw"``), against the switch's PoE budget. When it
is short, the lowest-priority ports are the ones the switch would deny. It also sizes the
supply: AC input from the PSU's efficiency, VA for a UPS, and the heat left in the room:

>>> sw = Switch("IDF-2 SW1", budget_w=400, pse="Type 4", base_w=60)
>>> ports = [Port(f"AP-{i}", pd_class=6, priority=1) for i in range(1, 6)]
>>> ports += [Port(f"Cam-{i}", pd_class=4) for i in range(1, 5)]
>>> b = budget(sw, ports)
>>> b.demand_w, b.headroom_w, b.denied
(420.0, -20.0, ('Cam-4',))
>>> b2 = budget(sw, ports, method="draw")
>>> b2.passes, b2.demand_w, b2.ac_input_w, b2.ups_va, b2.heat_btu_per_h
(True, 391.02, 501.13, 527.51, 375.7)

**Bundles.** Power heats each cable by its I²R loss, and a bundle holds the heat in: the rise
at its center grows with the number of cables. ``bundle()`` works it out for open air or tray
and for conduit, checks it against TSB-184-A's 15 °C and the cable's rating, and checks NEC
Table 725.144 for the bundle's gauge and size; ``max_bundle()`` finds the most cables that
pass, and ``derated_horizontal_m()`` how far the heat shortens a link:

>>> hot = bundle(96, 0.96, awg=23, ambient_c=30)  # Type 4 on every cable
>>> hot.rise_c, hot.conductor_c
(18.11, 48.1)
>>> hot.current_per_conductor_a, hot.nec_limit_a, hot.nec_allowed
(0.48, 0.4, False)
>>> print(hot.failures[0])
The bundle's center rises 18.11 °C; TSB-184-A recommends at most 15 °C.
>>> max_bundle(0.96, awg=23), max_bundle(0.96, awg=23, installed_in="conduit")
(80, 48)
>>> derated_horizontal_m(hot.conductor_c)
79.7

The bundle model is a simple one, calibrated to the rises TSB-184-A reports, and it gives the
published 100-cable capacities to within about 10 %; TSB-184-A's own tables, and the maker's
data for a particular cable, are better where they are to hand.

The voltage, current and class values come from the Ethernet Alliance's free 802.3bt overview
and are tracked for checking against IEEE 802.3 in a needs-validation issue, as are the NEC
and TSB-184-A values. Conductor resistance is from the NBS copper wire tables.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from ..copper.poe import PoEError, Port, PseType, Switch, power_class, pse_type
from ..data import rows
from ..precision import fmt, round_up, within
from .conductors import ConductorError, conductor, resistance_ohm

__all__ = ["conductor_resistance_ohm", "pse_power_w", "allocated_w", "PortResult", "port",
           "BudgetResult",
           "budget", "Installation", "installation", "BundleResult", "nec_ampacity_a",
           "nec_applies", "bundle", "max_bundle", "derated_horizontal_m"]  # fmt: skip

METHODS = ("class", "draw")
W_TO_BTU_PER_H = 3.412142


@keywords("temperature_c")
def conductor_resistance_ohm(awg: int, length_m: float, *, temperature_c: float = 20.0) -> float:
    """The DC resistance of one solid copper conductor of ``awg``, ``length_m`` long, from
    ``power.conductors``.

    Parameters
    ----------
    awg
        The conductor's AWG.
    length_m
        Its length.
    temperature_c
        Its temperature.

    Returns
    -------
    float
        The resistance, in ohms.

    Raises
    ------
    PoEError
        The size is unknown, or the length negative.
    """
    try:
        c = conductor(f"{awg} AWG", "cu", stranding="solid")
    except ConductorError:
        raise PoEError(f"No resistance for {awg} AWG (use 40 to 4/0).") from None
    if length_m < 0:
        raise PoEError("A length cannot be negative.")
    return resistance_ohm(c, length_m, temperature_c=temperature_c)


def pse_power_w(pd_w: float, voltage_v: float, channel_ohm: float) -> float:
    """The power a PSE at ``voltage_v`` must send so that ``pd_w`` reaches the PD over a
    channel of ``channel_ohm`` loop resistance. Raises ``PoEError`` when no current can.

    Parameters
    ----------
    pd_w
        The power the PD needs.
    voltage_v
        The PSE's voltage.
    channel_ohm
        The channel's loop resistance.

    Returns
    -------
    float
        The PSE's power, in watts.

    Raises
    ------
    PoEError
        No current delivers the power over the channel.
    """
    if channel_ohm <= 0:
        return pd_w
    disc = voltage_v**2 - 4 * channel_ohm * pd_w
    if disc < 0:
        raise PoEError(f"{pd_w:g} W cannot reach the PD from {voltage_v:g} V over "
                       f"{channel_ohm:g} ohm.")  # fmt: skip
    return voltage_v * (voltage_v - math.sqrt(disc)) / (2 * channel_ohm)


@dataclass(frozen=True, slots=True)
class PortResult:
    """One port worked out over its cable; ``failures`` names any limit it breaks."""

    port: Port
    pse: PseType
    pairs: int
    channel_ohm: float  # loop resistance the power flows through
    pse_w: float  # what the PSE sends for the device's draw over this cable
    allocated_w: float  # what the PSE reserves for the device's class
    current_per_pair_set_a: float
    pd_voltage_v: float  # at the PSE's lowest voltage
    cable_loss_w: float
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def allocated_w(pd_class: int, pse: str | int | PseType = "Type 4") -> float:
    """The power a ``pse`` type allocates at its port for a device of ``pd_class``: the
    class's PSE power, except at a Type 1 PSE, which allocates what reaches the device over
    its own worst-case channel from its lowest voltage, with the device's power held to Type 1
    power (Class 0's 12.95 W; 802.3bt's Class 3 is 13 W).

    Parameters
    ----------
    pd_class
        The PD's class.
    pse
        The PSE type.

    Returns
    -------
    float
        The allocation, in watts.

    Examples
    --------
    >>> allocated_w(4), round(allocated_w(3, "Type 1"), 1), allocated_w(3, "Type 3")
    (30.0, 15.4, 14.0)
    """
    t = pse if isinstance(pse, PseType) else pse_type(pse)
    c = power_class(pd_class)
    if t.slug != "type1":
        return c.pse_w
    return pse_power_w(min(c.pd_w, power_class(0).pd_w), t.min_v, t.channel_ohm)


def port(p: Port, pse: str | int = "Type 4") -> PortResult:
    """Work out one port: the pairs it uses, its channel resistance, what the PSE sends and
    reserves, the current per pair set, and the voltage and loss along the cable. A failure
    names the limit: the class or pairs the PSE can't give, more current than the type
    allows, or a draw that over this cable needs more than the class reserves.

    Parameters
    ----------
    p
        The port.
    pse
        The PSE type.

    Returns
    -------
    PortResult
        The port's result.
    """
    t = pse_type(pse)
    c = p.power_class
    problems = []
    if c.number > t.max_class:
        problems.append(f"A {t.name} PSE assigns classes up to {t.max_class}, not {c.number}.")
    want_four = c.four_pair if p.four_pair is None else p.four_pair
    if p.four_pair is False and c.four_pair:
        problems.append(f"Class {c.number} needs four-pair power.")
    if want_four and t.pairs < 4:
        problems.append(
            f"Class {c.number} needs four-pair power; a {t.name} PSE powers two pairs."
            if c.four_pair else f"A {t.name} PSE powers two pairs, not four."
        )  # fmt: skip
    structural = bool(problems)  # the PSE can't power this class at all
    pairs = 4 if want_four and t.pairs == 4 else 2
    sets = pairs // 2
    # A pair set's loop: each pair's two conductors in parallel, out on one pair and back on
    # the other, so one conductor's resistance; pair sets in parallel divide it.
    r = p.conductor_ohm() / sets
    if r * sets > t.channel_ohm:
        problems.append(
            f"The cable's pair set loop is {r * sets:.2f} ohm; a {t.name} PSE is designed for "
            f"{t.channel_ohm:g} ohm."
        )
    allocated = allocated_w(c.number, t)
    try:
        sent = pse_power_w(p.pd_w, t.min_v, r)
    except PoEError as e:
        return PortResult(p, t, pairs, round(r, 2), math.inf, round(allocated, 2), math.inf,
                          0.0, math.inf, (*problems, str(e)))  # fmt: skip
    current = sent / t.min_v
    per_set = current / sets
    if not structural and not within(per_set, t.max_current_a):
        problems.append(
            f"{fmt(per_set, 'per_set_a')} per pair set is more than a {t.name} PSE's "
            f"{t.max_current_a:g} A."
        )
    if not structural and sent > allocated + 0.005:
        problems.append(
            f"{p.name} needs {fmt(sent, 'sent_w')} from the PSE over this cable; Class {c.number} "
            f"reserves {fmt(allocated, 'allocated_w')}."
        )
    return PortResult(
        p, t, pairs, round(r, 2), round(sent, 2), round(allocated, 2), round(per_set, 3),
        round(t.min_v - current * r, 2), round(current**2 * r, 2), tuple(problems),
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class BudgetResult:
    """A switch's ports against its PoE budget, with the supply they need."""

    switch: Switch
    method: str
    ports: tuple[PortResult, ...]
    demand_w: float
    denied: tuple[str, ...]

    @property
    def headroom_w(self) -> float:
        return round(self.switch.budget_w - self.demand_w, 2)

    @property
    def failures(self) -> tuple[str, ...]:
        out = [f"{r.port.name}: {f}" for r in self.ports for f in r.failures]
        if self.headroom_w < 0:
            out.append(
                f"PoE demand is {fmt(self.demand_w, 'demand_w')} against a "
                f"{self.switch.budget_w:g} W "
                f"budget; the switch would deny {', '.join(self.denied)}."
            )
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.failures

    @property
    def ac_input_w(self) -> float:
        """The supply's AC input for the PoE demand (within budget) and the switch's draw."""
        poe = min(self.demand_w, self.switch.budget_w)
        return round((poe + self.switch.base_w) / self.switch.psu_efficiency, 2)

    @property
    def ups_va(self) -> float:
        """Apparent power, for sizing a UPS."""
        return round(self.ac_input_w / self.switch.power_factor, 2)

    @property
    def heat_btu_per_h(self) -> float:
        """Heat left in the room: the AC input less the power sent down the cables."""
        poe = min(self.demand_w, self.switch.budget_w)
        return round((self.ac_input_w - poe) * W_TO_BTU_PER_H, 1)


@keywords("method")
def budget(switch: Switch, ports: Iterable[Port], *, method: str = "class") -> BudgetResult:
    """A switch's ports against its PoE budget. ``method`` is ``"class"`` (each port reserves
    its class's PSE power, as most switches do without LLDP) or ``"draw"`` (each port takes
    what its device draws over its own cable, as LLDP or measured power allows). When the
    demand is over budget, ``denied`` lists the ports the switch would turn down, lowest
    priority and then highest port first, until the rest fit.

    Parameters
    ----------
    switch
        The switch.
    ports
        Its ports.
    method
        ``class`` or ``draw``.

    Returns
    -------
    BudgetResult
        The budget's result.

    Raises
    ------
    PoEError
        The method is not one of those.
    """
    if method not in METHODS:
        raise PoEError(f"“{method}” is not a method (use {', '.join(METHODS)}).")
    results = tuple(port(p, switch.pse) for p in ports)
    names = [r.port.name for r in results]
    if len(set(names)) != len(names):
        raise PoEError("Each port needs its own name.")

    def need(r: PortResult) -> float:
        return r.allocated_w if method == "class" else r.pse_w

    demand = round(sum(need(r) for r in results), 2)
    denied, left = [], demand
    order = sorted(enumerate(results), key=lambda ir: (ir[1].port.priority, -ir[0]))
    for _, r in order:
        if left <= switch.budget_w:
            break
        denied.append(r.port.name)
        left -= need(r)
    return BudgetResult(switch, method, results, demand, tuple(denied))


# --- bundles ------------------------------------------------------------------------------------

TEMPERATURE_RISE_LIMIT_C = 15.0  # TIA TSB-184-A's recommended most rise above ambient
NEC_EXEMPT_A = 0.3  # 24 AWG or larger at no more than this per conductor: no Table 725.144
NEC_HALF_CONDUCTORS = 1.4  # Table 725.144 may rise by this when half the conductors carry current
NEC_RATINGS_C = (60, 75, 90)
NEC_AMBIENT_C = 30.0
MAX_BUNDLE = 1000


@dataclass(frozen=True, slots=True)
class Installation:
    """How a bundle is installed, and its calibrated thermal resistance (see the data file)."""

    slug: str
    name: str
    k_c_m_per_w: float
    source: str


@cache
def _installations() -> dict[str, Installation]:
    return {r["slug"]: Installation(**r) for r in rows("poe", "installation")}


def installation(name: str) -> Installation:
    """``"air"`` (open air or tray) or ``"conduit"``.

    Parameters
    ----------
    name
        ``air`` or ``conduit``.

    Returns
    -------
    Installation
        The installation.
    """
    found = _installations().get(name.strip().lower())
    if found is None:
        raise PoEError(f"“{name}” is not an installation (use {', '.join(_installations())}).")
    return found


@dataclass(frozen=True, slots=True)
class BundleResult:
    """A powered bundle: the rise at its center, the conductor temperature there, and the NEC
    Table 725.144 limit for its gauge, size and cable rating."""

    cables: int
    current_per_pair_a: float
    powered_pairs: int
    awg: int
    installation: Installation
    ambient_c: float
    rating_c: int
    rise_c: float
    watts_per_m: float  # given off by each cable
    nec_limit_a: float | None  # per conductor; None when the NEC table doesn't apply
    nec_allowed: bool

    @property
    def current_per_conductor_a(self) -> float:
        return self.current_per_pair_a / 2

    @property
    def conductor_c(self) -> float:
        """The temperature at the bundle's center."""
        return round(self.ambient_c + self.rise_c, 1)

    @property
    def failures(self) -> tuple[str, ...]:
        out = []
        if self.rise_c > TEMPERATURE_RISE_LIMIT_C:
            out.append(
                f"The bundle's center rises {self.rise_c:g} °C; TSB-184-A recommends at most "
                f"{TEMPERATURE_RISE_LIMIT_C:g} °C."
            )
        if self.conductor_c > self.rating_c:
            out.append(
                f"The cable reaches {self.conductor_c:g} °C, over its {self.rating_c} °C rating."
            )
        if not self.nec_allowed:
            limit = "not allowed" if self.nec_limit_a == 0 else f"{self.nec_limit_a:g} A"
            out.append(
                f"{self.current_per_conductor_a:g} A per conductor in {self.cables} cables of "
                f"{self.awg} AWG is over NEC Table 725.144 ({limit} at {self.rating_c} °C); "
                f"use smaller bundles or LP-rated cable (LP-{_lp(self.current_per_conductor_a)})."
            )
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.failures


def _lp(amps: float) -> str:
    """The rated current in a cable's LP marking, ``LP-0.5A``: a mark, not a quantity to round."""
    return f"{round_up(amps * 10) / 10:.1f}" + "A"


@cache
def _nec() -> tuple[dict, ...]:
    return tuple(rows("poe", "nec_ampacity"))


@keywords("rating_c", "half_conductors")
def nec_ampacity_a(awg: int, cables: int, *, rating_c: int = 60,
                   half_conductors: bool = False) -> float:  # fmt: skip
    """NEC Table 725.144: the most current per conductor for ``cables`` 4-pair cables of
    ``awg`` in a bundle, rated ``rating_c`` (60, 75 or 90 °C). 0 where the table doesn't allow
    the bundle (over 192 cables, or 26 AWG over 91). ``half_conductors`` applies the 1.4
    factor for cables with only two pairs powered. The table is for 30 °C ambient; a correction
    for hotter spaces isn't applied.

    Parameters
    ----------
    awg
        The conductors' AWG.
    cables
        The 4-pair cables in the bundle.
    rating_c
        The cables' temperature rating: 60, 75 or 90 °C.
    half_conductors
        Whether only two pairs are powered.

    Returns
    -------
    float
        The current per conductor, in amperes.
    """
    if rating_c not in NEC_RATINGS_C:
        raise PoEError(f"Cable is rated 60, 75 or 90 °C in Table 725.144, not {rating_c}.")
    if cables < 1:
        raise PoEError("A bundle has at least one cable.")
    gauges = {r["awg"] for r in _nec()}
    if awg not in gauges:
        raise PoEError(f"Table 725.144 covers {', '.join(map(str, sorted(gauges)))} AWG.")
    for r in _nec():
        if r["awg"] == awg and r["bundle"][0] <= cables <= r["bundle"][1]:
            a = r[f"a_{rating_c}c"]
            return round(a * NEC_HALF_CONDUCTORS, 2) if half_conductors else a
    return 0.0


def nec_applies(awg: int, current_per_conductor_a: float) -> bool:
    """Whether Table 725.144 limits the bundle: not for 24 AWG or larger conductors carrying at
    most 0.3 A each.

    Parameters
    ----------
    awg
        The conductors' AWG.
    current_per_conductor_a
        The current on each.

    Returns
    -------
    bool
        Whether the table applies.
    """
    return not (awg <= 24 and current_per_conductor_a <= NEC_EXEMPT_A)


def _cable_watts_per_m(current_per_pair_a: float, powered_pairs: int, awg: int,
                       conductor_c: float) -> float:  # fmt: skip
    per_conductor = current_per_pair_a / 2
    r = conductor_resistance_ohm(awg, 1.0, temperature_c=conductor_c)
    return 2 * powered_pairs * per_conductor**2 * r


@keywords("awg", "installed_in", "ambient_c", "powered_pairs", "rating_c")
def bundle(
    cables: int,
    current_per_pair_a: float,
    *,
    awg: int = 24,
    installed_in: str = "air",
    ambient_c: float = 30.0,
    powered_pairs: int = 4,
    rating_c: int = 60,
) -> BundleResult:
    """The temperature rise at the center of a bundle of ``cables``, each with
    ``current_per_pair_a`` on ``powered_pairs`` pairs (2 or 4): ``k × cables × P``, with ``P``
    each cable's I²R loss per meter at the conductor's own (raised) temperature and ``k`` the
    installation's calibrated thermal resistance. Also checks NEC Table 725.144 for the
    bundle, at the cable's ``rating_c``.

    Parameters
    ----------
    cables
        The cables in the bundle.
    current_per_pair_a
        The current on each powered pair.
    awg
        The conductors' AWG.
    installed_in
        ``air`` or ``conduit``.
    ambient_c
        The ambient temperature.
    powered_pairs
        2 or 4.
    rating_c
        The cables' temperature rating.

    Returns
    -------
    BundleResult
        The rise and the checks.
    """
    if cables < 1:
        raise PoEError("A bundle has at least one cable.")
    if powered_pairs not in (2, 4):
        raise PoEError("Two or four pairs carry power.")
    if current_per_pair_a < 0:
        raise PoEError("A current cannot be negative.")
    inst = installation(installed_in)
    rise = 0.0
    for _ in range(50):  # resistance rises with temperature: settle the two together
        p = _cable_watts_per_m(current_per_pair_a, powered_pairs, awg, ambient_c + rise)
        new = inst.k_c_m_per_w * cables * p
        if abs(new - rise) < 1e-6:
            break
        rise = new
    per_conductor = current_per_pair_a / 2
    limit = None
    allowed = True
    if nec_applies(awg, per_conductor):
        limit = nec_ampacity_a(awg, cables, rating_c=rating_c, half_conductors=powered_pairs == 2)
        allowed = within(per_conductor, limit)
    return BundleResult(cables, current_per_pair_a, powered_pairs, awg, inst, ambient_c,
                        rating_c, round(rise, 2), round(p, 4), limit, allowed)  # fmt: skip


@keywords("installed_in", "ambient_c", "powered_pairs", "rating_c")
def max_bundle(
    current_per_pair_a: float,
    awg: int = 24,
    *,
    installed_in: str = "air",
    ambient_c: float = 30.0,
    powered_pairs: int = 4,
    rating_c: int = 60,
) -> int:
    """The most cables a bundle may hold and still pass ``bundle()``: within the 15 °C rise,
    the cable's rating and NEC Table 725.144, counting up to ``MAX_BUNDLE``. 0 when even one
    cable fails.

    Parameters
    ----------
    current_per_pair_a
        The current on each powered pair.
    awg
        The conductors' AWG.
    installed_in
        ``air`` or ``conduit``.
    ambient_c
        The ambient temperature.
    powered_pairs
        2 or 4.
    rating_c
        The cables' temperature rating.

    Returns
    -------
    int
        The most cables.
    """
    n = 0
    for cables in range(1, MAX_BUNDLE + 1):
        if not bundle(cables, current_per_pair_a, awg=awg, installed_in=installed_in,
                      ambient_c=ambient_c, powered_pairs=powered_pairs,
                      rating_c=rating_c).passes:  # fmt: skip
            break
        n = cables
    return n


@keywords("horizontal_m")
def derated_horizontal_m(conductor_c: float, screened: bool = False,
                         *, horizontal_m: float = 90.0) -> float:  # fmt: skip
    """The horizontal cable length that has the insertion loss of ``horizontal_m`` at 20 °C
    when its conductors run at ``conductor_c``, from the TIA-568.2-D temperature derating:
    how far a hot bundle shortens the link.

    Parameters
    ----------
    conductor_c
        The conductors' temperature.
    screened
        Whether the cable is screened.
    horizontal_m
        The length at 20 °C.

    Returns
    -------
    float
        The derated length, in meters.
    """
    from ..copper.media import CableError, temperature_factor

    try:
        return round(horizontal_m / temperature_factor(conductor_c, screened), 1)
    except CableError as e:
        raise PoEError(str(e)) from None
