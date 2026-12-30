"""Reference sheet: pluggable transceiver form factors, each module's top, side and front drawn
to one scale from its MSA or SFF specification, with the lanes, speeds, management interface
and power of every form factor that shares that module."""

from ..draw import Dim, Drawing, Text, Use, translate, wrap
from ..draw.text import text_width
from ..parts.formfactors import (
    MODULE_STYLES,
    SCHEMATIC,
    FormFactor,
    form_factors,
    module_end,
    module_side,
    module_top,
)
from ..parts.plugs import PART_STYLES
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

GAP = 8.0  # the least clear space between the views and the facts of a row
ROW_GAP = 7.0
NAME_W = 34.0
_FACT = 3.6  # text size of the facts, mm
_FACTS_W = 150.0
DIM = 3.4  # text size of the dimensions, mm

FIELDS = (
    Field("name", "Form factor"),
    Field("family", "Family"),
    Field("width_mm", "Module width", "mm"),
    Field("height_mm", "Module height", "mm"),
    Field("length_mm", "Overall length", "mm"),
    Field("in_cage_mm", "Length in the cage", "mm"),
    Field("front_w_mm", "Widest outside the cage", "mm"),
    Field("lanes", "Electrical lanes"),
    Field("speeds", "Speeds"),
    Field("management", "Management"),
    Field("max_power_w", "Highest fixed power class", "W"),
    Field("netbox", "NetBox interface types"),
)


def groups() -> list[list[FormFactor]]:
    """The form factors grouped by module: those of one size are drawn once."""
    out: dict[tuple, list[FormFactor]] = {}
    for f in form_factors().values():
        key = (f.width_mm, f.height_mm, f.length_mm, f.in_cage_mm, f.front_w_mm)
        out.setdefault(key, []).append(f)
    return list(out.values())


def facts(f: FormFactor) -> str:
    """One line on a form factor: its speeds, management and power.

    Parameters
    ----------
    f
        The form factor.

    Returns
    -------
    str
        The line.
    """
    power = ""
    if f.power_classes_w:
        power = f" · to {max(f.power_classes_w):g} W" + (" and declared above" if f.power_above_w
                                                          else "")  # fmt: skip
    return f"{f.name}: {', '.join(f.speeds())} · {f.management}{power}"


def form_factor_table() -> DataTable:
    """A row for each form factor, with its cited sizes, lanes, speeds and power.

    >>> row = form_factor_table().rows[0]
    >>> row["name"], row["width_mm"], row["speeds"]
    ('SFP', 13.55, '1G')
    """
    rows: list[Row] = []
    for f in form_factors().values():
        rows.append({
            "id": f.slug, "name": f.name, "family": f.family.upper(),
            "width_mm": f.width_mm, "height_mm": f.height_mm, "length_mm": f.length_mm,
            "in_cage_mm": f.in_cage_mm, "front_w_mm": f.front_w_mm, "lanes": f.lanes,
            "speeds": ", ".join(f.speeds()), "management": f.management,
            "max_power_w": f.max_power_w, "netbox": ", ".join(f.netbox) or None,
            "source": f.source,
        })  # fmt: skip
    return DataTable("form-factors", "Form factors", "name", FIELDS, tuple(rows))


def _columns() -> tuple[float, float, float, float]:
    """Where every row's cage front (top view), side view, front view and facts start, so the
    views line up in columns, ``GAP`` clear of the longest module before them."""
    gs = groups()
    front = max(g[0].front_mm for g in gs)
    body = max(g[0].in_cage_mm for g in gs) + 4 + 7  # the card edge and the width dimension
    widest = max(g[0].front_w_mm for g in gs)
    top_x = NAME_W + front
    side_x = top_x + body + GAP + front
    end_x = side_x + body + GAP + widest / 2
    return top_x, side_x, end_x, end_x + widest / 2 + GAP


def _names(group: list[FormFactor]) -> list[str]:
    """The names of a row's form factors, "SFP / SFP+ / ...", wrapped to the name column with
    each slash kept on the line of the name before it."""
    words = [f"{g.name} /" for g in group[:-1]] + [group[-1].name]
    lines: list[str] = []
    for word in words:
        trial = f"{lines[-1]} {word}" if lines else word
        if lines and text_width(trial, 4.6) <= NAME_W - 4:
            lines[-1] = trial
        else:
            lines.append(word)
    return lines


def _row(group: list[FormFactor], y: float) -> tuple[list, float]:
    """One module's row from its top edge ``y``: the names, the top, side and front views to
    scale with their sizes dimensioned, and a line of facts for each form factor."""
    f = group[0]
    w, h, front = f.width_mm, f.height_mm, f.front_mm
    tall = max(w, f.front_w_mm)
    cy = y + 7 + tall / 2  # room above for the length dimension
    top_x, side_x, end_x, facts_x = _columns()
    out: list = []
    for k, line in enumerate(_names(group)):
        out.append(Text(0, y + 10 + k * 5.6, line, 4.6, anchor="start", style="part-label"))
    out += [
        Use(module_top(f.slug, port=False), translate(top_x, cy)),
        Dim(top_x - front, cy - tall / 2, top_x + f.in_cage_mm, cy - tall / 2,
            f"{f.length_mm:g}", 2.5, size=DIM),
        Dim(top_x + f.in_cage_mm + 4, cy - w / 2, top_x + f.in_cage_mm + 4, cy + w / 2,
            f"{w:g}", 2.5, vertical=True, size=DIM),
        Use(module_side(f.slug), translate(side_x, cy)),
        Dim(side_x + f.in_cage_mm + 4, cy - h / 2, side_x + f.in_cage_mm + 4, cy + h / 2,
            f"{h:g}", 2.5, vertical=True, size=DIM),
        Use(module_end(f.slug), translate(end_x, cy)),
    ]  # fmt: skip
    ty = y + 8
    for g in group:
        for line in wrap(facts(g), _FACT, _FACTS_W):
            out.append(Text(facts_x, ty, line, _FACT, anchor="start", style="part-label"))
            ty += _FACT * 1.35
    bottom = max(cy + tall / 2 + 2, ty)
    return out, bottom


def form_factors_drawing() -> Drawing:
    """Every module size of ``data/form_factors.toml`` in a row, to one scale, with the views
    in columns under their headings."""
    top_x, side_x, end_x, facts_x = _columns()
    front = max(g[0].front_mm for g in groups())
    widest = max(g[0].front_w_mm for g in groups())
    styles = {**PART_STYLES, **MODULE_STYLES}
    d = Drawing(units="mm", stroke=0.2, font=3, styles=styles, title="Pluggable form factors")
    heads = (("Top", top_x - front), ("Side", side_x - front), ("Front", end_x - widest / 2),
             ("Lanes × rate = speed · management · power", facts_x))  # fmt: skip
    for text, x in heads:
        d.add(Text(x, 0, text, 4.0, anchor="start", style="part-label"))
    y = 3.0
    for g in groups():
        items, bottom = _row(g, y)
        d.add(*items)
        y = bottom + ROW_GAP
    d.view = (-2, -6, facts_x + _FACTS_W + 4, y - ROW_GAP + 8)
    return d


SOURCES = (
    "SNIA SFF-8432 Rev 5.2a (2018), SFP+ Module and Cage, Table 4-3 (SFP family sizes)",
    "SNIA SFF-8472 Rev 12.5a, Table 10-1 (SFP Power Levels)",
    "SNIA SFF-8661 Rev 2.5 (2018), QSFP+ 4X Module, Figure 5-1 (QSFP family sizes)",
    "SNIA SFF-8636 Rev 2.12, Table 6-16 (QSFP Power Classes)",
    "OSFP MSA, OSFP Module Specification Rev 5.2 (2025), Figures 3-2 and 12-4, Tables 1-1 and "
    "15-8 (OSFP and OSFP-RHS)",
    "OSFP MSA, OSFP-XD Specification Rev 1.11 (2025), Figures 3-2 and 3-3 (OSFP-XD)",
    "SNIA SFF-TA-1031 Rev 1.0 and draft 1.0.1, Figure 7-1 and Table 7-1 (SFP112 and SFP224)",
    "SFP-DD MSA Hardware Rev 5.2 (2023), Figure 27 and Table 11 (SFP-DD and SFP-DD112)",
    "QSFP112 MSA Rev 2.1.2 (2025), Figure 12 and Table 6 (QSFP112)",
    "QSFP-DD MSA Hardware Rev 7.1 (2024), Figures 42 and 63, Table 12 (QSFP-DD to QSFP-DD1600)",
    "NetBox dcim.choices.InterfaceTypeChoices (interface types)",
)  # every row's own source, by clause, is in the sheet's data


def pluggable_form_factors() -> ReferenceSheet:
    """SFP to OSFP-XD, with SFP-DD and QSFP-DD, from ``parts.formfactors``: each module's top,
    side and front at one scale, with the lanes, speeds, management and power of every form
    factor that uses it.

    >>> s = pluggable_form_factors()
    >>> s.title
    'Pluggable form factors: SFP, QSFP and OSFP families'
    >>> facts(form_factors()["qsfp28"])
    'QSFP28: 4 × 25G = 100G · SFF-8636 · to 5 W and declared above'
    """
    alt = (
        "Each pluggable module drawn from the top, the side and the front at one scale, a row "
        "per module size: "
        + "; ".join(f"{' and '.join(g.name for g in grp)}: {grp[0].width_mm:g} mm wide, "
                    f"{grp[0].height_mm:g} mm tall, {grp[0].length_mm:g} mm long"
                    for grp in groups())
        + ". Beside each, every form factor that uses that module, with its speeds, "
        "management interface and power."
    )  # fmt: skip
    return ReferenceSheet(
        slug="pluggable-form-factors",
        revision=5,  # r3: faces have their openings, gray pull tabs; r5: IBM Plex and the new logo
        title="Pluggable form factors: SFP, QSFP and OSFP families",
        lede=(
            "Every module to one scale, front (the cable end) to the left. Sizes from the MSA "
            "and SFF specifications; lanes × lane rate = port speed."
        ),
        body=form_factors_drawing(),
        alt=alt,
        notes=(
            "Width, height and lengths follow the sources; the "
            + ", ".join(SCHEMATIC)
            + " are drawn in proportion, not to a specification. Pull tabs and bails are drawn "
            "gray: the standards color them by the module's wavelength or reach. Power is "
            "the highest class with a fixed maximum; a module may declare more in a higher class.",
        ),
        sources=SOURCES,
        verify=("SFP224 against SFF-TA-1031 once Rev 1.0.1 is published (#369)",),
        formats=("wide", "letter", "a4"),
        data=(form_factor_table(),),
        category="Connectors and pluggables",
    )


__all__ = ["form_factor_table", "form_factors_drawing", "groups",
           "pluggable_form_factors"]  # fmt: skip
