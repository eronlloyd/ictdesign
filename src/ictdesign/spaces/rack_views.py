"""Plan, side, front and rear views of a rack or cabinet, with its clearances.

Each view is a ``Drawing`` in mm at full size, like ``racks.elevation``:

* ``rack_plan``: the top view, front at the bottom of the page: the outline (a cabinet's shell
  or a frame's posts), the mounting rails, the devices' depths as hidden lines, door swings,
  and the clearance zones around it, tinted and dimensioned.
* ``rack_side``: the left or right side: the outline, the rails, each device at its height and
  depth, and the front and rear clearances.
* ``rack_face``: the front or rear elevation inside the rack's outline.
* ``rack_views``: all of them on one sheet in third-angle projection: the plan above the front
  view, the left side to its left, the right side to its right and the rear beyond it.

Sizes come from the ``RackType`` (outer width, height and depth, mounting depth) and each
``DeviceType``'s ``depth_mm``; ``frame(rack_type)`` fills in typical sizes for what a rack type
leaves out, so a 2-post frame with no data sheet still draws.

>>> from ictdesign.spaces.racks import Rack, rack_type
>>> f = frame(rack_type("generic-cabinet-42u-600x1070"))
>>> f.width_mm, f.depth_mm, f.front_rail_mm, f.rear_rail_mm
(600.0, 1070.0, 160.0, 910.0)
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ..draw import (
    INK,
    MUTED,
    RACK_WIDTH_MM,
    Arc,
    Dim,
    Drawing,
    Group,
    Line,
    Meta,
    Polygon,
    Rect,
    Style,
    Text,
    standard_layers,
    translate,
)
from ..draw.text import wrap
from ..errors import ICTDesignError
from ..precision import close
from .clearances import Clearance, zones
from .keys import device_keys
from .racks import Device, Rack, RackType, elevation, rack_height

_POST_MM = 45.0  # a frame's upright, in plan
_SHELL_MM = 20.0  # a cabinet's side panel and door, in plan
LABEL = 40.0  # view titles and labels, at full size
GAP = 500.0  # between views on a sheet

STYLES = {
    "outline": Style(layer="equipment", fill="#ffffff", stroke=INK, width=2.0),
    "shell": Style(layer="equipment", fill="#d6d5cf", stroke=INK, width=1.2),
    "post": Style(layer="equipment", fill="#898781", stroke=INK, width=1.0),
    "rail": Style(layer="equipment", fill="#c3c2b7", stroke=INK, width=0.8),
    "hidden": Style(layer="equipment", stroke="#52514e", width=1.0, dash=True),
    "device-side": Style(layer="equipment", fill="#e9e8e3", stroke="#52514e", width=0.8),
    "door": Style(layer="equipment", stroke=MUTED, width=1.0, dash=True),
    "clearance": Style(
        layer="spaces/clearances",
        fill="#e34948",
        opacity=0.15,
        stroke="#b42318",
        width=1.2,
        dash=True,
    ),
    "clearance-label": Style(layer="spaces/clearances/labels", color="#b42318"),
    "working-space": Style(
        layer="spaces/clearances",
        fill="#f08c00",
        opacity=0.18,
        stroke="#d9480f",
        width=1.2,
        dash=True,
    ),
    "working-space-label": Style(layer="spaces/clearances/labels", color="#a63a0c"),
    "manager": Style(layer="equipment", fill="#dfe8df", stroke="#4d6b4d", width=1.0),
    "manager-side": Style(layer="equipment", stroke="#4d6b4d", width=1.5),
    "manager-finger": Style(layer="equipment", stroke="#4d6b4d", width=1.0),
    "view-title": Style(layer="notes", color=INK),
    "front-marker": Style(layer="equipment/labels", fill=INK),
    "note": Style(layer="notes", color=MUTED),
}


@dataclass(frozen=True, slots=True)
class Frame:
    """A rack's size, as drawn: outer ``width_mm``, ``depth_mm`` and ``height_mm``; the front
    and rear mounting rails' distance from the front face (``front_rail_mm``, ``rear_rail_mm``,
    the same for a 2-post frame); ``base_mm``, the height of the lowest unit's bottom above the
    floor; and ``doors`` for a cabinet."""

    width_mm: float
    depth_mm: float
    height_mm: float
    front_rail_mm: float
    rear_rail_mm: float
    base_mm: float
    doors: bool
    posts: int  # 2 or 4


def frame(rt: RackType) -> Frame:
    """The size of ``rt`` as drawn, with typical values for what it leaves out: a 2-post frame
    520 mm wide on a 380 mm base with the rails at its middle; a 4-post frame 600 mm wide and
    100 mm deeper than its mounting depth; a cabinet 600 mm wide and 300 mm deeper; the height
    from ``racks.rack_height``: published, or the units plus 100 mm (plinth and top).

    Parameters
    ----------
    rt
        The rack type.

    Returns
    -------
    Frame
        The size as drawn.
    """
    units = rt.u_height * rt.unit_mm
    two = rt.form_factor in ("2-post-frame", "wall-frame")
    width = rt.outer_width_mm or (520.0 if two else 600.0)
    mount = rt.mounting_depth_mm
    if two:
        depth = rt.outer_depth_mm or 380.0
        front = rear = depth / 2
    else:
        mount = mount or 0.7 * (rt.outer_depth_mm or 1000.0)
        extra = 300.0 if rt.form_factor.endswith("cabinet") else 100.0
        depth = rt.outer_depth_mm or mount + extra
        front = (depth - mount) / 2
        rear = front + mount
    height = rack_height(rt).mm
    base = max((height - units) * 0.6, 0.0)
    return Frame(float(width), float(depth), float(height), float(front), float(rear),
                 float(base), rt.form_factor.endswith("cabinet"), 2 if two else 4)  # fmt: skip


def device_depth(dev: Device, f: Frame) -> float:
    """How far a device reaches back from its mounting rail: its ``depth_mm``, else the
    mounting depth for a full-depth device and 300 mm for any other.

    Parameters
    ----------
    dev
        The device.
    f
        The rack's frame.

    Returns
    -------
    float
        The depth, in mm.
    """
    dt = dev.device_type
    if dt.depth_mm:
        return dt.depth_mm
    span = f.rear_rail_mm - f.front_rail_mm
    return span if dt.is_full_depth and span else min(300.0, f.depth_mm * 0.4)


def _extent(dev: Device, f: Frame) -> tuple[float, float]:
    """The device's front and back, as distances from the rack's front face."""
    d = device_depth(dev, f)
    if dev.face == "rear":
        return max(f.rear_rail_mm - d, 0.0), f.rear_rail_mm
    return f.front_rail_mm, min(f.front_rail_mm + d, f.depth_mm)


def _drawing(title: str, desc: str, items: list, font: float = 30.0) -> Drawing:
    d = Drawing(units="mm", title=title, desc=desc, font=font, stroke=1.0, styles=dict(STYLES),
                layers=standard_layers())  # fmt: skip
    d.add(*items)
    return d.fit(40)


def _zone_style(c: Clearance) -> str:
    return "working-space" if c.width_mm else "clearance"


def _clearance_items(f: Frame, c: Clearance) -> list:
    """Clearance zones in plan around the footprint (front at the bottom), dimensioned."""
    out: list = []
    style = _zone_style(c)
    for z in zones(f.width_mm, f.depth_mm, c):
        # zone y counts back from the front face; in plan the front is at y = depth
        y = f.depth_mm - z.y - z.h
        out.append(Rect(z.x, y, z.w, z.h, style=style, title=f"{z.side} clearance"))
        if z.side in ("front", "rear"):
            near = f.depth_mm if z.side == "front" else 0.0
            far = y + z.h if z.side == "front" else y
            out.append(Dim(z.x + z.w + 60, near, z.x + z.w + 60, far, f"{z.h:g}", 0,
                           vertical=True, layer="spaces/clearances/dimensions"))  # fmt: skip
            out.append(Text(z.x + z.w / 2, y + z.h / 2, f"{z.side.upper()} CLEARANCE", LABEL * 0.6,
                            style=f"{style}-label"))  # fmt: skip
        else:
            out.append(
                Dim(
                    z.x,
                    f.depth_mm + 60,
                    z.x + z.w,
                    f.depth_mm + 60,
                    f"{z.w:g}",
                    0,
                    layer="spaces/clearances/dimensions",
                )
            )
    return out


def _doors(f: Frame) -> list:
    """Door swings in plan, front and rear: one leaf hinged on the right up to 600 mm wide,
    else two leaves hinged on the outside edges."""
    if f.width_mm <= 600:
        leaves = [(f.width_mm, f.width_mm, (180.0, 270.0), (90.0, 180.0))]
    else:
        r = f.width_mm / 2
        leaves = [(0.0, r, (270.0, 360.0), (0.0, 90.0)),
                  (f.width_mm, r, (180.0, 270.0), (90.0, 180.0))]  # fmt: skip
    out = []
    for hinge, r, front, rear in leaves:
        out += [Arc(hinge, f.depth_mm, r, *front, style="door"),
                Line(hinge, f.depth_mm, hinge, f.depth_mm + r, style="door"),
                Arc(hinge, 0.0, r, *rear, style="door"),
                Line(hinge, 0.0, hinge, -r, style="door")]  # fmt: skip
    return out


def _managers(rt: RackType, f: Frame, view: str) -> list:
    """The vertical managers in the ``plan``, or on the ``front`` or ``rear`` face, each with its
    door (dashed) and a finger on both sides at every rack unit where its product has them."""
    from .cable_managers import manager_products

    out: list = []
    top = f.height_mm - f.base_mm - rt.u_height * rt.unit_mm
    for m in rt.managers:
        product = manager_products().get(m.product)
        said = m.name + (f", {product.maker} {product.part}" if product else "")
        x, wide, deep = m.left_mm - m.width_mm / 2, m.width_mm, m.depth_mm
        front = m.back_mm <= f.depth_mm / 2
        if view == "plan":
            y = f.depth_mm - m.back_mm - deep / 2
            out.append(Rect(x, y, wide, deep, style="manager", title=said))
            if product and product.door:
                at = y + deep if front else y
                out.append(Line(x, at, x + wide, at, style="rail", title=f"{m.name}'s door"))
            continue
        if front != (view == "front"):
            continue
        if not front:
            x = f.width_mm - x - wide
        out.append(Rect(x, 0, wide, f.height_mm, style="manager", title=said))
        if product and product.fingers:
            for n in range(rt.u_height + 1):
                y = top + n * rt.unit_mm
                out += [Line(a, y, a + wide / 4, y, style="manager-finger")
                        for a in (x, x + wide * 3 / 4)]  # fmt: skip
        if product and product.door:
            out.append(Rect(x + 8, 8, wide - 16, f.height_mm - 16, style="hidden",
                            title=f"{m.name}'s door"))  # fmt: skip
    return out


def _overall(rt: RackType, f: Frame) -> list:
    """The width over the managers that stand outside the rack, as a dimension."""
    lo = min([0.0, *(m.left_mm - m.width_mm / 2 for m in rt.managers)])
    hi = max([f.width_mm, *(m.left_mm + m.width_mm / 2 for m in rt.managers)])
    if close(hi - lo, f.width_mm):
        return []
    return [Dim(lo, 0, hi, 0, f"{hi - lo:g}", 180, layer="equipment/dimensions")]


def _plan_items(rack: Rack, c: Clearance | None) -> list:
    f = frame(rack.rack_type)
    out = []
    if c:
        out += _clearance_items(f, c)
    if f.doors:
        out += _doors(f)
    out.append(Rect(0, 0, f.width_mm, f.depth_mm, style="outline"))
    inner = (f.width_mm - RACK_WIDTH_MM) / 2
    if f.doors:
        out += [Rect(0, 0, _SHELL_MM, f.depth_mm, style="shell"),
                Rect(f.width_mm - _SHELL_MM, 0, _SHELL_MM, f.depth_mm, style="shell"),
                Rect(_SHELL_MM, f.depth_mm - _SHELL_MM, f.width_mm - 2 * _SHELL_MM, _SHELL_MM,
                     style="shell", title="front door"),
                Rect(_SHELL_MM, 0, f.width_mm - 2 * _SHELL_MM, _SHELL_MM, style="shell",
                     title="rear door")]  # fmt: skip
    rails = {f.front_rail_mm, f.rear_rail_mm}
    for r in sorted(rails):
        y = f.depth_mm - r
        for x in (inner, f.width_mm - inner - 20):
            out.append(Rect(x, y - 10, 20, 20, style="rail"))
        if not f.doors:
            for x in (inner - _POST_MM, f.width_mm - inner):
                out.append(Rect(max(x, 0), y - _POST_MM / 2, _POST_MM, _POST_MM, style="post"))
    # devices: the deepest outline on each face, as hidden lines
    for dev in rack.devices:
        if dev.position is None:
            continue
        a, b = _extent(dev, f)
        out.append(Rect(inner + 20, f.depth_mm - b, RACK_WIDTH_MM - 40, b - a, style="hidden",
                        title=dev.label))  # fmt: skip
    out += _managers(rack.rack_type, f, "plan") + _overall(rack.rack_type, f)
    # front marker and dimensions
    past = -min([0.0, *(m.left_mm - m.width_mm / 2 for m in rack.rack_type.managers)])
    out.append(
        Polygon(
            (
                (f.width_mm / 2 - 40, f.depth_mm + 30),
                (f.width_mm / 2 + 40, f.depth_mm + 30),
                (f.width_mm / 2, f.depth_mm + 80),
            ),
            style="front-marker",
        )
    )
    out.append(Text(f.width_mm / 2, f.depth_mm + 120, "FRONT", LABEL * 0.7, style="view-title"))
    out.append(Dim(0, 0, f.width_mm, 0, f"{f.width_mm:g}", 90, layer="equipment/dimensions"))
    out.append(
        Dim(
            0,
            0,
            0,
            f.depth_mm,
            f"{f.depth_mm:g}",
            -90 - max(c.left_mm if c else 0, past),
            vertical=True,
            layer="equipment/dimensions",
        )
    )
    return out


def rack_plan(rack: Rack, clearance: Clearance | None = None) -> Drawing:
    """The top view, front at the bottom, with ``clearance`` zones around it.

    Parameters
    ----------
    rack
        The rack.
    clearance
        The clearance to draw around it.

    Returns
    -------
    Drawing
        The top view.
    """
    return _drawing(f"Plan of {rack.label}", f"Top view of {rack.rack_type.model}.",
                    _plan_items(rack, clearance))  # fmt: skip


def _rack_meta(rack: Rack, key: str) -> Meta:
    key = key or (f"rack:{rack.name}" if rack.name else "")
    return Meta.of(key, "rack") if key else Meta()


def _side_items(rack: Rack, side: str, c: Clearance | None, *, key: str = "",
                ids: Sequence[str] = ()) -> list:  # fmt: skip
    """Seen from the rack's ``side``: from the left the front is on the right, from the right
    it is on the left. x 0 is the left edge of the view's outline, y 0 the top, floor at y =
    height."""
    if side not in ("left", "right"):
        raise ICTDesignError(f"Side must be left or right, not “{side}”.")
    rt = rack.rack_type
    f = frame(rt)
    ids = ids or device_keys([rack])[0]

    def x(dist_from_front: float) -> float:
        return f.depth_mm - dist_from_front if side == "left" else dist_from_front

    out: list = []
    if c:
        style = _zone_style(c)
        h = c.height_mm or f.height_mm
        for name, size, at in (("front", c.front_mm, 0.0), ("rear", c.rear_mm, f.depth_mm)):
            if not size:
                continue
            outward = -size if name == "front" else size
            x0, x1 = sorted((x(at), x(at + outward)))
            out.append(
                Rect(x0, f.height_mm - h, x1 - x0, h, style=style, title=f"{name} clearance")
            )
            out.append(
                Dim(
                    x0,
                    f.height_mm,
                    x1,
                    f.height_mm,
                    f"{size:g}",
                    -60,
                    layer="spaces/clearances/dimensions",
                )
            )
    out.append(Rect(0, 0, f.depth_mm, f.height_mm, style="outline", meta=_rack_meta(rack, key)))
    if f.doors:
        out += [Rect(min(x(0), x(_SHELL_MM)), 0, _SHELL_MM, f.height_mm, style="shell"),
                Rect(min(x(f.depth_mm), x(f.depth_mm - _SHELL_MM)), 0, _SHELL_MM, f.height_mm,
                     style="shell")]  # fmt: skip
    top_of_units = f.height_mm - f.base_mm - rt.u_height * rt.unit_mm
    for r in sorted({f.front_rail_mm, f.rear_rail_mm}):
        out.append(Rect(x(r) - 10, top_of_units, 20, rt.u_height * rt.unit_mm, style="rail"))
    for dev, name in zip(rack.devices, ids, strict=True):
        dt = dev.device_type
        if dev.position is None or not dt.u_height:
            continue
        a, b = _extent(dev, f)
        k = (
            (dev.position - rt.starting_unit)
            if rt.desc_units
            else (rt.top_unit + 1 - (dev.position + dt.u_height))
        )
        y = top_of_units + k * rt.unit_mm
        x0, x1 = sorted((x(a), x(b)))
        out.append(Rect(x0, y + 1, x1 - x0, dt.u_height * rt.unit_mm - 2, style="device-side",
                        title=dev.label, meta=Meta.of(name, "device")))  # fmt: skip
    for m in rt.managers:  # those on this side, in front of the rack as it is seen
        if (m.left_mm < f.width_mm / 2) == (side == "left"):
            x0, x1 = sorted((x(m.back_mm - m.depth_mm / 2), x(m.back_mm + m.depth_mm / 2)))
            out.append(Rect(x0, 0, x1 - x0, f.height_mm, style="manager-side", title=m.name))
    front_x = x(0)
    out.append(Text(front_x, -60, "FRONT", LABEL * 0.6, style="view-title"))
    out.append(Text(x(f.depth_mm), -60, "REAR", LABEL * 0.6, style="view-title"))
    out.append(Line(-200, f.height_mm, f.depth_mm + 200, f.height_mm, style="hidden"))  # floor
    out.append(
        Dim(
            f.depth_mm,
            0,
            f.depth_mm,
            f.height_mm,
            f"{f.height_mm:g}",
            90,
            vertical=True,
            layer="equipment/dimensions",
        )
    )
    return out


def rack_side(rack: Rack, side: str = "left", *, clearance: Clearance | None = None) -> Drawing:
    """The ``left`` or ``right`` side view, with the front and rear ``clearance``.

    Parameters
    ----------
    rack
        The rack.
    side
        ``left`` or ``right``.
    clearance
        The clearance to draw in front and behind.

    Returns
    -------
    Drawing
        The side view.
    """
    return _drawing(f"{side.capitalize()} side of {rack.label}",
                    f"{side.capitalize()} side view of {rack.rack_type.model}.",
                    _side_items(rack, side, clearance))  # fmt: skip


def _face_items(rack: Rack, face: str, ports: bool = False, *, key: str = "",
                ids: Sequence[str] = ()) -> tuple[list, dict]:  # fmt: skip
    rt = rack.rack_type
    f = frame(rt)
    el = elevation(rack, faces=(face,), ports=ports, key=key, ids=ids)
    out: list = [Rect(0, 0, f.width_mm, f.height_mm, style="outline")]
    if f.doors:
        out.append(Rect(0, 0, _SHELL_MM * 2, f.height_mm, style="shell"))
        out.append(Rect(f.width_mm - _SHELL_MM * 2, 0, _SHELL_MM * 2, f.height_mm, style="shell"))
    if f.posts == 2 or not f.doors:
        inner = (f.width_mm - RACK_WIDTH_MM) / 2
        out.append(Rect(inner - _POST_MM, 0, _POST_MM, f.height_mm, style="post"))
        out.append(Rect(f.width_mm - inner, 0, _POST_MM, f.height_mm, style="post"))
    if f.posts == 2:
        out.append(Rect(0, f.height_mm - 40, f.width_mm, 40, style="post", title="base"))
    top_of_units = f.height_mm - f.base_mm - rt.u_height * rt.unit_mm
    kept = [it for it in el.items if getattr(it, "style", "") != "face-title"]
    at = translate((f.width_mm - RACK_WIDTH_MM) / 2, top_of_units)
    if meta := _rack_meta(rack, key):  # the empty rack is one part, under what is in it
        empty, *kept = kept
        out = [Group((*out, Group(empty.items, at)), meta=meta)]
    out.append(Group(tuple(kept), at))
    out += _managers(rt, f, face) + _overall(rt, f)
    out.append(Line(-200, f.height_mm, f.width_mm + 200, f.height_mm, style="hidden"))  # floor
    out.append(Dim(0, 0, f.width_mm, 0, f"{f.width_mm:g}", 90, layer="equipment/dimensions"))
    return out, el.styles


def rack_face(rack: Rack, face: str = "front", *, ports: bool = False) -> Drawing:
    """The ``front`` or ``rear`` elevation drawn inside the rack's outline.

    Parameters
    ----------
    rack
        The rack.
    face
        ``front`` or ``rear``.
    ports
        Whether to draw the devices' ports.

    Returns
    -------
    Drawing
        The elevation.
    """
    items, styles = _face_items(rack, face, ports)
    d = _drawing(f"{face.capitalize()} of {rack.label}",
                 f"{face.capitalize()} elevation of {rack.rack_type.model}.", items)  # fmt: skip
    d.styles = {**styles, **d.styles}
    return d


def rack_views(rack: Rack, clearance: Clearance | None = None, *, ports: bool = False) -> Drawing:
    """Plan, front, left, right and rear views on one sheet in third-angle projection, the
    clearance zones on the plan and side views.

    Parameters
    ----------
    rack
        The rack.
    clearance
        The clearance to draw.
    ports
        Whether to draw the devices' ports.

    Returns
    -------
    Drawing
        The five views.
    """
    f = frame(rack.rack_type)
    c = clearance
    front_margin = (c.front_mm if c else 0) + 200
    rear_margin = (c.rear_mm if c else 0) + 200
    side_left = rear_margin + f.depth_mm + front_margin  # left view, front on its right
    x_front = side_left + GAP
    x_right = x_front + f.width_mm + GAP + front_margin
    x_rear = x_right + f.depth_mm + rear_margin + GAP
    face_items, face_styles = _face_items(rack, "front", ports)
    rear_items, _ = _face_items(rack, "rear", ports)
    plan_y = -(GAP + f.depth_mm + (c.front_mm if c else 0) + 200)
    views = [
        ("PLAN", x_front, plan_y, _plan_items(rack, c), f.width_mm),
        ("LEFT SIDE", rear_margin, 0.0, _side_items(rack, "left", c), f.depth_mm),
        ("FRONT", x_front, 0.0, face_items, f.width_mm),
        ("RIGHT SIDE", x_right, 0.0, _side_items(rack, "right", c), f.depth_mm),
        ("REAR", x_rear, 0.0, rear_items, f.width_mm),
    ]
    items: list = []
    for name, x0, y0, its, w in views:
        items.append(Group(tuple(its), translate(x0, y0), title=name))
        items.append(Text(x0 + w / 2, y0 + (f.height_mm if y0 == 0 else
                                                  f.depth_mm + (c.front_mm if c else 0)) + 260,
                          name, LABEL, style="view-title"))  # fmt: skip
    note = c.name or "Clearance" if c else ""
    if c:  # in the space right of the plan, above the right side and rear views
        x_note = x_right
        room = x_rear + f.width_mm - x_note
        items.append(Text(x_note, plan_y + 200, f"Clearance: {note}", LABEL, anchor="start",
                          valign="top", style="note"))  # fmt: skip
        if c.source:
            lines = wrap(f"Source: {c.source}", LABEL * 0.75, room)
            items.append(Text(x_note, plan_y + 200 + LABEL * 1.8, "\n".join(lines[:4]),
                              LABEL * 0.75, anchor="start", valign="top",
                              style="note"))  # fmt: skip
    d = _drawing(f"Views of {rack.label}", f"Plan, side, front and rear views of "
                 f"{rack.rack_type.model}.", items)  # fmt: skip
    d.styles = {**face_styles, **d.styles}
    return d


__all__ = ["Frame", "device_depth", "frame", "rack_face", "rack_plan", "rack_side",
           "rack_views"]  # fmt: skip
