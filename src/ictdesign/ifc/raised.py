"""A raised floor in an IFC model: its pedestals, stringers and panels, and the bonding grid under
them (#1140).

``ifc_model(layout, raised_floor=floor)`` adds what ``raised_elements`` gives for a
``spaces.raised_floor.RaisedFloor``: one ``IfcElementAssembly`` (RAISEDFLOOR) with an
``IfcCovering`` (FLOORING) for each panel, cut at the walls, columns and cable cutouts, an
``IfcMember`` (POST) for each pedestal, down to the slab, and an ``IfcMember`` (MEMBER) for each
stringer. A panel's ratings are in ``ICT_FloorPanel`` on its type. ``bonding_elements`` does the
same for a ``spaces.raised_floor_bonding.BondingGrid``: an ``IfcCableSegment`` (CONDUCTORSEGMENT)
for each length of conductor and an ``IfcDiscreteAccessory`` (GROUNDINGCLAMP) where two cross.

``read_raised_floor`` and ``read_bonding_grid`` read both back from a file of the library's own.
``ifc.read.to_layout`` gives the layout the floor's height and tile size.

The pieces are drawn to simple sizes: the ``framing-depth-mm`` rule for panel and stringer, the
post and base in ``data/raised_floors.toml``. Heads, adhesive and screws are left out.

>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> room = Layout(Floor("Cage", rect(0, 0, 2400, 1800)))
>>> floor = RaisedFloor(room.floor.outline, height_mm=600, changed={"AB02": "grate-1000"})
>>> model = ifc_model(room, raised_floor=floor)
>>> for ifc_class in ("IfcCovering", "IfcMember"):
...     print(ifc_class, sum(e.ifc_class == ifc_class for e in model.elements))
IfcCovering 12
IfcMember 51
>>> read_raised_floor(model) == floor
True
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from itertools import pairwise
from typing import Any

from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, clip_to_box, polygon_area
from ..precision import COINCIDENT_MM, IFC_DIGITS, fmt
from ..spaces.floor import Grid
from ..spaces.raised_floor import Panel, RaisedFloor, RowTiles, floor_rule
from ..spaces.raised_floor_bonding import BondingGrid
from ..units import in_to_mm
from .mapping import resolve
from .model import Element, ElementType, Geometry, IfcModel, Value
from .write import _extrude

__all__ = ["raised_elements", "bonding_elements", "read_raised_floor", "read_bonding_grid"]

_FLOOR_KEY, _GRID_KEY = "raised-floor", "bonding-grid"
PANEL_MM = 35.0  # a panel's depth at its edge, for drawing (the source of framing-depth-mm)
_BASE_MM = 6.0  # a pedestal's base plate, for drawing
_UNDER_MM = 25.0  # from the underside of the stringers to the bonding grid, for drawing


def _r(v: float) -> float:
    return round(v, IFC_DIGITS) + 0.0


def _numbers(values: Iterable[float]) -> Value:
    return ("IfcText", " ".join(f"{v:.10g}" for v in values))


def _pset(name: str, *props: tuple[str, Value | None]) -> tuple[str, tuple[tuple[str, Value], ...]]:
    return name, tuple((k, v) for k, v in props if v is not None)


def _block(x0: float, y0: float, z0: float, dx: float, dy: float, dz: float) -> Geometry:
    return Geometry("box", (_r(x0), _r(y0), _r(z0), _r(dx), _r(dy), _r(dz)))


def _cut_panel(outline: Sequence[Point], box: Box, holes: Sequence[Box],
               at: Point) -> tuple[Geometry, ...]:  # fmt: skip
    """What is left of a panel between the walls and around its holes, from its corner ``at``."""

    def local(points: Iterable[Point]) -> list[Point]:
        return [(_r(x - at[0]), _r(at[1] - y)) for x, y in points]

    def solid(part: Sequence[Point]) -> Geometry:
        return Geometry("prism", outline=tuple(local(part)), z0=-PANEL_MM, dz=PANEL_MM)

    x0, y0, x1, y1 = box
    own = [(max(a, x0), max(b, y0), min(c, x1), min(d, y1)) for a, b, c, d in holes
           if boxes_overlap(box, (a, b, c, d))]  # fmt: skip
    part = clip_to_box(outline, box)
    if not own:
        return (solid(part),)
    whole = polygon_area(part) >= (x1 - x0) * (y1 - y0) - 1
    a, b, c, d = own[0]
    if len(own) == 1 and whole and x0 < a and y0 < b and c < x1 and d < y1:
        points, faces = _extrude(local(((x0, y0), (x1, y0), (x1, y1), (x0, y1))),
                                 [local(((a, b), (c, b), (c, d), (a, d)))],
                                 lambda p, t: (p[0], p[1], (t - 1) * PANEL_MM))  # fmt: skip
        return (Geometry("mesh", points=tuple((_r(x), _r(y), _r(z)) for x, y, z in points),
                         faces=tuple((tuple(o), tuple(tuple(h) for h in hs))
                                     for o, hs in faces)),)  # fmt: skip
    # a hole at an edge, or several: the strips of panel between them
    ys = sorted({y0, y1, *(v for h in own for v in h[1::2])})
    out = []
    for low, high in pairwise(ys):
        x = x0
        across = sorted(h for h in own if h[1] < high and low < h[3])
        for h in (*across, (x1, low, x1, high)):
            if h[0] - x > COINCIDENT_MM:
                left = clip_to_box(part, (x, low, h[0], high))
                if len(left) > 2 and polygon_area(left) > 1:
                    out.append(solid(left))
            x = max(x, h[2])
    return tuple(out)


def _panel_type(p: Panel, wide: float, deep: float, schema: str) -> ElementType:
    pre, obj = resolve(schema, "IfcCovering", "FLOORING", object_type="")

    def real(v: float | None) -> Value | None:
        return None if v is None else ("IfcReal", round(v, 3))

    return ElementType(f"type:floor-panel:{p.slug}:{wide:.10g}x{deep:.10g}", "IfcCoveringType",
                       pre, obj, p.label, (_pset(
                           "ICT_FloorPanel", ("Slug", ("IfcLabel", p.slug)),
                           ("Kind", ("IfcLabel", p.kind)),
                           ("DesignLoadKn", real(p.design_kn)),
                           ("RollingLoad10PassesKn", real(p.rolling_10_kn)),
                           ("RollingLoad10000PassesKn", real(p.rolling_10000_kn)),
                           ("OpenPercent", real(p.open_percent) if p.open_percent else None),
                           ("Source", ("IfcText", p.source))),),
                       (_block(0, -deep, -PANEL_MM, wide, deep, PANEL_MM),),
                       _look(p))  # fmt: skip


def _look(p: Panel) -> str:
    return "airflow-panel" if p.open_percent else "floor-panel"


def _place(v: Point) -> str:
    return f"{v[0]:.10g}:{v[1]:.10g}"


def raised_elements(floor: RaisedFloor, schema: str = "IFC4X3_ADD2"
                    ) -> tuple[list[ElementType], list[Element]]:  # fmt: skip
    """A raised floor's element types and elements.

    Parameters
    ----------
    floor
        The floor, over the layout's own floor.
    schema
        The IFC schema.

    Returns
    -------
    tuple[list[ElementType], list[Element]]
        The types and the elements, the whole floor first. Keys come from the tiles' names and the
        pedestals' places, so GlobalIds stay the same when another part of the floor changes.
    """
    types: dict[str, ElementType] = {}
    g, up = floor.grid, floor.height_mm
    x0, y0, *_ = bounding_box(floor.outline)
    pre, obj = resolve(schema, "IfcElementAssembly", "USERDEFINED", object_type="RAISEDFLOOR")
    out = [Element(_FLOOR_KEY, "IfcElementAssembly", pre, obj, "Raised floor",
                   (_r(x0), _r(-y0), 0.0), description=f"Raised floor, {up:g} mm", psets=(_pset(
                       "ICT_RaisedFloor", ("Height", ("IfcPositiveLengthMeasure", up)),
                       ("Panel", ("IfcLabel", floor.panel_slug)),
                       ("Understructure", ("IfcLabel", floor.under_slug)),
                       ("Outline", _numbers(v for p in floor.outline for v in p)),
                       ("GridName", ("IfcLabel", g.name)),
                       ("GridOrigin", _numbers(g.origin_mm)),
                       ("GridPitch", _numbers((g.pitch_mm, *([g.pitch_y_mm] if g.pitch_y_mm
                                                             else ())))),
                       ("GridFirst", ("IfcInteger", g.first)),
                       ("RowTiles", ("IfcBoolean", isinstance(g, RowTiles))),
                       ("Columns", _numbers(v for c in floor.columns for v in c)),
                       ("Cutouts", _numbers(v for c in floor.cutouts for v in c))),))]  # fmt: skip

    cover, cover_obj = resolve(schema, "IfcCovering", "FLOORING", object_type="")
    for t in floor.tiles:
        ptype = _panel_type(t.panel, g.pitch_mm, g.py, schema)
        types.setdefault(ptype.key, ptype)
        at = t.box[:2]
        holes = [h for h in (*floor.columns, *floor.cutouts) if boxes_overlap(t.box, h)]
        shape = _cut_panel(floor.outline, t.box, holes, at) if t.cut else ()
        out.append(Element(f"{_FLOOR_KEY}/panel:{t.name}", "IfcCovering", cover, cover_obj,
                           f"Panel {t.name}", (_r(at[0]), _r(-at[1]), 0.0), tag=t.name,
                           description=t.panel.label + (", cut" if t.cut else ""),
                           type_key=ptype.key, geometry=shape, style=_look(t.panel),
                           parent=_FLOOR_KEY))  # fmt: skip

    post_mm = in_to_mm(floor.under.post_in)
    post, post_obj = resolve(schema, "IfcMember", "POST", object_type="")
    half, base = post_mm / 2, floor_rule("base-mm")
    stand = ElementType(f"type:floor-pedestal:{floor.under_slug}:{up:.10g}", "IfcMemberType", post,
                        post_obj, f"Pedestal, {up:g} mm floor", (_pset(
                            "ICT_FloorPedestal",
                            ("AxialLoadKn", ("IfcReal", round(floor.under.pedestal_kn, 3))),
                            ("Source", ("IfcText", floor.under.source))),),
                        (_block(-base / 2, -base / 2, -up, base, base, _BASE_MM),
                         _block(-half, -half, _BASE_MM - up, post_mm, post_mm,
                                up - PANEL_MM - _BASE_MM)), "floor-framing")  # fmt: skip
    types[stand.key] = stand
    out += [Element(f"{_FLOOR_KEY}/pedestal:{_place((p.x_mm, p.y_mm))}", "IfcMember", post,
                    post_obj, f"Pedestal {p.name}", (_r(p.x_mm), _r(-p.y_mm), 0.0), tag=p.name,
                    type_key=stand.key, style="floor-framing", parent=_FLOOR_KEY)
            for p in floor.pedestals]  # fmt: skip

    member, member_obj = resolve(schema, "IfcMember", "MEMBER", object_type="")
    deep = floor_rule("framing-depth-mm") - PANEL_MM
    for a, b in floor.stringers:
        long = math.dist(a, b)
        clear = _r(long - post_mm)
        if clear <= 0:
            continue
        key = f"type:floor-stringer:{clear:.10g}"
        name = f"Stringer, {fmt(long, 'length_mm', places=0)}"
        types.setdefault(key, ElementType(
            key, "IfcMemberType", member, member_obj, name,
            geometry=(_block(half, -half, -deep - PANEL_MM, clear, post_mm, deep),),
            style="floor-framing"))  # fmt: skip
        ax = ((b[0] - a[0]) / long, -(b[1] - a[1]) / long + 0.0)
        out.append(Element(f"{_FLOOR_KEY}/stringer:{_place(a)}:{_place(b)}", "IfcMember", member,
                           member_obj, "Stringer", (_r(a[0]), _r(-a[1]), 0.0), ax, type_key=key,
                           style="floor-framing", parent=_FLOOR_KEY))  # fmt: skip
    return list(types.values()), out


def _lengths(grid: BondingGrid) -> list[tuple[Point, Point]]:
    """The conductors as they are pulled: each straight length from end to end."""
    out: list[tuple[Point, Point]] = []
    for along in (0, 1):
        at = sorted(((a, b) if a[along] < b[along] else (b, a) for a, b in grid.conductors
                     if a[1 - along] == b[1 - along]),
                    key=lambda c: (c[0][1 - along], c[0][along]))  # fmt: skip
        for a, b in at:
            if out and out[-1][1] == a and out[-1][0][1 - along] == a[1 - along]:
                out[-1] = out[-1][0], b
            else:
                out.append((a, b))
    return out


def bonding_elements(grid: BondingGrid, schema: str = "IFC4X3_ADD2") -> list[Element]:
    """A bonding grid's elements. The bonds to racks, trays and the busbar are not among them.

    Parameters
    ----------
    grid
        The grid, on a raised floor's pedestals.
    schema
        The IFC schema.

    Returns
    -------
    list[Element]
        The whole grid first, then its conductors and clamps.
    """
    from ..power.conductors import size

    radius = in_to_mm(math.sqrt(size(grid.size).area_kcmil / 1000)) / 2
    half = in_to_mm(grid.floor.under.post_in) / 2
    z = -floor_rule("framing-depth-mm") - _UNDER_MM
    pre, obj = resolve(schema, "IfcElementAssembly", "USERDEFINED", object_type="BONDINGGRID")
    out = [Element(_GRID_KEY, "IfcElementAssembly", pre, obj, "Bonding grid", (0.0, 0.0, 0.0),
                   description=f"Bonding grid, {grid.size}", psets=(_pset(
                       "ICT_BondingGrid", ("Size", ("IfcLabel", grid.size)),
                       ("Xs", _numbers(grid.x_lines_mm)),
                       ("Ys", _numbers(grid.y_lines_mm))),))]  # fmt: skip
    pre, obj = resolve(schema, "IfcCableSegment", "CONDUCTORSEGMENT", object_type="")
    aside = half + radius  # it runs past the posts, one way over the other
    for a, b in _lengths(grid):
        flat = a[1] == b[1]
        shift = (0.0, aside, z + radius) if flat else (aside, 0.0, z - radius)
        path = tuple((_r(p[0] + shift[0]), _r(shift[1] - p[1]), _r(shift[2])) for p in (a, b))
        out.append(Element(f"{_GRID_KEY}/conductor:{_place(a)}:{_place(b)}", "IfcCableSegment", pre,
                           obj, f"Bonding conductor, {grid.size}", (0.0, 0.0, 0.0),
                           geometry=(Geometry("disk", radius=_r(radius), path=path),),
                           style="bonding", parent=_GRID_KEY))  # fmt: skip
    pre, obj = resolve(schema, "IfcDiscreteAccessory", "USERDEFINED", object_type="GROUNDINGCLAMP")
    grip = 2 * half + 4 * radius
    out += [Element(f"{_GRID_KEY}/clamp:{_place((p.x_mm, p.y_mm))}", "IfcDiscreteAccessory", pre,
                    obj, f"Clamp at {p.name}", (_r(p.x_mm), _r(-p.y_mm), 0.0),
                    geometry=(_block(-half - 4, -half - 4, z - 3 * radius, grip + 8, grip + 8,
                                     6 * radius),),
                    style="bonding", parent=_GRID_KEY)
            for p in grid.clamps]  # fmt: skip
    return out


# --- and back ------------------------------------------------------------------------------


def _said(model: IfcModel, name: str) -> tuple[Element, dict[str, Any]] | None:
    return next(((e, {k: v[1] for k, v in props}) for e in model.elements
                 for pset, props in e.psets if pset == name), None)  # fmt: skip


def _floats(text: str) -> tuple[float, ...]:
    return tuple(float(v) for v in text.split())


def _boxes(text: str) -> tuple[Box, ...]:
    v = _floats(text)
    return tuple((v[n], v[n + 1], v[n + 2], v[n + 3]) for n in range(0, len(v), 4))


def read_raised_floor(model: IfcModel) -> RaisedFloor | None:
    """The raised floor in a model that this library made.

    Parameters
    ----------
    model
        The model, from ``ifc.model.ifc_model`` or, for a file, ``ifc.read.read_ifc``.

    Returns
    -------
    RaisedFloor | None
        The floor, or None when there is none in it.
    """
    found = _said(model, "ICT_RaisedFloor")
    if found is None:
        return None
    whole, p = found
    slugs = {t.key: v[1] for t in model.types for pset, props in t.psets
             if pset == "ICT_FloorPanel" for k, v in props if k == "Slug"}  # fmt: skip
    outline = _floats(p["Outline"])
    ox, oy = _floats(p["GridOrigin"])
    pitch, *across = _floats(p["GridPitch"])
    kind = RowTiles if p["RowTiles"] else Grid
    changed = {e.tag: slug for e in model.elements
               if e.parent == whole.key and (slug := slugs.get(e.type_key, p["Panel"]))
               != p["Panel"]}  # fmt: skip
    return RaisedFloor(tuple(zip(outline[::2], outline[1::2], strict=True)),
                       kind(p["GridName"], (ox, oy), pitch, across[0] if across else None,
                            first=int(p["GridFirst"])),
                       p["Height"], p["Panel"], changed, _boxes(p["Columns"]), p["Understructure"],
                       _boxes(p["Cutouts"]))  # fmt: skip


def read_bonding_grid(model: IfcModel) -> BondingGrid | None:
    """The bonding grid in a model that this library made.

    Parameters
    ----------
    model
        The model, from ``ifc.model.ifc_model`` or, for a file, ``ifc.read.read_ifc``.

    Returns
    -------
    BondingGrid | None
        The grid on its raised floor, or None when the model has no grid or no raised floor.
    """
    found, floor = _said(model, "ICT_BondingGrid"), read_raised_floor(model)
    if found is None or floor is None:
        return None
    p = found[1]
    return BondingGrid(floor, _floats(p["Xs"]), _floats(p["Ys"]), p["Size"])
