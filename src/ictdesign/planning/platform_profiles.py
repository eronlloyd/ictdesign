"""How a hall measures up to what an OCP platform asks of it, attribute by attribute (#935).

A platform is a set of requirements from one document, in ``data/platform_profiles.toml``: the OCP
Ready colocation guidelines (``ocp-colo``), the hall of the Open Data Center design principles
(``ocp-ml``) and Project Deschutes' hot aisle containment (``deschutes-redmond-hac``).
``check_platform`` measures a layout, and gives each attribute a grade with the clause that asks
for it:

* ``optimum``: it meets the better of two values, where the document has two;
* ``acceptable``: it meets the value that is good enough;
* ``not-acceptable``: it doesn't;
* ``not-known``: nobody has said, such as a floor with no rating. It never counts as a pass.

It measures the aisles, the ways across all the rows, the rows, the cabinets, the ceiling,
the floor's ratings and height, and the doors that equipment comes in by. What else a document asks,
such as power feeds or ramps, isn't in the layout, so it isn't graded. ``check_hall`` takes the
ratings and the raised floor from the hall's own file, and ``ictutils hall-profile`` does the same
from a command line. The how-to guide
[Check a hall against an OCP platform](https://www.ictdesign.dev/howto/check-a-hall-against-ocp/)
uses them.

``spaces.hall.check_profile`` is the quicker check of a layout while it is drawn: aisles, pitch,
power density and the load of a rack, with no grades.

>>> from ictdesign.planning.structural_loads import FloorRatings
>>> from ictdesign.spaces.floor import Floor, Layout, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 9000), ceiling_mm=4000))
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y, facing in (("A", 2000, "south"), ("B", 4370, "north")):
...     racks = [Rack(kind, name=f"{row}{i}") for i in range(1, 11)]
...     _ = hall.row(racks, (3000, y), facing=facing, group=RackGroup(row.lower(), row))
>>> report = check_platform(hall, "ocp-colo", ratings=FloorRatings(distributed_kn_m2=12))
>>> [(f.clause, f.measured, f.grade) for f in report.findings if f.grade != "not-known"]
... # doctest: +NORMALIZE_WHITESPACE
[('4.02', '12 kN/m²', 'optimum'), ('4.04', '4000 mm', 'acceptable'),
 ('4.05', 'no access floor', 'optimum'), ('6.04', '1300 mm', 'acceptable')]
>>> report.ok, report.grade
(True, 'acceptable')
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

from .._frozen import read_only
from ..data import LENGTH_MM, rows, value
from ..geometry.plan import Box, Point, bounding_box
from ..precision import at_least, fmt, within
from ..problems import Problem
from ..spaces.floor import Layout, PlacedRack, Structure
from ..spaces.rack_views import frame
from ..units import ft_to_m
from .reference import PlanningError
from .structural_loads import FloorRatings

if TYPE_CHECKING:
    from ..spaces.raised_floor import Panel
    from .floor.hall_file import HallFile

__all__ = ["GRADES", "MEASURES", "Attribute", "Finding", "Grade", "Platform", "PlatformReport",
           "check_hall", "check_platform", "platform", "platforms"]  # fmt: skip

Grade = Literal["optimum", "acceptable", "not-acceptable", "not-known"]
GRADES: tuple[Grade, ...] = ("optimum", "acceptable", "not-acceptable", "not-known")
"""The grades, the best first."""

MEASURES = {
    "dock_width": "mm",
    "dock_height": "mm",
    "door_width": "mm",
    "door_height": "mm",
    "floor_rolling": "kn",
    "floor_uniform": "kn_m2",
    "floor_point": "kn",
    "ceiling": "mm",
    "access_floor": "mm",
    "access_floor_air": "mm",
    "cold_aisle_least": "mm",
    "hot_aisle_least": "mm",
    "hot_aisle_most": "mm",
    "cross_way_widest": "mm",
    "cross_way_second": "mm",
    "row_length_least": "mm",
    "cabinet_depth_most": "mm",
    "cabinet_height_most": "mm",
    "cabinet_height_least": "mm",
}
"""What ``check_platform`` measures in a hall, with the unit of each."""

_UNITS = {"mm": LENGTH_MM | {"ft": ft_to_m(1000.0)}, "kn": {"kn": 1.0}, "kn_m2": {"kn_m2": 1.0}}
_ROUNDING_MM = 1.0  # layouts are in whole millimeters, and inches seldom come out whole


_TEXT = {"kn": "kN", "kn_m2": "kN/m²"}


def _said(v: float, unit: str) -> str:
    return fmt(v, unit) if unit == "mm" else f"{round(v, 2):g} {_TEXT[unit]}"


@dataclass(frozen=True, slots=True)
class Attribute:
    """One thing a platform asks: its ``name``, the ``clause`` that has it, and the ``measure`` it
    is held against (``MEASURES``, which has its ``unit``). ``acceptable_value`` is good enough
    and ``optimum_value`` better, None when the document has one value only. They are the least
    that will do, or with ``most`` the most. Under ``notes_below_value`` it is acceptable, but the
    document asks the site to explain it. ``basis`` says how the requirement is read."""

    platform: str
    clause: str
    name: str
    measure: str
    acceptable_value: float
    optimum_value: float | None = None
    notes_below_value: float | None = None
    most: bool = False
    basis: str = ""
    source: str = ""

    @property
    def unit(self) -> str:
        """``mm``, ``kn`` or ``kn_m2``."""
        return MEASURES[self.measure]

    def grade(self, value: float) -> Grade:
        """The grade of what was measured.

        Parameters
        ----------
        value
            The value, in ``unit``.

        Returns
        -------
        Grade
            ``optimum``, ``acceptable`` or ``not-acceptable``.
        """
        if self.optimum_value is not None and self._meets(value, self.optimum_value):
            return "optimum"
        return "acceptable" if self._meets(value, self.acceptable_value) else "not-acceptable"

    def _meets(self, value: float, asked: float) -> bool:
        slack = _ROUNDING_MM if self.unit == "mm" else 0.0
        if self.most:
            return within(value, asked + slack)
        return at_least(value, asked - slack)


@dataclass(frozen=True, slots=True)
class Platform:
    """A platform: its ``slug``, its ``name``, the ``attributes`` it asks for in the document's
    order, and its ``source``."""

    slug: str
    name: str
    attributes: tuple[Attribute, ...]
    source: str = ""


@dataclass(frozen=True, slots=True)
class Finding:
    """The ``grade`` a hall reaches for one ``attribute``. ``value`` is what was measured, None when
    it isn't known or there is nothing to measure, and ``measured`` the same in words. ``where``
    says at what place, or why it isn't known, and ``note`` what the document adds."""

    attribute: Attribute
    grade: Grade
    value: float | None
    measured: str
    where: str = ""
    note: str = ""

    @property
    def clause(self) -> str:
        """The clause that asks for it."""
        return self.attribute.clause

    def asked(self, grade: Literal["acceptable", "optimum"] = "acceptable") -> str:
        """What the document asks for a grade, in words; empty when it has no such grade.

        Parameters
        ----------
        grade
            The grade.

        Returns
        -------
        str
            Such as ``at least 1200 mm``.
        """
        a = self.attribute
        v = a.acceptable_value if grade == "acceptable" else a.optimum_value
        if v is None:
            return ""
        return f"{'at most' if a.most else 'at least'} {_said(v, a.unit)}" if v else "any"


@dataclass(frozen=True)
class PlatformReport:
    """A hall held against a ``platform``: one of the ``findings`` for each attribute that applies
    to it, in the document's order."""

    platform: Platform
    findings: tuple[Finding, ...]

    def of(self, grade: Grade) -> tuple[Finding, ...]:
        """The findings with a grade.

        Parameters
        ----------
        grade
            The grade.

        Returns
        -------
        tuple[Finding, ...]
            Those findings.
        """
        return tuple(f for f in self.findings if f.grade == grade)

    @property
    def ok(self) -> bool:
        """Whether nothing measured is below acceptable. What isn't known doesn't count against it,
        so read ``of("not-known")`` too."""
        return not self.of("not-acceptable")

    @property
    def grade(self) -> Grade:
        """The lowest grade of all that was measured: ``not-known`` when nothing was. Where a
        document has one value only, meeting it counts for both grades."""
        known = [f for f in self.findings if f.grade != "not-known"]
        if not known:
            return "not-known"
        if any(f.grade == "not-acceptable" for f in known):
            return "not-acceptable"
        two = [f for f in known if f.attribute.optimum_value is not None]
        return "optimum" if two and all(f.grade == "optimum" for f in two) else "acceptable"

    def problems(self, want: Literal["acceptable", "optimum"] = "acceptable") -> list[Problem]:
        """What falls short, each naming its clause; what isn't known is a warning.

        Parameters
        ----------
        want
            The grade the hall should reach.

        Returns
        -------
        list[Problem]
            The problems, in the document's order. ``kind`` is the attribute's measure.
        """
        out = []
        for f in self.findings:
            a = f.attribute
            severity: Literal["error", "warning"] = "error"
            short = f.grade == "not-acceptable" or (
                want == "optimum" and f.grade == "acceptable" and a.optimum_value is not None
            )
            asked = f.asked(want) or f.asked()
            if f.grade == "not-known":
                severity = "warning"
                message = f"{a.name}: not known, as {f.where}; {a.clause} asks for {asked}."
            elif short:
                at = f" ({f.where})" if f.where else ""
                message = f"{a.name}: {f.measured}{at}; {a.clause} asks for {asked}."
            else:
                continue
            out.append(Problem(a.measure, message, (), severity, a.source))
        return out

    def table(self) -> list[tuple[str, str, str, str, str]]:
        """A line for each finding: its clause, its name, what was measured, what is asked for, and
        its grade."""
        return [(f.clause, f.attribute.name, f.measured, "; optimum ".join(
                 x for x in (f.asked(), f.asked("optimum")) if x), f.grade)
                for f in self.findings]  # fmt: skip

    def to_data(self) -> dict[str, Any]:
        """The report as plain data, for JSON."""
        return {"platform": self.platform.slug, "name": self.platform.name, "ok": self.ok,
                "grade": self.grade,
                "findings": [{"clause": f.clause, "name": f.attribute.name,
                              "measure": f.attribute.measure, "unit": f.attribute.unit,
                              "value": f.value, "acceptable": f.attribute.acceptable_value,
                              "optimum": f.attribute.optimum_value, "most": f.attribute.most,
                              "grade": f.grade, "where": f.where, "note": f.note,
                              "basis": f.attribute.basis, "source": f.attribute.source}
                             for f in self.findings]}  # fmt: skip


# --- the data ------------------------------------------------------------------------------


@cache
@read_only
def platforms() -> dict[str, Platform]:
    """The platforms in ``data/platform_profiles.toml``, by slug.

    >>> list(platforms())
    ['ocp-colo', 'deschutes-redmond-hac', 'ocp-ml']
    """
    asked: dict[str, list[Attribute]] = {}
    for r in rows("platform_profiles", "attribute"):
        units = _UNITS[MEASURES[r["measure"]]]
        least = value(r, "acceptable", units)
        if least is None:
            raise PlanningError(f"{r['platform']} {r['clause']}: no acceptable value.")
        asked.setdefault(r["platform"], []).append(
            Attribute(r["platform"], r["clause"], r["name"], r["measure"], least,
                      value(r, "optimum", units), value(r, "notes_below", units),
                      r.get("sense") == "most", r.get("basis", ""), r["source"]))  # fmt: skip
    return {r["slug"]: Platform(r["slug"], r["name"], tuple(asked[r["slug"]]), r["source"])
            for r in rows("platform_profiles", "platform")}  # fmt: skip


def platform(slug: str) -> Platform:
    """A platform by its slug.

    Parameters
    ----------
    slug
        Such as ``ocp-colo``.

    Returns
    -------
    Platform
        The platform.

    Raises
    ------
    PlanningError
        There is none of that slug.
    """
    found = platforms().get(slug)
    if found is None:
        raise PlanningError(f"No platform “{slug}”; there are: {', '.join(platforms())}.")
    return found


# --- what a hall measures ------------------------------------------------------------------


Measured = tuple[float | None, str]  # the value, and where it is or why it isn't known


def _rows(layout: Layout) -> dict[str, tuple[PlacedRack, Box]]:
    """Each row's first cabinet and its box, turned so that every row runs along x."""
    by: dict[str, list[PlacedRack]] = {}
    for p in layout.racks:
        if p.group:
            by.setdefault(p.group.slug, []).append(p)
    out = {}
    for name, racks in by.items():
        x0, y0, x1, y1 = bounding_box([pt for p in racks for pt in (p.box_mm[:2], p.box_mm[2:])])
        along_x = racks[0].facing in ("north", "south")
        out[name] = (racks[0], (x0, y0, x1, y1) if along_x else (y0, x0, y1, x1))
    return out


def _walls(outline: Sequence[Point], y: float) -> list[float]:
    """Where the line at ``y`` goes through a room's walls, in order."""
    out = []
    for (ax, ay), (bx, by) in pairwise([*outline, outline[0]]):
        if (ay <= y) != (by <= y):
            out.append(ax + (y - ay) * (bx - ax) / (by - ay))
    return sorted(out)


def _cross_ways(layout: Layout) -> list[tuple[float, str]]:
    """The ways across the rows that are clear past every one of them, the widest first: how wide
    each is, and between what. A column counts as standing in the way."""
    out: list[tuple[float, str]] = []
    every = _rows(layout).items()
    for turned in (False, True):
        rows_ = [(box, name) for name, (p, box) in every
                 if (p.facing in ("east", "west")) == turned]  # fmt: skip
        if not rows_:
            continue
        outline = [(y, x) if turned else (x, y) for x, y in layout.floor.outline]
        north, south = min(b[1] for b, _ in rows_), max(b[3] for b, _ in rows_)
        solid = [(b[0], b[2], name) for b, name in rows_]
        for k in layout.floor.keepouts:
            a, b, c, d = bounding_box(k.outline)
            a, b, c, d = (b, a, d, c) if turned else (a, b, c, d)
            if k.on_floor and k.kind in ("column", "shaft") and b < south and d > north:
                solid.append((a, c, k.name))
        walls = [_walls(outline, (b[1] + b[3]) / 2) for b, _ in rows_]
        reach = max((w[0] for w in walls if w), default=north), "the wall"
        for a, b, name in sorted(solid):
            if a > reach[0]:
                out.append((a - reach[0], f"{reach[1]} to {name}"))
            reach = max(reach, (b, name))
        end = min((w[-1] for w in walls if w), default=reach[0])
        if end > reach[0]:
            out.append((end - reach[0], f"{reach[1]} to the wall"))
    return sorted(out, reverse=True)


def _ends(found: Sequence[tuple[float, str]], none: str) -> tuple[Measured, Measured]:
    """The least and the most of some values."""
    if not found:
        return (None, none), (None, none)
    return min(found), max(found)


def _doors(layout: Layout, attributes: Sequence[Attribute]) -> dict[str, Measured]:
    """The best door equipment may come in by, as its width and its height."""
    from .floor.equipment import _opening

    doors = [k for k in layout.floor.keepouts if k.kind == "door" and k.on_floor]
    marked = [k for k in doors if "equipment" in k.uses]
    use = marked or [k for k in doors if not k.leads_out]
    if not use:
        why = "the layout has no door that equipment may use"
        return {"door_width": (None, why), "door_height": (None, why)}
    asked = [a for a in attributes if a.measure.startswith("door_")]

    def rank(size: tuple[float, float | None]) -> tuple[float, ...]:
        sizes = {"door_width": size[0], "door_height": size[1]}
        grades = [GRADES.index("not-known" if (v := sizes[a.measure]) is None else a.grade(v))
                  for a in asked]  # fmt: skip
        return (max(grades, default=0), sum(grades), -size[0])

    sized = [((_opening(k, layout)[1], k.z_max_mm), k.name) for k in use]
    (wide, high), name = min(sized, key=lambda s: rank(s[0]))
    at = name if marked else f"{name}; no door is marked for equipment"
    return {"door_width": (wide, at),
            "door_height": (high, at if high is not None else f"{name} has no height")}  # fmt: skip


def _carries(ratings: FloorRatings, panel: Panel | None,
             attributes: Sequence[Attribute]) -> dict[str, Measured]:  # fmt: skip
    """What the floor carries: the weaker of a raised floor's panel and the slab, where both are
    known, and the panel alone where the slab isn't. A slab that is too weak is so under any
    panel."""
    slab = {"floor_uniform": ratings.distributed_kn_m2, "floor_point": ratings.concentrated_kn,
            "floor_rolling": ratings.rolling_kn}  # fmt: skip
    if panel is None:
        why = "nobody has given the floor's rating"
        return {k: (v, ratings.source if v is not None else why) for k, v in slab.items()}
    panels = {"floor_uniform": panel.uniform_kn_m2, "floor_point": panel.design_kn,
              "floor_rolling": panel.rolling_kn()}  # fmt: skip
    out: dict[str, Measured] = {}
    for k, v in panels.items():
        under = slab[k]
        if (
            v is None
            and under is not None
            and any(a.measure == k and a.grade(under) == "not-acceptable" for a in attributes)
        ):
            out[k] = under, "the slab"
        elif v is None:
            out[k] = None, f"the maker of the {panel.label} panel gives no such rating"
        elif under is None:
            out[k] = v, f"the {panel.label} panel; the slab's rating isn't given"
        else:
            out[k] = (under, "the slab") if under < v else (v, f"the {panel.label} panel")
    return out


def _measure(layout: Layout, attributes: Sequence[Attribute], ratings: FloorRatings,
             panel: Panel | None, dock_mm: tuple[float, float] | None,
             air: bool) -> dict[str, Measured]:  # fmt: skip
    """Everything in ``MEASURES`` but the access floor that the hall doesn't have."""
    aisles = {kind: [(w, f"{a} to {b}") for a, b, k, w, _ in layout.aisles() if k == kind]
              for kind in ("cold", "hot")}  # fmt: skip
    cold, _ = _ends(aisles["cold"], "no two rows face each other")
    hot, hottest = _ends(aisles["hot"], "no two rows stand back to back")
    ways: list[Measured] = [*_cross_ways(layout), *[(0.0, "there is no other")] * 2]
    lengths = [(b[2] - b[0], name) for name, (_, b) in _rows(layout).items()]
    sizes = [(frame(p.rack.rack_type), layout.label(p)) for p in layout.racks]
    spaces = {id(p.space): p.space for p in layout.racks} or {0: None}
    ceilings = [(layout.ceiling(s), s.name if s and s.ceiling_mm is not None else "")
                for s in spaces.values()]  # fmt: skip
    none = "the layout has no cabinets"
    low, high = _ends([(f.height_mm, n) for f, n in sizes], none)
    dock = "the way from the dock isn't part of the hall's layout"
    up = layout.floor.structure.raised_floor_mm
    return _doors(layout, attributes) | _carries(ratings, panel, attributes) | {
        "dock_width": (dock_mm[0], "as given") if dock_mm else (None, dock),
        "dock_height": (dock_mm[1], "as given") if dock_mm else (None, dock),
        "ceiling": min(ceilings),
        "access_floor_air" if up and air else "access_floor": (up or 0.0, ""),
        "cold_aisle_least": cold,
        "hot_aisle_least": hot,
        "hot_aisle_most": hottest,
        "cross_way_widest": ways[0],
        "cross_way_second": ways[1],
        "row_length_least": _ends(lengths, "no cabinet is in a row")[0],
        "cabinet_depth_most": _ends([(f.depth_mm, n) for f, n in sizes], none)[1],
        "cabinet_height_least": low,
        "cabinet_height_most": high,
    }  # fmt: skip


def _finding(a: Attribute, measured: Measured) -> Finding:
    v, where = measured
    if v is None:
        return Finding(a, "not-known", None, "not known", where)
    if a.measure.startswith("access_floor") and not v:
        return Finding(a, "optimum", None, "no access floor")
    grade, note = a.grade(v), ""
    if a.notes_below_value is not None and grade == "acceptable" and v < a.notes_below_value:
        note = f"Under {_said(a.notes_below_value, a.unit)} the document asks the site for notes."
    return Finding(a, grade, v, _said(v, a.unit), where, note)


def check_platform(layout: Layout, profile: str | Platform, *, ratings: FloorRatings | None = None,
                   panel: Panel | None = None, dock_mm: tuple[float, float] | None = None,
                   air_under_floor: bool | None = None) -> PlatformReport:  # fmt: skip
    """Grade a layout against what a platform asks of its hall.

    Parameters
    ----------
    layout
        The layout. Its rows are its rack groups, and its doors the keepouts of kind ``"door"``.
    profile
        The platform, or its slug, such as ``ocp-colo``.
    ratings
        What the floor carries, from the structural engineer; a raised floor's slab, when there is a
        ``panel``. Without it, they are the layout's own (``Structure``), and a spread load that
        was left at the library's usual value counts as not known.
    panel
        The panel of its raised floor (``spaces.raised_floor.panel``).
    dock_mm
        The clear width and height of the narrowest place from the dock to the goods-in area, which
        a layout of the hall doesn't have.
    air_under_floor
        Whether the raised floor carries cooling air. Without it, it does when the layout has
        perforated tiles.

    Returns
    -------
    PlatformReport
        A finding for each attribute.

    Raises
    ------
    PlanningError
        There is no such platform, or ``dock_mm`` isn't above zero.
    """
    want = platform(profile) if isinstance(profile, str) else profile
    if dock_mm is not None and min(dock_mm) <= 0:
        raise PlanningError("dock_mm: the width and the height are above zero.")
    if ratings is None:
        s = layout.floor.structure
        usual = s.distributed_kn_m2 == Structure().distributed_kn_m2 and not s.source
        ratings = FloorRatings(distributed_kn_m2=None if usual else s.distributed_kn_m2,
                               concentrated_kn=s.concentrated_kn, rolling_kn=s.rolling_kn,
                               source=s.source)  # fmt: skip
    air = bool(layout.perforated) if air_under_floor is None else air_under_floor
    found = _measure(layout, want.attributes, ratings, panel, dock_mm, air)
    return PlatformReport(want, tuple(_finding(a, found[a.measure]) for a in want.attributes
                                      if a.measure in found))  # fmt: skip


def check_hall(hall: HallFile, layout: Layout, profile: str | Platform, *,
               dock_mm: tuple[float, float] | None = None) -> PlatformReport:  # fmt: skip
    """Grade a layout found for a hall, with the floor its file describes.

    Parameters
    ----------
    hall
        The hall's file. The ratings are those of its ``[room]`` and ``[structure]``, and the panel
        and the height are its ``[raised_floor]``'s.
    layout
        A layout found for it.
    profile
        The platform, or its slug.
    dock_mm
        As for ``check_platform``.

    Returns
    -------
    PlatformReport
        A finding for each attribute.

    Raises
    ------
    PlanningError
        As for ``check_platform``.
    """
    from ..spaces.raised_floor import panel

    r, s, up = hall.room, hall.structure, hall.raised_floor
    ratings = FloorRatings(distributed_kn_m2=r.distributed_kn_m2, rolling_kn=r.rolling_kn,
                           concentrated_kn=s.concentrated_kn if s else None,
                           source=(s.source if s else "") or "the hall's file")  # fmt: skip
    air = bool(hall.underfloor and hall.underfloor.heat_kw) or bool(layout.perforated)
    return check_platform(layout, profile, ratings=ratings, panel=panel(up.panel) if up else None,
                          dock_mm=dock_mm, air_under_floor=air)  # fmt: skip
