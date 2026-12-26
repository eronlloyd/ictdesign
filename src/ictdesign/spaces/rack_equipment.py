"""Rack-scale parts: the power shelves, battery shelves, trays, switches, cooling units and
couplings a fitted rack is built from, each with its size, power, weight and connections, and
a drawing of it (#519, phase 5).

``data/rack_equipment.toml`` holds the parts, most of them from the Open Compute Project's
documents. ``equipment`` looks one up:

>>> shelf = equipment("power-shelf-72kw")
>>> shelf.width_mm, shelf.height_mm, shelf.depth_mm, shelf.supply_w
(537, 46.2, 867.5, 60000)
>>> [(module.name, n) for module, n in shelf.holds]
[('Power supply module, 12 kW', 6), ('Power monitoring module', 1)]
>>> [(c.kind, c.quantity, c.face) for c in shelf.connections]
[('ac-power', 2, 'rear'), ('busbar', 1, 'rear')]

A value that no document gives is ``None``, never 0, and ``missing`` names it:

>>> shelf.missing()
('weight_kg',)

``equipment_views`` draws every view of a part to scale, with its sizes: front, rear, both sides,
plan, bottom and isometric. ``equipment_view`` draws one of them; ``equipment_face``,
``equipment_rear`` and ``equipment_isometric`` give the shapes, to place in another drawing.
``ifc.racks`` makes the same part a 3D model. ``spaces.fitted_racks`` puts the parts in a rack.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..draw import INK, MUTED, Dim, Drawing, Polygon, Rect, Style, Text, standard_layers
from ..draw import Line as Stroke
from ..parts.assembly import Line, PartType
from ..parts.formfactors import by_netbox
from .racks import InterfaceTemplate, RackError

__all__ = ["VIEWS", "Connection", "Equipment", "equipment", "equipment_items", "equipment_face",
           "equipment_rear", "equipment_side_style", "equipment_isometric", "equipment_view",
           "equipment_views", "isometric_box", "port_places", "EQUIPMENT_STYLES"]  # fmt: skip


# What a design has to know about a kind of part, beside its size and weight.
_NEEDS = {"power-shelf": ("supply_w",), "power-rack": ("supply_w",), "compute": ("load_w",),
          "switch": ("load_w",), "battery-shelf": ("backup_w",)}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Connection:
    """What has to be connected to a part: its ``kind`` (``ac-power``, ``hvdc-power``,
    ``busbar``, ``liquid``), how many, and the ``face`` they are on."""

    kind: str
    quantity: int
    face: str
    source: str = ""


@dataclass(frozen=True, slots=True)
class Equipment:
    """A part that goes in, on or beside a rack.

    ``weight_kg`` is its weight in service and ``shipping_kg`` as delivered (a cooling unit
    ships dry); ``max_weight_kg`` is what it is designed to stay under. ``supply_w`` is what it
    delivers with one module spare, ``input_w`` what its inputs can take, ``backup_w`` what it
    holds up in an outage, ``load_w`` what it draws, and ``cooling_w`` the heat it removes.
    ``holds`` are the modules that fill it, with how many of each, and
    ``ports`` the network ports on its front. ``label`` is its short name
    in a drawing. A value its document does not give is None."""

    slug: str
    name: str
    label: str
    kind: str
    width_mm: float | None = None
    height_mm: float | None = None
    depth_mm: float | None = None
    weight_kg: float | None = None
    shipping_kg: float | None = None
    max_weight_kg: float | None = None
    supply_w: float | None = None
    input_w: float | None = None
    backup_w: float | None = None
    load_w: float | None = None
    cooling_w: float | None = None
    flow_lpm: float | None = None
    floor_standing: bool = False
    holds: tuple[tuple[Equipment, int], ...] = ()
    connections: tuple[Connection, ...] = ()
    ports: tuple[InterfaceTemplate, ...] = ()
    source: str = ""

    def size_mm(self) -> tuple[float, float, float]:
        """Its width, height and depth; raises ``RackError`` for a part with no size."""
        if self.width_mm is None or self.height_mm is None or self.depth_mm is None:
            raise RackError(f"{self.name} has no published size, so it can't be drawn or placed.")
        return self.width_mm, self.height_mm, self.depth_mm

    def missing(self) -> tuple[str, ...]:
        """The values a design needs that are not known: its size, its weight, and what a
        power shelf delivers or a tray draws.

        >>> equipment("mgx-compute-tray").missing()
        ('weight_kg', 'load_w')
        """
        need = ["width_mm", "height_mm", "depth_mm", "weight_kg"]
        need += _NEEDS.get(self.kind, ())
        return tuple(n for n in need if getattr(self, n) is None)

    def part(self) -> PartType:
        """The part alone, without the modules in it, as a bill of materials counts it."""
        name = f"{self.name}, without modules" if self.holds else self.name
        return PartType(f"generic:{self.slug}", name, self.kind, source=self.source)

    def lines(self, quantity: int = 1) -> tuple[Line, ...]:
        """``quantity`` of the part and the modules that fill them, as lines of an assembly.

        >>> [(ln.quantity, ln.part.name) for ln in equipment("battery-shelf-15kw").lines(2)]
        [(2, 'Battery backup shelf, 2 OU, 15 kW, without modules'), (12, 'Battery backup module, 3 kW')]
        """  # noqa: E501 (one line of output)
        inside = (Line(m.part(), n * quantity) for m, n in self.holds)
        return (Line(self.part(), quantity), *inside)


@cache
def _items() -> dict[str, Equipment]:
    found: dict[str, Equipment] = {}
    held: dict[str, list] = {}
    joined: dict[str, list] = {}
    for h in rows("rack_equipment", "holds"):
        held.setdefault(h["item"], []).append((h["module"], h["quantity"]))
    for c in rows("rack_equipment", "connection"):
        joined.setdefault(c["item"], []).append(
            Connection(c["kind"], c["quantity"], c["face"], c["source"])
        )
    ports: dict[str, list] = {}
    for t in rows("rack_equipment", "port"):
        ports.setdefault(t["item"], []).append(InterfaceTemplate(
            t["type"], t["count"], t["name"], t.get("cage", ""), t.get("per_cage", 1),
            t.get("mgmt_only", False)))  # fmt: skip
    for r in rows("rack_equipment", "item"):  # modules are listed before what holds them
        inside = tuple((found[m], n) for m, n in held.get(r["slug"], ()))
        found[r["slug"]] = Equipment(
            **r,
            holds=inside,
            connections=tuple(joined.get(r["slug"], ())),
            ports=tuple(ports.get(r["slug"], ())),
        )
    return found


def equipment_items(kind: str = "") -> dict[str, Equipment]:
    """The parts in ``data/rack_equipment.toml``, by slug, or those of one ``kind``.

    >>> list(equipment_items("battery-shelf"))
    ['battery-shelf-15kw']
    """
    out = {s: e for s, e in _items().items() if kind in ("", e.kind)}
    if not out:
        kinds = ", ".join(sorted({e.kind for e in _items().values()}))
        raise RackError(f"No rack equipment of kind “{kind}”: use {kinds}.")
    return out


def equipment(slug: str) -> Equipment:
    """One part, by slug."""
    try:
        return _items()[slug]
    except KeyError:
        raise RackError(f"No rack equipment “{slug}”: use {', '.join(_items())}.") from None


# A face color for each group of parts, with a darker one for the side and a lighter one on top.
_COLORS = {
    "power": ("#e9a36f", "#b8713c", "#f5cfb0"),
    "battery": ("#9cc48a", "#6b9658", "#c9e2bd"),
    "compute": ("#8fb4dd", "#5b83b1", "#c4d8ef"),
    "switch": ("#b5a3d8", "#8571ad", "#d9cfec"),
    "cooling": ("#86c5c9", "#549599", "#bfe2e4"),
    "plain": ("#d6d5cf", "#a9a8a1", "#ecebe6"),
}
_GROUP = {"psu": "power", "power-shelf": "power", "power-rack": "power", "bbu": "battery",
          "battery-shelf": "battery", "compute": "compute", "switch": "switch",
          "manifold": "cooling", "rear-door": "cooling", "cdu": "cooling",
          "coupling": "cooling"}  # fmt: skip
EQUIPMENT_STYLES = {
    f"{group}-{face}": Style(fill=color, layer="equipment", stroke=INK, width=1.0)
    for group, colors in _COLORS.items()
    for face, color in zip(("front", "side", "top"), colors, strict=True)
} | {
    "detail": Style(layer="equipment", stroke="#52514e", width=0.7),
    "vent": Style(layer="equipment", fill="#52514e", width=0.0),
    "copper": Style(layer="equipment", fill="#c8743a", stroke=INK, width=0.8),
    "tab": Style(layer="equipment", fill="#2f6db5", width=0.0),
    "coolant": Style(layer="equipment", fill="#2a78d6", stroke=INK, width=0.8),
    "gear-label": Style(layer="equipment/labels", color=INK),
    "view-label": Style(layer="notes", color=MUTED),
}
_FLOOR_KINDS = ("power-rack", "cdu")


def _group(e: Equipment) -> str:
    return _GROUP.get(e.kind, "plain")


def equipment_side_style(e: Equipment) -> str:
    """The style in ``EQUIPMENT_STYLES`` of a part's side."""
    return f"{_group(e)}-side"


def _vents(x: float, y: float, w: float, h: float, pitch: float = 9.0) -> Iterable[Rect]:
    """A row of slots across a panel."""
    n = int(w // pitch)
    for i in range(n):
        yield Rect(x + (w - n * pitch) / 2 + i * pitch + pitch * 0.3, y, pitch * 0.4, h,
                   style="vent")  # fmt: skip


def _module_face(m: Equipment, x: float, y: float, w: float, h: float) -> list:
    """A module in its bay: its face, a handle, and a vent when it is wide enough."""
    g = _group(m)
    out: list = [Rect(x, y, w, h, style=f"{g}-front", title=m.name)]
    if w >= 40:
        out += _vents(x + w * 0.12, y + h * 0.18, w * 0.76, h * 0.28)
        out.append(Rect(x + w * 0.25, y + h * 0.62, w * 0.5, h * 0.18, rx=h * 0.06,
                        style="plain-top"))  # fmt: skip
    return out


_RJ45 = (13.5, 11.5)  # a jack's width and height as drawn
_GAP_MM = 0.8  # between ports in a group


@cache
def port_places(e: Equipment) -> dict[str, tuple[float, float, float, float]]:
    """Where each cage, and each jack, is drawn on a part's front: its middle, in mm to the
    right of the part's left edge and up from its lower edge, and its width and height. Sizes
    are the form factor's; places are schematic: the groups stand side by side at the right,
    in two rows for a group of more than sixteen.

    >>> places = port_places(equipment("mgx-compute-tray"))
    >>> list(places)
    ['osfp1', 'osfp2', 'osfp3', 'osfp4', 'mgmt']
    >>> places["osfp1"][2:]
    (22.58, 13.0)
    """
    width, height, _ = e.size_mm()
    groups = []
    for t in e.ports:
        names = t.cages() or t.names()
        ff = by_netbox(t.type) if t.cage else None
        w, h = (ff.width_mm, ff.height_mm) if ff else _RJ45
        groups.append((names, w, h, 2 if len(names) > 16 else 1))
    at = width - 10 - sum(math.ceil(len(n) / r) * (w + _GAP_MM) + 6 for n, w, _, r in groups)
    out = {}
    for names, w, h, deep in groups:
        for i, name in enumerate(names):
            x = at + (i // deep + 0.5) * (w + _GAP_MM)
            z = height * (0.5 if deep == 1 else (0.72, 0.28)[i % deep])
            out[name] = (round(x, 3), round(z, 3), w, h)
        at += math.ceil(len(names) / deep) * (w + _GAP_MM) + 6
    return out


def _port_items(e: Equipment, x: float, y: float, seated: Collection[str]) -> list:
    """The cages and jacks on a part's front, and the modules in those that are ``seated``."""
    _, height, _ = e.size_mm()
    out: list = []
    for name, (px, pz, w, h) in port_places(e).items():
        left, top = x + px - w / 2, y + height - pz - h / 2
        out.append(Rect(left, top, w, h, style="vent", title=name))
        if name in seated:
            out.append(Rect(left, top, w, h, style="plain-front", title=f"module in {name}"))
            out.append(Rect(left + w * 0.3, top + h * 0.15, w * 0.4, h * 0.2, style="tab"))
    return out


def equipment_face(e: Equipment, x_mm: float = 0, y_mm: float = 0, *, label: bool = True,
                   seated: Collection[str] = ()) -> list:  # fmt: skip
    """The front of a part at full size in mm, its top left corner at ``x_mm``, ``y_mm``: its
    modules side by side in their bays, or the bays, vents and doors that tell one kind from
    another.
    Bay, port and vent positions are schematic; the outline is to size. ``seated`` names the
    cages with a transceiver in them."""
    w, h, _ = e.size_mm()
    taken = 0.0
    if e.ports:
        taken = w - min(px - pw / 2 for px, _, pw, _ in port_places(e).values()) + 4
    g = _group(e)
    out: list = [Rect(x_mm, y_mm, w, h, style=f"{g}-front", title=e.name)]
    size = min(h * 0.42, 26.0)
    if e.holds:
        wide = [m.size_mm()[0] for m, n in e.holds for _ in range(n)]
        gap = max((w - sum(wide)) / (len(wide) + 1), 0)
        at = x_mm + gap
        for m, n in e.holds:
            mw, mh, _ = m.size_mm()
            for _ in range(n):
                out += _module_face(m, at, y_mm + (h - mh) / 2, mw, mh)
                at += mw + gap
    elif e.kind == "compute":
        # Four I/O bays across the front, over the full height.
        for i in range(4):
            bay = (w - 16 - taken) / 4
            out.append(Rect(x_mm + 8 + i * bay + 2, y_mm + h * 0.12, bay - 4, h * 0.76, rx=2,
                            style="compute-top"))  # fmt: skip
    elif e.kind == "switch" and not e.ports:
        n = 24
        step = w * 0.62 / n
        for i in range(n):
            out.append(Rect(x_mm + w * 0.35 + i * step, y_mm + h * 0.22, step * 0.7, h * 0.56,
                            style="detail"))  # fmt: skip
    elif e.kind == "power-shelf":
        for i in range(6):
            bay = (w - 20 - taken) / 6
            out.append(Rect(x_mm + 10 + i * bay + 2, y_mm + h * 0.1, bay - 4, h * 0.8,
                            style="power-top"))  # fmt: skip
    elif e.kind in _FLOOR_KINDS:
        middle = x_mm + w / 2
        out += [
            Stroke(middle, y_mm + 60, middle, y_mm + h - 100, style="detail"),
            Rect(x_mm + 40, y_mm + 60, w - 80, h - 160, style="detail"),
            Rect(middle - 45, y_mm + h / 2 - 90, 20, 180, rx=8, style="vent"),
            Rect(middle + 25, y_mm + h / 2 - 90, 20, 180, rx=8, style="vent"),
        ]
        size = 60.0
    elif e.kind == "rear-door":
        for i in range(int((h - 200) // 60)):
            out.append(Stroke(x_mm + 50, y_mm + 100 + i * 60, x_mm + w - 50, y_mm + 100 + i * 60,
                              style="detail"))  # fmt: skip
        size = 60.0
    elif e.kind == "manifold":
        n = 24  # ports drawn, one a side for each row of trays; the real pitch varies
        for i in range(n):
            out.append(Rect(x_mm + w / 2 - 15, y_mm + (i + 0.5) * h / n - 15, 30, 30, rx=15,
                            style="cooling-top"))  # fmt: skip
        return out
    if e.ports:
        out += _port_items(e, x_mm, y_mm, seated)
    if label and taken < 0.7 * w:
        # Left of the ports, or in the middle of a part with none drawn there; not where the
        # ports fill the front.
        across = 0.18 if e.kind == "switch" else 0.5 * (1 - taken / w)
        down = h * (0.25 if e.floor_standing else 0.5)
        out.append(Text(x_mm + w * across, y_mm + down, e.label, size, style="gear-label",
                        halo="#ffffff"))  # fmt: skip
    return out


def equipment_rear(e: Equipment, x_mm: float = 0, y_mm: float = 0) -> list:
    """The rear of a part at full size in mm, its top left corner at ``x_mm``, ``y_mm``: its
    outline to size, and what has to be connected there (``Equipment.connections``). The busbar
    clip is at the middle; the documents give the other positions in their drawings only, so the
    inlets and couplings are spread evenly and are schematic."""
    w, h, _ = e.size_mm()
    out: list = [Rect(x_mm, y_mm, w, h, style=f"{_group(e)}-front", title=f"{e.name}, rear")]
    clip = min(h * 0.7, 34.0)
    others: list[str] = []
    for c in e.connections:
        if c.face != "rear":
            continue
        if c.kind == "busbar":
            out.append(Rect(x_mm + w / 2 - 20, y_mm + (h - clip) / 2, 40, clip, style="copper",
                            title="busbar clip"))  # fmt: skip
        else:
            others += [c.kind] * c.quantity
    # Half of the others go on each side of the busbar.
    size = min(h * 0.6, 30.0)
    for i, kind in enumerate(others):
        at = x_mm + w * (i + 1) / (len(others) + 1)
        if abs(at - (x_mm + w / 2)) < 20 + size:
            at = x_mm + w / 2 + 25 + size
        look = "coolant" if kind == "liquid" else "vent"
        wide = size if kind == "liquid" else size * 1.8
        out.append(Rect(at - wide / 2, y_mm + (h - size) / 2, wide, size,
                        rx=size / 2 if kind == "liquid" else 3, style=look,
                        title=kind))  # fmt: skip
    return out


VIEWS = ("front", "rear", "left", "right", "top", "bottom", "isometric")
"""The views ``equipment_view`` draws."""


def _view_items(e: Equipment, view: str, x: float, y: float) -> list:
    """One flat view of a part with its top left corner at ``x``, ``y``."""
    w, h, d = e.size_mm()
    g = _group(e)
    if view == "front":
        return equipment_face(e, x, y, label=e.floor_standing)
    if view == "rear":
        return equipment_rear(e, x, y)
    if view in ("left", "right"):
        return [Rect(x, y, d, h, style=f"{g}-side", title=f"{view} side")]
    out: list = [Rect(x, y, w, d, style=f"{g}-top", title=view)]
    if view == "top" and e.holds:  # modules slide in from the front, the lower edge
        m, n = e.holds[0]
        mw, _, md = m.size_mm()
        every = [k.size_mm()[0] for k, q in e.holds for _ in range(q)]
        space = max((w - sum(every)) / (len(every) + 1), 0)
        out += [Rect(x + space + j * (mw + space), y + d - md, mw, md, style="detail",
                     title=m.name) for j in range(n)]  # fmt: skip
    return out


def equipment_view(e: Equipment, view: str = "front") -> Drawing:
    """One view of a part at full size in mm, with its sizes: ``front``, ``rear``, ``left`` or
    ``right`` side, ``top`` (its plan), ``bottom`` or ``isometric``. In the plan and the bottom
    view the front is the lower edge."""
    w, h, d = e.size_mm()
    if view not in VIEWS:
        raise RackError(f"No view “{view}”: use {', '.join(VIEWS)}.")
    font = max(14.0, min(max(w, h, d) / 24, 90.0))
    dr = Drawing(units="mm", title=f"{e.name}, {view}", desc=f"{e.name}, {view} view.",
                 font=font, stroke=1.0, styles=dict(EQUIPMENT_STYLES),
                 layers=standard_layers())  # fmt: skip
    if view == "isometric":
        return dr.add(*equipment_isometric(e)).fit(font)
    across = d if view in ("left", "right") else w
    down = d if view in ("top", "bottom") else h
    dr.add(*_view_items(e, view, 0, 0),
           Dim(0, down, across, down, f"{across:g}", -font * 1.8, layer="equipment/dimensions"),
           Dim(0, 0, 0, down, f"{down:g}", -font * 1.8, vertical=True,
               layer="equipment/dimensions"))  # fmt: skip
    return dr.fit(font)


def _iso(x: float, y: float, z: float) -> tuple[float, float]:
    """A point ``x`` to the right along the front, ``y`` back from it and ``z`` up, seen from
    the front, the right and above."""
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    return round((x + y) * c, 3), round(x * s - y * s - z, 3)


def isometric_box(size_mm: tuple[float, float, float], at: tuple[float, float, float],
                  styles: tuple[str, str, str], title: str = "") -> list:  # fmt: skip
    """The front, right side and top of a box in isometric view. ``size_mm`` is its width,
    height and depth; ``at`` its lower front left corner, as right, back and up; ``styles`` the
    styles of the three faces."""
    (w, h, d), (x, y, z) = size_mm, at
    corners = (
        ((0, 0, 0), (w, 0, 0), (w, 0, h), (0, 0, h)),
        ((w, 0, 0), (w, d, 0), (w, d, h), (w, 0, h)),
        ((0, 0, h), (w, 0, h), (w, d, h), (0, d, h)),
    )
    return [
        Polygon(tuple(_iso(x + a, y + b, z + c) for a, b, c in face), style=style, title=title)
        for face, style in zip(corners, styles, strict=True)
    ]


def equipment_isometric(e: Equipment, at: tuple[float, float, float] = (0, 0, 0)) -> list:
    """A part as a solid in isometric view, seen from the front, the right and above, with its
    lower front left corner at ``at`` (right, back and up, mm)."""
    g = _group(e)
    return isometric_box(e.size_mm(), at, (f"{g}-front", f"{g}-side", f"{g}-top"), e.name)


def equipment_views(e: Equipment) -> Drawing:
    """Every view of a part on one drawing at full size in mm, in third-angle projection: the
    left side, front, right side and rear in a row, the plan over the front and the bottom under
    it, and an isometric view, with its sizes."""
    w, h, d = e.size_mm()
    font = max(18.0, min(max(w, h, d) / 20, 110.0))
    gap = font * 5
    dr = Drawing(units="mm", title=e.name,
                 desc=f"{e.name}: front, rear, side, plan, bottom and isometric views, "
                      f"{w:g} mm wide, {h:g} mm high and {d:g} mm deep.",
                 font=font, stroke=1.0, styles=dict(EQUIPMENT_STYLES),
                 layers=standard_layers())  # fmt: skip
    row = {"left": (-gap - d, d), "front": (0.0, w), "right": (w + gap, d),
           "rear": (w + 2 * gap + d, w)}  # fmt: skip
    top_y, low_y = -(gap + d), h + gap
    items: list = []
    for view, (x, wide) in row.items():
        name = {"left": "LEFT SIDE", "right": "RIGHT SIDE"}.get(view, view.upper())
        items += [*_view_items(e, view, x, 0),
                  Text(x + wide / 2, h + font * (3.4 if view == "front" else 1.4), name,
                       font * 0.8, style="view-label")]  # fmt: skip
    items += [
        *_view_items(e, "top", 0, top_y),
        *_view_items(e, "bottom", 0, low_y),
        Text(w / 2, top_y - font, "PLAN", font * 0.8, style="view-label"),
        Text(w / 2, low_y + d + font, "BOTTOM", font * 0.8, style="view-label"),
        Dim(0, h, w, h, f"{w:g}", -font * 1.5, layer="equipment/dimensions"),
        Dim(-gap - d, 0, -gap - d, h, f"{h:g}", -font * 1.5, vertical=True,
            layer="equipment/dimensions"),
        Dim(0, top_y, 0, top_y + d, f"{d:g}", -font * 1.5, vertical=True,
            layer="equipment/dimensions"),
    ]  # fmt: skip
    iso = equipment_isometric(e)
    pts = [p for s in iso for p in s.points]
    dx, dy = w + gap - min(p[0] for p in pts), -gap - max(p[1] for p in pts)
    items += [
        Polygon(tuple((px + dx, py + dy) for px, py in s.points), style=s.style, title=s.title)
        for s in iso
    ]
    items += [
        Text(w + gap, low_y + d / 2, e.name, font * 1.2, anchor="start"),
        Text(w + gap, low_y + d / 2 + font * 1.6, "Outline to size; bays, vents and inlets "
             "schematic", font * 0.8, anchor="start", style="view-label"),
    ]  # fmt: skip
    dr.add(*items)
    return dr.fit(font)
