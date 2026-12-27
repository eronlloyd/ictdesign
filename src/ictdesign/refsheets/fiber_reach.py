"""Reference sheet: how far each Ethernet application goes on each fiber, from
``optical.ethernet`` and ``data/ethernet_pmds.toml``.

Multimode reaches are charted by fiber category, OM3, OM4 and OM5, in meters; single-mode
reaches, which run to kilometers, are charted on their own scale. Each application's label
carries the fibers it lights and the connector a module for it takes.
"""

from ..draw import Drawing
from ..draw.chart import Axis, BarChart, Series
from ..optical.ethernet import Pmd, pmds
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

MULTI = ("om3", "om4", "om5")
COLORS = {"om3": "#14b1b8", "om4": "#9b4fc4", "om5": "#6cbf3c"}  # aqua, violet (erika), lime
SMF_COLOR = "#e6b800"  # the yellow of a single-mode jacket
CHART_W_MM = 205.0
FONT_MM = 3.6
GAP_MM = 14.0


def _label(p: Pmd) -> str:
    return f"{p.name} · {p.fibers} fibers, {p.connector}"


def _km(m: int) -> str:
    return f"{m / 1000:g} km" if m >= 1000 else f"{m} m"


def reach_drawing() -> Drawing:
    """A chart of multimode reach by category beside a chart of single-mode reach, each across
    the page so the application names read in full. Placed from their measured extents."""
    multi, single = pmds("multi"), pmds("single")
    mm = BarChart(
        tuple(_label(p) for p in multi),
        tuple(Series(c.upper(), tuple(p.reach_m(c) for p in multi), color=COLORS[c],
                     labels=tuple(f"{p.reach_m(c)} m" if p.reach_m(c) else "" for p in multi))
              for c in MULTI),
        value_axis=Axis("Reach on multimode (m)"),
        title="Multimode, 850 nm",
        across=True, value_labels=True, bar_mm=3.6,
        width_mm=CHART_W_MM, height_mm=len(multi) * 15.0 + 24, font_mm=FONT_MM,
    )  # fmt: skip
    sm = BarChart(
        tuple(_label(p) for p in single),
        (Series("Single-mode (OS2)", tuple((p.reach_m("smf") or 0) / 1000 for p in single),
                color=SMF_COLOR,
                labels=tuple(_km(p.reach_m("smf") or 0) for p in single)),),
        value_axis=Axis("Reach on single-mode (km)"),
        title="Single-mode, 1310 and 1550 nm",
        across=True, value_labels=True, bar_mm=5.0,
        width_mm=CHART_W_MM, height_mm=len(single) * 11.0 + 24, font_mm=FONT_MM,
    )  # fmt: skip
    left, right = mm.drawing(), sm.drawing()
    lx, ly, lw, lh = left.view
    rx, ry, rw, rh = right.view
    d = Drawing(view=(0, 0, lw + GAP_MM + rw, max(lh, rh)), units="mm", stroke=0.25,
                font=FONT_MM, layers={**mm.layers(), **sm.layers()},
                title="Fiber reach by application")  # fmt: skip
    d.add(mm.group(-lx, -ly))
    d.add(sm.group(lw + GAP_MM - rx, -ry))
    return d


def reach_table() -> DataTable:
    """Each PMD with its reach on each category it is specified for.

    >>> reach_table().rows[0]["om3_m"], reach_table().rows[0]["om4_m"]
    (300, 400)
    """
    rows: list[Row] = []
    for p in pmds():
        rows.append({"id": p.slug, "name": p.name, "gbps": p.gbps, "mode": p.mode, "nm": p.nm,
                     "fibers": p.fibers, "connector": p.connector,
                     "om3_m": p.reach_m("om3"), "om4_m": p.reach_m("om4"),
                     "om5_m": p.reach_m("om5"), "smf_m": p.reach_m("smf"),
                     "source": p.source})  # fmt: skip
    return DataTable("applications", "Ethernet applications", "name",
                     (Field("name", "Application"), Field("gbps", "Rate", "Gb/s"),
                      Field("mode", "Fiber mode"), Field("nm", "Wavelength", "nm"),
                      Field("fibers", "Fibers lit"), Field("connector", "Connector"),
                      Field("om3_m", "Reach on OM3", "m"), Field("om4_m", "Reach on OM4", "m"),
                      Field("om5_m", "Reach on OM5", "m"),
                      Field("smf_m", "Reach on single-mode", "m")), tuple(rows))  # fmt: skip


def sources() -> tuple[str, ...]:
    """The PMDs' sources, each standard once with the clauses cited from it.

    >>> sources()[0]
    'IEEE Std 802.3-2022, Clauses 52, 86, 88, 95, 112, 114, 124, 140 and 151'
    """
    clauses: dict[str, list[int]] = {}
    other: list[str] = []
    for p in pmds():
        std, _, rest = p.source.partition(", ")
        word, _, number = rest.partition(" ")
        if word == "Clause" and number.split(" ")[0].isdigit():
            n = int(number.split(" ")[0])
            if n not in clauses.setdefault(std, []):
                clauses[std].append(n)
        else:
            other.append(f"{std}, {rest.split(' (')[0]}")
    out = []
    for std, ns in clauses.items():
        ns = sorted(ns)
        listed = ", ".join(map(str, ns[:-1])) + f" and {ns[-1]}" if len(ns) > 1 else str(ns[0])
        out.append(f"{std}, Clause{'s' if len(ns) > 1 else ''} {listed}")
    return (*out, *dict.fromkeys(other))


def fiber_reach() -> ReferenceSheet:
    """How far each Ethernet application goes on OM3, OM4, OM5 and single-mode fiber.

    >>> s = fiber_reach()
    >>> s.title
    'Fiber reach: how far each Ethernet application goes'
    >>> s.item("10gbase-sr")[1]["om4_m"]
    400
    """
    multi, single = pmds("multi"), pmds("single")
    fast = [p for p in multi if p.gbps > 10]
    shortest = min(p.reach_m("om4") or 0 for p in fast)
    longest = max(p.reach_m("om4") or 0 for p in fast)
    sm_reach = [p.reach_m("smf") or 0 for p in single]
    alt = (
        "Two bar charts across the page. Multimode reach at 850 nm on OM3, OM4 and OM5: "
        + "; ".join(f"{p.name} " + ", ".join(f"{c.upper()} {p.reach_m(c)} m" for c in MULTI
                                             if p.reach_m(c)) for p in multi)
        + ". Single-mode reach: "
        + "; ".join(f"{p.name} {_km(p.reach_m('smf') or 0)}" for p in single)
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="fiber-reach",
        # r2: labels stack over the shapes in the SVG and PDF; r3: ER, 40G LR4, ER4, CWDM4,
        # PSM4 and 200G DR4 added
        revision=4,  # the ictdesign.dev logo in the footer
        title="Fiber reach: how far each Ethernet application goes",
        lede=(
            "Multimode reach falls as speed rises: above 10 Gb/s, OM4 carries "
            f"{shortest} to {longest} m. Single-mode carries {_km(min(sm_reach))} to "
            f"{_km(max(sm_reach))} at any speed, so pick the fiber for the fastest application "
            "the cabling must outlive."
        ),
        body=reach_drawing(),
        alt=alt,
        notes=(
            "Reaches are the longest channel IEEE 802.3 or the MSA specifies, with its loss "
            "budget: more connections than the clause assumes shorten it. OM5 is listed where a "
            "clause gives it a reach of its own; elsewhere it carries what OM4 does.",
        ),
        sources=sources(),
        verify=(
            "IEEE 802.3 operating ranges, clause by clause (#82)",
            "ISO/IEC 11801-1 and TIA-492 fiber categories (#78)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(reach_table(),),
        category="Fiber and optical",
    )
