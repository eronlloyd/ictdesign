"""Reference sheet: PON split plans and loss, from ``network.pon.tree``: centralized and cascaded
plans to 32 and 64 ONTs, the worst ONT's loss in each, and its margin against the GPON B+ and
C+ and XGS-PON N1 classes."""

from typing import TYPE_CHECKING

from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..network.pon import tree
from ..optical.components import pon_splitter
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
FEEDER_M = 4000.0
DISTRIBUTION_M = 1000.0
DROP_M = 150.0
PLANS = ((32,), (64,), (2, 16), (4, 8), (8, 4), (8, 8))
CLASSES = ("gpon-b-plus", "gpon-c-plus", "xgs-pon-n1-up")
_CLASS_NAMES = {"gpon-b-plus": "GPON B+", "gpon-c-plus": "GPON C+",
               "xgs-pon-n1-up": "XGS-PON N1 (up)"}  # fmt: skip
_RATIOS = (2, 4, 8, 16, 32, 64)


def _name(splits: tuple[int, ...]) -> str:
    return " → ".join(f"1:{s}" for s in splits)


def worst(splits: tuple[int, ...], pon_class: str) -> tree.OntLoss:
    """The ONT with the most loss in a plan of ``splits``: the feeder to the first splitter,
    1 km between stages, 150 m drops.

    >>> round(worst((8, 8), "gpon-b-plus").margin_db, 2)
    1.66
    """
    dist = [DISTRIBUTION_M] * (len(splits) - 1)
    feeder = FEEDER_M + (DISTRIBUTION_M if len(splits) == 1 else 0.0)
    plan = tree.gpon(list(splits), feeder_m=feeder, distribution_m=dist, drop_m=DROP_M)
    losses = tree.ont_losses(plan, pon_class=pon_class, write=False)
    return max(losses.values(), key=lambda o: o.loss.nominal_db)


def plan_rows() -> list[tuple[str, ...]]:
    """Each plan: its splits, ONTs, the worst ONT's loss (GPON downstream) and the margin left
    in each class.

    >>> plan_rows()[5][:3]
    ('1:8 → 1:8', '64', '26.3 dB')
    """
    out: list[tuple[str, ...]] = []
    for sp in PLANS:
        n = 1
        for s in sp:
            n *= s
        marg = [worst(sp, c).margin_db for c in CLASSES]
        out.append((_name(sp), f"{n}", f"{worst(sp, CLASSES[0]).loss.nominal_db:.1f} dB",
                    *(f"{m:+.1f} dB" for m in marg)))  # fmt: skip
    return out


def plan_table() -> DataTable:
    """The plans as data.

    >>> plan_table().rows[0]["onts"]
    32
    """
    rows: list[Row] = []
    for sp in PLANS:
        n = 1
        for s in sp:
            n *= s
        rows.append({"id": "x".join(f"{s}" for s in sp), "plan": _name(sp), "onts": n,
                     "worst_loss_db": round(worst(sp, CLASSES[0]).loss.nominal_db, 2),
                     **{f"margin_{c.replace('-', '_')}_db": round(worst(sp, c).margin_db, 2)
                        for c in CLASSES},
                     "source": "network.pon.tree with the optical.budget defaults"})  # fmt: skip
    return DataTable("plans", "PON split plans and the worst ONT's margin", "plan",
                     (Field("plan", "Plan"), Field("onts", "ONTs"),
                      Field("worst_loss_db", "Worst loss", "dB"),
                      *(Field(f"margin_{c.replace('-', '_')}_db", f"Margin, {_CLASS_NAMES[c]}",
                              "dB") for c in CLASSES)), tuple(rows))  # fmt: skip


def splitter_rows() -> list[tuple[str, str]]:
    """Each splitter ratio and its largest insertion loss (normal band, window 1).

    >>> splitter_rows()[4]
    ('1:32', '17.5 dB')
    """
    return [(f"1:{n}", f"{pon_splitter(n).il['normal']['wr1'][1]:g} dB") for n in _RATIOS]


def _margin_chart() -> BarChart:
    """The margin each plan leaves in each class."""
    return BarChart(tuple(_name(sp) for sp in PLANS),
                    tuple(Series(_CLASS_NAMES[c], tuple(round(worst(sp, c).margin_db, 1)
                                                      for sp in PLANS)) for c in CLASSES),
                    value_axis=Axis("Margin left (dB)"), across=True, bar_mm=3.6,
                    width_mm=140.0, height_mm=95.0, font_mm=FONT_MM)  # fmt: skip


def _plans_drawing() -> "Drawing":
    """The plans table and splitter table beside the margin chart."""
    plans = Table("Split plans: the worst ONT",
                  [Column("Plan", 28), Column("ONTs", 14, "end"), Column("Loss", 20, "end"),
                   *(Column(_CLASS_NAMES[c].removesuffix(" (up)"), 26, "end") for c in CLASSES)],
                  plan_rows(), size=FONT_MM)  # fmt: skip
    split = Table("Splitter loss, largest", [Column("Ratio", 18), Column("Loss", 20, "end")],
                  splitter_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        f"Every plan reaches {FEEDER_M / 1000 + DISTRIBUTION_M / 1000:g} km to its last "
        f"splitter, with {DROP_M:g} m drops. A splitter's loss roughly adds 3 dB for every "
        "doubling, so 1:8 then 1:4 costs about the same as one 1:32; the extra connectors "
        "and splices of a cascade cost a little more. A negative margin fails the class. "
        "Keep about 3 dB for repairs and aging: 1:8 then 1:8 works on B+ but leaves less, so use "
        "C+ optics or a shorter feeder.", plans.width, FONT_MM,
        heading="How to read it")  # fmt: skip
    return compose([[column([table(plans), how, table(split)], GAP_MM), chart(_margin_chart())]],
                   "PON split plans and loss")  # fmt: skip


def split_plans() -> ReferenceSheet:
    """PON split plans, worst loss and margin by class.

    >>> s = split_plans()
    >>> s.slug, s.category
    ('split-plans', 'PON and FTTx')
    """
    alt = ("Table of PON split plans with the worst ONT's loss and its margin against "
           + ", ".join(_CLASS_NAMES[c] for c in CLASSES) + ": "
           + "; ".join(f"{r[0]}, {r[1]} ONTs, {r[2]}, margins {', '.join(r[3:])}"
                       for r in plan_rows())
           + ". Bar chart of the margins. Table of splitter loss: "
           + "; ".join(f"{a} {b}" for a, b in splitter_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="split-plans",
        title="PON split plans and loss: centralized and cascaded, to 32 and 64",
        lede=(
            "A split plan divides one OLT port among 32 or 64 homes, in one splitter or in a "
            "cascade. The splits cost nearly the same either way; what decides the plan is the "
            "margin the farthest home has left in the optics' class."
        ),
        body=_plans_drawing(),
        alt=alt,
        notes=(
            "Losses are network.pon.tree's worst case: the splitters' largest insertion loss, "
            "fiber at the budget's attenuation, and its default connectors and "
            "splices. Plan to keep about 3 dB of the margin for repairs and aging. GPON "
            "downstream; XGS-PON N1 upstream.",
        ),
        sources=tuple(dict.fromkeys(pon_splitter(n).source for n in _RATIOS)),
        verify=("ITU-T G.984.2, G.9807.1 classes and G.671 splitter limits (#374)",),
        formats=("wide", "letter", "a4"),
        data=(plan_table(),),
        category="PON and FTTx",
        revision=4,  # r4: the margin to keep is no longer counted as loss
    )
