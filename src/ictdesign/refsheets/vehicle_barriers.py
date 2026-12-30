"""Reference sheet: vehicle barrier ratings. The ASTM F2656 designation taken apart, the energy
each test vehicle brings at each speed, how far past the barrier it may travel, and the older
K ratings, from ``security.perimeter`` and ``data/security_perimeter.toml``."""

import math
from typing import TYPE_CHECKING

from ..data import rows
from ..draw import Line, Rect, Text
from ..draw.chart import Axis, LineChart, Series
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..precision import fmt
from ..security.perimeter import rating
from .blocks import GAP_MM, Block, chart, column, compose, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_KMH_PER_MPH = 1.609344
_SPEEDS_MPH = (20, 30, 40, 50, 60)
COLORS = ("#6cbf3c", "#257de0", "#d2691e", "#9b4fc4")
BARRIER, SHADES = "#1a1a1a", ("#d3e5f9", "#a8cbf3", "#7cb1ec", "#5097e6")
STRIP_W_MM, _STRIP_TO_M = 142.0, 35.0  # the penetration strip's width, and the distance it shows
ROW_MM = 9.0


def vehicles() -> list[dict]:
    """The test vehicles, lightest first.

    >>> [v["slug"] for v in vehicles()]
    ['C', 'P', 'M', 'H']
    """
    return sorted(rows("security_perimeter", "vehicle"), key=lambda v: v["mass_kg"])


def energy_kj(mass_kg: float, speed_mph: float) -> float:
    """The kinetic energy of ``mass_kg`` at ``speed_mph``.

    >>> energy_kj(6800, 50)
    1698.7
    """
    v = speed_mph * _KMH_PER_MPH / 3.6
    return round(mass_kg * v * v / 2000, 1)


def vehicle_rows() -> list[tuple[str, ...]]:
    """Each test vehicle: its letter, name, mass and energy at 30 and 50 mph.

    >>> vehicle_rows()[2]
    ('M', 'Medium-duty truck', '6,800 kg', '612 kJ', '1,699 kJ')
    """
    return [(v["slug"], v["name"], fmt(v["mass_kg"], "mass_kg", commas=True),
             *(f"{energy_kj(v['mass_kg'], s):,.0f} kJ" for s in (30, 50)))
            for v in vehicles()]  # fmt: skip


def legacy_rows() -> list[tuple[str, ...]]:
    """Each older K rating and the F2656 rating it is read as.

    >>> legacy_rows()[-1]
    ('K12', 'M50-P1', '50 mph (80 km/h)')
    """
    out: list[tuple[str, ...]] = []
    for r in rows("security_perimeter", "legacy"):
        s = rating(r["slug"]).speed_mph
        out.append((r["slug"], r["rating"], f"{s} mph ({s * _KMH_PER_MPH:.0f} km/h)"))
    return out


def _energy_chart() -> LineChart:
    """The energy each vehicle brings over speed."""
    return LineChart(
        _SPEEDS_MPH,
        tuple(Series(f"{v['slug']}: {v['name'].lower()}",
                     tuple(energy_kj(v["mass_kg"], s) for s in _SPEEDS_MPH), color=c)
              for v, c in zip(vehicles(), COLORS, strict=True)),
        x_axis=Axis("Speed at impact (mph)", lo=20, hi=60, ticks=_SPEEDS_MPH),
        y_axis=Axis("Energy (kJ, log scale)", lo=20, hi=20000, log=True,
                    ticks=(20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000)),
        title="Energy at the barrier", width_mm=150.0, height_mm=120.0,
        font_mm=FONT_MM, legend=True,
    )  # fmt: skip


def penetrations() -> list[tuple[str, float, float]]:
    """Each penetration rating with the distances past the barrier it covers, in m.

    >>> penetrations()
    [('P1', 0.0, 1.0), ('P2', 1.0, 7.0), ('P3', 7.0, 30.0), ('P4', 30.0, inf)]
    """
    out, lo = [], 0.0
    for r in rows("security_perimeter", "penetration"):
        hi = float(r["max_m"]) or math.inf
        out.append((r["slug"], lo, hi))
        lo = hi
    return out


def _penetration_strip() -> Block:
    """How far past the barrier each penetration rating lets the vehicle travel, to scale."""
    px = STRIP_W_MM / _STRIP_TO_M
    head, x0 = 9.0, 12.0
    ps = penetrations()
    height = head + len(ps) * ROW_MM + 9.0

    def parts(x: float, y: float) -> list:
        out: list = [Text(x, y, "Penetration: how far past the barrier the vehicle gets",
                          FONT_MM, color=INK, anchor="start", valign="top",
                          layer="notes")]  # fmt: skip
        top, x1 = y + head, x + x0
        for i, (slug, lo, hi) in enumerate(ps):
            cy = top + i * ROW_MM
            end = min(hi, _STRIP_TO_M)
            says = f"to {hi:g} m" if math.isfinite(hi) else f"past {lo:g} m"
            out.append(Text(x, cy + ROW_MM / 2, slug, FONT_MM, color=INK, anchor="start",
                            layer="notes"))  # fmt: skip
            out.append(Rect(x1, cy + 1.5, end * px, ROW_MM - 3, fill=SHADES[i],
                            stroke="none", layer="data"))  # fmt: skip
            inside = end * px > 40
            at = x1 + end * px + (-2 if inside else 2)
            out.append(Text(at, cy + ROW_MM / 2, says, FONT_MM, color=INK,
                            anchor="end" if inside else "start", layer="notes"))  # fmt: skip
        foot = top + len(ps) * ROW_MM
        out.append(Line(x1, top, x1, foot, stroke=BARRIER, width=1.2, layer="data"))
        for m in (0, 10, 20, 30):
            out.append(Line(x1 + m * px, foot, x1 + m * px, foot + 1.5, stroke=MUTED, width=0.25,
                            layer="data"))  # fmt: skip
            out.append(Text(x1 + m * px, foot + 2.5, "barrier" if m == 0 else f"{m} m",
                            FONT_MM * 0.85, color=MUTED, valign="top", layer="notes"))  # fmt: skip
        return out

    return Block(x0 + STRIP_W_MM, height, parts)


def _barriers_drawing() -> "Drawing":
    """The designation's tables and strip beside the energy chart."""
    vs = Table("Test vehicle",
               [Column("Letter", 16), Column("Vehicle", 52), Column("Mass", 26, "end"),
                Column("At 30 mph", 30, "end"), Column("At 50 mph", 30, "end")],
               vehicle_rows(), size=FONT_MM)  # fmt: skip
    ks = Table("Older K ratings, read as",
               [Column("K rating", 24), Column("F2656", 24), Column("M truck's speed", 44)],
               legacy_rows(), size=FONT_MM)  # fmt: skip
    r = rating("M50-P1")
    mass = fmt(r.mass_kg, "mass_kg", commas=True)
    how = paragraph(
        f"{r} is the {r.vehicle} vehicle ({mass}) at {r.speed_mph} mph, stopped "
        f"within {r.penetration_m:g} m. Energy grows with the square of speed, so 50 mph brings "
        f"{(50 / 30) ** 2:.1f} times what 30 mph does. One rating meets "
        "another only when its vehicle is as heavy, its speed as high and its penetration no "
        "farther: P30-P1 does not meet M30-P1.",
        vs.width, FONT_MM, heading="Reading a rating")  # fmt: skip
    left = column([table(vs), _penetration_strip(), how], GAP_MM)
    right = column([chart(_energy_chart()), table(ks)], GAP_MM)
    return compose([[left, right]], "Vehicle barrier ratings")


def _vehicles_table() -> DataTable:
    """The test vehicles and the energy each brings, as data."""
    out: tuple[DataRow, ...] = tuple(
        {"id": v["slug"].lower(), "vehicle": v["name"], "letter": v["slug"],
         "mass_kg": v["mass_kg"],
         **{f"at_{s}_mph_kj": energy_kj(v["mass_kg"], s) for s in _SPEEDS_MPH},
         "source": v["source"]}
        for v in vehicles())  # fmt: skip
    return DataTable("vehicles", "Test vehicles", "vehicle",
                     (Field("vehicle", "Vehicle"), Field("letter", "Letter"),
                      Field("mass_kg", "Mass", "kg"),
                      *(Field(f"at_{s}_mph_kj", f"At {s} mph", "kJ") for s in _SPEEDS_MPH)),
                     out)  # fmt: skip


def vehicle_barrier_ratings() -> ReferenceSheet:
    """ASTM F2656 vehicle barrier ratings, taken apart.

    >>> s = vehicle_barrier_ratings()
    >>> s.slug, s.category
    ('vehicle-barrier-ratings', 'Physical security and A/V')
    """
    alt = (
        "Table of test vehicles: "
        + "; ".join(f"{r[0]}, {r[1].lower()}, {r[2]}, {r[3]} at 30 mph, {r[4]} at 50 mph"
                    for r in vehicle_rows())
        + ". Bars of the distance past the barrier each penetration rating allows: "
        + "; ".join(f"{s}, {f'to {hi:g} m' if math.isfinite(hi) else f'past {lo:g} m'}"
                    for s, lo, hi in penetrations())
        + ". Chart of energy over speed for each vehicle. Older K ratings: "
        + "; ".join(f"{r[0]} is read as {r[1]}" for r in legacy_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="vehicle-barrier-ratings",
        title="Vehicle barrier ratings: what M50-P1 means",
        lede=(
            "A crash rating names the vehicle in the test, its speed, and how far it got past "
            "the barrier."
        ),
        body=_barriers_drawing(),
        alt=alt,
        notes=(
            "The energies are computed from mass and speed; the rating itself comes from a "
            "crash test, not a calculation. Take the barrier's test report, with its "
            "foundation and spacing.",
        ),
        sources=tuple(dict.fromkeys(
            r["source"].split(",")[0].split(" (")[0]
            for t in ("vehicle", "penetration", "legacy") for r in rows("security_perimeter", t)
        )),
        verify=("ASTM F2656 vehicles and penetration distances (#412)",),
        formats=("wide", "letter", "a4"),
        data=(_vehicles_table(),),
        category="Physical security and A/V",
        revision=3,  # r3: IBM Plex and the new logo
    )  # fmt: skip
