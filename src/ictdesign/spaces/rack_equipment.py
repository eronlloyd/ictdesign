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
from dataclasses import dataclass, replace
from functools import cache, partial
from typing import Any, Literal

from ..data import rows
from ..draw import (
    INK,
    MUTED,
    Circle,
    Dim,
    Drawing,
    Group,
    Meta,
    Polygon,
    Rect,
    Style,
    Text,
    Use,
    standard_layers,
    translate,
)
from ..draw import Line as Stroke
from ..draw.parts import Blocks, leaf_shapes, rekeyed
from ..geometry.isometric import isometric
from ..parts.assembly import Line, PartType
from .device_faces import (
    FACE_STYLES,
    Slot,
    bay_module_key,
    face_callouts,
    face_items,
    face_layout,
    face_tree,
)
from .racks import InterfaceTemplate, RackError

__all__ = ["VIEWS", "Connection", "ControlPort", "Equipment", "PowerSpec",
           "busbar_clip_mm", "equipment", "equipment_items", "equipment_face",
           "equipment_rear", "equipment_side_style", "equipment_isometric", "equipment_view",
           "equipment_views", "isometric_box", "isometric_point", "module_faces", "part_key_of",
           "port_places",
           "EQUIPMENT_STYLES"]  # fmt: skip


# What a design has to know about a kind of part, beside its size and weight.
_NEEDS = {"power-shelf": ("supply_w", "power_in"), "power-rack": ("supply_w", "power_in"),
          "compute": ("load_w", "power_in"), "switch": ("load_w", "power_in"),
          "battery-shelf": ("backup_w", "power_in"), "psu": ("power_in",), "bbu": ("power_in",),
          "monitor": ("power_in",),
          "cdu": ("load_w", "power_in")}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Connection:
    """What has to be connected to a part: its ``kind`` (``ac-power``, ``hvdc-power``,
    ``busbar``, ``liquid``, ``interconnect``), how many, and the ``face`` they are on. An
    ``interconnect`` is a blind-mate connector of the rack's own high-speed copper: ``pairs``
    are the differential pairs in each, and ``to`` what it mates with."""

    kind: str
    quantity: int
    face: str
    source: str = ""
    pairs: int = 0
    to: str = ""


@dataclass(frozen=True, slots=True)
class PowerSpec:
    """The power that goes ``in`` or ``out`` of a part, in the terms of a NetBox power feed:
    ``supply`` (``ac`` or ``dc``), ``phase`` (``single-phase`` or ``three-phase``, AC only),
    voltage and current.

    ``nominal_min_v`` to ``nominal_max_v`` is the nominal range, and ``min_v`` to ``max_v`` what
    the part works at. A three-phase voltage is between lines, and a ``split`` DC supply is from
    pole to pole: 800 V for ±400 V. ``quantity`` is the number of inputs or outputs, and
    ``current_a``, ``protection_a`` (the breaker or fuse upstream) and ``power_w`` are for each.
    ``via`` is the connector or the busbar. A value its document does not give is None."""

    direction: Literal["in", "out"]
    supply: Literal["ac", "dc"]
    nominal_min_v: float
    nominal_max_v: float
    phase: Literal["", "single-phase", "three-phase"] = ""
    min_v: float | None = None
    max_v: float | None = None
    split: bool = False
    frequency_min_hz: float | None = None
    frequency_max_hz: float | None = None
    current_a: float | None = None
    protection_a: float | None = None
    power_w: float | None = None
    quantity: int = 1
    via: str = ""
    source: str = ""

    def __post_init__(self):
        if self.direction not in ("in", "out"):
            raise RackError(f"Power goes in or out, not “{self.direction}”.")
        if self.supply not in ("ac", "dc"):
            raise RackError(f"A supply is ac or dc, not “{self.supply}”.")
        if (self.supply == "ac") != (self.phase in ("single-phase", "three-phase")):
            raise RackError("An AC supply is single-phase or three-phase, and a DC supply is "
                            "neither.")  # fmt: skip
        if self.split and self.supply == "ac":
            raise RackError("Only a DC supply is split.")

    def volts(self) -> str:
        """The nominal voltage in words.

        >>> equipment("psu-18kw").power[0].volts()
        '±400 to ±410 V'
        """
        return _span(self.nominal_min_v, self.nominal_max_v, "V", self.split)

    def text(self) -> str:
        """The supply in a few words, as the catalog and NetBox show it.

        >>> for p in equipment("psu-3kw").power:
        ...     print(p.direction, p.text())
        in Single-phase AC, 200 to 277 V, 47 to 63 Hz
        out DC, 51 V
        """
        kind = f"{self.phase.capitalize()} AC" if self.phase else "DC"
        words = [kind, self.volts()]
        if self.frequency_min_hz is not None and self.frequency_max_hz is not None:
            words.append(_span(self.frequency_min_hz, self.frequency_max_hz, "Hz"))
        return ", ".join(words)

    def to_netbox(self) -> dict[str, Any]:
        """The fields of a NetBox power feed that could supply this input: ``supply``, ``phase``,
        ``voltage`` and ``amperage``. The voltage is the highest nominal one for AC and the lowest
        for DC, and the amperage is the upstream protection, else the input current. NetBox takes
        ``single-phase`` for DC.

        >>> equipment("power-shelf-72kw").power[0].to_netbox()
        {'supply': 'ac', 'phase': 'three-phase', 'voltage': 480, 'amperage': 60}
        """
        out: dict[str, Any] = {
            "supply": self.supply, "phase": self.phase or "single-phase",
            "voltage": round(self.nominal_max_v if self.supply == "ac" else self.nominal_min_v),
        }  # fmt: skip
        amps = self.protection_a or self.current_a
        if amps is not None:
            out["amperage"] = round(amps)
        return out


@dataclass(frozen=True, slots=True)
class ControlPort:
    """A group of jacks that carry serial or signal wiring and no Ethernet, however much they look
    like it: a power shelf's RJ45 jacks are RS-485. ``type`` is a NetBox console port type
    (``rj-45``, ``usb-c``), ``name`` takes ``{n}``, and ``carries`` says what is on the wires."""

    type: str
    count: int
    name: str
    carries: str
    face: str = "front"
    source: str = ""

    def names(self) -> list[str]:
        """The name of each."""
        return [self.name.format(n=n) for n in range(1, self.count + 1)]


def _span(low: float, high: float, unit: str, split: bool = False) -> str:
    sign, share = ("±", 2) if split else ("", 1)
    a, b = f"{sign}{low / share:g}", f"{sign}{high / share:g}"
    return f"{a} {unit}" if a == b else f"{a} to {b} {unit}"


@dataclass(frozen=True, slots=True)
class Equipment:
    """A part that goes in, on or beside a rack.

    ``weight_kg`` is its weight in service and ``shipping_kg`` as delivered (a cooling unit
    ships dry); ``max_weight_kg`` is what it is designed to stay under. ``supply_w`` is what it
    delivers with one module spare, ``input_w`` what its inputs can take, ``backup_w`` what it
    holds up in an outage, ``load_w`` what it draws, and ``cooling_w`` the heat it removes.
    ``holds`` are the modules that fill it, with how many of each, and
    ``ports`` the network ports on its front. ``power`` is what kind of power goes in and out
    (``PowerSpec``), ``controls`` its serial and signal jacks (``ControlPort``), and ``airflow``
    the way air goes through, by NetBox's names. ``purpose`` says in a line what it does.
    ``slots`` are where they and the module bays sit, for a part of your own (``device_faces``).
    ``label`` is its short name in a drawing. A value its document does not give is None."""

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
    slots: tuple[Slot, ...] = ()
    power: tuple[PowerSpec, ...] = ()
    controls: tuple[ControlPort, ...] = ()
    airflow: str = ""
    purpose: str = ""
    source: str = ""

    def size_mm(self) -> tuple[float, float, float]:
        """Its width, height and depth; raises ``RackError`` for a part with no size."""
        if self.width_mm is None or self.height_mm is None or self.depth_mm is None:
            raise RackError(f"{self.name} has no published size, so it can't be drawn or placed.")
        return self.width_mm, self.height_mm, self.depth_mm

    @property
    def power_in(self) -> tuple[PowerSpec, ...] | None:
        """The power it takes, or None when its document does not say."""
        return tuple(p for p in self.power if p.direction == "in") or None

    @property
    def power_out(self) -> tuple[PowerSpec, ...] | None:
        """The power it gives, or None."""
        return tuple(p for p in self.power if p.direction == "out") or None

    def missing(self) -> tuple[str, ...]:
        """The values a design needs that are not known: its size, its weight, the kind of power
        it takes, and what a power shelf delivers or a tray draws.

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
            Connection(
                c["kind"], c["quantity"], c["face"], c["source"], c.get("pairs", 0), c.get("to", "")
            )
        )
    ports: dict[str, list] = {}
    for t in rows("rack_equipment", "port"):
        ports.setdefault(t["item"], []).append(InterfaceTemplate(
            t["type"], t["count"], t["name"], t.get("cage", ""), t.get("per_cage", 1),
            t.get("mgmt_only", False)))  # fmt: skip
    power: dict[str, list] = {}
    for r in rows("rack_equipment", "power"):
        fields = {k: v for k, v in r.items() if k not in ("slug", "item")}
        power.setdefault(r["item"], []).append(PowerSpec(**fields))
    controls: dict[str, list] = {}
    for r in rows("rack_equipment", "control"):
        fields = {k: v for k, v in r.items() if k not in ("slug", "item")}
        controls.setdefault(r["item"], []).append(ControlPort(**fields))
    for r in rows("rack_equipment", "item"):  # modules are listed before what holds them
        inside = tuple((found[m], n) for m, n in held.get(r["slug"], ()))
        found[r["slug"]] = Equipment(
            **r,
            holds=inside,
            connections=tuple(joined.get(r["slug"], ())),
            ports=tuple(ports.get(r["slug"], ())),
            power=tuple(power.get(r["slug"], ())),
            controls=tuple(controls.get(r["slug"], ())),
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
EQUIPMENT_STYLES = (
    {
        f"{group}-{face}": Style(fill=color, layer="equipment", stroke=INK, width=1.0)
        for group, colors in _COLORS.items()
        for face, color in zip(("front", "side", "top"), colors, strict=True)
    }
    | {
        "detail": Style(layer="equipment", stroke="#52514e", width=0.7),
        "vent": Style(layer="equipment", fill="#52514e", width=0.0),
        "copper": Style(layer="equipment", fill="#c8743a", stroke=INK, width=0.8),
        "small-label": Style(layer="equipment/labels", color=INK),
        "tab": Style(layer="equipment", fill="#2f6db5", width=0.0),
        "coolant": Style(layer="equipment", fill="#2a78d6", stroke=INK, width=0.8),
        "gear-label": Style(layer="equipment/labels", color=INK),
        "view-label": Style(layer="notes", color=MUTED),
    }
    | {k: v for k, v in FACE_STYLES.items() if k != "face"}
)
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


def part_key_of(e: Equipment) -> str:
    """The key of a part that stands on its own, not in a rack: ``rack-equipment:psu-3kw``."""
    return f"rack-equipment:{e.slug}"


def _module_face(m: Equipment, w: float, h: float, key: str) -> list:
    """A module in its bay: what its ``device_faces`` rows put on its front, else a handle, and a
    vent when it is wide enough."""
    g = _group(m)
    out: list = [Rect(0, 0, w, h, style=f"{g}-front", title=m.name)]
    layout = face_layout(m)
    if layout.slots:
        out += face_items(layout, styles=_slot_styles(g), key=key)
    elif w >= 40:
        out += _vents(w * 0.12, h * 0.18, w * 0.76, h * 0.28)
        out.append(Rect(w * 0.25, h * 0.62, w * 0.5, h * 0.18, rx=h * 0.06,
                        style="plain-top"))  # fmt: skip
    return out


def _slot_styles(group: str) -> dict[str, str]:
    return {"port": "vent", "bay": f"{group}-top", "vent": f"{group}-top",
            "module": "plain-front", "tab": "tab", "label": "small-label"}  # fmt: skip


def port_places(e: Equipment) -> dict[str, tuple[float, float, float, float]]:
    """Where each cage and each jack is on a part's front, from its ``device_faces`` layout: its
    middle, in mm to the right of the part's left edge and up from its lower edge, and its width
    and height.

    >>> places = port_places(equipment("mgx-compute-tray"))
    >>> list(places)
    ['osfp1', 'osfp2', 'osfp3', 'osfp4', 'mgmt']
    >>> places["osfp1"]
    (45.8, 12.0, 22.58, 13.0)
    """
    return {n: (p.x_mm, p.z_mm, p.width_mm, p.height_mm)
            for n, p in face_layout(e).places("port").items()}  # fmt: skip


def _label_x(e: Equipment, width_mm: float) -> float | None:
    """The middle of the widest stretch of a part's front without ports, or None when the ports
    leave no room for its label."""
    edges = sorted((p.box_mm[0], p.box_mm[2]) for p in face_layout(e).places("port").values())
    at, best = 0.0, (0.0, 0.0)
    for left, right in [*edges, (width_mm, width_mm)]:
        best = max(best, (left - at, (left + at) / 2))
        at = max(at, right)
    return best[1] if best[0] >= width_mm * 0.3 else None


def equipment_face(e: Equipment, x_mm: float = 0, y_mm: float = 0, *, label: bool = True,
                   seated: Collection[str] = (), key: str = "",
                   blocks: Blocks | None = None) -> list:  # fmt: skip
    """The front of a part at full size in mm, its top left corner at ``x_mm``, ``y_mm``: its
    modules side by side in their bays, or the bays, vents and doors that tell one kind from
    another. The outline comes first, then a group for each thing on it (``draw.parts``).
    What is on it and where comes from its ``device_faces`` layout. ``seated`` names the cages
    with a transceiver in them. ``key`` is the part's own, which the ids of what is on it start
    from, and ``blocks`` the drawing's components, so that alike modules are drawn once."""
    w, h, _ = e.size_mm()
    g, key, blocks = _group(e), key or part_key_of(e), blocks or Blocks(EQUIPMENT_STYLES)
    layout = face_layout(e)
    out: list = [Rect(x_mm, y_mm, w, h, style=f"{g}-front", title=e.name)]
    size = min(h * 0.42, 26.0)
    if e.holds:
        modules = [m for m, n in e.holds for _ in range(n)]
        for m, p in zip(modules, layout.places("bay").values(), strict=False):
            left, _, _, top = p.box_mm
            of, wide, high = bay_module_key(key, p.name), p.width_mm, p.height_mm
            out.append(Group((blocks.place(
                f"{m.slug}-front", partial(_module_face, m, wide, high),
                (x_mm + left, y_mm + h - top), Meta.of(of, "module", type=m.slug),
                title=m.name, like=(m, wide, high)),), title=p.name,
                meta=Meta.of(f"{key}/bay:{p.name}", "bay", name=p.name)))  # fmt: skip
        layout = replace(layout, slots=tuple(s for s in layout.slots if s.kind != "bay"))
    elif e.kind in _FLOOR_KINDS:
        middle = x_mm + w / 2
        out.append(Group((
            Stroke(middle, y_mm + 60, middle, y_mm + h - 100, style="detail"),
            Rect(x_mm + 40, y_mm + 60, w - 80, h - 160, style="detail"),
            Rect(middle - 45, y_mm + h / 2 - 90, 20, 180, rx=8, style="vent"),
            Rect(middle + 25, y_mm + h / 2 - 90, 20, 180, rx=8, style="vent"),
        ), title="doors", meta=Meta.of(f"{key}/doors:1", "doors")))  # fmt: skip
        size = 60.0
    elif e.kind == "rear-door":
        out.append(Group(tuple(
            Stroke(x_mm + 50, y_mm + 100 + i * 60, x_mm + w - 50, y_mm + 100 + i * 60,
                   style="detail") for i in range(int((h - 200) // 60))),
            title="coil", meta=Meta.of(f"{key}/coil:1", "coil")))  # fmt: skip
        size = 60.0
    elif e.kind == "manifold":
        for part in face_tree(layout, key):
            p = part.place
            left, _, _, top = p.box_mm
            out.append(Rect(x_mm + left, y_mm + h - top, p.width_mm, p.height_mm,
                            rx=p.width_mm / 2, style="cooling-top", title=p.name,
                            meta=Meta.of(part.key, p.kind, name=p.name)))  # fmt: skip
        return out
    out += face_items(layout, x_mm, y_mm, seated=seated, styles=_slot_styles(g), key=key)
    across = _label_x(e, w)
    if label and across is not None:
        down = h * (0.25 if e.floor_standing else 0.5)
        out.append(Text(x_mm + across, y_mm + down, e.label, size, style="gear-label",
                        halo="#ffffff"))  # fmt: skip
    return out


def busbar_clip_mm(e: Equipment) -> tuple[float, float, float, float]:
    """Where a part's busbar clip is drawn on its rear, at the middle: its left edge and lower
    edge, its width and its height. The size is schematic."""
    w, h, _ = e.size_mm()
    high = min(h * 0.7, 34.0)
    return w / 2 - 20, (h - high) / 2, 40.0, high


def equipment_rear(e: Equipment, x_mm: float = 0, y_mm: float = 0, *, key: str = "") -> list:
    """The rear of a part at full size in mm, its top left corner at ``x_mm``, ``y_mm``: its
    outline to size, and what has to be connected there (``Equipment.connections``). The busbar
    clip is at the middle; the inlets and couplings are where the part's ``device_faces`` layout
    has them, spread evenly and schematic when it has none. ``key`` is as for
    ``equipment_face``."""
    w, h, _ = e.size_mm()
    key = key or part_key_of(e)
    out: list = [Rect(x_mm, y_mm, w, h, style=f"{_group(e)}-front", title=f"{e.name}, rear")]
    if any(c.kind == "busbar" and c.face == "rear" for c in e.connections):
        left, low, wide, high = busbar_clip_mm(e)
        out.append(Rect(x_mm + left, y_mm + low, wide, high, style="copper",
                        title="busbar clip",
                        meta=Meta.of(f"{key}/busbar-clip:1", "busbar-clip")))  # fmt: skip
    layout = face_layout(e, "rear")
    inlets = tuple(s for s in layout.slots if s.kind == "inlet")
    others = tuple(s for s in layout.slots if s.kind != "inlet")
    out += face_items(replace(layout, slots=others), x_mm, y_mm,
                      styles=_slot_styles(_group(e)), key=key)  # fmt: skip
    for part in face_tree(replace(layout, slots=inlets), key):
        p = part.place
        left, _, _, top = p.box_mm
        liquid = p.name.startswith("liquid")
        out.append(Rect(x_mm + left, y_mm + h - top, p.width_mm, p.height_mm,
                        rx=p.height_mm / 2 if liquid else 3,
                        style="coolant" if liquid else "vent", title=p.name,
                        meta=Meta.of(part.key, p.kind, name=p.name)))  # fmt: skip
    return out


VIEWS = ("front", "rear", "left", "right", "top", "bottom", "isometric")
"""The views ``equipment_view`` draws."""


def _view_items(e: Equipment, view: str, x: float, y: float,
                blocks: Blocks | None = None) -> list:  # fmt: skip
    """One flat view of a part with its top left corner at ``x``, ``y``, as one group."""
    w, h, d = e.size_mm()
    g, key = _group(e), part_key_of(e)
    if view == "front":
        out = equipment_face(e, x, y, label=e.floor_standing, blocks=blocks)
    elif view == "rear":
        out = equipment_rear(e, x, y)
    elif view in ("left", "right"):
        out = [Rect(x, y, d, h, style=f"{g}-side", title=f"{view} side")]
    else:
        out = [Rect(x, y, w, d, style=f"{g}-top", title=view)]
    if view == "top":  # modules, bays and what is in them go in from the front, the lower edge
        bays = list(face_layout(e).places("bay").values())
        modules = [m for m, n in e.holds for _ in range(n)]
        inside = (
            [(p, m.name, *m.size_mm()[::2]) for m, p in zip(modules, bays, strict=False)]
            if (e.holds)
            else [(p, p.name, p.width_mm, p.depth_mm) for p in bays if p.depth_mm]
        )
        out += [Rect(x + p.x_mm - pw / 2, y + d - pd, pw, pd, style="detail", title=name,
                     meta=Meta.of(f"{key}/bay:{p.name}", "bay", name=p.name))
                for p, name, pw, pd in inside]  # fmt: skip
    return [Group(tuple(out), title=e.name, meta=Meta.of(key, "device", type=e.slug))]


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
        whole = Group(tuple(equipment_isometric(e)), title=e.name,
                      meta=Meta.of(part_key_of(e), "device", type=e.slug))  # fmt: skip
        return dr.add(whole).fit(font)
    across = d if view in ("left", "right") else w
    down = d if view in ("top", "bottom") else h
    dr.add(*_view_items(e, view, 0, 0),
           Dim(0, down, across, down, f"{across:g}", -font * 1.8, layer="equipment/dimensions"),
           Dim(0, 0, 0, down, f"{down:g}", -font * 1.8, vertical=True,
               layer="equipment/dimensions"))  # fmt: skip
    return dr.fit(font)


def isometric_point(x_mm: float, y_mm: float, z_mm: float) -> tuple[float, float]:
    """Where a point is in the isometric views: ``x_mm`` to the right along the front, ``y_mm``
    back from it and ``z_mm`` up, seen from the front, the right and above. It is the projection
    of ``geometry.isometric`` for a part whose front faces south: a cabinet whose front left
    corner is at x, y on a plan stands at x, -y here, under its routes in ``routing.views.iso``."""
    x, y = isometric(x_mm, -y_mm, z_mm)
    return round(x, 3), round(y, 3)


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
        Polygon(
            tuple(isometric_point(x + a, y + b, z + c) for a, b, c in face),
            style=style,
            title=title,
        )
        for face, style in zip(corners, styles, strict=True)
    ]


def _on_front(item, h: float, at: tuple[float, float, float], blocks: Blocks):
    """An item of a front ``h`` high, turned onto the front of a solid at ``at`` in isometric
    view, with what it groups. None for text, which is left out."""
    x, y, z = at

    def turn(u: float, v: float) -> tuple[float, float]:
        return isometric_point(x + u, y, z + h - v)

    if isinstance(item, Use):  # drawn once here too, about its own 0, 0
        c, (u, v) = item.component, item.transform.apply(0, 0)
        if not (inside := _turned(c.items, 0.0, (0, 0, 0), blocks)):
            return None
        return blocks.place(f"{c.name}-isometric", lambda own: rekeyed(inside, c.name, own),
                            turn(u, v), item.meta, title=item.title, like=c)  # fmt: skip
    if isinstance(item, Group):
        return replace(item, items=_turned(item.items, h, at, blocks))
    if isinstance(item, Stroke):
        return Stroke(*turn(item.x1, item.y1), *turn(item.x2, item.y2), style=item.style)
    if isinstance(item, Polygon):
        return Polygon(tuple(turn(u, v) for u, v in item.points), style=item.style)
    if isinstance(item, Circle):
        item = Rect(item.cx - item.r, item.cy - item.r, item.r * 2, item.r * 2, rx=item.r,
                    style=item.style)  # fmt: skip
    if not isinstance(item, Rect):
        return None
    left, top, w, tall = item.x, item.y, item.w, item.h
    if item.rx and item.rx * 2 >= max(w, tall):  # a circle
        rim = [math.radians(15 * i) for i in range(24)]
        points = [(left + w / 2 * (1 + math.cos(a)), top + tall / 2 * (1 + math.sin(a)))
                  for a in rim]  # fmt: skip
    else:
        points = [(left, top), (left + w, top), (left + w, top + tall), (left, top + tall)]
    return Polygon(tuple(turn(u, v) for u, v in points), style=item.style, title=item.title,
                   meta=item.meta)  # fmt: skip


def _turned(items: Iterable, h: float, at: tuple[float, float, float], blocks: Blocks) -> tuple:
    turned = (_on_front(i, h, at, blocks) for i in items)
    return tuple(i for i in turned if i is not None and (not isinstance(i, Group) or i.items))


def equipment_isometric(e: Equipment, at: tuple[float, float, float] = (0, 0, 0), *,
                        face: bool = True, key: str = "",
                        blocks: Blocks | None = None) -> list:  # fmt: skip
    """A part as a solid in isometric view, seen from the front, the right and above, with its
    lower front left corner at ``at`` (right, back and up, mm). What is on its front is drawn
    too, without the names; ``face=False`` leaves the front plain. ``key`` and ``blocks`` are as
    for ``equipment_face``."""
    g, blocks = _group(e), blocks or Blocks(EQUIPMENT_STYLES)
    out = isometric_box(e.size_mm(), at, (f"{g}-front", f"{g}-side", f"{g}-top"), e.name)
    if face:
        front = equipment_face(e, label=False, key=key)[1:]  # the first is the outline
        out += _turned(front, e.size_mm()[1], at, blocks)
    return out


def module_faces(e: Equipment) -> Drawing:
    """The front and the rear of a part side by side at full size in mm, with the name of
    everything on them: the fan's vent, the handle and latch, the lights and the connectors.

    >>> d = module_faces(equipment("psu-3kw"))
    >>> d.title
    'Power supply module, 3 kW, front and rear'
    """
    w, h, _ = e.size_mm()
    wide = w > 200  # a shelf: the rear goes under the front
    font = 11.0 if wide else 3.4
    dr = Drawing(units="mm", title=f"{e.name}, front and rear",
                 desc=f"The front and rear of {e.name}, with everything on them named.",
                 font=font, stroke=0.3, styles=dict(EQUIPMENT_STYLES),
                 layers=standard_layers())  # fmt: skip
    dr.styles["face-leader"] = replace(dr.styles["face-leader"], width=font * 0.07)
    at = down = 0.0
    sides = [face_layout(e, "front"), face_layout(e, "rear")]
    for i, layout in enumerate(sides):
        named = face_callouts(layout, at, down, size_mm=font, style="view-label")
        if wide and i:  # room for the names over this one
            down += named.above_mm
            named = face_callouts(layout, at, down, size_mm=font, style="view-label")
        items = equipment_face(e, at, down, label=False) if layout.side == "front" else (
            equipment_rear(e, at, down))  # fmt: skip
        whole = Group(tuple(items), title=e.name,
                      meta=Meta.of(part_key_of(e), "device", type=e.slug))  # fmt: skip
        dr.add(whole, *named.items,
               Text(at, down - named.above_mm - font * 1.2, layout.side.upper(), font,
                    anchor="start", style="view-label"))  # fmt: skip
        if wide:
            down += h + named.below_mm + font * 3
        else:
            at = max(named.right_mm, at + w) + 12
    if any(f.schematic or any(s.assumed for s in f.slots) for f in sides if f.slots):
        low = max(h, down - font, *(i.y for i in dr.items if isinstance(i, Text)))
        dr.add(Text(0, low + font * 2,
                    "* place assumed: no document gives it", font * 0.9, anchor="start",
                    style="view-label"))  # fmt: skip
    return dr.fit(4)


def _view_note(e: Equipment) -> str:
    """What to know about a part's views: which places on it are not its document's."""
    front, rear = face_layout(e), face_layout(e, "rear")
    if e.kind == "compute" and not front.slots:
        return "Envelope only: the front is set by the maker"
    if e.floor_standing:
        return "Outline to size; the front is schematic"
    loose = any(f.schematic or any(s.assumed for s in f.slots) for f in (front, rear) if f.slots)
    if loose:
        return "Outline to size; some places on the front or rear are assumed"
    return "Outline to size"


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
    if e.kind == "cartridge":  # which connectors mate with what
        for s in face_layout(e).slots:
            low, high = [f(p.z_mm for p in s.places().values()) for f in (min, max)]
            half = s.size_mm()[1] / 2
            items += [Stroke(w + font * 0.6, h - high - half, w + font * 0.6, h - low + half,
                             style="detail"),
                      Text(w + font * 1.3, h - (low + high) / 2, f"{s.count} to "
                           f"{s.name.split()[0]} trays", font * 0.6, rotate=-90,
                           style="view-label")]  # fmt: skip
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
    iso = Group(tuple(equipment_isometric(e)), title=e.name,
                meta=Meta.of(part_key_of(e), "device", type=e.slug))  # fmt: skip
    pts = [t.apply(*p) for s, t in leaf_shapes([iso]) if isinstance(s, Polygon) for p in s.points]
    dx, dy = w + gap - min(p[0] for p in pts), -gap - max(p[1] for p in pts)
    items.append(replace(iso, transform=translate(dx, dy)))
    items += [
        Text(w + gap, low_y + d / 2, e.name, font * 1.2, anchor="start"),
        Text(w + gap, low_y + d / 2 + font * 1.6, _view_note(e), font * 0.8,
             anchor="start", style="view-label"),
    ]  # fmt: skip
    dr.add(*items)
    return dr.fit(font)
