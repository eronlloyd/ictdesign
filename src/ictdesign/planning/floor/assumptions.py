"""Every value a planned hall assumes, in one list, with who confirms it (#994).

A hall's file (``planning.floor.hall_file``) may leave a lot out: the tray sizes, the floor's
ratings, the voltage of the busways. The plan then takes a default. ``assumptions`` lists each value
the best layout used and the file doesn't give, once: its unit, what rests on it, who confirms it
and where it comes from. The rules whose ``basis`` is ``assumed`` are in it too.

When somebody confirms a value, write it into the hall's file with their name and the date:

```toml
[[confirmed]]
what = "trays.row_in"
value = [24, 6]
by = "R. Diaz"
on = "2027-01-11"
```

It then counts as confirmed. When the plan uses another value later, it counts as assumed again, and
the list has both. ``what`` is the value's name in the list, which is its field in the hall's file
where it has one. A value that the file gives itself may be confirmed as well.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> best = finish(hall, search(**hall.request(), target_value=4).designs[:1])[0]
>>> found = assumptions(hall, best)
>>> row = found["trays.row_in"]
>>> row.said, row.used, row.ask
('24 × 6 in', 'Tray fill, supports and loads', 'telecom designer')
>>> hall = replace(hall, confirmed=(Confirmed("trays.row_in", (24, 6), "R. Diaz", "2027-01-11"),))
>>> assumptions(hall, best)["trays.row_in"].status
'confirmed'
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import MISSING, dataclass, fields, is_dataclass, replace
from datetime import date
from difflib import get_close_matches
from functools import cached_property
from typing import TYPE_CHECKING, Any, Literal

from ...data import by_slug, rows
from ...precision import close
from ...spaces.building_joints import joint_defaults, sure_joints
from .doors import door_ways
from .rules import FIXED, RuleError

if TYPE_CHECKING:
    from ...spaces.capacity import Parameter
    from ..power_cooling import RackLoad
    from ..structural_loads import HallLoads
    from .hall_file import HallFile
    from .hall_results import Finished
    from .hall_services import Served
    from .rules import Limit, RuleSet, Setting

__all__ = ["CONFIRMED", "HEADER", "Confirmed", "HallValue", "Register",
           "assumptions", "confirm_power", "given_fields", "marked", "structural"]  # fmt: skip

CONFIRMED = "confirmed"
HEADER = ("what", "name", "value", "unit", "used for", "who confirms it", "status", "was",
          "confirmed by", "on", "where it comes from")  # fmt: skip
PEOPLE = {  # who a discipline of spaces.capacity is, on a sheet
    "architectural": "architect",
    "structural": "structural engineer",
    "mechanical": "mechanical engineer",
    "electrical": "electrical engineer",
    "telecom": "telecom designer",
}
# the file's own, of HallFile
_NOT_LISTED = ("confirmed", "files", "folder", "given", "name", "places", "rules")

Value = bool | int | float | str | tuple[int | float, ...]


@dataclass(frozen=True, slots=True)
class Confirmed:
    """A value somebody has confirmed: ``what`` it is, by its name in the list, the ``value`` they
    confirmed, who they are (``by``) and the day (``on``), such as ``2027-01-11``."""

    what: str
    value: Value
    by: str
    on: str

    def __post_init__(self) -> None:
        if not self.by.strip():
            raise RuleError(f"{self.what}: say who confirmed it: by.")
        try:
            date.fromisoformat(self.on)
        except ValueError:
            raise RuleError(f"{self.what}: on is a day such as 2027-01-11, "
                            f"not “{self.on}”.") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class HallValue:
    """A value the plan uses. ``what`` is its name in the hall's file or in this list, ``name``
    says it in plain words, ``used`` is what rests on it, ``ask`` who confirms it and ``source``
    where it comes from.

    ``status`` is ``assumed``, ``confirmed`` (``by`` whom and ``on`` which day), or ``changed``:
    the value ``was`` another one when it was confirmed, so it counts as assumed again."""

    what: str
    name: str
    value: Value
    unit: str
    used: str
    ask: str
    source: str
    status: Literal["assumed", "confirmed", "changed"] = "assumed"
    was: Value | None = None
    by: str = ""
    on: str = ""

    @property
    def said(self) -> str:
        """The value in words, with its unit."""
        return _said(self.value, self.unit)

    @property
    def was_said(self) -> str:
        """The value that was confirmed, when it has changed since."""
        return "" if self.was is None else _said(self.was, self.unit)

    @property
    def open(self) -> bool:
        """Whether somebody still has to confirm it."""
        return self.status != CONFIRMED


@dataclass(frozen=True)
class Register:
    """The values of one layout of a ``hall``, in the order of its file."""

    hall: str
    values: tuple[HallValue, ...]

    @cached_property
    def _by_name(self) -> dict[str, HallValue]:
        return {v.what: v for v in self.values}

    def __getitem__(self, what: str) -> HallValue:
        return self._by_name[what]

    def __contains__(self, what: str) -> bool:
        return what in self._by_name

    @property
    def assumed(self) -> tuple[HallValue, ...]:
        """Those still to be confirmed, with those that changed since they were."""
        return tuple(v for v in self.values if v.open)

    @property
    def confirmed(self) -> tuple[HallValue, ...]:
        """Those that somebody confirmed and that are still the same."""
        return tuple(v for v in self.values if not v.open)

    def by_person(self) -> dict[str, tuple[HallValue, ...]]:
        """The values each person is asked for, those still assumed first.

        Returns
        -------
        dict[str, tuple[HallValue, ...]]
            By who confirms them, in alphabetical order.
        """
        out: dict[str, list[HallValue]] = {}
        for v in sorted(self.values, key=lambda v: not v.open):
            out.setdefault(v.ask, []).append(v)
        return {k: tuple(out[k]) for k in sorted(out)}

    def rows(self) -> list[tuple[str, ...]]:
        """The list as a table, for a CSV file.

        Returns
        -------
        list[tuple[str, ...]]
            ``HEADER``, then a row for each value.
        """
        return [HEADER, *((v.what, v.name, _plain(v.value), v.unit, v.used, v.ask, v.status,
                           "" if v.was is None else _plain(v.was), v.by, v.on, v.source)
                          for v in self.values)]  # fmt: skip


def _cabinets(who: str) -> str:
    return "all others" if who == "*" else who


def _said(value: Value, unit: str = "") -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str):
        return value
    if isinstance(value, tuple):
        return f"{' × '.join(f'{x:g}' for x in value)} {unit}".strip()
    if value != round(value):  # a rating keeps its decimals
        return f"{value:,.10g}{'' if unit == '°' else ' '}{unit}".strip()
    return f"{value:,.0f}{'' if unit == '°' else ' '}{unit}".strip()


def _plain(value: Value) -> str:
    """A value as the hall's file has it."""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, tuple):
        return f"[{', '.join(f'{x:.10g}' for x in value)}]"
    return value if isinstance(value, str) else f"{value:.10g}"


def _same(a: Value, b: Value) -> bool:
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(map(close, a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return close(a, b)
    return a == b


# --- the fields of a hall's file ------------------------------------------------------------


def _key(entry: Any, n: int) -> str:
    """The name of one of several tables, or its number from 1 when it has none."""
    name = entry.get("name") if isinstance(entry, Mapping) else getattr(entry, "name", "")
    return str(name or n)


def given_fields(said: Mapping[str, Any], under: str = "") -> Iterator[str]:
    """The name of every value a hall's file gives.

    Parameters
    ----------
    said
        The file, as TOML reads it.
    under
        The table it is in, with a period after it.

    Yields
    ------
    str
        Such as ``room.length_mm`` or ``assembly.MPO cord.od_mm``.
    """
    for k, v in said.items():
        at = f"{under}{k}"
        if isinstance(v, Mapping):
            yield from given_fields(v, f"{at}.")
        elif isinstance(v, list) and v and all(isinstance(x, Mapping) for x in v):
            for n, x in enumerate(v, 1):
                yield from given_fields(x, f"{at}.{_key(x, n)}.")
        else:
            yield at


def _fields(of: Any, given: frozenset[str], under: str = "", general: str = ""
            ) -> Iterator[tuple[str, str, Any, bool]]:  # fmt: skip
    """Each value of a hall's file in use: its name, the same with ``[]`` for the name of one of
    several tables, the value, and whether the file gives it."""
    for f in fields(of):
        if not under and f.name in _NOT_LISTED:
            continue
        v, at, as_ = getattr(of, f.name), f"{under}{f.name}", f"{general}{f.name}"
        if is_dataclass(v):
            yield from _fields(v, given, f"{at}.", f"{as_}.")
        elif isinstance(v, Mapping):
            yield from ((f"{at}.{k}", f"{as_}.*", x, True) for k, x in v.items())
        elif isinstance(v, tuple) and v and all(is_dataclass(x) for x in v):
            for n, x in enumerate(v, 1):
                yield from _fields(x, given, f"{at}.{_key(x, n)}.", f"{as_}[].")
        else:
            usual = f.default
            if usual is MISSING and f.default_factory is not MISSING:
                usual = f.default_factory()
            yield at, as_, v, at in given or v != usual


def _used(hall: HallFile, when: str) -> bool:
    """Whether the plan uses a value that only some halls need."""
    p = hall.power
    if when == "no-model":
        return hall.room.assumed
    if when == "new-door":
        return bool(hall.doors and hall.doors.check_in and not hall.doors.check_in.among)
    if when == "no-people":
        return bool(hall.security and hall.security.people is None)
    if when == "airflow":
        return bool(hall.underfloor and hall.underfloor.heat_kw)
    if when == "dc":  # what power racks are for
        return bool(p and p.dc and not p.mv_source)
    if when == "coolant":
        return bool(p and any(x.liquid_fraction for x in p.loads()))
    if when == "busway":
        return bool(p and any(x.supply == "ac" for x in p.loads()))
    return True


# --- what the results assume ----------------------------------------------------------------


def _found() -> dict[str, dict[str, Any]]:
    return {r["key"]: r for r in rows("hall_assumptions", "found")}


def _name_of(key: str) -> tuple[str, str]:
    """The name in the list of what the loads or the power assume, and the cabinets it is for."""
    every = _found()
    if key in every:
        return every[key]["what"], ""
    start, _, who = key.partition(" of ")
    return f"{every[f'{start} of']['what']}.{who}", who


def marked(found: Mapping[str, Parameter], confirmed: Iterable[Confirmed]) -> dict[str, Parameter]:
    """What the loads or the power assume, with the values somebody confirmed marked so.

    Parameters
    ----------
    found
        ``HallLoads.assumptions`` or ``PowerCooling.assumptions``.
    confirmed
        The hall's file's.

    Returns
    -------
    dict[str, Parameter]
        The same, in which a value confirmed as it is has the status ``confirmed``.
    """
    given = {c.what: c for c in confirmed}
    out = {}
    for key, p in found.items():
        c = given.get(_name_of(key)[0])
        ok = c is not None and _same(c.value, p.value)
        out[key] = replace(p, status=CONFIRMED) if ok else p
    return out


def _liquid_pct(load: RackLoad) -> float:
    return round(100 * load.liquid_fraction, 1)


def confirm_power(served: Served, confirmed: Sequence[Confirmed]) -> Served:
    """A hall's power and cooling with the values somebody confirmed marked so.

    Parameters
    ----------
    served
        What ``hall_services.serve`` made of it.
    confirmed
        The hall's file's.

    Returns
    -------
    Served
        A copy; the same when nothing is confirmed.
    """
    if not served.power or not confirmed:
        return served
    given = {c.what: c for c in confirmed}

    def settled(x: RackLoad) -> bool:
        both = (("it_kw", x.it_kw), ("liquid_pct", _liquid_pct(x)))
        return all((c := given.get(f"power.{f}.{x.racks}")) is not None and _same(c.value, v)
                   for f, v in both)  # fmt: skip

    return replace(served, power=replace(served.power,
                                         assumptions=marked(served.power.assumptions, confirmed)),
                   loads=tuple(replace(x, assumed=x.assumed and not settled(x))
                               for x in served.loads))  # fmt: skip


def _of_parameters(found: Mapping[str, Parameter]) -> Iterator[HallValue]:
    every = _found()
    for key, p in found.items():
        what, who = _name_of(key)
        r = every[key if key in every else f"{key.partition(' of ')[0]} of"]
        name = f"{r['name']}: {_cabinets(who)}" if who else r["name"]
        yield HallValue(what, name, p.value, r["unit"], r["used"],
                        PEOPLE.get(p.owner, p.owner), p.source)  # fmt: skip


def _of_coolant(table: str, loads: Iterable[RackLoad]) -> Iterator[HallValue]:
    """The share of each cabinet's heat the coolant takes, where the file doesn't say."""
    for x in loads:
        name = f"Heat the coolant takes: {_cabinets(x.racks)}"
        yield HallValue(f"{table}.liquid_pct.{x.racks}", name,
                        _liquid_pct(x), "%", "The coolant's flow, and the heat left to the air",
                        PEOPLE["mechanical"], x.source if x.assumed else
                        "None of it, as the hall's file gives no share")  # fmt: skip


def _of_phases(hall: HallFile) -> Iterator[HallValue]:
    """The load of each system the phases count with."""
    if hall.buildout is None:
        return
    systems = hall.structure.rack_systems if hall.structure else None
    for x in hall.buildout.loads(systems):
        if x.assumed:
            name = f"Load of a cabinet, by phase: {_cabinets(x.racks)}"
            yield HallValue(f"buildout.it_kw.{x.racks}", name,
                            x.it_kw, "kW", "The power and heat of each phase", "owner",
                            x.source)  # fmt: skip
    yield from _of_coolant("buildout", hall.buildout.loads(systems))


def _of_cables(hall: HallFile, made: Finished) -> Iterator[HallValue]:
    """What a cable's record leaves out: its diameter, its bend and the size of its pulling head."""
    from ...cabling.build import parse
    from ...cabling.cables import CABLE_TYPES

    ask = PEOPLE["telecom"]
    for name, a in hall.assemblies().items():
        used = made.design.cabling.assemblies.get(name)
        if used is None:
            continue
        record = parse(a.build)
        if a.od_mm is None and record.cable_od_mm is None:
            kind = CABLE_TYPES[record.cable or record.type].label
            yield HallValue(f"assembly.{name}.od_mm", f"Diameter of the cable: {name}",
                            used.cable.od_mm, "mm", "Tray fill and loads", ask,
                            f"Typical of {kind}")  # fmt: skip
        if a.min_bend_radius_mm is None and used.cable.min_bend_radius_mm:
            yield HallValue(f"assembly.{name}.min_bend_radius_mm",
                            f"Smallest bend of the cable: {name}", used.cable.min_bend_radius_mm,
                            "mm", "The trays' fittings", ask, "Typical of its type")  # fmt: skip
        if a.grip_od_mm is None and used.grip_od_mm:
            yield HallValue(f"assembly.{name}.grip_od_mm", f"Pulling head: {name}",
                            used.grip_od_mm, "mm", "The fill limit of the trays it is pulled "
                            "through", ask,
                            "Estimated from its connectors (cabling.pulling)")  # fmt: skip


def _of_air(hall: HallFile, made: Finished) -> Iterator[HallValue]:
    """The pressure under the floor."""
    air = made.under.airflow if made.under else None
    if air and hall.underfloor and hall.underfloor.pressure_pa is None:
        yield HallValue("underfloor.pressure_pa", "Air pressure under the floor", air.pressure_pa,
                        "Pa", "How many airflow panels are laid", PEOPLE["mechanical"],
                        "The usual one (data/raised_floors.toml)")  # fmt: skip


def _of_columns(hall: HallFile, made: Finished) -> Iterator[HallValue]:
    """Where the columns stand, when nobody knows yet."""
    if not hall.room.column_grid:
        return
    n = sum(k.kind == "column" for k in made.layout.floor.keepouts)
    yield HallValue("columns", "Columns, where the plan shows them", n, "",
                    "Where rows and corridors fit", PEOPLE["structural"],
                    "Estimated from the longest span the hall's file gives")  # fmt: skip
    yield from _of_framing(hall)


def _of_framing(hall: HallFile) -> Iterator[HallValue]:
    """The loads the first sizes of the assumed columns are worked out with."""
    want = hall.room.column_grid
    if not want or not want.framing:
        return
    system = want.system()
    used, ask = "First sizes for the columns and what spans them", PEOPLE["structural"]
    yield HallValue("room.column_grid.roof_dead_kn_m2", "Weight of the roof with its steel or "
                    "concrete", system.roof_dead_kn_m2, "kN/m²", used, ask,
                    system.source)  # fmt: skip
    if want.floors_above is None:
        yield HallValue("room.column_grid.floors_above", "Floors over the hall",
                        system.floors_above, "", used, ask,
                        f"Usual with {system.label}")  # fmt: skip
    n = system.floors_above if want.floors_above is None else want.floors_above
    if n:
        yield HallValue("room.column_grid.floor_dead_kn_m2", "Weight of each floor above",
                        system.floor_dead_kn_m2, "kN/m²", used, ask, system.source)  # fmt: skip
        if want.floor_live_kn_m2 is None:
            yield HallValue("room.column_grid.floor_live_kn_m2", "Load on each floor above",
                            system.floor_live_kn_m2, "kN/m²", used, ask,
                            system.source)  # fmt: skip
    if want.snow_kn_m2 is None:
        yield HallValue("room.column_grid.snow_kn_m2", "Snow on the roof", 0.0, "kN/m²", used, ask,
                        "Left out until the site's snow load is known")  # fmt: skip
    if want.height_mm is None:
        yield HallValue("room.column_grid.height_mm", "Height of a column", hall.room.ceiling_mm,
                        "mm", used, ask, "The room's ceiling (room.ceiling_mm)")  # fmt: skip


def _of_joints(made: Finished) -> Iterator[HallValue]:
    """How wide the building's expansion joints are, how far they move and what a splice takes."""
    from ...pathways.joints import BUILDING, joints

    sure = sure_joints(made.layout)
    every = by_slug("building_joints", "assumed")
    sliding = {j.refs[0] for j in joints(made.layout) if j.kind == BUILDING} if sure else set()
    said = {"width_mm": ("Width", "Where rows stand beside it"),
            "moves_mm": ("Movement", "The splices of what goes over it"),
            "splice_takes_mm": ("Movement one expansion splice takes, at",
                                "The splices of the trays that go over it")}  # fmt: skip
    for j in sure:
        for field in j.assumed:
            if field == "splice_takes_mm" and j.name not in sliding:
                continue
            row, (name, used) = every[field], said[field]
            name = f"{name} {j.name}" if name.endswith("at") else f"{name} of {j.name}"
            yield HallValue(f"joint.{j.name}.{field}", name, joint_defaults()[field], "mm", used,
                            PEOPLE[row["owner"]], row["source"])  # fmt: skip


def _of_above(hall: HallFile) -> Iterator[HallValue]:
    """What the rods hold to, when the file doesn't say."""
    if hall.structure is None or not hall.structure.above:
        yield HallValue("structure.above", "What things hang from overhead", "steel", "",
                        "The anchors of every rod, and their count", PEOPLE["structural"],
                        "Steel beams, the usual case (supports.strut.anchor_for)")  # fmt: skip


def _of_racking(hall: HallFile, made: Finished) -> Iterator[HallValue]:
    """What the trays on the racking may hold, and its base plates, when the file doesn't say."""
    if hall.racking is None or not (fit := made.racking):
        return
    typical = sorted({r.kg_per_m for x in fit.results for r in x.ratings if not r.given})
    if typical:
        yield HallValue("racking.tray_rating_kg_per_m", "Most a meter of each tray may hold",
                        " or ".join(f"{v:g}" for v in typical), "kg/m",
                        "The racking's steel, and the load under every post", PEOPLE["telecom"],
                        "Typical of a tray of its kind and width at its usual support span; the "
                        "maker's rating at the span built can be higher")  # fmt: skip
    if hall.racking.plate_mm is None:
        along, across = hall.racking.plate(fit.layout.racking[0].post)
        yield HallValue("racking.plate_mm", "Base plate of a post, along the row and across it",
                        f"{along:g} x {across:g}", "mm", "The room between cabinets, and the "
                        "load on the floor under it", PEOPLE["structural"],
                        "As wide as the gap in the row leaves room for")  # fmt: skip


def _of_doors(hall: HallFile, made: Finished) -> Iterator[HallValue]:
    """Where a new check-in door goes, how each door swings, and the hardware we gave it."""
    want = hall.doors.check_in if hall.doors else None
    for w in door_ways(made.layout):
        if want and not want.among and w.door == want.name:
            yield HallValue("doors.check_in.place", "Place of the check-in door",
                            f"{w.wall} wall, onto {w.name or w.onto}", "",
                            "Every walk, and the way in for cabinets", PEOPLE["architectural"],
                            "The corridor's end with the shortest walks (planning.floor.check_in)"
                            )  # fmt: skip
    for d in made.secured.doors if made.secured else ():
        if "swing" in d.assumed:
            yield HallValue(f"doors.door.{d.name}.swing", f"Way the door swings: {d.name}",
                            d.swing, "", "Its hand, and the rules for a way out",
                            PEOPLE["architectural"], "Out of the hall, the way people leave"
                            )  # fmt: skip
        if "hardware" in d.assumed:
            yield HallValue(f"security.door.{d.name}.set", f"Hardware set of the door: {d.name}",
                            d.hardware.name, "", "Its lock, its schedule and the parts list",
                            "security designer",
                            f"Our proposal for its use, {d.use} (data/hall_door_security.toml)",
                            )  # fmt: skip


def _of_rules(rules: RuleSet) -> Iterator[HallValue]:
    every: list[Setting | Limit] = [*rules.settings, *rules.limits]
    for r in every:
        if r.basis != "assumed" or r.ask == FIXED:
            continue
        yield HallValue(f"rules.{r.id}", r.name, rules.value(r.id), rules.unit(r.id),
                        "A rule every layout keeps", r.ask,
                        r.source or (f"Tied to {r.tied_to}" if r.tied_to else r.why))  # fmt: skip


def structural(hall: HallFile, made: Finished) -> HallLoads:
    """The structural loads of a layout, also when the hall's file has no ``[structure]``: every
    rating is then assumed.

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        A design, as ``hall_results.finish`` made it.

    Returns
    -------
    HallLoads
        The loads and their checks.
    """
    from .hall_results import loads_of
    from .structure import HallStructure

    if hall.structure is None:
        hall = replace(hall, structure=HallStructure())
    found = loads_of(hall, made)
    assert found is not None  # it has a [structure] now
    return found


def assumptions(hall: HallFile, made: Finished, rules: RuleSet | None = None,
                loads: HallLoads | None = None) -> Register:  # fmt: skip
    """Every value a layout uses that the hall's file doesn't give, with what was confirmed.

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        The best design, as ``hall_results.finish`` made it.
    rules
        The rules, when they were read already.
    loads
        Its ``structural`` loads, when they were worked out already.

    Returns
    -------
    Register
        The values.

    Raises
    ------
    RuleError
        Something confirmed isn't a value the plan uses, or is confirmed twice.
    """
    rules = rules or hall.ruleset()
    loads = loads or structural(hall, made)
    of = {r["field"]: r for r in rows("hall_assumptions", "value")}
    every: dict[str, HallValue] = {}
    said: dict[str, Value] = {}
    if hall.structure is None:  # its sheet still checks the loads
        from .structure import HallStructure

        hall = replace(hall, structure=HallStructure())
    for at, general, v, given in _fields(hall, frozenset(hall.given)):
        r = of.get(general)
        if given:
            said[at] = v
        elif r and v is not None and _used(hall, r.get("when", "")):
            every[at] = HallValue(at, _with_name(r["name"], at, general), v, r["unit"], r["used"],
                                  r["ask"], r["source"])  # fmt: skip
    power = made.served.power if made.served else None
    more = [
        _of_columns(hall, made),
        _of_joints(made),
        _of_above(hall),
        _of_racking(hall, made),
        _of_doors(hall, made),
        _of_cables(hall, made),
        _of_air(hall, made),
        _of_parameters(loads.assumptions),
    ]
    if power and hall.power:
        more += [_of_parameters(power.assumptions), _of_coolant("power", hall.power.loads())]
    if made.ways:
        more.append(_of_parameters(made.ways.assumptions))
    more += [_of_phases(hall), _of_rules(rules)]
    for x in more:
        for value in x:
            if value.what not in said:
                every.setdefault(value.what, value)
    return Register(hall.name, tuple(_confirmed(hall.confirmed, every, said, of)))


def _with_name(name: str, at: str, general: str) -> str:
    """A value's name, with the one of several tables it is in."""
    if "[]" not in general:
        return name
    match = re.fullmatch(re.escape(general).replace(r"\[\]", r"\.(.+)"), at)
    return f"{name}: {match[1]}" if match else name


def _confirmed(confirmed: Sequence[Confirmed], every: Mapping[str, HallValue],
               said: Mapping[str, Value], of: Mapping[str, Mapping[str, Any]]
               ) -> list[HallValue]:  # fmt: skip
    """The values with what was confirmed of them, then those the file gives that were confirmed."""
    out, seen = dict(every), set()
    for c in confirmed:
        if c.what in seen:
            raise RuleError(f"confirmed: {c.what} is there twice: keep the last one.")
        seen.add(c.what)
        value = every.get(c.what)
        if value is None and c.what in said:
            r = of.get(c.what, {"name": c.what, "unit": "", "used": "The hall's file gives it",
                                "ask": c.by})  # fmt: skip
            value = HallValue(c.what, r["name"], said[c.what], r["unit"], r["used"], r["ask"],
                              "The hall's file")  # fmt: skip
        if value is None:
            near = get_close_matches(c.what, [*every, *said], n=1)
            hint = f" Is it {near[0]}?" if near else ""
            raise RuleError(f"confirmed: this plan uses nothing called {c.what}.{hint} The list "
                            "of assumed values has the name of each.")  # fmt: skip
        same = _same(c.value, value.value)
        out[c.what] = replace(value, status="confirmed" if same else "changed", by=c.by, on=c.on,
                              was=None if same else c.value)  # fmt: skip
    return list(out.values())
