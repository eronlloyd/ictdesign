"""Reference sheet: dispersion limits by rate, from ``optical.dispersion``,
``optical.interfaces`` and ``optical.media``: how far each interface's chromatic dispersion
tolerance carries it over worst-case G.652.D fiber, how much each fiber category disperses, and
how PMD grows with length."""

from typing import TYPE_CHECKING

from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..optical import interfaces as oi
from ..optical import media
from ..optical.dispersion import Span, pmd_ps
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
FIBER = "G.652.D"
CATEGORIES = ("G.652.D", "G.653.B", "G.654.E", "G.655.D", "G.656", "G.657.A2")
_PMD_KM = (10, 100, 1000, 3000)


def _short(name: str) -> str:
    """An interface's name without its family's long prefix."""
    return name.removeprefix("ITU-T G.959.1 ").removeprefix("OIF ").split(",")[0].split(" (")[0]


def _cd(iface: oi.Interface) -> tuple[float, float]:
    """The interface's CD tolerance at each end of its range; every interface listed has one."""
    return iface.cd_max_ps_per_nm or (0.0, 0.0)


def cd_reach_km(iface: oi.Interface, fiber: str = FIBER) -> float:
    """How far the interface goes before the worst-case dispersion of ``fiber`` reaches its
    tolerance, at whichever end of its wavelength range runs out first.

    >>> round(cd_reach_km(oi.interface("p1l1-2d2")), 1)
    81.5
    """
    f = media.fiber(fiber)
    out = []
    for nm, tol in zip(iface.nm, _cd(iface), strict=True):
        d = f.max_dispersion_ps_per_nm_km(nm)
        if d:
            out.append(tol / d)
    return min(out)


def reach_rows() -> list[tuple[str, ...]]:
    """Each interface: its rate and wavelengths, its CD tolerance and its reach over
    worst-case G.652.D.

    >>> reach_rows()[-1]
    ('400ZR', '1529–1567 nm', '2400 ps/nm', '121 km')
    """
    return [(_short(i.name), f"{i.nm[0]:.0f}–{i.nm[1]:.0f} nm",
             f"{max(_cd(i)):g} ps/nm", f"{cd_reach_km(i):.0f} km")
            for i in oi.interfaces()]  # fmt: skip


def reach_table() -> DataTable:
    """The reaches as data.

    >>> reach_table().rows[0]["cd_reach_km"]
    21.5
    """
    rows: tuple[Row, ...] = tuple(
        {"id": i.slug, "name": i.name, "from_nm": i.nm[0], "to_nm": i.nm[1],
         "cd_max_ps_per_nm": max(_cd(i)), "dgd_max_ps": i.dgd_max_ps,
         "cd_reach_km": round(cd_reach_km(i), 1), "source": i.source}
        for i in oi.interfaces())  # fmt: skip
    return DataTable("interfaces", "Dispersion-limited reach over G.652.D", "name",
                     (Field("name", "Interface"), Field("from_nm", "From", "nm"),
                      Field("to_nm", "To", "nm"),
                      Field("cd_max_ps_per_nm", "CD tolerance", "ps/nm"),
                      Field("dgd_max_ps", "DGD tolerance", "ps"),
                      Field("cd_reach_km", "CD-limited reach", "km")), rows)  # fmt: skip


def fiber_rows() -> list[tuple[str, ...]]:
    """Each fiber category: its worst dispersion magnitude at 1310 and 1550 nm and its PMDQ.

    >>> fiber_rows()[0]
    ('G.652.D', '1.3', '18.6', '0.2')
    """
    out: list[tuple[str, ...]] = []
    for name in CATEGORIES:
        f = media.fiber(name)
        d13, d15 = f.max_dispersion_ps_per_nm_km(1310), f.max_dispersion_ps_per_nm_km(1550)
        a = "—" if d13 is None else f"{d13:.1f}"
        b = "—" if d15 is None else f"{d15:.1f}"
        out.append((name.removeprefix("ITU-T "), a, b, f"{f.pmdq_ps_per_sqrt_km:g}"))
    return out


def reach_chart() -> BarChart:
    """The CD-limited reach of each interface, as bars across."""
    return BarChart(tuple(f"{_short(i.name)}, {sum(i.nm) / 2:.0f} nm" for i in oi.interfaces()),
                    (Series(f"CD-limited reach over worst-case {FIBER}",
                            tuple(round(cd_reach_km(i), 1) for i in oi.interfaces())),),
                    value_axis=Axis("Reach (km)"), value_labels=True, across=True,
                    bar_mm=7.0, width_mm=170.0, height_mm=80.0, font_mm=FONT_MM)  # fmt: skip


def pmd_rows() -> list[tuple[str, str]]:
    """The PMD link design value of G.652.D at lengths from 10 to 3000 km.

    >>> pmd_rows()[2]
    ('1000 km', '6.3 ps')
    """
    return [(f"{km} km", f"{pmd_ps([Span(FIBER, km)]):.1f} ps") for km in _PMD_KM]


def _dispersion_drawing() -> "Drawing":
    """The reach chart and the three tables."""
    reach = Table("CD tolerance and reach",
                  [Column("Interface", 28), Column("Wavelength", 32), Column("CD tolerance", 30,
                                                                             "end"),
                   Column("Reach", 20, "end")], reach_rows(), size=FONT_MM)  # fmt: skip
    fibers = Table("Worst dispersion and PMDQ by category",
                   [Column("Fiber", 24), Column("1310 nm", 22, "end", "ps/nm·km"),
                    Column("1550 nm", 22, "end", "ps/nm·km"),
                    Column("PMDQ", 22, "end", "ps/√km")], fiber_rows(), size=FONT_MM)  # fmt: skip
    pmd = Table(f"PMD of {FIBER}", [Column("Length", 22), Column("PMD", 22, "end")],
                pmd_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Chromatic dispersion adds with length: reach is the tolerance divided by the "
        "fiber's worst coefficient at the transmitter's wavelength. PMD adds as the square "
        "root of length. Coherent receivers (400ZR) undo tens of thousands of ps/nm "
        "electronically; their data sheet tolerance is the limit.", 170.0, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[column([chart(reach_chart()), how], GAP_MM), column([table(reach),
                                                                         table(fibers),
                                                                         table(pmd)], GAP_MM)]],
                   "Dispersion limits by rate")  # fmt: skip


def dispersion_limits() -> ReferenceSheet:
    """Dispersion-limited reach by interface and dispersion by fiber category.

    >>> s = dispersion_limits()
    >>> s.slug, s.category
    ('dispersion-limits', 'Fiber and optical')
    """
    alt = (
        f"Bar chart of chromatic-dispersion-limited reach over worst-case {FIBER}: "
        + "; ".join(f"{r[0]} {r[3]}" for r in reach_rows())
        + ". Table of each interface's wavelength and CD tolerance. Table of worst dispersion "
        "at 1310 and 1550 nm and PMDQ: "
        + "; ".join(f"{r[0]} {r[1]} and {r[2]} ps/nm·km, PMDQ {r[3]}" for r in fiber_rows())
        + f". PMD of {FIBER}: "
        + "; ".join(f"{a} {b}" for a, b in pmd_rows())
        + "."
    )
    return ReferenceSheet(
        slug="dispersion-limits",
        title="Dispersion limits by rate: how far before the pulse spreads",
        lede=(
            "Near 1310 nm standard single-mode fiber barely disperses; at 1550 nm it spreads "
            f"up to {media.fiber(FIBER).max_dispersion_ps_per_nm_km(1550):g} ps/nm per km. A "
            "direct-detect 10G laser at 1550 nm runs out of dispersion tolerance in tens of km, "
            "long before it runs out of power."
        ),
        body=_dispersion_drawing(),
        alt=alt,
        notes=(
            "Worst case: the fiber's largest allowed coefficient at the wavelength, and the "
            "interface's tolerance at the same end of its range. Real fiber is usually lower; "
            "the reach is a design limit, not a typical one.",
        ),
        sources=tuple(
            dict.fromkeys(
                [*(i.source for i in oi.interfaces()), *(media.fiber(n).source for n in CATEGORIES)]
            )
        ),  # fmt: skip
        verify=(
            "ITU-T G.959.1 and OIF 400ZR tolerances",
            "ITU-T G.652 to G.657 coefficients (#78)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(reach_table(),),
        category="Fiber and optical",
        revision=3,  # r3: IBM Plex and the new logo
    )
