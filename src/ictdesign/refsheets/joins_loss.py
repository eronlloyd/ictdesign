"""Reference sheet: connector and splice loss allowances, from ``optical.components`` and
``data/components.toml``: what a budget allows per mated pair and per splice, the IEC 61753-1
grades a connector may be bought to, and the return loss each grade promises."""

from typing import TYPE_CHECKING

from ..data import rows as data_rows
from ..draw.chart import Axis, BarChart, Series
from ..draw.sheets import Column, Table
from ..optical import components as oc
from .blocks import GAP_MM, chart, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
CHART_W_MM, CHART_H_MM = 170.0, 95.0


def _db(v: float) -> str:
    return f"{v:g} dB"


def allowance_rows() -> list[tuple[str, str, str]]:
    """The loss a budget allows per mated pair and per splice: the ANSI/TIA-568.3 maxima and
    the library's planning values.

    >>> allowance_rows()
    [('ANSI/TIA-568.3 maximum', '0.75 dB', '0.3 dB'), ('Planning value', '0.5 dB', '0.1 dB')]
    """
    out = []
    for slug, name in (("tia-568-3-max", "ANSI/TIA-568.3 maximum"), ("planning", "Planning value")):
        pair, splice = oc.loss_allowance(slug)
        out.append((name, _db(pair), _db(splice)))
    return out


def grade_rows() -> list[tuple[str, ...]]:
    """Each IEC 61753-1 attenuation grade: mode, the most the mean may be, and the most 97 % of
    random matings may lose.

    >>> grade_rows()[0]
    ('Grade B', 'Single-mode', '0.12 dB', '0.25 dB')
    """
    return [(f"Grade {g.grade}", "Single-mode" if g.mode == "single" else "Multimode",
             _db(g.mean_db), _db(g.max_db)) for g in oc.grades()]  # fmt: skip


def return_loss_rows() -> list[tuple[str, str, str]]:
    """Each IEC 61753-1 return loss grade, mated, with its reflectance.

    >>> return_loss_rows()[0]
    ('Grade 1 (APC)', '60 dB', '−60 dB')
    """
    out = []
    for n in ("1", "2", "3", "4"):
        g = oc.return_loss_grade(n)
        name = f"Grade {g.grade}" + (" (APC)" if g.unmated_min_db else "")
        out.append((name, f"{g.min_db:g} dB", f"−{g.min_db:g} dB"))
    return out


def grade_table() -> DataTable:
    """The attenuation grades as data.

    >>> grade_table().rows[1]["max_db"]
    0.5
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"grade-{g.grade.lower()}", "grade": g.grade, "mode": g.mode, "mean_db": g.mean_db,
         "max_db": g.max_db, "source": g.source} for g in oc.grades())  # fmt: skip
    return DataTable("grades", "Connector attenuation grades", "grade",
                     (Field("grade", "Grade"), Field("mode", "Mode"),
                      Field("mean_db", "Mean, at most", "dB"),
                      Field("max_db", "97 % of matings, at most", "dB")), rows)  # fmt: skip


def _allowance_source(slug: str) -> str:
    return next(str(r["source"]) for r in data_rows("components", "loss_allowance")
                if r["slug"] == slug)  # fmt: skip


def allowance_table() -> DataTable:
    """The allowances per mated pair and per splice, as data.

    >>> allowance_table().rows[0]["connection_db"]
    0.75
    """
    rows: list[Row] = []
    for slug, name in (("tia-568-3-max", "ANSI/TIA-568.3 maximum"), ("planning", "Planning value")):
        pair, splice = oc.loss_allowance(slug)
        rows.append({"id": slug, "name": name, "connection_db": pair, "splice_db": splice,
                     "source": _allowance_source(slug)})  # fmt: skip
    return DataTable("allowances", "Loss allowances", "name",
                     (Field("name", "Allowance"), Field("connection_db", "Per mated pair", "dB"),
                      Field("splice_db", "Per splice", "dB")), tuple(rows))  # fmt: skip


def loss_chart() -> BarChart:
    """The most one mated pair may lose, by what a budget assumes."""
    tia, _ = oc.loss_allowance("tia-568-3-max")
    plan, _ = oc.loss_allowance("planning")
    cats = ["TIA-568.3 max", "Planning", *(f"Grade {g.grade}" for g in oc.grades())]
    worst = [tia, plan, *(g.max_db for g in oc.grades())]
    return BarChart(tuple(cats),
                    (Series("Most a mated pair may lose (a grade: 97 % of matings)",
                            tuple(worst)),),
                    value_axis=Axis("Loss per mated pair (dB)"), value_labels=True,
                    bar_mm=7.0, width_mm=CHART_W_MM, height_mm=CHART_H_MM,
                    font_mm=FONT_MM)  # fmt: skip


def joins_loss_drawing() -> "Drawing":
    """The chart, beside the three tables and a worked count."""
    allow = Table("What a budget allows",
                  [Column("Allowance", 52), Column("Mated pair", 26, "end"),
                   Column("Splice", 20, "end")], allowance_rows(), size=FONT_MM)  # fmt: skip
    grades = Table("IEC 61753-1 attenuation grades",
                   [Column("Grade", 24), Column("Mode", 26), Column("Mean", 20, "end"),
                    Column("97 %", 20, "end")], grade_rows(), size=FONT_MM)  # fmt: skip
    rl = Table("Return loss grades, mated",
               [Column("Grade", 32), Column("Return loss", 30, "end"),
                Column("Reflectance", 30, "end")], return_loss_rows(), size=FONT_MM)  # fmt: skip
    tia, tia_s = oc.loss_allowance("tia-568-3-max")
    plan, plan_s = oc.loss_allowance("planning")
    worked = paragraph(
        f"A link with 4 mated pairs and 2 splices: {4 * tia + 2 * tia_s:g} dB at the TIA "
        f"maxima (4 × {tia:g} + 2 × {tia_s:g}), {4 * plan + 2 * plan_s:g} dB at planning "
        f"values. Grade B connectors keep 97 % of pairs under "
        f"{oc.grade('B').max_db:g} dB.",
        CHART_W_MM,
        FONT_MM,
        heading="Worked count",
    )
    left = column([chart(loss_chart()), worked], GAP_MM)
    right = column([table(allow), table(grades), table(rl)], GAP_MM)
    return compose([[left, right]], "Connector and splice loss allowances")


def connector_splice_loss() -> ReferenceSheet:
    """What a budget allows per mated pair and per splice, and the IEC connector grades.

    >>> s = connector_splice_loss()
    >>> s.slug, s.category
    ('connector-splice-loss', 'Fiber and optical')
    """
    tia, tia_s = oc.loss_allowance("tia-568-3-max")
    alt = (
        "Bar chart of loss per mated pair: "
        + "; ".join(f"{c} {w:g} dB" for c, w in zip(loss_chart().categories,
                                                     loss_chart().series[0].values, strict=True))
        + ". Tables: allowances "
        + "; ".join(f"{a} {b} a mated pair, {c} a splice" for a, b, c in allowance_rows())
        + "; attenuation grades "
        + "; ".join(f"{r[0]} {r[1]} mean {r[2]}, 97 % {r[3]}" for r in grade_rows())
        + "; return loss grades "
        + "; ".join(f"{r[0]} {r[1]}" for r in return_loss_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="connector-splice-loss",
        title="Connector and splice loss: allowances and grades",
        lede=(
            f"Structured cabling budgets each mated pair at {tia:g} dB and each splice at "
            f"{tia_s:g} dB, the ANSI/TIA-568.3 maxima. A connector bought to an IEC 61753-1 "
            "grade does better, so a design budget may use the grade's value instead."
        ),
        body=joins_loss_drawing(),
        alt=alt,
        notes=(
            "A grade's 97 % value is for random matings of two grade connectors; its mean is "
            "the average over many. Planning values are the library's own, for link and "
            "transceiver budgets, not a standard's.",
            "Return loss is how much weaker the reflection is than the light sent; "
            "reflectance is the same number negative. Angled (APC) polish reaches grade 1.",
        ),
        sources=tuple(
            dict.fromkeys(
                [
                    *(str(r["source"]) for r in allowance_table().rows),
                    *(g.source for g in oc.grades()),
                    oc.return_loss_grade("2").source,
                ]
            )
        ),  # fmt: skip
        verify=(
            "ANSI/TIA-568.3-E connecting hardware and splice performance (#77)",
            "IEC 61753-1:2018 grades",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(allowance_table(), grade_table()),
        category="Fiber and optical",
        revision=3,  # r3: IBM Plex and the new logo
    )
