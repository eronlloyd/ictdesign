"""Slack stores and loops (#605, R12; rows L1 to L5 of #534).

A **slack store** is a place where cable can be coiled: a vertical cable manager's slack spools
or a slack bay beside a cabinet (``at="rack:A01"``), or a tray's coil zone (``at="pathway:Feed"``).
It has the least coil diameter it gives (``coil_diameter_mm``, the spool's) and how much cable it
holds (``capacity_mm``, of cable length, every cable of a bundle counted).

A cable asks for slack (``Ask``) at its ``a`` or ``b`` end, or ``before-riser``: before the
first change of level on its way. ``place`` takes each cable of an assignment in the order it
was routed and puts each of its loops in a store:

* **At an end** (L1): a store at that end's rack. The loop's length adds to the cable's.
* **Before a riser** (L5): the last store on the way before the first riser edge, never one
  after it; a store at the ``a`` rack counts as the first place on the way.
* **Coil diameter** (L2): a store whose coil is under twice the cable's least bend radius
  (``pathways.routing.bend_radius``) is refused for it, and the next store tried; with none
  left, a problem names the stores refused and why.
* **Capacity** (L3): stores fill in assignment order; a store too full for a loop is passed
  over for the next, and the problem names it.
* **Droops** (L4): with ``droop_mm``, each drop over a waterfall gains a service loop of that
  length, coiled round the larger of the waterfall's radius and the cable's bend radius.

Every row's numbers are the caller's, so a plan states what it used.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import Request, assign
>>> from ictdesign.routing.catalog import hall
>>> lay = hall(1, 3)
>>> a = assign(build(lay), lay, [Request("C1", "rack:R000", "rack:R002",
...                                      CableLine.of("cat6a", 1))])
>>> s = place(a, [Store("VCM-R000", "rack:R000", coil_diameter_mm=150, capacity_mm=60000)],
...           [Ask("C1", 3000, "a")])
>>> s.loops[0].store, s.loops[0].length_mm, s.length_mm("C1") - a.route("C1").length_mm
('VCM-R000', 3000, 3000)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..pathways.routing import bend_radius
from ..problems import Problem as BaseProblem
from .graph import RoutingError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .assign import Assignment


WHERE = ("a", "b", "before-riser")
STORE_KINDS = ("spools", "slack-bay", "coil-zone")


@dataclass(frozen=True, slots=True)
class Store:
    """A place to coil slack: its ``name``, where it is (``at``: a rack key, for spools or a
    slack bay beside that rack, or ``pathway:<name>`` for a coil zone on that tray), its
    ``kind``, the coil diameter it gives and the cable length it holds."""

    name: str
    at: str
    coil_diameter_mm: float
    capacity_mm: int
    kind: str = "spools"

    def __post_init__(self):
        if self.kind not in STORE_KINDS:
            raise RoutingError(f"Store {self.name}: kind is one of {', '.join(STORE_KINDS)}.")
        if not self.at.startswith(("rack:", "pathway:")):
            raise RoutingError(f"Store {self.name}: at is a rack key or pathway:<name>.")
        if self.coil_diameter_mm <= 0 or self.capacity_mm <= 0:
            raise RoutingError(f"Store {self.name}: coil_diameter_mm and capacity_mm are > 0.")


@dataclass(frozen=True, slots=True)
class Ask:
    """Slack asked for: ``length_mm`` of it on cable ``cable``, at its ``a`` or ``b`` end or
    ``before-riser``."""

    cable: str
    length_mm: int
    where: str = "a"

    def __post_init__(self):
        if self.where not in WHERE:
            raise RoutingError(f"Slack for {self.cable}: where is one of {', '.join(WHERE)}.")
        if self.length_mm <= 0:
            raise RoutingError(f"Slack for {self.cable}: length_mm must be more than 0.")


@dataclass(frozen=True, slots=True)
class Loop:
    """A loop placed: the ``cable``, the ``store`` (or the waterfall's key, for a droop), its
    ``length_mm`` (each cable of a bundle), the coil diameter, and ``where`` it was asked."""

    cable: str
    store: str
    length_mm: int
    coil_diameter_mm: float
    where: str


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Slack that found no store: ``kind`` ``no-store``, the cable in ``refs``."""


@dataclass(frozen=True)
class Plan:
    """What ``place`` did: the ``loops`` placed (in assignment order), the ``droops`` at
    waterfalls, the ``problems``, each store's cable length ``used`` and each cable's route
    length (``routed``)."""

    loops: tuple[Loop, ...]
    droops: tuple[Loop, ...]
    problems: tuple[Problem, ...]
    used: dict[str, int]
    routed: dict[str, int]

    def length_mm(self, cable: str) -> int:
        """Cable ``cable``'s length: its route, slack at both ends, loops and droops."""
        extra = sum(lp.length_mm for lp in (*self.loops, *self.droops) if lp.cable == cable)
        return self.routed[cable] + extra


def _position(route, store: Store) -> int | None:
    """Where on ``route`` the store sits, as an edge index: -1 at its ``a`` rack, the last edge
    on its pathway, len(edges) at its ``b`` rack; None when it is not on the way."""
    if store.at == route.a:
        return -1
    if store.at == route.b:
        return len(route.edges)
    name = store.at.removeprefix("pathway:")
    at = [i for i, e in enumerate(route.edges) if e.pathway == name and e.kind == "run"]
    return at[-1] if at else None


def place(assignment: Assignment, stores: Sequence[Store], asks: Sequence[Ask], *,
          droop_mm: int = 0) -> Plan:  # fmt: skip
    """Put each slack loop asked for in a store, cable by cable in the order ``assignment``
    (``routing.assign``) placed them, and a droop of ``droop_mm`` at each waterfall a cable
    drops over; see the module for the rules.

    Parameters
    ----------
    assignment
        The cables assigned (``routing.assign``).
    stores
        The slack stores, tried in the order given where two are as good.
    asks
        The slack asked for.
    droop_mm
        The service loop at each waterfall drop, 0 for none.

    Returns
    -------
    Plan
        The loops, droops, problems and what each store holds.

    Raises
    ------
    RoutingError
        If two stores share a name, or an ask names a cable that was not assigned.
    """
    names = [s.name for s in stores]
    if len(set(names)) != len(names):
        raise RoutingError("Two slack stores share a name.")
    placed = {p.request.name: p for p in assignment.placed}
    for ask in asks:
        if ask.cable not in placed:
            raise RoutingError(f"Slack asked for {ask.cable}, which was not assigned.")
    used = dict.fromkeys(names, 0)
    loops: list[Loop] = []
    droops: list[Loop] = []
    problems: list[Problem] = []
    routed: dict[str, int] = {}
    for p in assignment.placed:
        r, line = p.route, p.request.cable
        if r is None:
            continue
        name = p.request.name
        routed[name] = r.length_mm
        bend, _ = bend_radius(line)
        need = 2 * (bend or 0.0)
        for ask in (a for a in asks if a.cable == name):
            riser = next((i for i, e in enumerate(r.edges) if e.kind == "riser"), None)
            ranked = []
            for k, s in enumerate(stores):
                at = _position(r, s)
                if at is None:
                    continue
                if (ask.where == "a" and s.at != r.a) or (ask.where == "b" and s.at != r.b):
                    continue
                if ask.where == "before-riser" and (riser is None or at >= riser):
                    continue
                ranked.append((-at if ask.where == "before-riser" else 0, k, s))
            why = []
            for _, _, s in sorted(ranked, key=lambda t: t[:2]):
                coil = ask.length_mm * line.count
                if s.coil_diameter_mm < need:
                    why.append(
                        f"{s.name}'s {s.coil_diameter_mm:g} mm coils are under the "
                        f"{need:g} mm this cable needs (twice its bend radius)"
                    )
                    continue
                if used[s.name] + coil > s.capacity_mm:
                    why.append(
                        f"{s.name} has {s.capacity_mm - used[s.name]} mm left of "
                        f"{s.capacity_mm} mm, under the {coil} mm asked"
                    )
                    continue
                used[s.name] += coil
                loops.append(Loop(name, s.name, ask.length_mm, s.coil_diameter_mm, ask.where))
                break
            else:
                where = {"a": f"at {r.a}", "b": f"at {r.b}",
                         "before-riser": "before its riser"}[ask.where]  # fmt: skip
                if ask.where == "before-riser" and riser is None:
                    where = "before a riser, but its way has none"
                reason = "; ".join(why) or "no store there"
                problems.append(Problem("no-store", f"{name}: no store for {ask.length_mm} mm "
                                        f"of slack {where}: {reason}.", refs=(name,)))  # fmt: skip
        if droop_mm > 0:
            for e in r.edges:
                if e.kind == "drop" and e.plane == "vertical" and e.radius_mm:
                    d = 2 * max(float(e.radius_mm), bend or 0.0)
                    droops.append(Loop(name, e.key, droop_mm, d, "droop"))
    return Plan(tuple(loops), tuple(droops), tuple(problems), used, routed)


__all__ = ["STORE_KINDS", "WHERE", "Ask", "Loop", "Plan", "Problem", "Store", "place"]
