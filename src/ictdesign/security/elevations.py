"""Door elevations: an opening drawn flat from its outside, the leaf in its frame, each item of
its hardware set as a symbol at its mounting height, the heights of the operable parts
dimensioned from the finished floor and the accessible hardware band shaded.

Where each category goes and at what height is in ``data/security_mounting.toml``: design
practice after DHI's recommended locations, within the operable-parts range of the 2010 ADA
Standards 404.2.7, every row pending validation. ``mounting`` reads one row:

>>> m = mounting("mortise-lock")
>>> m.on, m.z_mm, m.code
('latch', 1016.0, 'L')

``door_elevation`` draws an opening with its set. Devices on the wall beside it (a card reader)
are given as (code, height, name):

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> door = Opening("101", width_mm=915, height_mm=2134, handing="RH", hardware_set="04")
>>> hw = HardwareSet("04", (
...     Hardware("hinge", quantity=3), Hardware("electrified-lock", function="storeroom",
...                                             fail="secure"),
...     Hardware("closer"), Hardware("door-position-switch"), Hardware("request-to-exit"),
... ))
>>> d = door_elevation(door, hw, wall_devices=(("R", 1016, "Card reader"),))
>>> sorted({it.title for it in d.items if type(it).__name__ == "Rect" and it.title})
['CL', 'DPS', 'EL', 'H', 'R', 'RX']
>>> [it.text for it in d.items if type(it).__name__ == "Dim"]
['2700 mm', '1016 mm AFF', '2134 mm', '915 mm']

``camera_section`` draws a camera in section on the same view: its mount height and tilt, the
top and bottom of its view, a standing person's head and face, the blind zone under it and the
stretch of floor where the face gets a task's pixel density:

>>> from ictdesign.security.video import Camera, Mount
>>> s = camera_section(Camera("C1", h_px=2560, v_px=1440, hfov_deg=100),
...                    Mount(height_m=3.0, tilt_deg=15))
>>> [it.text for it in s.items if type(it).__name__ == "Dim"]
['3000 mm lens height', 'blind 1.05 m', 'identify 1.05 to 4.06 m']
"""

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ..data import rows
from ..draw import Dim, Drawing, Line, Polygon, Rect, Style, Text
from ..draw.drawing import INK, standard_layers
from ..draw.elevations import BAND, band, height, mounted, wall
from ..draw.section import Section
from ..precision import fmt
from .doors import DoorError, HardwareSet, Opening, category

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .video import Camera, Mount


__all__ = ["Band", "Mounting", "camera_section", "door_elevation", "hardware_band", "mounting"]

_FRAME_MM = 50.0  # the frame's face width drawn round the opening
WALL_MM = 700.0  # wall drawn each side of the frame
CEILING_MM = 2700.0
PLACES = ("hinge", "latch", "leaf", "head", "head-hinge", "frame", "wall")

STYLES = {
    "leaf": Style(fill="#f7f7f5", stroke=INK, width=8),
    "frame": Style(fill="#d9d9d9", stroke=INK, width=8),
    "hardware": Style(fill="#ffffff", stroke="#b2182b", width=6, layer="security/doors"),
    "device": Style(fill="#ffffff", stroke="#1f5fa8", width=6, layer="security/access"),
    "band": BAND,
}


@dataclass(frozen=True, slots=True)
class Mounting:
    """Where a category of hardware is drawn: ``on`` a part of the opening, at ``z_mm`` above
    the floor or ``from_top_mm`` down from the head, ``height_mm`` tall, lettered ``code``."""

    category: str
    on: str
    height_mm: float
    code: str
    source: str
    z_mm: float | None = None
    from_top_mm: float | None = None
    needs_validation: bool = False

    def z(self, opening_mm: float) -> float:
        """Its center above the floor in an opening ``opening_mm`` high."""
        if self.z_mm is not None:
            return self.z_mm
        return opening_mm - (self.from_top_mm or 0.0)


@dataclass(frozen=True, slots=True)
class Band:
    """A range of heights shaded on a door elevation."""

    slug: str
    name: str
    low_mm: float
    high_mm: float
    source: str
    needs_validation: bool = False


@cache
def _mountings() -> dict[str, Mounting]:
    out = {}
    for r in rows("security_mounting", "mounting"):

        def mm(key: str, row=r) -> float | None:
            return float(row[key]) if key in row else None

        m = Mounting(str(r["category"]), str(r["on"]), float(r["height_mm"]), str(r["code"]),
                     str(r["source"]), mm("z_mm"), mm("from_top_mm"),
                     bool(r.get("needs_validation", False)))  # fmt: skip
        if m.on not in PLACES:
            raise DoorError(f"{m.category}: on must be one of {', '.join(PLACES)}.")
        out[m.category] = m
    return out


def mounting(slug: str) -> Mounting | None:
    """Where the hardware category ``slug`` is drawn, or None for one that isn't drawn on an
    elevation (seals, silencers, a cylinder inside its lock)."""
    category(slug)
    return _mountings().get(slug)


def hardware_band() -> Band:
    """The accessible hardware band: the heights operable parts go between."""
    (r,) = [r for r in rows("security_mounting", "band") if r["slug"] == "operable"]
    return Band(str(r["slug"]), str(r["name"]), float(r["low_mm"]), float(r["high_mm"]),
                str(r["source"]), bool(r.get("needs_validation", False)))  # fmt: skip


def _hinges(m: Mounting, quantity: int, h: float) -> list[float]:
    top = h - (m.from_top_mm or 0.0)
    bottom = 254.0 + m.height_mm / 2  # the bottom hinge's bottom 10 in above the floor
    if quantity <= 1:
        return [top]
    step = (top - bottom) / (quantity - 1)
    return [bottom + i * step for i in range(quantity)]


def door_elevation(opening: Opening, hardware: HardwareSet | None = None, *,
                   wall_devices: tuple[tuple, ...] = (),
                   ceiling_mm: float = CEILING_MM, title: str = "") -> Drawing:  # fmt: skip
    """``opening`` seen from its outside, as a fitted ``draw.Drawing`` in mm: the wall, the
    frame and leaf (the hinges on the side its hand says), each item of ``hardware`` at its
    mounting height, ``wall_devices`` (code, center height) on the wall beside the latch jamb,
    the operable parts' heights dimensioned from the floor, the opening's size, the accessible
    hardware band shaded across the leaf, and a key of the codes drawn. An item's own
    ``height_mm`` places it; otherwise its category's mounting height does.

    Parameters
    ----------
    opening
        The opening.
    hardware
        Its hardware set; none drawn when None.
    wall_devices
        Devices on the wall by the latch, as (code, center height) or (code, center height,
        name): a card reader ``("R", 1016, "Card reader")``.
    ceiling_mm
        The ceiling height drawn.
    title
        The drawing's title; the opening's tag when empty.

    Returns
    -------
    Drawing
        The elevation.
    """
    if opening.leaves != 1:
        raise DoorError(f"{opening.tag}: door elevations draw single leaves for now.")
    e = Section()
    w, h = opening.width_mm, opening.height_mm
    x0 = WALL_MM + _FRAME_MM
    hinge_left = opening.hinge == "left"
    hinge_x, latch_x = (x0, x0 + w) if hinge_left else (x0 + w, x0)
    inward = 1.0 if hinge_left else -1.0  # from the hinge edge toward the latch
    length = w + 2 * (WALL_MM + _FRAME_MM)
    layers = standard_layers("spaces", "security", "dimensions", "labels")
    d = Drawing(units="mm", title=title or f"Door {opening.tag}: elevation from outside",
                stroke=8, font=70, styles=dict(STYLES), layers=layers)  # fmt: skip
    d.add(*wall(e, length, ceiling_mm))
    fx, fy = e.page(WALL_MM, h + _FRAME_MM)
    d.add(Rect(fx, fy, w + 2 * _FRAME_MM, h + _FRAME_MM, style="frame", layer="spaces"))
    lx, ly = e.page(x0, h)
    d.add(Rect(lx, ly, w, h, style="leaf", layer="spaces"))
    b = hardware_band()
    d.add(*band(e, x0, x0 + w, b.low_mm, b.high_mm, b.name, text_mm=45))
    dims: list[float] = []
    key: dict[str, str] = {}
    for item in hardware.ordered if hardware else ():
        m = mounting(item.category)
        if m is None:
            continue
        if item.category == "hinge":
            zs = _hinges(m, item.quantity, h)
        else:  # the item's own operable height where the set gives one
            zs = [item.height_mm if item.height_mm is not None else m.z(h)]
        for z in zs:
            if m.on == "hinge":
                x, iw = hinge_x - inward * 20, 40.0
            elif m.on == "latch":
                x, iw = latch_x - inward * 90, 70.0
            elif m.on == "leaf":
                x, iw = x0 + w / 2, w * 0.8
            elif m.on == "head":
                x, iw = latch_x - inward * 200, 150.0
            elif m.on == "head-hinge":
                x, iw = hinge_x + inward * 280, 420.0
            elif m.on == "frame":
                x, iw = latch_x + inward * _FRAME_MM / 2, _FRAME_MM * 0.8
            elif m.from_top_mm is not None:  # wall, above the head
                x, iw = x0 + w / 2, 260.0
            else:  # wall, beside the latch jamb
                x, iw = latch_x + inward * (_FRAME_MM + 250), 90.0
            box, label = mounted(e, x, z, iw, m.height_mm, m.code, style="hardware",
                                 layer="security/doors", text_mm=55)  # fmt: skip
            d.add(box, label)
            key.setdefault(m.code, item.kind.name)
            if b.low_mm - 300 <= z <= b.high_mm + 300 and m.on != "hinge":
                dims.append(z)
    for code, z, *named in wall_devices:
        x = latch_x + inward * (_FRAME_MM + 250)
        box, label = mounted(e, x, z, 90.0, 130.0, code, style="device", layer="security/access",
                             text_mm=55)  # fmt: skip
        d.add(box, label)
        key.setdefault(code, named[0] if named else "Wall device")
        dims.append(z)
    edge = latch_x + inward * (_FRAME_MM + 450)  # heights off the floor, out past the latch
    for i, z in enumerate(sorted(set(dims))):
        d.add(height(e, edge, z, offset=inward * 170.0 * (i + 1)))
    d.add(e.level(hinge_x - inward * _FRAME_MM, 0, h, offset=-inward * 250))
    (ax, _), (bx, _) = e.page(x0, 0), e.page(x0 + w, 0)
    d.add(_width(ax, bx, 250.0, w))
    hx, hy = e.page(hinge_x, 0)
    d.add(Text(hx, hy + 500, "hinge side", 60, color=INK, layer="labels"))
    kx, ky = e.page(length + 250, ceiling_mm)
    d.add(Text(kx, ky, f"Door {opening.tag}, set {hardware.name}" if hardware else
               f"Door {opening.tag}", 80, color=INK, anchor="start", valign="top",
               layer="labels"))  # fmt: skip
    for i, (code, name) in enumerate(key.items()):
        d.add(Text(kx, ky + 160 + i * 110, f"{code}  {name}", 60, color=INK, anchor="start",
                   valign="top", layer="labels"))  # fmt: skip
    return d.fit(300)


def _width(x1: float, x2: float, y: float, w: float):
    return Dim(x1, y, x2, y, f"{w:g} mm", 0, layer="dimensions")


def camera_section(
    camera: "Camera",
    mount: "Mount",
    need: str = "identify",
    *,
    person: str = "person",
    length_m: float | None = None,
    title: str = "",
) -> Drawing:
    """A camera in section, as a fitted ``draw.Drawing`` in mm (x along the floor from the
    point under the lens, z up): the lens at its mount height, the top and bottom rays of its
    vertical view at its tilt, the head and face heights of a standing ``person``, the blind
    zone under the camera where the head is not seen shaded, and the stretch of floor where
    the face gets ``need``'s pixel density (``video.task_range``) shaded and dimensioned.

    Parameters
    ----------
    camera
        A ``video.Camera``.
    mount
        Its ``video.Mount``.
    need
        The task (``identify``, ``recognize``, …) whose stretch is shown.
    person
        The ``video.target`` standing in the view.
    length_m
        How much floor to draw; a fifth past the task's far end (at least 6 m) when None.
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The section.
    """
    from math import inf, radians, tan

    from .video import target, task_range, view

    t = target(person)
    v = view(camera, mount, target=t)
    r = task_range(camera, mount, need, target=t)
    far_task = r[1] if r else v.near_m
    length = (length_m if length_m is not None else max(6.0, far_task * 1.2)) * 1000
    hmm = mount.height_m * 1000
    e = Section()
    layers = standard_layers("spaces", "security", "dimensions", "labels")
    looks = dict(STYLES) | {
        "blind": Style(fill="#7f7f7f", stroke="#7f7f7f", opacity=0.25, layer="security/video"),
        "task": Style(fill="#b2182b", stroke="#b2182b", opacity=0.18, layer="security/video"),
        "ray": Style(stroke="#1f5fa8", width=12, layer="security/video"),
        "person": Style(stroke="#555555", width=8, dash=True, layer="labels"),
    }
    d = Drawing(units="mm", title=title or f"{camera.name}: section", stroke=8, font=110,
                styles=looks, layers=layers)  # fmt: skip

    def shade(x0: float, x1: float, z1: float, style: str, name: str) -> Polygon:
        pts = (e.page(x0, 0), e.page(x1, 0), e.page(x1, z1), e.page(x0, z1))
        return Polygon(pts, style=style, title=name)

    head, face = t.head_m * 1000, t.face_m * 1000
    blind = min(v.near_m * 1000, length)
    zones = [(0.0, blind, "blind", "Head not seen")]
    if r:
        zones.append((r[0] * 1000, min(r[1] * 1000, length), "task", f"Face at {need}"))
    for x0, x1, style, name in zones:
        lx, ly = e.page((x0 + x1) / 2, head / 2)
        d.add(shade(x0, x1, head, style, name), Text(lx, ly, name, 100, color=INK, layer="labels"))
    fx0, fy = e.page(0, 0)
    fx1, _ = e.page(length, 0)
    d.add(Line(fx0, fy, fx1, fy, stroke=INK, width=24, layer="spaces"))
    for z, name in ((head, "head"), (face, "face")):
        (ax, ay), (bx, _) = e.page(0, z), e.page(length, z)
        d.add(Line(ax, ay, bx, ay, style="person"),
              Text(bx + 120, ay, f"{name} {z:g} mm", 110, color=INK, anchor="start",
                   layer="labels"))  # fmt: skip
    for deg in (mount.tilt_deg - camera.vfov_deg / 2, mount.tilt_deg + camera.vfov_deg / 2):
        if deg <= 0:  # at or above level: drawn to the end of the floor, or 600 mm up
            rise = tan(radians(-deg))
            run = min(length, 600.0 / rise) if rise > 0 else length
            end = (run, hmm + run * rise)
        else:
            run = hmm / tan(radians(deg))
            end = (min(run, length), hmm - min(run, length) * tan(radians(deg)))
        line, _ = e.ray((0, hmm), end, style="ray")
        d.add(line)
    cx, cy = e.page(0, hmm)
    d.add(Rect(cx - 160, cy - 80, 220, 160, style="device", layer="security/video"),
          Text(cx - 50, cy - 160, camera.name, 120, color=INK, valign="bottom",
               layer="labels"))  # fmt: skip
    d.add(height(e, 0, hmm, offset=-350, text="{:g} mm lens height"))
    tilt = Text(cx + 300, cy - 200, f"tilted {mount.tilt_deg:g}° down, "
                                    f"{fmt(camera.vfov_deg, 'vfov_deg')} "
                f"vertical view", 110, color=INK, anchor="start", layer="labels")  # fmt: skip
    d.add(tilt)
    below = 450.0
    d.add(Dim(fx0, fy, e.page(blind, 0)[0], fy,
              f"blind {fmt(blind / 1000, 'length_m')}" if v.near_m < inf else "blind", -below,
              layer="dimensions"))  # fmt: skip
    if r:
        a, b = e.page(r[0] * 1000, 0)[0], e.page(min(r[1] * 1000, length), 0)[0]
        d.add(Dim(a, fy, b, fy, f"{need} {fmt(r[0], 'length_m', unit=False)} to "
                                f"{fmt(r[1], 'length_m')}", -below * 2,
                  layer="dimensions"))  # fmt: skip
    return d.fit(300)
