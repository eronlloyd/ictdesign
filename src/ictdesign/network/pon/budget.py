"""The power budget of every ONT on a split plan, in both directions.

``ont_budgets`` walks each path from the OLT to an ONT, as ``ont_losses`` does, and works out
two losses at each direction's wavelength: the most the path can lose (fiber, connectors,
splices and the most ITU-T G.671 clause 6.6 lets each splitter lose) and the least (the splitters'
G.671 minimum, and fiber at ``min_fiber_db_per_km``, with no connector or splice). From the
class's launch powers it gives the lowest and highest mean power each receiver sees: the lowest
against the sensitivity and path penalty, the highest against the overload. The least loss is also
checked against the class's minimum attenuation: a path that loses less needs an attenuator, even
where the receiver copes. The cable margin is kept for repairs and aging, not lost:
``keeps_margin`` says whether a path that works also has it.

>>> from ictdesign.network.pon import gpon, ont_budgets
>>> plan = gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
>>> b = ont_budgets(plan, pon_class="xgs-pon-n1")["ont-1"]
>>> b.downstream.wavelength_nm, b.upstream.wavelength_nm
(1577, 1270)
>>> round(b.downstream.rx_min_dbm, 2), round(b.downstream.sensitivity_margin_db, 2)
(-20.34, 6.66)
>>> round(b.upstream.rx_min_dbm, 2), round(b.upstream.sensitivity_margin_db, 2)
(-18.76, 6.24)
>>> round(b.min_loss_db, 2), b.passes
(13.6, False)
>>> b.problems[0]
'The path can lose as little as 13.6 dB, under the class minimum of 14 dB: add an attenuator.'

With no fiber loss counted, the two splitters' G.671 minimum alone is under the N1 floor. Give
the cable's lowest attenuation coefficient and the same path passes:

>>> b = ont_budgets(plan, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)["ont-1"]
>>> round(b.min_loss_db, 2), round(b.downstream.overload_headroom_db, 2), b.passes
(14.21, 0.21, True)
"""

from collections.abc import Hashable
from dataclasses import dataclass

from ...draw.graph import Graph
from ...optical.budget import (
    DEFAULT_MARGIN_DB,
    POWER_PRESETS,
    LossResult,
    OpticalError,
    require_range,
)
from ...precision import at_least, fmt, within
from .classes import Direction, Link, PathClass, PonError, path_class
from .tree import _attenuation, _path_loss, _paths, _splitter_losses


@dataclass(frozen=True, slots=True)
class LinkBudget:
    """One direction of one ONT's path: the class's link, the wavelength, the most the path
    can lose (``max_loss``, itemized) and the least (``min_loss_db``)."""

    direction: Direction
    wavelength_nm: int
    link: Link
    max_loss: LossResult
    min_loss_db: float

    @property
    def max_loss_db(self) -> float:
        """The most the path itself can lose, without the cable margin."""
        return self.max_loss.nominal_db

    @property
    def design_margin_db(self) -> float:
        """The cable margin the design wants to keep."""
        return self.max_loss.margin_db

    @property
    def spare_db(self) -> float:
        """What the path leaves of this direction's budget: the least of the room under the
        class maximum and the power above the sensitivity (negative: short)."""
        return min(self.sensitivity_margin_db, self.link.max_loss_db - self.max_loss_db)

    @property
    def keeps_margin(self) -> bool:
        """Whether the direction passes and still has the cable margin to spare."""
        return self.passes and at_least(self.spare_db, self.design_margin_db)

    @property
    def rx_min_dbm(self) -> float:
        """The lowest mean power at the receiver: the least launch over the most loss."""
        return self.link.launch_min_dbm - self.max_loss_db

    @property
    def rx_max_dbm(self) -> float:
        """The highest mean power at the receiver: the most launch over the least loss."""
        return self.link.launch_max_dbm - self.min_loss_db

    @property
    def sensitivity_margin_db(self) -> float:
        """Power left above the sensitivity once the path penalty is paid (negative: short)."""
        return self.rx_min_dbm - self.link.sensitivity_dbm - self.link.penalty_db

    @property
    def overload_headroom_db(self) -> float:
        """Power left below the receiver's overload (negative: overloaded)."""
        return self.link.overload_dbm - self.rx_max_dbm

    @property
    def problems(self) -> tuple[str, ...]:
        out = []
        receiver = "ONU" if self.direction == "downstream" else "OLT"
        if not at_least(self.sensitivity_margin_db, 0.0):
            out.append(f"{self.direction.capitalize()} at {self.wavelength_nm} nm: the {receiver} "
                       f"may see {fmt(self.rx_min_dbm, 'dbm')}, "
                       f"{fmt(-self.sensitivity_margin_db, 'db')} short of its sensitivity "
                       "with the path penalty.")  # fmt: skip
        if not at_least(self.overload_headroom_db, 0.0):
            out.append(f"{self.direction.capitalize()} at {self.wavelength_nm} nm: the {receiver} "
                       f"may see {fmt(self.rx_max_dbm, 'dbm')}, "
                       f"{fmt(-self.overload_headroom_db, 'db')} over its overload.")  # fmt: skip
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.problems


@dataclass(frozen=True, slots=True)
class OntBudget:
    """The path from the OLT to one ONT and its power budget in both directions."""

    ont: Hashable
    path: tuple[Hashable, ...]
    length_m: float
    pon_class: PathClass
    downstream: LinkBudget
    upstream: LinkBudget

    def link(self, direction: Direction) -> LinkBudget:
        if direction not in ("downstream", "upstream"):
            raise PonError(f"“{direction}” is not a direction (use downstream or upstream).")
        return self.downstream if direction == "downstream" else self.upstream

    @property
    def max_loss_db(self) -> float:
        """The most the path can lose, at whichever direction's wavelength loses more."""
        return max(self.downstream.max_loss_db, self.upstream.max_loss_db)

    @property
    def min_loss_db(self) -> float:
        """The least the path can lose, at whichever direction's wavelength loses less."""
        return min(self.downstream.min_loss_db, self.upstream.min_loss_db)

    @property
    def problems(self) -> tuple[str, ...]:
        """What fails, in words: the class's attenuation range, then each direction's
        sensitivity and overload."""
        low, high = self.pon_class.range_db
        out = []
        if not within(self.max_loss_db, high):
            out.append(f"The path can lose {fmt(self.max_loss_db, 'db')}, over the class maximum "
                       f"of {high:g} dB.")  # fmt: skip
        if not at_least(self.min_loss_db, low):
            out.append(f"The path can lose as little as {fmt(self.min_loss_db, 'db')}, under the "
                       f"class minimum of {low:g} dB: add an attenuator.")  # fmt: skip
        return (*out, *self.downstream.problems, *self.upstream.problems)

    @property
    def passes(self) -> bool:
        return not self.problems

    @property
    def spare_db(self) -> float:
        """What the path leaves of the budget, in whichever direction leaves less."""
        return min(self.downstream.spare_db, self.upstream.spare_db)

    @property
    def keeps_margin(self) -> bool:
        """Whether the path passes and still has the cable margin to spare both ways."""
        return self.passes and self.downstream.keeps_margin and self.upstream.keeps_margin


def ont_budgets(g: Graph, root: Hashable = "olt", *, pon_class: str = "gpon-b-plus",
                connectors_per_splitter: int = 2, end_connectors: int = 2,
                splices_per_run: int = 2, margin_db: float = DEFAULT_MARGIN_DB,
                min_fiber_db_per_km: float = 0.0,
                write: bool = True) -> dict[Hashable, OntBudget]:  # fmt: skip
    """The power budget from ``root`` to every ONT (``role == "ont"``) against a class of
    ``data/pon.toml`` (``gpon-b-plus``, ``xgs-pon-n1`` …), downstream at the class's downstream
    wavelength and upstream at its upstream one. The most loss counts the parts as
    ``ont_losses`` does; the least counts the splitters' G.671 minimum (a splitter's own
    ``min_insertion_loss_db``, else its ``insertion_loss_db``; for an unbalanced splitter or
    tap, its port's ``port_min_loss_db``, else ``port_loss_db``) and fiber at
    ``min_fiber_db_per_km``, which is 0 unless you know the cable's lowest coefficient, so the
    overload check errs safe. ``margin_db`` is the cable margin to keep: it never makes a path
    fail (``OntBudget.keeps_margin``). With ``write`` the ONT nodes get ``rx_downstream_dbm`` and
    ``rx_upstream_dbm`` (the lowest power each receiver sees) and ``budget_passes``."""
    cls = path_class(pon_class)
    try:
        require_range(min_fiber_db_per_km, "least fiber attenuation (dB/km)", 0, 5)
    except OpticalError as e:
        raise PonError(str(e)) from None
    waves: dict[Direction, int] = {}
    sides: tuple[tuple[Direction, str], ...] = (("downstream", cls.slug),
                                                ("upstream", f"{cls.slug}-up"))  # fmt: skip
    for direction, slug in sides:
        nm = POWER_PRESETS[slug].wavelength_nm
        if nm is None:  # pragma: no cover (every PON preset has a nominal wavelength)
            raise PonError(f"The {slug} preset has no wavelength.")
        waves[direction] = nm
    out = {}
    for ont, (path, meters) in _paths(g, root).items():
        links = {}
        for direction, nm in waves.items():
            loss = _path_loss(
                g, path, meters, nm, connectors_per_splitter=connectors_per_splitter,
                end_connectors=end_connectors, splices_per_run=splices_per_run,
                margin_db=margin_db, budget_db=cls.link(direction).max_loss_db,
            )  # fmt: skip
            least = _least_loss(g, path, meters, nm, min_fiber_db_per_km)
            links[direction] = LinkBudget(direction, nm, cls.link(direction), loss, least)
        b = OntBudget(ont, path, meters, cls, links["downstream"], links["upstream"])
        out[ont] = b
        if write:
            g.nodes[ont].update(rx_downstream_dbm=round(b.downstream.rx_min_dbm, 2),
                                rx_upstream_dbm=round(b.upstream.rx_min_dbm, 2),
                                budget_passes=b.passes)  # fmt: skip
    return out


def _least_loss(g: Graph, path, meters: float, wavelength_nm: float, db_per_km: float) -> float:
    return (meters / 1000 * db_per_km + sum(_splitter_losses(g, path, wavelength_nm, least=True))
            + _attenuation(g, path))  # fmt: skip


__all__ = ["LinkBudget", "OntBudget", "ont_budgets"]
