"""Parameter sweeps: compose a requirement over a range of settings and compare the options.

``sweep(requirement, ranges)`` composes one capacity plan for every combination of the
settings in ``ranges``, reports and checks it, and scores it against ``OBJECTIVES``. A key in
``ranges`` is a field of the ``Requirement`` (``availability``, ``gpus``, ``utility_kw``) or
a module's setting as ``Module.setting`` (``Hall.racks_per_row``, ``Power.block_kw``). An
option with an error is infeasible: its problems say why.

Every objective is a number to make smaller: the floor's area, the area per MW of IT, the
facility load, the UPS modules and CDUs, the power and cooling provided but not used at the
phase (stranded), the halls, and the floor a test fit takes (``fit_floor_m2``, the plan's
floor where the sweep does not test fit). ``pareto`` keeps the feasible options no other
option beats on every objective, ``rank`` orders them by weighted, normalized scores, and
``table`` and ``csv`` lay them out to compare. ``search`` finds the smallest (or largest)
value of one setting that is feasible, by bisection, where feasibility changes once along
the values.

>>> from ictdesign.planning import Requirement
>>> need = Requirement("B200", system="dgx-b200", sus=4, utility_kw=3000)
>>> options = sweep(need, {"availability": ["F2", "F3", "F4"], "Hall.racks_per_row": [8, 16]})
>>> for o in options[::2]:
...     print(o.label(), o.feasible, round(o.scores["floor_m2"]), o.scores["ups_modules"])
availability=F2, Hall.racks_per_row=8 True 923 3.0
availability=F3, Hall.racks_per_row=8 True 922 3.0
availability=F4, Hall.racks_per_row=8 True 1204 4.0
>>> [o.label() for o in pareto(options, ["floor_m2", "ups_modules"])]
['availability=F3, Hall.racks_per_row=16']
>>> search(need, "utility_kw", range(1000, 4001, 100)).settings
{'utility_kw': 2600}
"""

from __future__ import annotations

import csv as _csv
import io
import itertools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, fields, replace
from typing import Any, Protocol, cast

from .._compat import keywords
from ..problems import Problem as BaseProblem
from ..spaces.capacity import CapacityPlan, CapacityReport, Problem, number, report
from .fit import Fit, fit_layout
from .modules import DEFAULT_MODULES, Module, Requirement, compose
from .reference import PlanningError

__all__ = ["OBJECTIVES", "Option", "Scored", "sweep", "evaluate", "pareto", "rank", "table", "csv",
           "search"]  # fmt: skip


class Scored(Protocol):
    """What ``pareto``, ``rank``, ``table`` and ``csv`` read of an option: its ``settings``,
    ``scores``, ``problems`` and ``error``, and whether it is ``feasible``. ``Option`` is one;
    other sweeps, such as ``network.pon.pol.compare``, give their own."""

    @property
    def settings(self) -> dict: ...

    @property
    def scores(self) -> dict[str, float]: ...

    @property
    def problems(self) -> Sequence[BaseProblem]: ...

    @property
    def error(self) -> str: ...

    @property
    def feasible(self) -> bool: ...


def _floor_m2(o: Option) -> float:
    return sum(number(f.area_m2) for f in o.built()[0].floors if f.area_m2 is not None)


def _halls(o: Option) -> list:
    return [s for s in o.built()[0].spaces if s.kind == "computer-room"]


def _stranded(o: Option, names: tuple[str, ...], load) -> float:
    """Capacity provided to the spaces with racks less the load on them at the phase."""
    plan, r = o.built()
    loads = {s.name: s for s in r.spaces}
    total = 0.0
    for s in plan.spaces:
        if s.name not in loads or not s.rows:
            continue
        provided = sum(number(getattr(s, n)) for n in names if getattr(s, n) is not None)
        total += max(0.0, provided - load(loads[s.name]))
    return total


def _m2_per_mw(o: Option) -> float:
    it_kw = o.built()[1].it_kw
    return _floor_m2(o) / (it_kw / 1000) if it_kw else 0.0


OBJECTIVES: dict[str, Callable[[Option], float]] = {
    "floor_m2": _floor_m2,
    "white_space_m2": lambda o: sum(number(s.area_m2) for s in _halls(o) if s.area_m2),
    "m2_per_mw": _m2_per_mw,
    "facility_kw": lambda o: o.built()[1].facility_kw or 0.0,
    "ups_modules": lambda o: o.built()[1].ups_modules or 0,
    "cdu_modules": lambda o: o.built()[1].cdu_modules or 0,
    "stranded_power_kw": lambda o: _stranded(o, ("power_kw",), lambda s: s.it_kw),
    "stranded_cooling_kw": lambda o: _stranded(o, ("air_cooling_kw", "liquid_cooling_kw"),
                                               lambda s: s.air_kw + s.liquid_kw),
    "halls": lambda o: len(_halls(o)),
    "fit_floor_m2": lambda o: o.fit.floor_m2 if o.fit else _floor_m2(o),
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Option:
    """One combination of settings: the ``settings`` swept, the plan composed from them and
    its report, its ``problems`` and ``scores``, and its test ``fit`` when the sweep asked
    for one. ``error`` says why a combination could not
    be composed at all (then ``plan`` and ``report`` are None)."""

    settings: dict
    plan: CapacityPlan | None
    report: CapacityReport | None
    problems: tuple[Problem, ...] = ()
    scores: dict[str, float] = field(default_factory=dict)
    error: str = ""
    fit: Fit | None = None

    @property
    def feasible(self) -> bool:
        """Composed, with no problem of severity ``error``."""
        return not self.error and not any(p.severity == "error" for p in self.problems)

    def built(self) -> tuple[CapacityPlan, CapacityReport]:
        """The plan and its report, or a ``PlanningError`` that says why there are none."""
        if self.plan is None or self.report is None:
            raise PlanningError(f"This option was not composed: {self.error or 'no plan'}.")
        return self.plan, self.report

    def label(self) -> str:
        """The settings as ``key=value`` pairs."""
        return ", ".join(f"{k}={v}" for k, v in self.settings.items())


def _split(settings: dict, modules: Sequence[Module]) -> tuple[dict, list[Module]]:
    """The settings for the requirement, and the modules with theirs applied."""
    names: dict[str, type[Any]] = {cls.__name__: cls for cls in DEFAULT_MODULES}
    names.update({type(m).__name__: type(m) for m in modules})
    req: dict = {}
    by_module: dict[str, dict] = {}
    for key, value in settings.items():
        if "." in key:
            name, attr = key.split(".", 1)
            cls = names.get(name)
            if cls is None or attr not in {f.name for f in fields(cls)}:
                raise PlanningError(f"“{key}” is not a module setting; give a Module setting "
                                    f"as Hall.racks_per_row, from "
                                    f"{', '.join(sorted(names))}.")  # fmt: skip
            by_module.setdefault(name, {})[attr] = value
        else:
            if key not in {f.name for f in fields(Requirement)}:
                raise PlanningError(f"“{key}” is not a field of Requirement.")
            req[key] = value
    out: list[Module] = []
    for m in modules:
        out.append(replace(cast(Any, m), **by_module.pop(type(m).__name__, {})))
    out += [names[name](**attrs) for name, attrs in by_module.items()]
    return req, out


@keywords("modules", "phase", "objectives", "fit")
def evaluate(requirement: Requirement, settings: dict | None = None,
             *, modules: Sequence[Module] = (), phase: int | None = None,
             objectives: Iterable[str] | None = None, fit: bool = False) -> Option:  # fmt: skip
    """One option: the requirement and modules with ``settings`` applied, composed,
    reported at ``phase`` and scored on ``objectives`` (every one of ``OBJECTIVES`` by
    default). With ``fit``, the plan is laid out by ``planning.fit.fit_layout`` too, and the
    layout's problems count with the plan's.

    Parameters
    ----------
    requirement
        The requirement.
    settings
        Module settings and requirement fields to apply.
    modules
        The modules to start from.
    phase
        The phase to report at; every phase by default.
    objectives
        The objectives to score; every one by default.
    fit
        Whether to test fit the plan too.

    Returns
    -------
    Option
        The option.

    Raises
    ------
    PlanningError
        A setting is not a module setting or a requirement field.
    """
    settings = dict(settings or {})
    try:
        req, mods = _split(settings, modules)
        plan = compose(replace(requirement, **req), mods)
    except PlanningError as exc:
        if "not a" in str(exc):  # a misspelled setting is the caller's error, not an option's
            raise
        return Option(settings, None, None, error=str(exc))
    r = report(plan, phase)
    f = fit_layout(plan) if fit else None
    o = Option(settings, plan, r, r.problems + (f.problems if f else ()), fit=f)
    for name in objectives or OBJECTIVES:
        o.scores[name] = float(OBJECTIVES[name](o))
    return o


@keywords("modules", "phase", "objectives", "fit")
def sweep(requirement: Requirement, ranges: dict[str, Iterable],
          *, modules: Sequence[Module] = (), phase: int | None = None,
          objectives: Iterable[str] | None = None, fit: bool = False) -> list[Option]:  # fmt: skip
    """Every combination of the values in ``ranges``, in order, each an ``Option``
    composed, checked at ``phase`` and scored. ``modules`` are the modules to start from;
    with ``fit``, each option is test fit as well (``evaluate``).

    Parameters
    ----------
    requirement
        The requirement.
    ranges
        The values to try, by setting.
    modules
        The modules to start from.
    phase
        The phase to report at; every phase by default.
    objectives
        The objectives to score; every one by default.
    fit
        Whether to test fit each option too.

    Returns
    -------
    list[Option]
        The options, in order.
    """
    keys = list(ranges)
    unknown = set(objectives or ()) - set(OBJECTIVES)
    if unknown:
        raise PlanningError(f"Unknown objective {', '.join(sorted(unknown))}; use "
                            f"{', '.join(OBJECTIVES)}.")  # fmt: skip
    return [
        evaluate(
            requirement,
            dict(zip(keys, values, strict=True)),
            modules=modules,
            phase=phase,
            objectives=objectives,
            fit=fit,
        )
        for values in itertools.product(*(list(ranges[k]) for k in keys))
    ]


def pareto[S: Scored](options: Iterable[S], objectives: Sequence[str]) -> list[S]:
    """The feasible options that no other feasible option matches or beats on every one of
    ``objectives`` while beating on at least one, in their order.

    Parameters
    ----------
    options
        The options.
    objectives
        The objectives.

    Returns
    -------
    list[Option]
        The front, in order.
    """
    feasible = [o for o in options if o.feasible]

    def beats(a: S, b: S) -> bool:
        pairs = [(a.scores[k], b.scores[k]) for k in objectives]
        return all(x <= y for x, y in pairs) and any(x < y for x, y in pairs)

    return [o for o in feasible if not any(beats(p, o) for p in feasible if p is not o)]


def rank[S: Scored](options: Iterable[S], weights: dict[str, float]) -> list[S]:
    """The feasible options, best first, by the weighted sum of their scores, each score
    scaled to 0 (the best option's) to 1 (the worst's) so that units do not matter.

    Parameters
    ----------
    options
        The options.
    weights
        Each objective's weight.

    Returns
    -------
    list[Option]
        The feasible options, best first.
    """
    feasible = [o for o in options if o.feasible]
    span = {}
    for k in weights:
        values = [o.scores[k] for o in feasible]
        span[k] = (min(values, default=0.0), max(values, default=0.0))

    def cost(o: S) -> float:
        total = 0.0
        for k, w in weights.items():
            lo, hi = span[k]
            total += w * ((o.scores[k] - lo) / (hi - lo) if hi > lo else 0.0)
        return total

    return sorted(feasible, key=cost)


def table(options: Iterable[Scored], objectives: Sequence[str] | None = None) -> list[dict]:
    """One row per option: its settings, whether it is feasible, its scores and its error
    problems, ready for ``csv`` or a pandas DataFrame.

    Parameters
    ----------
    options
        The options.
    objectives
        The objectives to list; every one scored by default.

    Returns
    -------
    list[dict]
        One row per option.
    """
    rows = []
    for o in options:
        row = dict(o.settings)
        row["feasible"] = o.feasible
        for k in objectives or o.scores:
            row[k] = o.scores.get(k)
        errors = [p.message for p in o.problems if p.severity == "error"]
        row["problems"] = "; ".join([o.error] if o.error else errors)
        rows.append(row)
    return rows


def csv(options: Iterable[Scored], objectives: Sequence[str] | None = None) -> str:
    """The ``table`` as CSV text.

    Parameters
    ----------
    options
        The options.
    objectives
        The objectives to list; every one scored by default.

    Returns
    -------
    str
        The CSV text.
    """
    rows = table(options, objectives)
    out = io.StringIO()
    if rows:
        w = _csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return out.getvalue()


@keywords("modules", "phase", "largest", "fit")
def search(
    requirement: Requirement,
    key: str,
    values: Sequence,
    *,
    modules: Sequence[Module] = (),
    phase: int | None = None,
    largest: bool = False,
    fit: bool = False,
) -> Option | None:
    """The option at the smallest of ``values`` (sorted) that is feasible, or with
    ``largest`` the largest, found by bisection: feasibility must change only once along the
    values, as it does for a utility's capacity (more is never worse) or a GPU count on a
    fixed site (more is never better). None when no value is feasible. With ``fit``, each
    option tried is test fit as well.

    Parameters
    ----------
    requirement
        The requirement.
    key
        The setting to search.
    values
        The values to try.
    modules
        The modules to start from.
    phase
        The phase to report at; every phase by default.
    largest
        Whether to find the largest feasible value instead of the smallest.
    fit
        Whether to test fit each option too.

    Returns
    -------
    Option | None
        The option, or None.
    """
    values = sorted(values)
    if not values:
        return None

    def at(i: int) -> Option:
        return evaluate(requirement, {key: values[i]}, modules=modules, phase=phase, fit=fit)

    ok = (lambda o: o.feasible) if not largest else (lambda o: not o.feasible)
    lo, hi = 0, len(values)  # the first index where ok() holds is in [lo, hi]
    found: dict[int, Option] = {}
    while lo < hi:
        mid = (lo + hi) // 2
        found[mid] = at(mid)
        if ok(found[mid]):
            hi = mid
        else:
            lo = mid + 1
    i = lo if not largest else lo - 1
    if not 0 <= i < len(values):
        return None
    o = found.get(i) or at(i)
    return o if o.feasible else None
