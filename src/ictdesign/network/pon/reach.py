"""How far each ONT is from the OLT, and which limit on reach binds it first.

Three limits cap how far an ONT can be:

* the class's **fiber distance** (``max_fiber_km`` in ``data/pon.toml``: 20 km for GPON B+,
  60 km for C+, 40 km for the XGS-PON classes);
* the system's **logical reach**, the most its higher layers range (60 km for GPON, from
  G.984.2 Table 2a; XGS-PON sets none apart from fiber distance, G.9807.1 clause 5.6);
* the **power budget**: the fiber the path could still add before either direction runs out
  of margin, from ``ont_budgets`` at the coefficient of that direction's wavelength.

Across the port, the **differential distance** (the farthest ONT less the nearest) must fit a
category of the system (``gpon``, 20 km; XGS-PON ``dd20`` or ``dd40``). A larger category
allows a larger downstream path penalty (2 dB for DD40), which the budget pays for the ONTs past
20 km. ``port_reach`` names, for each ONT, the limit with the least room left.

>>> from ictdesign.network.pon import gpon, port_reach
>>> plan = gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
>>> r = port_reach(plan, pon_class="gpon-b-plus")
>>> o = r.onts["ont-1"]
>>> o.fiber_km, o.limit, round(o.spare_km, 1)
(2.46, 'power budget', 6.0)
>>> r.differential_km, r.category.slug, r.passes
(0.0, 'gpon', True)

A 1:8 has budget to spare, so the class's 20 km of fiber binds first:

>>> o = port_reach(gpon([8], feeder_m=2000), pon_class="gpon-b-plus").onts["ont-1"]
>>> o.limit, round(o.spare_km, 2), round(o.room_km["power budget"], 2)
('fiber distance', 17.95, 27.95)
"""

from collections.abc import Hashable
from dataclasses import dataclass

from ..._compat import keywords
from ...draw.graph import Graph
from ...optical.budget import DEFAULT_MARGIN_DB, WAVELENGTHS
from ...precision import at_least, fmt, within
from .budget import ont_budgets
from .classes import (
    DifferentialDistance,
    PathClass,
    PonError,
    differential_distances,
    path_class,
)

_BASE_DIFFERENTIAL_KM = 20.0  # the distance past which a larger category's penalty applies


@dataclass(frozen=True, slots=True)
class OntReach:
    """One ONT's fiber distance and the room each limit leaves it, in km."""

    ont: Hashable
    fiber_km: float
    room_km: dict[str, float]  # limit name -> km left (negative: over)

    @property
    def limit(self) -> str:
        """The limit with the least room: ``fiber distance``, ``logical reach`` or ``power
        budget``."""
        return min(self.room_km, key=lambda k: self.room_km[k])

    @property
    def spare_km(self) -> float:
        """The fiber the ONT could still add before its binding limit (negative: over)."""
        return self.room_km[self.limit]

    @property
    def passes(self) -> bool:
        return at_least(self.spare_km, 0.0)


@dataclass(frozen=True, slots=True)
class PortReach:
    """Every ONT's reach on one OLT port, and the port's differential distance."""

    pon_class: PathClass
    onts: dict[Hashable, OntReach]
    differential_km: float
    category: DifferentialDistance | None  # the one the port is planned to, if any fits

    @property
    def problems(self) -> tuple[str, ...]:
        out = []
        if self.category is None:
            largest = max(d.max_km for d in differential_distances(self.pon_class.system.slug))
            out.append(f"The ONTs differ by {fmt(self.differential_km, 'km')} of fiber, more than "
                       f"the largest differential distance of {largest:g} km.")  # fmt: skip
        elif not within(self.differential_km, self.category.max_km):
            cat = self.category
            out.append(f"The ONTs differ by {fmt(self.differential_km, 'km')} of fiber, more than "
                       f"{cat.slug.upper()} allows ({cat.max_km:g} km).")  # fmt: skip
        for o in self.onts.values():
            if not o.passes:
                out.append(f"{o.ont} at {o.fiber_km:g} km is {fmt(-o.spare_km, 'km')} past its "
                           f"{o.limit}.")  # fmt: skip
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.problems


@keywords(
    "pon_class",
    "differential",
    "connectors_per_splitter",
    "end_connectors",
    "splices_per_run",
    "margin_db",
    "write",
)
def port_reach(g: Graph, root: Hashable = "olt", *, pon_class: str = "gpon-b-plus",
               differential: str = "", connectors_per_splitter: int = 2,
               end_connectors: int = 2, splices_per_run: int = 2,
               margin_db: float = DEFAULT_MARGIN_DB, write: bool = True) -> PortReach:  # fmt: skip
    """The reach of every ONT (``role == "ont"``) on the port at ``root`` against ``pon_class``,
    and the port's differential distance against ``differential`` (a category slug such as
    ``dd20`` or ``dd40``; by default the smallest the port fits). The loss counts as in
    ``ont_budgets``. With ``write`` the ONT nodes get ``fiber_km``, ``reach_limit`` and
    ``reach_spare_km``."""
    cls = path_class(pon_class)
    cats = differential_distances(cls.system.slug)
    budgets = ont_budgets(g, root, pon_class=pon_class,
                          connectors_per_splitter=connectors_per_splitter,
                          end_connectors=end_connectors, splices_per_run=splices_per_run,
                          margin_db=margin_db, write=False)  # fmt: skip
    km = {n: b.length_m / 1000 for n, b in budgets.items()}
    spread = max(km.values()) - min(km.values()) if km else 0.0
    if differential:
        chosen = next((d for d in cats if d.slug == differential), None)
        if chosen is None:
            known = ", ".join(d.slug for d in cats)
            raise PonError(f"“{differential}” is not a differential distance category of "
                           f"{cls.system.name} (use {known}).")  # fmt: skip
        category: DifferentialDistance | None = chosen
    else:
        category = next((d for d in cats if within(spread, d.max_km)), None)
    extra_penalty_db = max(0.0, (category.downstream_penalty_db if category else 0.0)
                           - cls.downstream.penalty_db)  # fmt: skip

    onts = {}
    for n, b in budgets.items():
        room = {"fiber distance": cls.max_fiber_km - km[n]}
        if cls.system.max_logical_reach_km is not None:
            room["logical reach"] = cls.system.max_logical_reach_km - km[n]
        spare = []
        for link in (b.downstream, b.upstream):
            left = min(link.sensitivity_margin_db, cls.max_loss_db - link.max_loss_db)
            if link.direction == "downstream" and km[n] > _BASE_DIFFERENTIAL_KM:
                left -= extra_penalty_db
            spare.append(left / WAVELENGTHS[link.wavelength_nm][1])
        room["power budget"] = min(spare)
        onts[n] = OntReach(n, round(km[n], 6), room)
        if write:
            g.nodes[n].update(fiber_km=onts[n].fiber_km, reach_limit=onts[n].limit,
                              reach_spare_km=round(onts[n].spare_km, 2))  # fmt: skip
    return PortReach(cls, onts, round(spread, 6), category)


__all__ = ["OntReach", "PortReach", "port_reach"]
