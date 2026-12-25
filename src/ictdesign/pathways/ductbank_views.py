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
"""

from ..draw import Circle, Drawing, Line, Polyline, Rect, Text
from ..draw.drawing import INK, MUTED
from ..errors import ICTDesignError
from ..precision import fmt
from ..units import mm_to_in
from .ductbank import DuctBankResult
from .marking import color_for

__all__ = ["CONCRETE", "section"]

CONCRETE = "#e4e2dc"  # the envelope's fill
EARTH = "#f3ede2"  # soil between grade and the envelope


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
