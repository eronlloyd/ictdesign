"""Size halls from a compute requirement as copies of one module.

``plan_halls(requirement, module)`` runs the planner (``planning.modules.compose``) with its
``Hall`` step building halls of ``module`` copies: the compute racks fill each copy in turn,
phase by phase, and a hall holds as many whole copies as its rack limit allows. It gives the
capacity plan, as ``compose`` does, with each hall's copies stamped on a near-square grid and
a floor for each hall the size of that grid, so the module checks, roll-ups, sheets and IFC
work on the halls the planner sized.

>>> from ictdesign.modules import module, plan_halls
>>> from ictdesign.planning import Requirement
>>> from ictdesign.spaces.capacity import report
>>> need = Requirement("Pod study", system="dgx-gb200", gpus=1152, availability="F3",
...                    utility_kw=8000, phases=2)
>>> h = plan_halls(need, module("pod-ai-10x40"))
>>> {hall: [c.key for c in copies] for hall, copies in h.copies.items()}
{'DH-1': ['module:POD-1', 'module:POD-2']}
>>> [r.name for r in h.plan.spaces[0].rows]
['POD-1 A', 'POD-1 B', 'POD-2 A', 'POD-2 B']
>>> h.layouts["DH-1"].floor.outline[2], report(h.plan).problems
((6000, 4540), ())

Each phase's 8 compute racks fill a pod's row A and three places of its row B, and the next
phase starts a pod of its own. The
plan's racks take the compute system's profile (``data/planning.toml``); the copies keep the
module's own, so their roll-up is the module as designed, not as loaded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..spaces.floor import Floor, Layout, rect
from .stamps import Module, footprint

if TYPE_CHECKING:
    from ..parts.assembly import Occurrence
    from ..planning.modules import Requirement, Step
    from ..spaces.capacity import CapacityPlan

__all__ = ["ModuleHalls", "plan_halls"]


@dataclass
class ModuleHalls:
    """The planner's capacity ``plan``, each hall's module ``copies`` and a ``layouts`` floor
    for each hall, without the copies (``flatten``, ``stamped_plan`` and ``module_ifc`` put
    them on)."""

    plan: CapacityPlan
    copies: dict[str, list[Occurrence]] = field(default_factory=dict)
    layouts: dict[str, Layout] = field(default_factory=dict)


def plan_halls(requirement: Requirement, module: Module, steps: list[Step] | None = None, *,
               racks_per_hall: int | None = None, circulation_fraction: float | None = None,
               copy_prefix: str = "", revision: str = "") -> ModuleHalls:  # fmt: skip
    """The halls a requirement needs, built of copies of ``module``.

    Parameters
    ----------
    requirement
        The requirement.
    module
        The module the halls are built of, with racks and a ``size_mm``.
    steps
        Other planner steps with settings of their own (``Power(...)``); a ``Hall`` among
        them is replaced.
    racks_per_hall
        The most racks a hall holds; the planning default otherwise.
    circulation_fraction
        The share of area added to each hall for circulation; the planning default otherwise.
    copy_prefix
        The copies' names (``POD`` gives ``POD-1``); the module's kind in capitals by default.
    revision
        The plan's revision.

    Returns
    -------
    ModuleHalls
        The plan, each hall's copies and its floor.
    """
    from ..planning.modules import Hall, compose_draft

    hall = Hall(racks_per_hall=racks_per_hall, circulation=circulation_fraction, module=module,
                copy_prefix=copy_prefix)  # fmt: skip
    given = [s for s in (steps or []) if not isinstance(s, Hall)] + [hall]
    draft = compose_draft(requirement, given, revision=revision)
    layouts = {}
    for name, copies in draft.stamps.items():
        x1 = max(p[0] for c in copies for p in footprint(c))
        y1 = max(p[1] for c in copies for p in footprint(c))
        layouts[name] = Layout(Floor(name, rect(0, 0, x1, y1)))
    return ModuleHalls(draft.plan, dict(draft.stamps), layouts)
