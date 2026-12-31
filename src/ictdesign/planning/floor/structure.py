"""What a planned hall puts on its structure, from the ``[structure]`` of its file (#980).

``HallStructure`` is what the file says: the kind of floor, the structural engineer's ratings, what
the cabinets weigh when full, and the other loads on the building. ``check_structure`` hands it to
``planning.structural_loads`` with a finished layout, and ``said`` and ``notes`` put what it found
in ``ictutils hall-plan``. The guide
[Check a hall's structural loads](https://www.ictdesign.dev/howto/structural-loads/) uses it.

>>> want = HallStructure("slab-on-grade", rack_systems={"GPU*": "dgx-gb200"}, weight_kg={"*": 900})
>>> [(w.racks, w.weight_kg, w.assumed) for w in want.weights()]
[('GPU*', 1471.9, True), ('*', 900, False)]
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ...supports.strut import SupportError, anchor_for
from ..reference import PlanningError
from ..structural_loads import (
    FloorRatings,
    HallLoads,
    LoadType,
    RackWeight,
    load_types,
    structural_loads,
)
from .rules import RuleError

if TYPE_CHECKING:
    from ...spaces.capacity import Parameter
    from ...spaces.floor import Layout
    from ...supports.makers_grids import Hung
    from ...supports.racking import PostLoad
    from ..power_cooling import Gear
    from .equipment import EquipmentRoutes
    from .pod_cables import PodCabling
    from .raised import RaisedHall

__all__ = ["HallStructure", "check_structure", "notes", "said"]


@dataclass(frozen=True, slots=True)
class HallStructure:
    """What carries the hall, and what stands on it.

    ``floor`` is the slab, ``slab-on-grade`` or ``suspended-slab``; with a ``[raised_floor]`` it is
    the slab under it. ``above`` is what everything overhead hangs from, ``steel`` beams, a
    ``concrete`` slab or a metal ``deck``, and so what anchors its rods get: clamps on steel are
    assumed until it is given. ``concentrated_kn`` is what it carries on one point and
    ``hanging_kn_m2`` what may hang from the structure above; ``source`` names the engineer's
    drawing or letter. The room has the other two ratings, ``distributed_kn_m2`` and ``rolling_kn``.
    Each one that nobody gives is assumed.

    ``rack_systems`` names the rack-scale system some cabinets are, for its weight, and
    ``weight_kg`` gives the weight of others when full: by kind or by name, ``*`` for any letters,
    the first that fits, systems first. ``kg_per_m`` is what busways weigh, ``impact_factor`` what a
    wheel's load is multiplied by, and ``loads`` what the engineers gave for the other loads on the
    building, by ``load_types``' slugs, such as ``snow``.
    """

    floor: str = "suspended-slab"
    concentrated_kn: float | None = None
    hanging_kn_m2: float | None = None
    source: str = ""
    rack_systems: dict[str, str] = field(default_factory=dict)
    weight_kg: dict[str, float] = field(default_factory=dict)
    kg_per_m: dict[str, float] = field(default_factory=dict)
    impact_factor: float | None = None
    loads: dict[str, str] = field(default_factory=dict)
    above: str = ""

    def __post_init__(self) -> None:
        if self.floor == "raised-floor":
            raise RuleError("floor is the slab's: slab-on-grade or suspended-slab. A raised floor "
                            "has its own table, [raised_floor].")  # fmt: skip
        try:
            anchor_for(self.above)
        except SupportError as e:
            raise RuleError(f"above: {e}") from None
        try:
            self.ratings()
            self.weights()
            self.load_types()
        except PlanningError as e:
            raise RuleError(str(e)) from None

    def ratings(self, *, distributed_kn_m2: float | None = None, rolling_kn: float | None = None,
                raised: bool = False) -> FloorRatings:  # fmt: skip
        """The ratings, with the room's two.

        Parameters
        ----------
        distributed_kn_m2
            What the floor carries spread evenly.
        rolling_kn
            What it carries on one wheel.
        raised
            Whether a raised floor stands on it.

        Returns
        -------
        FloorRatings
            The ratings; None for each one nobody gave.
        """
        return FloorRatings("raised-floor" if raised else self.floor, distributed_kn_m2,
                            self.concentrated_kn, rolling_kn, self.hanging_kn_m2,
                            self.source)  # fmt: skip

    def weights(self, more: Mapping[str, float] | None = None) -> tuple[RackWeight, ...]:
        """What the cabinets weigh, the first that fits first.

        Parameters
        ----------
        more
            Weights from elsewhere, such as ``[raised_floor]``, for cabinets with none here.

        Returns
        -------
        tuple[RackWeight, ...]
            The weights: a system's is assumed, and one the file gives is not.
        """
        own = [RackWeight.of_system(racks, slug) for racks, slug in self.rack_systems.items()]
        given = [*self.weight_kg.items(), *(more or {}).items()]
        return (*own, *(RackWeight(r, kg, "The hall's file", assumed=False) for r, kg in given))

    def load_types(self) -> tuple[LoadType, ...]:
        """Every type of load on the building, with the values its engineers gave."""
        return load_types(self.loads)


def check_structure(want: HallStructure, layout: Layout, ratings: FloorRatings, *,
                    kinds: Mapping[str, str], weight_kg: Mapping[str, float] | None = None,
                    cabling: PodCabling | None = None, routes: Sequence[EquipmentRoutes] = (),
                    raised: RaisedHall | None = None, posts: Sequence[PostLoad] = (),
                    gear: Sequence[Gear] = (), hung: Sequence[Hung] = ()
                    ) -> HallLoads:  # fmt: skip
    """Check a finished layout against what carries it.

    Parameters
    ----------
    want
        What the hall's file says.
    layout
        The layout, with its racking up.
    ratings
        ``want.ratings``, with the room's two.
    kinds
        The kind of each cabinet, by its name.
    weight_kg
        Weights for cabinets with none in ``want``.
    cabling
        The cables in its trays.
    routes
        The routes of each load that has to get in.
    raised
        The raised floor under it.
    posts
        What each racking post puts on the floor.
    gear
        The cooling units and power racks on it.
    hung
        The devices over it, by what their rods and poles hold.

    Returns
    -------
    HallLoads
        The loads, the checks and what was assumed.

    Raises
    ------
    RuleError
        Something in ``want`` can't be used.
    """
    try:
        return structural_loads(layout, want.weights(weight_kg), ratings, cabling=cabling,
                                routes=routes, raised=raised, posts=posts, kinds=kinds,
                                kg_per_m=want.kg_per_m,
                                impact_factor=want.impact_factor, gear=gear, hung=hung)  # fmt: skip
    except PlanningError as e:
        raise RuleError(f"structure: {e}") from None


def said(want: HallStructure, found: HallLoads) -> dict[str, Any]:
    """What the check found, as plain data.

    Parameters
    ----------
    want
        What the hall's file says.
    found
        What ``check_structure`` found.

    Returns
    -------
    dict
        The ``floor``, whether it is ``ok``, each of the ``checks`` with its ``load``, its
        ``rating``, and whether that is ``assumed`` and ``governs``, the ``average_kn_m2``, what is
        still ``assumed``, and the ``other_loads`` on the building: who supplies each, and its
        ``value`` once they gave it.
    """
    return {"floor": want.floor, "ok": found.ok,
            "checks": [{"check": c.name, "of": c.of, "load": c.load_value,
                        "rating": c.rating_value, "unit": c.unit, "used_pct": c.used_pct,
                        "ok": c.ok, "assumed": c.assumed, "governs": c.governs}
                       for c in found.checks],
            "average_kn_m2": found.average_kn_m2,
            "assumed": [{"what": p.note, "ask": p.owner} for p in _open(found)],
            "other_loads": [{"load": t.name, "chapter": t.chapter, "supplier": t.supplier,
                             "value": t.value} for t in want.load_types()]}  # fmt: skip


def _open(found: HallLoads) -> list[Parameter]:
    """What nobody has confirmed yet."""
    return [p for p in found.assumptions.values() if p.status != "confirmed"]


def notes(found: HallLoads) -> list[str]:
    """What the check found, in sentences.

    Parameters
    ----------
    found
        What ``check_structure`` found.

    Returns
    -------
    list[str]
        How many checks passed, what didn't, and what is still assumed.
    """
    # what a raised floor's own check says is in the notes on that floor
    wrong = [p for p in found.problems if not p.kind.startswith("raised-floor ")]
    passed = sum(c.ok for c in found.checks)
    out = [f"structural loads: {passed} of {len(found.checks)} checks pass."]
    out += [p.message for p in wrong]
    if _open(found):
        out.append("the structural loads still assume "
                   + "; ".join(p.note for p in _open(found)) + ".")  # fmt: skip
    return out
