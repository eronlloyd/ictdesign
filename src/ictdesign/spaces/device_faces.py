"""The front and rear of any device as data: where each port, module bay, inlet, vent and label
sits (#1041).

A ``FaceLayout`` is a width, a height and its ``Slot`` groups. A slot group is one or more things
of one size in rows and columns: 48 jacks, four cages, eight drive bays. Positions are in mm to the
right of the face's left edge and up from its lower edge, seen from outside at that face, and give
the middle of the first one, the top left. The names are those of the device's own ports and bays,
the same that go to NetBox:

>>> jacks = Slot("port", 20, 28, "{n}", 48, shape="8p8c-jack", rows=2, pitch_x_mm=14,
...              pitch_y_mm=15, group=6, group_gap_mm=3)
>>> places = jacks.places()
>>> places["1"].x_mm, places["2"].z_mm, places["3"].x_mm, places["13"].x_mm
(20, 13, 34, 107)

``face_layout(device)`` gives the layout of a ``rack_equipment.Equipment`` or a
``racks.DeviceType``: its own ``slots``, else its rows in ``data/device_faces.toml``, else one
arranged from its ports and bays, whose places are schematic (``schematic`` is True). One function
draws them all: ``face_drawing``. The elevations, the 3D model's ports and the lengths of cables in
a rack read the same places.

>>> from ictdesign.spaces.rack_equipment import equipment
>>> tray = face_layout(equipment("mgx-compute-tray"))
>>> tray.schematic, [s.kind for s in tray.slots][:3], round(tray.places()["osfp1"].x_mm, 2)
(False, ['bay', 'bay', 'bay'], 45.8)
>>> tray.check()
[]
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Literal, get_args

from ..data import rows
from ..draw import Dim, Drawing, Line, Rect, Style, Text, standard_layers
from ..draw.text import fit_size, text_width
from ..errors import ICTDesignError
from ..parts.formfactors import by_netbox, form_factor, form_factors
from ..problems import Problem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .rack_equipment import Equipment
    from .racks import DeviceType, InterfaceTemplate

__all__ = ["FACE_STYLES", "SIDES", "SLOT_KINDS", "FaceError", "FaceLayout", "FacePlace", "Slot",
           "arrange", "face_callouts", "face_drawing", "face_items", "face_layout", "face_style",
           "slot_size"]  # fmt: skip

Side = Literal["front", "rear"]
SlotKind = Literal["port", "bay", "inlet", "vent", "label", "connector", "handle", "latch",
                   "light", "button"]  # fmt: skip
SIDES: tuple[Side, ...] = get_args(Side)
SLOT_KINDS: tuple[SlotKind, ...] = get_args(SlotKind)
"""What a slot can be: a network ``port`` (a jack or a cage), a module ``bay``, a power or coolant
``inlet``, a ``vent``, a ``label``, a ``connector`` that is no network port (a module's blind-mate
power connector, a control jack), a ``handle``, a ``latch``, a status ``light`` or a ``button``."""
_ON_TOP = ("handle", "latch", "light", "button")  # what sits over the panel or a vent
_INLETS = {"ac-power": "AC input", "hvdc-power": "HVDC input", "liquid": "coolant coupling"}
_GAP_MM = 0.8  # between ports of a group, where the library arranges them
_ROOM_MM = 6.0  # between groups


class FaceError(ICTDesignError, ValueError):
    """A face layout that can't be read."""


def slot_size(shape: str) -> tuple[float, float]:
    """The width and height of a slot's ``shape``: a transceiver form factor (``osfp``), or a
    connector of ``data/connectors.toml`` (``8p8c-jack``, ``lc``).

    Parameters
    ----------
    shape
        The slug.

    Returns
    -------
    tuple[float, float]
        The size, in mm.

    Raises
    ------
    FaceError
        Neither has that slug.

    Examples
    --------
    >>> slot_size("osfp"), slot_size("8p8c-jack")
    ((22.58, 13.0), (12.0, 10.0))
    """
    from ..cabling.connectors import connector

    if shape in form_factors():
        ff = form_factor(shape)
        return ff.width_mm, ff.height_mm
    try:
        c = connector(shape)
    except ICTDesignError:
        raise FaceError(f"No form factor or connector “{shape}” to take a size from.") from None
    return c.width_mm, c.height_mm


@dataclass(frozen=True, slots=True)
class FacePlace:
    """Where one thing is on a face: its middle, and its width and height."""

    name: str
    kind: SlotKind
    x_mm: float
    z_mm: float
    width_mm: float
    height_mm: float
    assumed: bool = False
    contacts: str = ""
    color: str = ""

    @property
    def box_mm(self) -> tuple[float, float, float, float]:
        """Its left, bottom, right and top edges."""
        w, h = self.width_mm / 2, self.height_mm / 2
        return self.x_mm - w, self.z_mm - h, self.x_mm + w, self.z_mm + h


@dataclass(frozen=True, slots=True)
class Slot:
    """``count`` things of one ``kind`` and size on a face, in ``rows`` rows. ``x_mm`` and
    ``z_mm`` are the middle of the first, at the top left. Give a ``shape`` (``slot_size``) or a
    ``width_mm`` and ``height_mm``. ``order`` is ``down`` for numbers that go down each column and
    then across, as switches number their ports, or ``across`` for along each row. After each
    ``group`` columns there is ``group_gap_mm`` more. ``name`` takes ``{n}``, counted from
    ``first``. ``assumed`` marks a place no document gives. ``contacts`` draws a connector's
    contacts from left to right: ``H`` a high-power blade, ``L`` a low-power one, ``S`` a block of
    signal pins. ``color`` is a light's, ``blue`` or ``amber``."""

    kind: SlotKind
    x_mm: float
    z_mm: float
    name: str = "{n}"
    count: int = 1
    shape: str = ""
    width_mm: float = 0.0
    height_mm: float = 0.0
    rows: int = 1
    pitch_x_mm: float = 0.0
    pitch_y_mm: float = 0.0
    order: Literal["down", "across"] = "down"
    group: int = 0
    group_gap_mm: float = 0.0
    first: int = 1
    assumed: bool = False
    contacts: str = ""
    color: Literal["", "blue", "amber"] = ""

    def __post_init__(self):
        if self.kind not in SLOT_KINDS:
            raise FaceError(f"A slot is one of {', '.join(SLOT_KINDS)}, not “{self.kind}”.")
        if self.order not in ("down", "across"):
            raise FaceError(f"A slot's order is down or across, not “{self.order}”.")
        if set(self.contacts) - set("HLS"):
            raise FaceError(f"{self.name}: contacts are H, L or S, not “{self.contacts}”.")
        if self.color not in ("", "blue", "amber"):
            raise FaceError(f"{self.name}: a light is blue or amber, not “{self.color}”.")
        if self.count < 1 or self.rows < 1:
            raise FaceError(f"{self.name}: a slot needs a count and rows of 1 or more.")
        if bool(self.shape) == bool(self.width_mm and self.height_mm):
            raise FaceError(f"{self.name}: give a slot a shape, or a width and a height.")
        if self.count > 1 and "{n}" not in self.name:
            raise FaceError(f"{self.name}: a name for {self.count} needs {{n}} for the number.")

    def size_mm(self) -> tuple[float, float]:
        """The width and height of each."""
        return slot_size(self.shape) if self.shape else (self.width_mm, self.height_mm)

    def places(self) -> dict[str, FacePlace]:
        """Where each is, by name, in the order of their numbers."""
        w, h = self.size_mm()
        columns = math.ceil(self.count / self.rows)
        out = {}
        for i in range(self.count):
            if self.order == "down":
                column, row = divmod(i, self.rows)
            else:
                row, column = divmod(i, columns)
            gaps = column // self.group if self.group else 0
            name = self.name.format(n=i + self.first)
            out[name] = FacePlace(name, self.kind,
                                  self.x_mm + column * self.pitch_x_mm + gaps * self.group_gap_mm,
                                  self.z_mm - row * self.pitch_y_mm, w, h,
                                  self.assumed, self.contacts, self.color)  # fmt: skip
        return out


@dataclass(frozen=True, slots=True)
class FaceLayout:
    """One side of a device: its size and its ``slots``. ``schematic`` says that the library
    arranged them, so their places are not the device's own."""

    width_mm: float
    height_mm: float
    slots: tuple[Slot, ...] = ()
    side: Side = "front"
    name: str = ""
    schematic: bool = False

    def places(self, *kinds: SlotKind) -> dict[str, FacePlace]:
        """Where everything is, by name, or only things of the ``kinds`` given."""
        return {n: p for s in self.slots if not kinds or s.kind in kinds
                for n, p in s.places().items()}  # fmt: skip

    def check(self, ports: Collection[str] = ()) -> list[Problem]:
        """What is wrong with the layout: a name used twice (``name``), a thing over the edge
        (``outside``), two things in one place (``overlap``; a bay may hold what is wholly inside
        it, and handles, latches, lights and buttons sit over what is behind them), and, given the
        device's ``ports``, one with no place or a place with no port (``port``).

        Parameters
        ----------
        ports
            The names of the device's jacks and cages.

        Returns
        -------
        list[Problem]
            The problems, with the names they are about as refs.
        """
        out: list[Problem] = []
        every = [p for s in self.slots for p in s.places().values()]
        seen: set[str] = set()
        for p in every:
            if p.name in seen:
                out.append(Problem("name", f"Two places are named {p.name}.", (p.name,)))
            seen.add(p.name)
            left, low, right, top = p.box_mm
            if min(left, low) < -_SLACK or right > self.width_mm + _SLACK or (
                    top > self.height_mm + _SLACK):  # fmt: skip
                out.append(Problem("outside", f"{p.name} goes over the edge of the face.",
                                   (p.name,)))  # fmt: skip
        solid = [p for p in every if p.kind != "label" and p.kind not in _ON_TOP]
        for i, p in enumerate(solid):
            out += [Problem("overlap", f"{p.name} and {q.name} overlap.", (p.name, q.name))
                    for q in solid[i + 1:] if _clash(p, q)]  # fmt: skip
        if ports:
            placed = set(self.places("port"))
            out += [Problem("port", f"Port {n} has no place on the face.", (n,))
                    for n in ports if n not in placed]  # fmt: skip
            out += [Problem("port", f"{n} is on the face and is not a port of the device.", (n,))
                    for n in sorted(placed - set(ports))]  # fmt: skip
        return out


_SLACK = 0.01  # mm: rounding in a data row


def _clash(p: FacePlace, q: FacePlace) -> bool:
    a, b = p.box_mm, q.box_mm
    if a[2] <= b[0] + _SLACK or b[2] <= a[0] + _SLACK or (
            a[3] <= b[1] + _SLACK or b[3] <= a[1] + _SLACK):  # fmt: skip
        return False
    return not ((p.kind == "bay" and _inside(b, a)) or (q.kind == "bay" and _inside(a, b)))


def _inside(a: tuple, b: tuple) -> bool:
    return (a[0] >= b[0] - _SLACK and a[1] >= b[1] - _SLACK
            and a[2] <= b[2] + _SLACK and a[3] <= b[3] + _SLACK)  # fmt: skip


def _names(t: InterfaceTemplate) -> tuple[list[str], str]:
    """What a group of interfaces shows on a face, its cages or its jacks, and their shape."""
    if t.cage:
        try:
            return t.cages(), by_netbox(t.type).slug
        except ICTDesignError:
            return t.cages(), "8p8c-jack"  # a cage of no known form factor, as a small box
    return t.names(), "8p8c-jack"


def arrange(width_mm: float, height_mm: float, ports: Collection[InterfaceTemplate] = (),
            bays: Collection[tuple[str, int, float, float]] = (), *, side: Side = "front",
            name: str = "") -> FaceLayout:  # fmt: skip
    """A layout worked out from what a device has, for one with no layout of its own: ``bays``
    side by side in the middle, and the ports side by side at the right, a group of more than
    sixteen in two rows or as many as it needs. The sizes are real and the places schematic.

    Parameters
    ----------
    width_mm
        The face's width.
    height_mm
        The face's height.
    ports
        The groups of interfaces.
    bays
        The module bays, as name (with ``{n}``), count, width and height in mm.
    side
        The side.
    name
        The device's name.

    Returns
    -------
    FaceLayout
        The layout.
    """
    slots: list[Slot] = []
    if bays:
        wide = sum(n * w for _, n, w, _ in bays)
        gap = max((width_mm - wide) / (sum(n for _, n, _, _ in bays) + 1), 0.0)
        at = gap
        for label, n, w, h in bays:
            slots.append(Slot("bay", round(at + w / 2, 6), height_mm / 2, label, n, width_mm=w,
                              height_mm=h, pitch_x_mm=round(w + gap, 6)))  # fmt: skip
            at += n * (w + gap)
    shown = [(t, *_names(t)) for t in ports]

    def across(rows_: int) -> list[tuple[int, float]]:
        """The rows and the width of each group, with up to ``rows_`` rows for a large one."""
        out = []
        for _, names, shape in shown:
            deep = rows_ if len(names) > 16 else 1
            out.append((deep, math.ceil(len(names) / deep) * (slot_size(shape)[0] + _GAP_MM)))
        return out

    most = max(int(height_mm // 18), 2)  # rows that fit, for a cage or jack and its latch
    tries = [across(r) for r in range(2, most + 1)]
    groups = next((g for g in tries if sum(w + _ROOM_MM for _, w in g) <= width_mm - 20),
                  tries[-1])  # fmt: skip
    at = width_mm - 10 - sum(w + _ROOM_MM for _, w in groups)
    for (t, names, shape), (deep, wide) in zip(shown, groups, strict=True):
        step = slot_size(shape)[0] + _GAP_MM
        pitch = height_mm * 0.44 if deep == 2 else height_mm / deep
        slots.append(Slot("port", round(at + step / 2, 3),
                          round(height_mm / 2 + pitch * (deep - 1) / 2, 3), t.cage or t.name,
                          len(names), shape=shape, rows=deep, pitch_x_mm=round(step, 3),
                          pitch_y_mm=round(pitch, 3)))  # fmt: skip
        at += wide + _ROOM_MM
    return FaceLayout(width_mm, height_mm, tuple(slots), side, name, schematic=True)


@cache
def _rows() -> dict[tuple[str, str], tuple[Slot, ...]]:
    out: dict[tuple[str, str], tuple[Slot, ...]] = {}
    for r in rows("device_faces", "slot"):
        fields = {k: v for k, v in r.items() if k not in ("slug", "device", "side", "source")}
        key = (r["device"], r.get("side", "front"))
        out[key] = (*out.get(key, ()), Slot(**fields))
    return out


def face_layout(device: Equipment | DeviceType, side: Side = "front") -> FaceLayout:
    """The layout of a side of a device: its own ``slots``, else its rows in
    ``data/device_faces.toml``, else one arranged from its ports and modules.

    Parameters
    ----------
    device
        A ``rack_equipment.Equipment`` with a size, or a ``racks.DeviceType`` that takes rack
        units.
    side
        ``front`` or ``rear``.

    Returns
    -------
    FaceLayout
        The layout.

    Raises
    ------
    FaceError
        No side has that name, or the device takes no rack units.
    """
    from .rack_equipment import Equipment

    if side not in SIDES:
        raise FaceError(f"A side is front or rear, not “{side}”.")
    if isinstance(device, Equipment):
        return _equipment_layout(device, side)
    from .racks import RACK_UNIT_MM, RACK_WIDTH_MM

    if not device.u_height:
        raise FaceError(f"{device.model} takes no rack units, so it has no face to lay out.")
    size = RACK_WIDTH_MM, device.u_height * RACK_UNIT_MM
    known = _rows().get((device.slug, side))
    if known:
        return FaceLayout(*size, known, side, device.model)
    return arrange(*size, device.interfaces if side == "front" else (), side=side,
                   name=device.model)  # fmt: skip


@cache
def _equipment_layout(e: Equipment, side: Side) -> FaceLayout:
    w, h, _ = e.size_mm()
    known = (e.slots if side == "front" else ()) or _rows().get((e.slug, side), ())
    if known:
        return FaceLayout(w, h, known, side, e.name)
    if side == "front":
        bays = [(f"{m.label} {{n}}", n, *m.size_mm()[:2]) for m, n in e.holds]
        return arrange(w, h, e.ports, bays, name=e.name)
    # Inlets and couplings, spread evenly: the documents give their places in drawings only.
    kinds = [(c.kind, c.quantity) for c in e.connections if c.kind != "busbar" and c.face == side]
    total = sum(n for _, n in kinds)
    size = min(h * 0.6, 30.0)
    at, slots = 1, []
    for kind, n in kinds:
        step = w / (total + 1)
        slots.append(Slot("inlet", round(step * at, 6), h / 2, f"{kind} {{n}}", n,
                          width_mm=size, height_mm=size,
                          pitch_x_mm=round(step, 6)))  # fmt: skip
        at += n
    return FaceLayout(w, h, tuple(slots), side, e.name, schematic=True)


FACE_STYLES = {
    "face": Style(layer="equipment", fill="#efeeea", stroke="#1d1c1a", width=0.5),
    "face-port": Style(layer="equipment/ports", fill="#3d3c39", stroke="#1d1c1a", width=0.25),
    "face-module": Style(layer="equipment/ports", fill="#c9c8c2", stroke="#1d1c1a", width=0.25),
    "face-tab": Style(layer="equipment/ports", fill="#2f6db5", width=0.0),
    "face-bay": Style(layer="equipment", fill="#fbfbf9", stroke="#52514e", width=0.3),
    "face-inlet": Style(layer="equipment/ports", fill="#7fb6bd", stroke="#1d1c1a", width=0.3),
    "face-vent": Style(layer="equipment", fill="#d6d5cf", stroke="#898781", width=0.2),
    "face-slot": Style(layer="equipment", fill="#52514e", width=0.0),
    "face-connector": Style(layer="equipment/ports", fill="#3d3c39", stroke="#1d1c1a", width=0.25),
    "face-contact": Style(layer="equipment/ports", fill="#e0a94f", width=0.0),
    "face-handle": Style(layer="equipment", fill="#97d700", stroke="#1d1c1a", width=0.25),
    "face-latch": Style(layer="equipment", fill="#97d700", stroke="#1d1c1a", width=0.25),
    "face-light": Style(layer="equipment", fill="#fbfbf9", stroke="#1d1c1a", width=0.2),
    "face-light-blue": Style(layer="equipment", fill="#2a78d6", stroke="#1d1c1a", width=0.2),
    "face-light-amber": Style(layer="equipment", fill="#f2a900", stroke="#1d1c1a", width=0.2),
    "face-button": Style(layer="equipment", fill="#c9c8c2", stroke="#1d1c1a", width=0.25),
    "face-leader": Style(layer="notes", stroke="#898781", width=0.2),
    "face-label": Style(layer="equipment/labels", color="#1d1c1a"),
    "face-name": Style(layer="equipment/ports/labels", color="#1d1c1a"),
    "face-number": Style(layer="equipment/ports/labels", color="#ffffff"),
}
"""The styles of ``face_items``."""


def face_style(place: FacePlace) -> str:
    """The style in ``FACE_STYLES`` of a thing on a face."""
    return f"face-{place.kind}{'-' + place.color if place.color else ''}"


def _grille(p: FacePlace, x: float, y: float) -> list:
    """Upright slots across a vent."""
    n = max(min(int(p.width_mm // 5), 24), 1)
    step = p.width_mm / n
    return [Rect(x + (i + 0.3) * step, y + p.height_mm * 0.1, step * 0.4, p.height_mm * 0.8,
                 style="face-slot") for i in range(n)]  # fmt: skip


def _contacts(p: FacePlace, x: float, y: float) -> list:
    """A connector's contacts, evenly spaced: blades as bars and signal pins as a block of dots."""
    step = p.width_mm * 0.9 / len(p.contacts)
    x += p.width_mm * 0.05
    out: list = []
    for i, c in enumerate(p.contacts):
        left = x + i * step
        if c == "S":
            pin = min(step / 7, p.height_mm / 9)
            out += [Rect(left + step * (j + 1) / 4 - pin / 2, y + p.height_mm * (k + 1) / 5
                         - pin / 2, pin, pin, style="face-contact")
                    for j in range(3) for k in range(4)]  # fmt: skip
            continue
        wide, tall = (0.34, 0.66) if c == "H" else (0.16, 0.5)
        out.append(Rect(left + step * (1 - wide) / 2, y + p.height_mm * (1 - tall) / 2, step * wide,
                        p.height_mm * tall, style="face-contact"))  # fmt: skip
    return out


def face_items(layout: FaceLayout, x_mm: float = 0.0, y_mm: float = 0.0, *,
               seated: Collection[str] = (),
               styles: Mapping[str, str] | None = None) -> list:  # fmt: skip
    """The slots of a face at full size, the face's top left corner at ``x_mm``, ``y_mm``: bays
    first, then what is in them.

    Parameters
    ----------
    layout
        The layout.
    x_mm
        The face's left edge.
    y_mm
        The face's top edge.
    seated
        The cages with a transceiver in them.
    styles
        Another style for a kind of slot, or for ``module`` and ``tab``, in place of ``face-`` and
        the kind.

    Returns
    -------
    list
        The drawing's items.
    """
    use = {k: f"face-{k}" for k in (*SLOT_KINDS, "module", "tab")} | dict(styles or {})
    out: list = []
    places = [p for s in layout.slots for p in s.places().values()]
    for p in sorted(places, key=lambda p: (p.kind in _ON_TOP, p.kind not in ("bay", "vent"))):
        left, _, _, top = p.box_mm
        x, y = x_mm + left, y_mm + layout.height_mm - top
        if p.kind == "label":
            size = fit_size(p.name, p.height_mm, p.width_mm, smallest=1.0) or 1.0
            out.append(Text(x_mm + p.x_mm, y + p.height_mm / 2, p.name, size,
                            style=use["label"]))  # fmt: skip
            continue
        short = min(p.width_mm, p.height_mm)
        rx = {"light": short / 2, "button": short / 2, "handle": short * 0.4,
              "latch": short * 0.2}.get(p.kind, 0.0)  # fmt: skip
        out.append(Rect(x, y, p.width_mm, p.height_mm, rx=rx, title=p.name,
                        style=face_style(p) if p.color else use[p.kind]))  # fmt: skip
        if p.kind == "vent" and not p.name.startswith("panel"):
            out += _grille(p, x, y)
        if p.contacts:
            out += _contacts(p, x, y)
        if p.name in seated:
            out += [Rect(x, y, p.width_mm, p.height_mm, style=use["module"],
                         title=f"module in {p.name}"),
                    Rect(x + p.width_mm * 0.3, y + p.height_mm * 0.15, p.width_mm * 0.4,
                         p.height_mm * 0.2, style=use["tab"])]  # fmt: skip
    return out


def face_callouts(layout: FaceLayout, x_mm: float = 0.0, y_mm: float = 0.0, *,
                  size_mm: float = 3.4,
                  style: str = "face-label") -> tuple[list, float]:  # fmt: skip
    """The name of everything on a face beside it, at the right, each with a line to it. A name
    ends in ``*`` when its place is assumed. Things of a group share one name.

    Parameters
    ----------
    layout
        The layout.
    x_mm
        The face's left edge.
    y_mm
        The face's top edge.
    size_mm
        The height of the text.
    style
        The style of the text.

    Returns
    -------
    tuple[list, float]
        The drawing's items, and the right edge of the names.
    """
    named = []
    for s in layout.slots:
        if s.kind == "label":
            continue
        p = list(s.places().values())[-1]
        words = s.name.replace("{n}", "").strip(" -")
        name = p.name if s.count == 1 else f"{s.count} × {words}"
        if s.count > 1 and s.name == "{n}":
            name += "port" if s.kind == "port" else s.kind
        for kind, words in _INLETS.items():
            name = name.replace(kind, words)
        named.append(
            (p, name[:1].upper() + name[1:] + (" *" if s.assumed or layout.schematic else ""))
        )
    named.sort(key=lambda n: (-n[0].z_mm, -n[0].x_mm))
    pitch = size_mm * 1.6
    down = y_mm + (layout.height_mm - pitch * (len(named) - 1)) / 2
    x = x_mm + layout.width_mm + 9
    out: list = []
    right = x_mm + layout.width_mm
    for i, (p, name) in enumerate(named):
        y = down + i * pitch
        edge = x_mm + p.x_mm + p.width_mm * (0.0 if p.kind in ("light", "button") else 0.42)
        out += [Line(edge, y_mm + layout.height_mm - p.z_mm, x - 1, y, style="face-leader"),
                Text(x, y, name, size_mm, anchor="start", style=style)]  # fmt: skip
        right = max(right, x + text_width(name, size_mm))
    return out, right


def face_drawing(device: Equipment | DeviceType | FaceLayout, side: Side = "front", *,
                 seated: Collection[str] = ()) -> Drawing:  # fmt: skip
    """A device's face at full size in mm, with the name of every port, bay and inlet and the
    face's own size. It says so when places are assumed.

    Parameters
    ----------
    device
        The device, or a layout.
    side
        ``front`` or ``rear``, for a device.
    seated
        The cages with a transceiver in them.

    Returns
    -------
    Drawing
        The drawing.
    """
    f = device if isinstance(device, FaceLayout) else face_layout(device, side)
    title = f"{f.name or 'Device'}, {f.side}"
    d = Drawing(units="mm", title=title, desc=f"{title}: its ports, bays and labels.", font=4.0,
                stroke=0.3, styles=dict(FACE_STYLES), layers=standard_layers())  # fmt: skip
    d.add(Rect(0, 0, f.width_mm, f.height_mm, rx=1.0, style="face", title=f.name),
          *face_items(f, seated=seated))  # fmt: skip
    if any(s.kind in (*_ON_TOP, "connector") for s in f.slots):
        d.add(*face_callouts(f)[0])
    places = f.places("port", "bay", "inlet")
    holding = {n for n, p in places.items() if p.kind == "bay" and any(
        q.kind != "label" and q.name != n and _inside(q.box_mm, p.box_mm)
        for s in f.slots for q in s.places().values())}  # fmt: skip
    for name, p in places.items():
        y = f.height_mm - p.z_mm
        if name in holding:  # along its lower edge, under the face
            size = fit_size(name, 3.0, p.width_mm - 1, smallest=1.4)
            if size:
                d.add(Text(p.x_mm, f.height_mm + 4, name, size, style="face-name"))
            continue
        upright = p.height_mm > 1.6 * p.width_mm
        long, short = (p.height_mm, p.width_mm) if upright else (p.width_mm, p.height_mm)
        size = fit_size(name, min(3.4, short * 0.6), long * 0.86, smallest=1.0)
        if size:
            dark = p.kind == "port" and name not in seated
            d.add(Text(p.x_mm, y, name, size, rotate=-90 if upright else 0,
                       style="face-number" if dark else "face-name"))  # fmt: skip
    d.add(Dim(0, f.height_mm, f.width_mm, f.height_mm, f"{f.width_mm:g}", -14,
              layer="equipment/dimensions"),
          Dim(0, 0, 0, f.height_mm, f"{f.height_mm:g}", -10, vertical=True,
              layer="equipment/dimensions"),
          Text(0, -7, title, 5.0, anchor="start", style="face-label"))  # fmt: skip
    guess = f.schematic or all(s.assumed for s in f.slots)
    if guess or any(s.assumed for s in f.slots):
        words = "Places are assumed" if guess else "Some places are assumed"
        d.add(Text(f.width_mm, -7, words, 3.4, anchor="end",
                   style="face-label"))  # fmt: skip
    return d.fit(6)
