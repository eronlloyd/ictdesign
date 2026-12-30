"""Reference sheet: pulling cable through conduit, from ``pathways.pull``: the equations, how
the tension builds along a run pulled from each end, and why bend radius, not tension, often
governs."""

from typing import TYPE_CHECKING

from ..cabling.cables import CableLine
from ..draw.chart import Axis, LineChart, Series
from ..draw.sheets import Column, Table
from ..pathways import pull
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_DUCT_MM = 27.0
CABLE = "fiber-osp"
RUN = pull.Run((pull.Section.straight(120), pull.Section.bend(90, radius_m=0.3),
                pull.Section.straight(80), pull.Section.bend(90, radius_m=0.3),
                pull.Section.straight(40)))  # fmt: skip
_EQUATIONS = (
    ("Straight, level", "T_out = T_in + f · w · W · L"),
    ("Straight, up", "T_out = T_in + W · L"),
    ("Straight, down", "T_out = T_in − W · L (not below 0)"),
    ("Bend", "T_out = T_in · e^(f · w · θ)"),
    ("Sidewall pressure", "SWBP = T_out / R (one cable)"),
)


def result(run: pull.Run = RUN) -> pull.PullResult:
    """The pull of one outside plant fiber cable through ``run`` in a 27 mm duct.

    >>> r = result()
    >>> round(r.forward_tension_n), round(r.backward_tension_n), r.governing
    (135, 95, 'bend radius')
    """
    return pull.pull("Fiber", [CableLine.of(CABLE, 1)], _DUCT_MM, run)


def _profile(steps: list[pull.Step], sections, reverse: bool) -> list[tuple[float, float]]:
    """(position from A in m, tension in N) at each section boundary."""
    total = sum(s.length_m for s in sections)
    at, out = 0.0, [(total if reverse else 0.0, 0.0)]
    for st in steps:
        at += st.section.length_m
        out.append((total - at if reverse else at, st.tension_n))
    return out


def profile_rows() -> list[tuple[str, str, str]]:
    """The tension at each point of the run, pulled each way, by its distance from A; a
    bend has two points, its A side and its B side.

    >>> profile_rows()[1:3]
    [('120 m, A side of bend', '30 N', '65 N'), ('120 m, B side of bend', '52 N', '37 N')]
    """
    r = result()
    fwd = _profile(r.forward, RUN.sections, False)
    back = _profile(r.backward, list(reversed(RUN.sections)), True)[::-1]
    kinds = [s.kind for s in RUN.sections]
    out = []
    for k, ((x, t), (_, tb)) in enumerate(zip(fwd, back, strict=True)):
        if k == 0:
            where = f"{x:g} m (A)"
        elif k == len(fwd) - 1:
            where = f"{x:g} m (B)"
        elif kinds[k] == pull.BEND:
            where = f"{x:g} m, A side of bend"
        else:
            where = f"{x:g} m, B side of bend" if kinds[k - 1] == pull.BEND else f"{x:g} m"
        out.append((where, f"{t:.0f} N", f"{tb:.0f} N"))
    return out


def tension_chart() -> LineChart:
    """Tension along the run, pulled from A and from B."""
    r = result()
    fwd = _profile(r.forward, RUN.sections, False)
    back = _profile(r.backward, list(reversed(RUN.sections)), True)[::-1]
    xs = tuple(x for x, _ in fwd)  # a bend repeats its x: the line steps straight up
    return LineChart(xs, (Series("Fed at A, pulled out at B", tuple(t for _, t in fwd)),
                          Series("Fed at B, pulled out at A", tuple(t for _, t in back))),
                     x_axis=Axis("Distance from A (m)", lo=0),
                     y_axis=Axis("Tension (N)", lo=0), width_mm=150.0, height_mm=80.0,
                     font_mm=FONT_MM)  # fmt: skip


def tight() -> pull.PullResult:
    """The same run with 0.15 m sweeps: the tension falls, but the bends are too tight.

    >>> t = tight()
    >>> [round(b.radius_pct) for b in t.bend_checks()], t.passes_all
    ([105, 105], False)
    """
    sweep = pull.Section.bend(90, radius_m=0.15)
    return result(pull.Run(tuple(sweep if s.kind == pull.BEND else s for s in RUN.sections)))


def check_table() -> DataTable:
    """The utilizations as data.

    >>> check_table().rows[0]["sweep_radius_m"]
    0.3
    """
    rows: list[Row] = []
    for slug, radius, r in (("sweep-300mm", 0.3, result()), ("sweep-150mm", 0.15, tight())):
        u = r.utilization
        rows.append({"id": slug, "sweep_radius_m": radius,
                     "tension_pct": round(u.get("tension", 0), 1),
                     "bend_radius_pct": round(u.get("bend radius", 0), 1),
                     "governing": r.governing or "", "passes": bool(r.passes_all),
                     "source": "pathways.pull, with the cables.toml fiber-osp row"})  # fmt: skip
    return DataTable("checks", "The pull checked at two sweep radii", "sweep_radius_m",
                     (Field("sweep_radius_m", "Sweep radius", "m"),
                      Field("tension_pct", "Tension used", "%"),
                      Field("bend_radius_pct", "Bend radius used", "%"),
                      Field("governing", "Governs"), Field("passes", "Passes")),
                     tuple(rows))  # fmt: skip


def _pulling_drawing() -> "Drawing":
    """The equations and the profile table beside the tension chart and the lesson."""
    eq = Table("The pulling equations", [Column("Section", 32), Column("Tension", 64)],
               list(_EQUATIONS), size=FONT_MM)  # fmt: skip
    prof = Table("Tension at each point", [Column("Where", 46), Column("From A", 22, "end"),
                                           Column("From B", 22, "end")], profile_rows(),
                 size=FONT_MM)  # fmt: skip
    r, t = result(), tight()
    how = paragraph(
        "f is the friction coefficient, w the weight correction factor, W the cable weight "
        "per meter and θ the bend angle in radians. Straights add tension, bends multiply it, "
        "so feed from the end nearer the bends: here B, for "
        f"{r.backward_tension_n:.0f} N instead of {r.forward_tension_n:.0f} N. Both are "
        f"{r.pct:.1f} % of the cable's rating, so tension doesn't govern: bend radius does. "
        f"Tighten the sweeps to 0.15 m and the tension falls, yet each bend uses "
        f"{t.bend_checks()[0].radius_pct:.0f} % of the cable's least radius: the pull fails.",
        150.0, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[column([table(eq), table(prof)], GAP_MM),
                     column([chart(tension_chart()), how], GAP_MM)]],
                   "Pulling cable through conduit")  # fmt: skip


def conduit_pulling() -> ReferenceSheet:
    """Pulling tension along a duct run, from each end.

    >>> s = conduit_pulling()
    >>> s.slug, s.category
    ('conduit-pulling', 'Pathways and spaces')
    """
    r, t = result(), tight()
    alt = ("Table of the pulling equations: "
           + "; ".join(f"{a}: {b}" for a, b in _EQUATIONS)
           + ". A 240 m duct run, 120 m, a 90° sweep of 0.3 m, 80 m, another sweep and 40 m, "
           "with one outside plant fiber cable in a 27 mm duct. Line chart and table of the "
           "tension along it pulled from each end: "
           + "; ".join(f"{a} {b} from A, {c} from B" for a, b, c in profile_rows())
           + f". Feeding at B ends at {r.backward_tension_n:.0f} N. Bend radius governs; "
           f"0.15 m sweeps use {t.bend_checks()[0].radius_pct:.0f} % of the least radius "
           "and fail.")  # fmt: skip
    return ReferenceSheet(
        slug="conduit-pulling",
        title="Pulling cable through conduit: tension, bends and which end to feed",
        lede=(
            "Pulling tension grows along every straight and multiplies at every bend, so "
            "the same run pulls easier from one end. Check the bends too: a tight sweep can "
            "fail a pull the tension would pass."
        ),
        body=_pulling_drawing(),
        alt=alt,
        notes=(
            "The run is the pathways.pull example: one outside plant loose tube cable (the "
            "fiber-osp row of cables.toml) in a 27 mm duct, at the default friction.",
        ),
        sources=(
            "IEEE 1185 and cable makers' pulling guides, as pathways.pull applies them",
            "data/cables.toml fiber-osp row",
        ),  # fmt: skip
        verify=("IEEE 1185 pulling equations and the cable maker's limits",),
        formats=("wide", "letter", "a4"),
        data=(check_table(),),
        category="Pathways and spaces",
        revision=3,  # r3: IBM Plex and the new logo
    )
