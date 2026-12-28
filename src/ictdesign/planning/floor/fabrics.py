"""Fabrics over one hall: which are turned on, and what each does to the trays (#980, #994).

A hall carries the cables of several networks, or fabrics: production, storage, out-of-band
management (OOBM). Each ``planning.floor.pod_cables.PodCable`` names the ``fabric`` it belongs to,
and ``cabling`` lays them all together. A ``Scenario`` is a named list of fabrics that are on.
``compare`` puts scenarios side by side: how many cables each has, its fullest tray, whether that
keeps the limit, and which fabric adds most to it. Every cable keeps its way whatever else is on,
so what tells two scenarios apart is only the fabrics turned on.

``add_fabrics`` draws each fabric on a layer of its own over a plan, and ``cable_list`` gives every
cable with its fabric, for a file.

A hall's file names the fabrics and the scenarios, and can take a fabric from a map file that
several halls share (``planning.floor.hall_file``).

>>> from ictdesign.planning.floor.hall_file import example, example_texts, loads
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> text = example_texts()[0].replace("[[cable]]", '[[cable]]\\nfabric = "Production"') + '''
... [[assembly]]
... name = "Patch cord"
... build = "8P8C -> 8P8C, Cat6A, 30 m"
...
... [[cable]]
... fabric = "OOBM"
... assembly = "Patch cord"
... a = "GPU*"
... b = "NET"
... quantity = 30
... within = "su"
... '''
>>> hall, rules = loads(text), example().ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> for x in compare(laid, hall.scenarios(), rules):
...     print(x.scenario.name, x.cables, x.tray, x.fill_pct, x.keeps, x.adds_most)
Production alone 56064 Corridor 2 backbone tray 22.3 True Production
OOBM alone 7680 Row 1 tray 4.42 True OOBM
All fabrics 63744 Row 12 tray 23.59 True Production
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase

from ...draw import Drawing, Layer, Rect, Text, text_width
from ...precision import within
from .pod_cables import PodCabling, PodStretch, tray_strip
from .rules import RuleError, RuleSet

__all__ = ["ALL", "Scenario", "ScenarioFill", "add_fabrics", "cable_list", "compare"]

ALL = "All fabrics"
COLORS = ("#8e3fc7", "#e8590c", "#009aa6", "#c2185b", "#9a7d00", "#4a5bd4")
EDGE_MM = 25  # the white line round a strip, so that it stands out on any fill color
OTHER = "#8a8f98"  # a fabric past the last color
COLUMNS = ("fabric", "assembly", "from", "to", "quantity", "tray_tier", "length_m")


@dataclass(frozen=True, slots=True)
class Scenario:
    """A ``name`` for some ``fabrics`` turned on together."""

    name: str
    fabrics: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.fabrics:
            raise RuleError(f"{self.name}: a scenario turns on at least one fabric.")


@dataclass(frozen=True, slots=True)
class ScenarioFill:
    """What a ``scenario`` does to the trays: how many ``cables`` it has, and the stretch of tray
    nearest its limit (``at``), with that ``limit_pct``, None where nothing limits it. ``adds``
    gives each fabric's part of the cable area there, in percent. ``keeps`` says whether every
    tray keeps its limit."""

    scenario: Scenario
    cables: int
    at: PodStretch
    limit_pct: float | None
    keeps: bool
    adds: Mapping[str, float]

    @property
    def tray(self) -> str:
        """The name of the tray nearest its limit."""
        return self.at.fill.pathway

    @property
    def fill_pct(self) -> float:
        """How full that tray is."""
        return self.at.fill.fill_pct

    @property
    def adds_most(self) -> str:
        """The fabric with the most cable area there."""
        return max(self.adds, key=lambda f: self.adds[f])


def compare(cabling: PodCabling, scenarios: Iterable[Scenario],
            rules: RuleSet | None = None) -> list[ScenarioFill]:  # fmt: skip
    """Put scenarios side by side over one plan.

    Parameters
    ----------
    cabling
        The cables of every fabric, from ``pod_cables.cabling``.
    scenarios
        Which fabrics are on in each.
    rules
        A rule file whose limits on the trays' fill count beside the standard's.

    Returns
    -------
    list[ScenarioFill]
        One for each scenario, in order.

    Raises
    ------
    RuleError
        A scenario names a fabric that has no cables here, or its cables use no tray.
    """
    out = []
    for s in scenarios:
        try:
            on = cabling.on(*s.fabrics)
        except RuleError as e:
            raise RuleError(f"{s.name}: {e}") from None
        every = [(x, _limit(x, rules)) for x in on.stretches()]
        if not every:
            raise RuleError(f"{s.name}: its cables use no tray.")
        at, limit = max(every, key=lambda e: e[0].fill.fill_pct / (e[1] or 100))
        area = on.area_mm2(at)
        whole = sum(area.values())
        keeps = all(most is None or within(x.fill.fill_pct, most) for x, most in every)
        out.append(ScenarioFill(s, sum(r.quantity for r in on.runs), at, limit, keeps,
                                {f: 100 * a / whole for f, a in area.items()}))  # fmt: skip
    return out


def _limit(x: PodStretch, rules: RuleSet | None) -> float | None:
    """The least fill, in percent, that the standard or a rule allows a stretch of tray."""
    f = x.fill
    found = [f.limit_pct]
    for r in rules.limits if rules else ():
        if r.at_most is None or not fnmatchcase(f.pathway, r.args.get("pathway", "*")) or (
                r.args.get("tray_tier") not in (None, f.tier)):  # fmt: skip
            continue
        if r.measure == "tray_fill_pct":
            found.append(r.at_most)
        elif r.measure == "limit_used_pct" and f.limit_pct is not None:
            found.append(f.limit_pct * r.at_most / 100)
    return min((v for v in found if v is not None), default=None)


def cable_list(cabling: PodCabling) -> list[tuple[str | int | float, ...]]:
    """Every cable with its fabric, as rows for a file.

    Parameters
    ----------
    cabling
        The cables.

    Returns
    -------
    list[tuple]
        The names of the columns, then one row for each fabric, assembly, tray tier and pair of
        cabinets: how many cables, and how long each has to be.
    """
    out: list[tuple[str | int | float, ...]] = [COLUMNS]
    for x in cabling.runs:
        r = cabling.routes[x.route]
        out.append((x.fabric, x.assembly, r.a, r.b, x.quantity, x.tray_tier,
                    round(r.length_mm / 1000, 3)))  # fmt: skip
    return out


def add_fabrics(d: Drawing, cabling: PodCabling, scenario: str = "", *,
                order: Sequence[str] = ()) -> Drawing:  # fmt: skip
    """Draw which trays each fabric uses on a floor plan, each fabric as a strip of its own color
    on a layer of its own, with a key below the plan.

    Parameters
    ----------
    d
        The plan of the cabling's layout, from ``spaces.floor.floor_plan``.
    cabling
        The cables that are turned on.
    scenario
        The scenario's name, to write in the key.
    order
        Every fabric the hall has, on or not, so that a fabric keeps its color and its place in
        the tray from one scenario to the next. The cabling's own by default.

    Returns
    -------
    Drawing
        The plan, with the fabrics added.
    """
    order = tuple(dict.fromkeys((*order, *cabling.fabrics)))
    on = cabling.fabrics
    d.layers.setdefault("fabrics", Layer(label="Fabrics"))
    layer = {f: f"fabrics/{n}" for n, f in enumerate(order, 1) if f in on}
    color = {f: COLORS[n] if n < len(COLORS) else OTHER for n, f in enumerate(order)}
    for f, name in layer.items():
        d.layers.setdefault(name, Layer(label=f))
        for tray, spans in cabling.spans(f).items():
            for a, b in spans:
                box = tray_strip(cabling, tray, a, b, 2 * order.index(f) + 1, 2 * len(order) + 1)
                d.add(Rect(box[0], box[1], box[2] - box[0], box[3] - box[1], fill=color[f],
                           stroke="#ffffff", width=EDGE_MM, layer=name,
                           title=f"{f}: {tray}"))  # fmt: skip
    bounds = d.bounds()
    if bounds is None:
        return d
    x, _, right, y = bounds
    size = max((right - x) / 140, 150)
    y += size * 1.5
    says = f"Scenario: {scenario or ALL}. Fabrics in each tray:"
    d.add(Text(x, y + size / 2, says, size, anchor="start", layer="fabrics"))
    x += text_width(says, size) + size
    for f, name in layer.items():
        says = f"{f} ({sum(r.quantity for r in cabling.runs if r.fabric == f):,} cables)"
        d.add(Rect(x, y, size * 1.5, size, fill=color[f], layer=name))
        d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=name))
        x += size * 3.5 + text_width(says, size)
    return d
