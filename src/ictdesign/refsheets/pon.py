"""Reference sheet: PON at a glance, from ``network.pon`` and ``data/pon.toml``.

The wavelengths GPON and XGS-PON use in each direction, the attenuation range of every
optical path loss class, the systems' rates, and a 1:32 split worked through to the loss at
one ONT. Every value comes from ``network.pon.classes`` and ``network.pon.tree``.
"""

from ..draw import Drawing, Group, Line, Rect, Text, translate
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.pon.classes import PathClass, System, path_classes, systems
from ..network.pon.tree import OntLoss, gpon, ont_losses
from ..optical.budget import g
from ..precision import within
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
GAP_MM = 12.0
PANEL_W_MM = 200.0
ROW_H_MM = 9.0
DOWN = "#1f5fa8"
UP = "#d2691e"
_SYSTEM_COLORS = {"gpon": "#1f5fa8", "xgs-pon": "#9b4fc4"}
_NM_RANGE = (1250.0, 1600.0)
SPLITS = (8, 4)
FEEDER_M, DISTRIBUTION_M, DROP_M = 2000.0, 400.0, 60.0


def _nm(band: tuple[float, float]) -> str:
    return f"{band[0]:g}–{band[1]:g} nm"


def band_rows() -> list[tuple[str, tuple[float, float], tuple[float, float]]]:
    """Each distinct pair of downstream and upstream bands, named by the system and the
    classes that use it.

    >>> for name, down, up in band_rows():
    ...     print(name, down, up)
    GPON B+ (1480.0, 1500.0) (1260.0, 1360.0)
    GPON C+ (1480.0, 1500.0) (1290.0, 1330.0)
    XGS-PON N1, N2, E1, E2 (1575.0, 1580.0) (1260.0, 1280.0)
    """
    seen: dict[tuple, list[PathClass]] = {}
    for c in path_classes():
        seen.setdefault((c.system.slug, c.downstream_nm, c.upstream_nm), []).append(c)
    return [(f"{cs[0].system.name} {', '.join(c.name for c in cs)}", down, up)
            for (_, down, up), cs in seen.items()]  # fmt: skip


def _axis(out: list, x0: float, w: float, y: float, lo: float, hi: float, step: float,
          unit: str, sz: float) -> None:  # fmt: skip
    """A horizontal scale from ``lo`` to ``hi`` with a tick and label every ``step``."""
    out.append(Line(x0, y, x0 + w, y, stroke=INK, width=0.25))
    v = lo
    while within(v, hi):
        x = x0 + (v - lo) / (hi - lo) * w
        out.append(Line(x, y, x, y + sz * 0.5, stroke=INK, width=0.25))
        out.append(Text(x, y + sz * 1.6, f"{v:g}", sz * 0.8, color=MUTED, valign="baseline"))
        v += step
    out.append(Text(x0 + w / 2, y + sz * 3.0, unit, sz * 0.85, color=MUTED, valign="baseline"))


def _wavelength_drawing() -> Drawing:
    """The downstream and upstream bands of each system on one wavelength scale."""
    sz = FONT_MM
    rows = band_rows()
    label_w = max(text_width(name, sz * 0.9) for name, _, _ in rows) + 4.0
    lo, hi = _NM_RANGE
    w = PANEL_W_MM - label_w
    title = "WAVELENGTHS ON ONE FIBER"
    out: list = [Text(0, sz, title, sz * 1.25, color=INK, anchor="start", valign="baseline")]
    y = sz * 3.0
    for name, down, up in rows:
        out.append(Text(0, y + ROW_H_MM * 0.5 + sz * 0.3, name, sz * 0.9, color=INK,
                        anchor="start", valign="baseline"))  # fmt: skip
        for band, color in ((up, UP), (down, DOWN)):
            x0 = label_w + (band[0] - lo) / (hi - lo) * w
            x1 = label_w + (band[1] - lo) / (hi - lo) * w
            out.append(Rect(x0, y + 1.5, max(x1 - x0, 0.8), ROW_H_MM - 3, fill=color,
                            stroke=None, title=_nm(band)))  # fmt: skip
        y += ROW_H_MM
    _axis(out, label_w, w, y + 1.0, lo, hi, 50.0, "Wavelength (nm)", sz)
    y += sz * 4.6
    key_x = label_w
    for text, color in (("Downstream, OLT to ONU", DOWN), ("Upstream, ONU to OLT", UP)):
        out.append(Rect(key_x, y - sz * 0.7, sz * 1.4, sz * 0.8, fill=color, stroke=None))
        out.append(Text(key_x + sz * 2.0, y, text, sz * 0.85, color=INK, anchor="start",
                        valign="baseline"))  # fmt: skip
        key_x += sz * 2.0 + text_width(text, sz * 0.85) + sz * 3
    d = Drawing(view=(0, 0, PANEL_W_MM, y + sz * 0.6), units="mm", stroke=0.25, font=sz,
                title="PON wavelengths")  # fmt: skip
    d.add(*out)
    return d


def _class_drawing(worked: OntLoss | None = None) -> Drawing:
    """Each path loss class's attenuation range as a bar on one dB scale, with the worked
    ONT's loss marked across them.

    Parameters
    ----------
    worked
        The worked ONT's loss, to mark.

    Returns
    -------
    Drawing
        The bars.
    """
    sz = FONT_MM
    classes = path_classes()
    names = [f"{c.system.name} {c.name}" for c in classes]
    label_w = max(text_width(n, sz * 0.9) for n in names) + 4.0
    lo, hi = 10.0, 40.0
    w = PANEL_W_MM - label_w
    title = "OPTICAL PATH LOSS CLASSES"
    out: list = [Text(0, sz, title, sz * 1.25, color=INK, anchor="start", valign="baseline")]
    y = sz * 3.0
    top = y
    for c, name in zip(classes, names, strict=True):
        out.append(Text(0, y + ROW_H_MM * 0.5 + sz * 0.3, name, sz * 0.9, color=INK,
                        anchor="start", valign="baseline"))  # fmt: skip
        x0 = label_w + (c.min_loss_db - lo) / (hi - lo) * w
        x1 = label_w + (c.max_loss_db - lo) / (hi - lo) * w
        out.append(Rect(x0, y + 1.5, x1 - x0, ROW_H_MM - 3, fill=_SYSTEM_COLORS[c.system.slug],
                        stroke=None))  # fmt: skip
        out.append(Text(x0 + 1.5, y + ROW_H_MM * 0.5 + sz * 0.3,
                        f"{c.min_loss_db:g} to {c.max_loss_db:g} dB", sz * 0.8,
                        color="#ffffff", anchor="start", valign="baseline"))  # fmt: skip
        y += ROW_H_MM
    if worked is not None:
        x = label_w + (worked.loss.nominal_db - lo) / (hi - lo) * w
        out.append(Line(x, top - sz * 0.2, x, y + 0.5, stroke=INK, width=0.4, dash=True))
        out.append(Text(x, top - sz * 0.6, f"1:32 example, {_db(worked.loss.nominal_db)}",
                        sz * 0.8, color=INK, valign="baseline"))  # fmt: skip
    _axis(out, label_w, w, y + 1.0, lo, hi, 5.0, "Attenuation between OLT and ONU (dB)", sz)
    d = Drawing(view=(0, 0, PANEL_W_MM, y + sz * 3.6), units="mm", stroke=0.25, font=sz,
                title="PON path loss classes")  # fmt: skip
    d.add(*out)
    return d


def _db(v: float) -> str:
    return f"{g(round(v, 2))} dB"


def worked() -> OntLoss:
    """The first ONT of a 1:8 then 1:4 split (32 ONTs) on GPON class B+.

    >>> w = worked()
    >>> round(w.loss.nominal_db, 2), w.range_db, w.passes
    (22.34, (13, 28), True)
    """
    plan = gpon(SPLITS, FEEDER_M, distribution_m=[DISTRIBUTION_M], drop_m=DROP_M)
    return ont_losses(plan, pon_class="gpon-b-plus", write=False)["ont-1"]


def system_rows() -> list[tuple[str, ...]]:
    """Each system's Recommendation, line rates and bands.

    >>> system_rows()[1]
    ('XGS-PON', 'ITU-T G.9807.1', '9.95', '9.95', '1575–1580 nm', '1260–1280 nm')
    """
    out: list[tuple[str, ...]] = []
    for s in systems():
        out.append((s.name, s.recommendation, f"{s.downstream_gbit_s:.2f}",
                    f"{s.upstream_gbit_s:.2f}", _nm(s.downstream_nm),
                    _nm(s.upstream_nm)))  # fmt: skip
    return out


def worked_rows(w: OntLoss) -> list[tuple[str, ...]]:
    """The worked ONT's loss, item by item, then the total against the class.

    Parameters
    ----------
    w
        The worked ONT's loss.

    Returns
    -------
    list[tuple[str, ...]]
        The rows.

    Examples
    --------
    >>> worked_rows(worked())[3]
    ('Splitters 1:8 and 1:4', '', '18 dB')
    """
    rows: list[tuple[str, ...]] = []
    for i in w.loss.items:
        label = (
            "Splitters " + " and ".join(f"1:{n}" for n in SPLITS) if i.key == "other" else i.label
        )
        quantity = "" if i.key == "other" else f"{i.quantity} × {i.unit}"
        rows.append((label, quantity, _db(i.loss_db)))
    rows.append((f"Total, against class B+ {w.range_db[0]:g} to {w.range_db[1]:g} dB", "",
                 _db(w.loss.nominal_db)))  # fmt: skip
    return rows


def _pon_drawing() -> Drawing:
    """Wavelengths and classes side by side on top; the systems and the worked split under
    them, each placed from its measured extents."""
    w = worked()
    waves, classes = _wavelength_drawing(), _class_drawing(w)
    sys_table = Table("Systems", [Column("System", 24), Column("Recommendation", 40),
                                  Column("Down (Gb/s)", 30, "end"),
                                  Column("Up (Gb/s)", 26, "end"),
                                  Column("Downstream", 36), Column("Upstream", 36)],
                      system_rows(), size=FONT_MM)  # fmt: skip
    example = Table(f"1:32 split worked: feeder {g(FEEDER_M / 1000)} km, "
                    f"distribution {g(DISTRIBUTION_M)} m, drop {g(DROP_M)} m",
                    [Column("Item", 104), Column("Quantity", 52, "end"),
                     Column("Loss", 28, "end")],
                    worked_rows(w), size=FONT_MM)  # fmt: skip
    x_r = PANEL_W_MM + GAP_MM * 1.5
    y_low = max(waves.view[3], classes.view[3]) + GAP_MM
    width = max(x_r + PANEL_W_MM, sys_table.width + GAP_MM * 1.5 + example.width)
    height = y_low + max(sys_table.height(), example.height())
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=FONT_MM,
                title="PON at a glance")  # fmt: skip
    d.add(Group(tuple(waves.items), transform=translate(0, 0)))
    d.add(Group(tuple(classes.items), transform=translate(x_r, 0)))
    d.add(*sys_table.draw(0, y_low))
    d.add(*example.draw(sys_table.width + GAP_MM * 1.5, y_low))
    return d


def class_table() -> DataTable:
    """Every path loss class as data."""
    rows: list[Row] = [
        {"id": c.slug, "name": f"{c.system.name} {c.name}", "system": c.system.name,
         "min_loss_db": c.min_loss_db, "max_loss_db": c.max_loss_db,
         "downstream_nm": _nm(c.downstream_nm), "upstream_nm": _nm(c.upstream_nm),
         "source": c.source}
        for c in path_classes()
    ]  # fmt: skip
    return DataTable("classes", "Optical path loss classes", "name",
                     (Field("name", "Class"), Field("system", "System"),
                      Field("min_loss_db", "Least attenuation", "dB"),
                      Field("max_loss_db", "Most attenuation", "dB"),
                      Field("downstream_nm", "Downstream band"),
                      Field("upstream_nm", "Upstream band")), tuple(rows))  # fmt: skip


def _system_sources(ss: tuple[System, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(s.source for s in ss))


def pon_at_a_glance() -> ReferenceSheet:
    """GPON and XGS-PON wavelengths, path loss classes and rates, with a split worked through.

    >>> s = pon_at_a_glance()
    >>> s.title
    'PON at a glance: wavelengths, loss classes and a split worked'
    >>> s.item("xgs-pon-e1")[1]["max_loss_db"]
    33.0
    """
    w = worked()
    classes = path_classes()
    narrow = next(c.upstream_nm for c in classes if c.slug == "gpon-c-plus")
    xgs_up = next(s.upstream_nm for s in systems() if s.slug == "xgs-pon")
    alt = (
        "Wavelength bands on one scale from 1250 to 1600 nm: "
        + "; ".join(f"{n} downstream {_nm(d)}, upstream {_nm(u)}" for n, d, u in band_rows())
        + ". Attenuation range of each path loss class: "
        + "; ".join(f"{c.system.name} {c.name} {c.min_loss_db:g} to {c.max_loss_db:g} dB"
                    for c in classes)
        + ". Systems: "
        + "; ".join(f"{r[0]} ({r[1]}) {r[2]} Gb/s down, {r[3]} Gb/s up" for r in system_rows())
        + ". A 1:32 split worked: "
        + "; ".join(f"{r[0]} {r[2]}" for r in worked_rows(w))
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="pon-at-a-glance",
        title="PON at a glance: wavelengths, loss classes and a split worked",
        lede=(
            "GPON and XGS-PON can share one fiber once GPON's upstream keeps to the narrow "
            f"{_nm(narrow)} band, clear of XGS-PON's {_nm(xgs_up)}. The class sets the loss "
            "the ODN must fall within: a 1:32 split "
            f"over {g(round(w.loss.inp.length_km, 2))} km loses {_db(w.loss.nominal_db)}, "
            f"inside class B+ with {_db(w.margin_db)} to spare, more than the "
            f"{_db(w.loss.margin_db)} to keep for repairs and aging."
        ),
        body=_pon_drawing(),
        alt=alt,
        notes=(
            "Splitter losses in the worked split are the most ITU-T G.671 clause 6.6 allows at "
            "1490 nm; connector, splice and margin-to-keep values are planning values from "
            "optical.budget. Use the figures of your own components.",
        ),
        sources=(
            *_system_sources(systems()),
            "Recommendation ITU-T G.984.2 (08/2019), Annex A and Appendix V (classes B+ and C+)",
            "Recommendation ITU-T G.9807.1 (02/2023), Table B.6.1 (classes N1 to E2)",
            "Recommendation ITU-T G.671 (11/2025), clause 6.6 (PON splitter insertion loss)",
        ),  # fmt: skip
        verify=("ITU-T G.984.2 and G.9807.1 class tables (#374)",),
        formats=("wide", "letter", "a4"),
        revision=5,  # r5: the margin to keep is no longer counted as loss
        data=(class_table(),),
        category="PON and FTTx",
    )
