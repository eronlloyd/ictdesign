"""Plan a data hall from a compute requirement: requirements as building blocks in code.

* ``reference``: the BICSI 002 availability classes, the compute systems a rack holds and
  planning defaults, from ``data/planning.toml``.
* ``modules``: a ``Requirement`` and the ICT, electrical, mechanical and architectural
  modules that ``compose`` into a ``spaces.capacity.CapacityPlan``.
* ``fit``: a floor layout generated from a plan, checked, and compared with it (``drift``).
* ``sweep``: compose a requirement over ranges of settings, score the options, keep the
  Pareto front, rank them and search one setting for the smallest or largest that fits.
* ``review``: the review set of a plan, its floor plan, section, elevation, power single
  line, cooling and network schematics and capacity stack, as SVG or one PDF.
* ``case``: a study in one TOML case file, run end to end (``ictutils plan CASE.toml``).
* ``graphs``: the plan as space, power, cooling and network graphs, with single points of
  failure, disjoint paths and N−1 failure analysis, and export to NetworkX or Topologic.
* ``floor``: hall templates, a data hall as fields dealt with a fabric's SUs, annotated with
  SU numbers and dimensions and checked against the design conventions (#761); and
  ``floor.rules``, rule files that judge and rank hall designs (#980).
* ``power_cooling``: CDUs, power racks and busways on a hall's plan, with the load of each row
  and pod against what feeds it, and the heat density of each pod (#980).
* ``fitted_hall``: whole fitted racks on a floor, with their load, heat, coolant, connections
  and materials summed by row, room and product (#1041).
* ``fitted_planner``: fitted racks as the cabinets of the hall planner, and its layouts sorted by
  what the building can power and cool (#1041).
* ``structural_loads``: what a hall's cabinets, the equipment rolling in and the trays overhead
  put on its floor and roof, held against their ratings (#980).
* ``trays``: the cable tray an AI fabric takes per route class, sized per MW of IT load like
  power and cooling (``tray_capacity``), and its fiber scaling factor (``fiber_scaling``).
* ``deployment``: the tasks that build a site, on a calendar: the critical path, each task's
  float, the hold points, and the schedule as a table and a bar chart.

The roadmap for the planning tool is #197.
"""

from . import case, floor, graphs, power_cooling, review, structural_loads, trays
from .fit import Fit, drift, fit_layout
from .graphs import Failure, n_minus_1, power_graph, single_points_of_failure, space_graph
from .modules import (
    DEFAULT_MODULES,
    Compute,
    Cooling,
    Draft,
    Hall,
    Network,
    Power,
    Requirement,
    Step,
    Support,
    compose,
)
from .reference import (
    CLASSES,
    AvailabilityClass,
    PlanningError,
    availability_class,
    availability_classes,
    default,
    system,
)
from .review import review_pdf, review_set
from .sweep import OBJECTIVES, Option, evaluate, pareto, rank, search, sweep, table

__all__ = ["Requirement", "Draft", "Step", "Compute", "Network", "Hall", "Power", "Cooling",
           "Support", "DEFAULT_MODULES", "compose", "CLASSES", "AvailabilityClass",
           "PlanningError", "availability_class", "availability_classes", "system",
           "default", "OBJECTIVES", "Option", "sweep", "evaluate", "pareto", "rank", "table",
           "search", "Fit", "fit_layout", "drift", "review", "review_set", "review_pdf",
           "case", "graphs", "power_graph", "space_graph", "single_points_of_failure", "Failure",
           "n_minus_1", "trays", "floor", "power_cooling",
           "structural_loads"]  # fmt: skip


def __getattr__(name: str) -> object:
    if name == "Module":  # renamed Step in 0.7 (#548); warns, and goes in the next minor version
        from . import modules

        return modules.Module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
