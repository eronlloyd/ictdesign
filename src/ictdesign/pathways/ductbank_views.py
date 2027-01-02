"""A duct bank drawn in section, from ``ductbank.calculate``: the concrete envelope, each
conduit at its size with its bore and position, the reinforcing bars, the finished grade above
with the burial depth, and the envelope's width, height, conduit spacing and cover
dimensioned. Conduits can be tinted by the facility each carries, in the APWA uniform colors
of ``marking``.

>>> from ictdesign.pathways.ductbank import DuctBankInput, calculate
>>> r = calculate(DuctBankInput("pvc40", ((103, 103), (103, None)), depth_mm=762))
>>> d = section(r, uses={"A1": "communications", "A2": "communications"})
>>> sorted(t.text for t in d.items if getattr(t, "text", "") in ("A1", "A2", "B1"))
['A1', 'A2', 'B1']

``envelope_section`` is the working drawing of the same bank: the conduits in the colors they are
bought in, the bars and their tie, and those too close to a conduit in red.
"""

from __future__ import annotations

from collections.abc import Mapping

from ..draw import (
    Circle,
    Dim,
    Drawing,
    Earth,
    Hatch,
    Layer,
    Line,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    standard_layers,
)
from ..draw.drawing import INK, MUTED
from ..errors import ICTDesignError
from ..precision import fmt
from ..units import MM_PER_IN, length_text, mm_to_in
from .ductbank import DuctBankResult
from .marking import color_for

__all__ = ["CONCRETE", "envelope_section", "section"]

CONCRETE = "#e4e2dc"  # the envelope's fill
EARTH = "#f3ede2"  # soil between grade and the envelope
_DUCT, _CLASH, _BAR, _TIE = "#2a78d6", "#b42318", "#3b3a36", "#6b6a64"
UNITS = ("mm", "in")


def _unit(units: str) -> float:
    """What a millimeter is in the drawing's units."""
    if units not in UNITS:
        raise ICTDesignError(f"A section is drawn in {' or '.join(UNITS)}, not {units!r}.")
    return 1.0 if units == "mm" else 1 / MM_PER_IN


def _length(value_mm: float, units: str) -> str:
    """A dimension's text: ``660 mm``, or ``2'-2"`` to the nearest 1/8 in."""
    if units == "in":
        return length_text(value_mm, denominator=8)
    return fmt(value_mm, "value_mm", places=0, commas=True)


def _buried_layers(**extra: Layer) -> dict[str, Layer]:
    """The layers of a section through the ground: the soil and grade, the parts named in
    ``extra``, the ducts, cables, text and dimensions."""
    layers = standard_layers("spaces", "pathways", "cabling", "labels", "dimensions")
    return {"spaces": layers.pop("spaces"), **extra, **layers}


def _len(mm: float) -> str:
    return f"{fmt(mm, 'length_mm', places=0, commas=True)} ({mm_to_in(mm):.3g} in)"


def section(result: DuctBankResult, *, uses: dict[str, str] | None = None,
            text_mm: float = 22.0, soil_mm: float | None = None,
            title: str = "Duct bank section") -> Drawing:  # fmt: skip
    """The duct bank in section, at full size in mm (scale it to place it).

    Parameters
    ----------
    result
        The laid-out bank from ``ductbank.calculate``.
    uses
        The facility each position carries (``{"A1": "communications"}``), keys of
        ``marking.FACILITIES``; a conduit not named is drawn plain, as a spare.
    text_mm
        The labels' and dimensions' text size, at full size.
    soil_mm
        Draw the soil over the envelope this tall, with a break, when the burial depth is
        deeper; the depth is still dimensioned at its true value. None draws it to scale.
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The section, envelope's top-left corner at (0, 0), grade above it.

    Raises
    ------
    ICTDesignError
        For a use at a position with no conduit.
    """
    uses = uses or {}
    names = {d.name for d in result.ducts}
    for pos in uses:
        if pos not in names:
            raise ICTDesignError(f"There is no conduit at {pos} to carry {uses[pos]}.")
    sz = text_mm
    w, h = result.width_mm, result.height_mm
    true_depth = result.inp.depth_mm
    depth = true_depth
    broken = depth is not None and soil_mm is not None and depth > soil_mm
    if broken:
        depth = soil_mm
    above = (depth if depth is not None else 0.0) + sz * 3.0
    items: list = []
    if depth is not None and true_depth is not None:
        items.append(Rect(-sz * 4, -depth, w + sz * 8, depth, fill=EARTH, stroke=None,
                          title="Soil over the envelope"))  # fmt: skip
        items.append(Line(-sz * 4, -depth, w + sz * 4, -depth, stroke=INK, width=sz * 0.12))
        items.append(Text(-sz * 4, -depth - sz * 0.8, "Finished grade", sz, color=INK,
                          anchor="start", valign="bottom"))  # fmt: skip
        x = -sz * 1.6
        items.append(Line(x, -depth, x, 0, stroke=INK, width=sz * 0.05, arrow="both"))
        need = result.inp.required_depth_mm
        if broken:
            # A break across the soil: two short zigzags, the depth not to scale.
            ym, zz = -depth / 2, sz * 0.5
            for dy in (-zz, zz):
                pts = []
                xs = -sz * 0.4
                while xs < w + sz * 3:
                    pts.append((xs, ym + dy))
                    pts.append((xs + sz * 0.5, ym + dy - zz))
                    pts.append((xs + sz, ym + dy + zz))
                    xs += sz * 1.5
                items.append(Polyline(tuple(pts), stroke=MUTED, width=sz * 0.05))
        items.append(Text(x - sz * 0.6, -depth / 2, f"{_len(true_depth)} cover", sz, color=INK,
                          anchor="middle", rotate=90))  # fmt: skip
        items.append(Text(x + sz * 0.6, -depth / 2, f"at least {_len(need)}", sz * 0.85,
                          color=MUTED, anchor="middle", rotate=90, valign="top"))  # fmt: skip
    items.append(Rect(0, 0, w, h, fill=CONCRETE, stroke=INK, width=sz * 0.1,
                      title="Concrete envelope"))  # fmt: skip
    for d in result.ducts:
        use = uses.get(d.name)
        fill = color_for(use).hex if use else "#ffffff"
        items.append(Circle(d.cx_mm, d.cy_mm, d.outer_mm / 2, fill=fill, stroke=INK,
                            width=sz * 0.08,
                            title=f"{d.name}: {d.trade_size} {use or 'spare'}"))  # fmt: skip
        items.append(Circle(d.cx_mm, d.cy_mm, d.inner_mm / 2, stroke=INK, width=sz * 0.04))
        if use:
            items.append(Text(d.cx_mm, d.cy_mm, d.name, sz, color=INK))
        else:
            items.append(Text(d.cx_mm, d.cy_mm - sz * 0.45, d.name, sz, color=INK))
            items.append(Text(d.cx_mm, d.cy_mm + sz * 0.75, "spare", sz * 0.8, color=MUTED))
    if result.bar:
        for bar in result.bars:
            items.append(Circle(bar.x_mm, bar.y_mm, max(result.bar.diameter_mm / 2, sz * 0.2),
                                fill=INK, stroke=INK, title="Reinforcing bar"))  # fmt: skip
    # Width under the envelope, height to its right.
    yb = h + sz * 1.8
    items.append(Line(0, yb, w, yb, stroke=INK, width=sz * 0.05, arrow="both"))
    items.append(Text(w / 2, yb + sz * 1.2, _len(w), sz, color=INK))
    xr = w + sz * 1.8
    items.append(Line(xr, 0, xr, h, stroke=INK, width=sz * 0.05, arrow="both"))
    items.append(Text(xr + sz * 1.0, h / 2, _len(h), sz, color=INK, rotate=90))
    # Cover and spacing along the top row, where the first two conduits are.
    row = sorted((d for d in result.ducts if d.row == 0), key=lambda d: d.column)
    first = row[0]
    yc = first.cy_mm
    items.append(Line(0, yc, first.cx_mm - first.outer_mm / 2, yc, stroke=INK,
                      width=sz * 0.04, arrow="both"))  # fmt: skip
    items.append(Text((first.cx_mm - first.outer_mm / 2) / 2, yc - sz * 0.7,
                      fmt(result.inp.cover_mm, "cover_mm", places=0, commas=True), sz * 0.8,
                      color=INK))  # fmt: skip
    if len(row) > 1:
        a, b = row[0], row[1]
        x0, x1 = a.cx_mm + a.outer_mm / 2, b.cx_mm - b.outer_mm / 2
        items.append(Line(x0, yc, x1, yc, stroke=INK, width=sz * 0.04, arrow="both"))
        items.append(Text((x0 + x1) / 2, yc - sz * 0.7,
                          fmt(result.inp.spacing_mm, "spacing_mm", places=0, commas=True),
                          sz * 0.8, color=INK))  # fmt: skip
    left = -sz * 4
    right = xr + sz * 2.4
    view = (left, -above, right - left, above + yb + sz * 2.2)
    return Drawing(view=view, items=items, title=title, units="mm", stroke=sz * 0.06,
                   font=sz)  # fmt: skip


def envelope_section(result: DuctBankResult, *, units: str = "mm",
                     colors: Mapping[str, tuple[str, str]] | None = None) -> Drawing:  # fmt: skip
    """The duct bank cut across as a working drawing: the concrete envelope in the soil under the
    finished grade, each conduit's wall and bore with its position and trade size, the bars and the
    tie round them, and the envelope's width, height and cover. A conduit too close to a bar is red,
    or has a red ring round it when it has a color of its own.

    Parameters
    ----------
    result
        The laid-out bank, from ``ductbank.calculate``.
    units
        What the drawing and its labels are in: ``mm`` or ``in`` (feet and inches).
    colors
        The color a position's conduit is made in, as its name and its CSS color:
        ``{"A1": ("Orange", "#f58220")}``. The others are drawn in blue.

    Returns
    -------
    Drawing
        The section, with y = 0 at the finished grade, or at the top of the envelope when the bank
        has no burial depth, and x = 0 at the envelope's left face.

    Raises
    ------
    ICTDesignError
        For other units, or a color at a position with no conduit.

    Examples
    --------
    >>> from ictdesign.pathways.ductbank import DuctBankInput, calculate
    >>> bank = calculate(DuctBankInput("pvc40", ((103, 103),), depth_mm=762))
    >>> drawing = envelope_section(bank, units="in", colors={"A1": ("Orange", "#f58220")})
    >>> print(drawing.desc)
    2 conduits in a concrete envelope 1'-6" wide and 10 1/2" high, 2'-6" below grade.
    """
    colors = colors or {}
    for position in sorted(colors.keys() - {d.name for d in result.ducts}):
        raise ICTDesignError(f"There is no conduit at {position} to color.")
    k = _unit(units)
    w, h = result.width_mm * k, result.height_mm * k
    depth = result.inp.depth_mm
    buried = depth is not None
    top = (depth or 0.0) * k  # of the envelope, below grade
    size = max(w, h + top)
    font, stroke = max(size / 30, 20 * k), size / 300
    side = max(150 * k, w * 0.3) if buried else 0.0
    below = max(100 * k, h * 0.25) if buried else 0.0
    pad = font * 4
    desc = (
        f"{len(result.ducts)} conduits in a concrete envelope "
        f"{_length(result.width_mm, units)} wide and {_length(result.height_mm, units)} high"
    )
    if depth is not None:
        desc += f", {_length(depth, units)} below grade"
    if result.bars:
        desc += f", with {len(result.bars)} reinforcing bars"
    d = Drawing(
        view=(-side - pad, -pad, w + 2 * side + 2 * pad, top + h + below + 2 * pad),
        title="Cross-section of the duct bank", desc=f"{desc}.", units=units, stroke=stroke,
        font=font,
        layers=_buried_layers(concrete=Layer(8, label="Concrete"),
                              rebar=Layer(1, label="Reinforcing bars")),
        styles={"concrete": Style(hatch=Hatch("AR-CONC", mm_to_in(font / k) * 0.4)),
                "rebar": Style(hatch=Hatch(color=1))},
    )  # fmt: skip
    if buried:
        d.add(Earth(-side, 0, w + 2 * side, top + h + below, holes=((0, top, w, h),),
                    tile=max(size / 10, 38 * k)),
              Line(-side, 0, w + side, 0, width=stroke * 2.5, layer="spaces"),
              Text(-side, -font * 0.8, "FINISHED GRADE", font * 0.8, anchor="start",
                   layer="labels"))  # fmt: skip
    d.add(Rect(0, top, w, h, fill="#d9d7cf", stroke="#52514e", layer="concrete", style="concrete"))
    bar, tie = result.bar, result.tie
    if bar and tie and result.bars:
        span = (bar.diameter_mm + tie.diameter_mm) / 2
        xs, ys = [b.x_mm for b in result.bars], [b.y_mm for b in result.bars]
        d.add(Rect((min(xs) - span) * k, top + (min(ys) - span) * k,
                   (max(xs) - min(xs) + 2 * span) * k, (max(ys) - min(ys) + 2 * span) * k,
                   stroke=_TIE, width=tie.diameter_mm * k, rx=tie.diameter_mm * k,
                   layer="rebar"))  # fmt: skip
    for duct in result.ducts:
        x, y = duct.cx_mm * k, top + duct.cy_mm * k
        outer, inner = duct.outer_mm / 2 * k, duct.inner_mm / 2 * k
        clash = duct.name in result.clashes
        label = f'{duct.trade_size}"' if units == "in" else str(duct.size)
        name, color = colors.get(duct.name, ("", ""))
        title = f"{duct.name}: {label}" + (f", {name.lower()}" if name else "")
        if color:  # outlined, so that white shows
            d.add(Ring(x, y, outer, inner, color, title=title, edge="#52514e", cad_color=True,
                       layer="pathways"))  # fmt: skip
            if clash:
                d.add(Circle(x, y, outer + stroke * 2.5, stroke=_CLASH, width=stroke * 2.5,
                             layer="pathways"))  # fmt: skip
        else:
            d.add(Ring(x, y, outer, inner, _CLASH if clash else _DUCT, title=title,
                       layer="pathways"))  # fmt: skip
        if inner * 2 >= font * 2.2:  # room for the position and the size under it
            d.add(Text(x, y - font * 0.45, duct.name, font * 0.8, layer="labels"),
                  Text(x, y + font * 0.55, label, font * 0.65, layer="labels"))  # fmt: skip
        else:
            d.add(Text(x, y, duct.name, font * 0.7, layer="labels"))
    if bar:
        d.add(*(Circle(b.x_mm * k, top + b.y_mm * k, bar.diameter_mm / 2 * k, fill=_BAR,
                       layer="rebar", style="rebar", title="Reinforcing bar")
                for b in result.bars))  # fmt: skip
    gap = font * 2.2  # the dimensions are outside the soil, their extension lines through it
    d.add(Dim(0, top + h, w, top + h, _length(result.width_mm, units), offset=-(below + gap)),
          Dim(w, top, w, top + h, _length(result.height_mm, units), offset=side + gap,
              vertical=True))  # fmt: skip
    if depth:
        d.add(Dim(0, 0, 0, top, f"{_length(depth, units)} cover", offset=-(side + gap),
                  vertical=True))  # fmt: skip
    return d
