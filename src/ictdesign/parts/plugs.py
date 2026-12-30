"""Detailed connector plugs: a side view and a mating-face view of each plug in
``data/plugs.toml``, as engine components, for drawings where the detail earns its place
(assembly drawings, spec sheets, close-ups). Panels and elevations keep the light footprints of
``cabling.connectors``.

The face view shows what the plug carries: its ferrule or ferrules, an MT ferrule's fiber
positions numbered from 1 (on the left with the key up, looking at the face, as TIA-568 counts
them), its guide pins (pinned) or holes (unpinned), and an RJ45's eight contacts. Ferrule and
contact sizes and pitches are from the cited sources; the plug bodies are proportions for
drawing (each row lists them under ``schematic``).

Housings take the TIA-568 connector colors by ``tone``: ``smf-upc`` blue, ``smf-apc`` green,
``mmf`` (OM1, OM2) beige, ``mmf-om3`` and ``mmf-om4`` aqua, ``mmf-om5`` lime, ``copper`` clear
gray; ``tone_for`` picks one from a NetBox cable type and a polish.

>>> plug("mpo").ferrule_w_mm, plug("mpo").fiber_pitch_mm
(6.4, 0.25)
>>> fiber_positions(8)  # an MPO-8 uses the outer four of each side of twelve
[1, 2, 3, 4, 9, 10, 11, 12]
"""

import math
from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from .._frozen import read_only
from ..data import rows
from ..draw import Circle, Component, Polygon, Polyline, Rect, Style, Text
from ..errors import ICTDesignError, pick

TONES = {
    "smf-upc": "#2f6db5",
    "smf-apc": "#3c9a4b",
    "smf": "#2f6db5",
    "mmf": "#d9c7a0",
    "mmf-om3": "#3fb7b7",
    "mmf-om4": "#3fb7b7",
    "mmf-om5": "#9bcb3c",
    "copper": "#c9c8c2",
    "": "#c9c8c2",
}


# What each tone marks, for legends: the TIA-568 connector color code (TONES).
TONE_LABELS = {
    "smf-upc": "Singlemode, UPC polish",
    "smf-apc": "Singlemode, APC (angled) polish",
    "mmf": "Multimode OM1 and OM2",
    "mmf-om3": "Multimode OM3 and OM4",
    "mmf-om5": "Multimode OM5",
    "copper": "Copper",
}
TONE_SOURCE = "ANSI/TIA-568.3-E connector and adapter color identification (#77)"


def _shade(color: str, k: float) -> str:
    """A color darkened towards black by ``k`` (1 keeps it)."""
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c * k):02x}" for c in (r, g, b))


PART_STYLES = {
    **{f"housing-{k or 'plain'}": Style(fill=v, stroke="#2b2a27", width=0.12)
       for k, v in TONES.items()},
    **{f"recess-{k or 'plain'}": Style(fill=_shade(v, 0.62), stroke="#2b2a27", width=0.06)
       for k, v in TONES.items()},
    "ferrule": Style(fill="#f6f4ec", stroke="#8f8e84", width=0.05),
    "ferrule-face": Style(fill="#fbfaf6"),
    "cladding": Style(fill="#d9e6ef"),
    "core": Style(fill="#2f6db5"),
    "mt": Style(fill="#34332f", stroke="#1d1c1a", width=0.06),
    "boot": Style(fill="#4a4945", stroke="#2b2a27", width=0.12),
    "boot-rib": Style(stroke="#2b2a27", width=0.12),
    "latch": Style(stroke="#2b2a27", width=0.35),
    "key": Style(fill="#2b2a27"),
    "fiber": Style(fill="#eef4f8"),
    "fiber-line": Style(stroke="#2f6db5", width=0.12),
    "guide": Style(stroke="#8f8e84", width=0.06, dash=True),
    "fiber-dark": Style(fill="#34332f", stroke="#77766e", width=0.025),
    "pin": Style(fill="#b9bcbf", stroke="#55534d", width=0.05),
    "pin-shine": Style(fill="#eef0f2"),
    "hole": Style(fill="#0e0e0d", stroke="#55534d", width=0.05),
    "contact": Style(fill="#c9a227", stroke="#8a6d12", width=0.04),
    "pair": Style(stroke="#7d8a8d", width=0.18),
    "slot": Style(fill="#c7d0d2", stroke="#9aa5a8", width=0.05),
    "clear": Style(fill="#e7eced", stroke="#7d8a8d", width=0.12),
    "nut": Style(fill="#c4c6c8", stroke="#55534d", width=0.12),
    "thread-ring": Style(fill="#9c9fa2", stroke="#55534d", width=0.08),
    "dielectric": Style(fill="#f6f4ec", stroke="#8f8e84", width=0.05),
    "conductor": Style(fill="#b87333", stroke="#7a4a1f", width=0.05),
    "thread": Style(stroke="#55534d", width=0.15),
    "part-label": Style(color="#2b2a27"),
    "part-label-light": Style(color="#f1f0ec"),
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Plug:
    """A plug's drawn profile, from ``data/plugs.toml``: its ferrule kind, housing, body, boot
    and cable sizes, latch, ferrules, and its source."""

    slug: str
    name: str
    ferrule: str  # round, mt, contacts or pin
    housing_w_mm: float
    housing_h_mm: float
    body_mm: float
    boot_mm: float
    cable_mm: float
    latch: str
    source: str
    ferrule_mm: float = 0.0
    ferrules: int = 1
    ferrule_pitch_mm: float = 0.0
    ferrule_w_mm: float = 0.0
    ferrule_h_mm: float = 0.0
    fiber_pitch_mm: float = 0.0
    row_pitch_mm: float = 0.0
    guide_pitch_mm: float = 0.0
    pin_mm: float = 0.0
    contacts: int = 0
    contact_pitch_mm: float = 0.0
    thread_mm: float = 0.0
    ferrule_layout: str = "stacked"  # two round ferrules: stacked or side-by-side
    standard: str = ""  # the interface standard, or the maker that defines the connector
    variants: tuple[tuple[str, str], ...] = ()  # compatible connectors drawn the same: (name, how)
    schematic: tuple[str, ...] = ()
    center: str = "pin"  # a coax plug's center contact: pin, or socket (reverse polarity)

    def ferrule_offsets(self) -> list[tuple[float, float]]:
        """Where each round ferrule's center sits on the mating face, x across and y down."""
        n = self.ferrules
        steps = [(k - (n - 1) / 2) * self.ferrule_pitch_mm for k in range(n)]
        if self.ferrule_layout == "side-by-side":
            return [(s, 0.0) for s in steps]
        return [(0.0, s) for s in steps]


def _read(table: str) -> dict[str, Plug]:
    out = {}
    for r in rows("plugs", table):
        r = dict(r)
        r["schematic"] = tuple(r.get("schematic", ()))
        r["variants"] = tuple(r.get("variants", {}).items())
        out[r["slug"]] = Plug(**r)
    return out


@cache
@read_only
def plugs() -> dict[str, Plug]:
    """The plugs in ``data/plugs.toml``, by slug."""
    return _read("plug")


@cache
@read_only
def rf_plugs() -> dict[str, Plug]:
    """The RF coaxial plugs in ``data/plugs.toml`` (N, SMA, RP-SMA, TNC, BNC, QMA, 4.3-10), by
    slug: drawn like F with ``plug_face`` and ``plug_side``, but not yet used by panels or
    assemblies, so kept out of ``plugs()``.

    >>> sorted(rf_plugs())[:3]
    ['4-3-10', 'bnc', 'n']
    >>> rf_plugs()["rp-sma"].center
    'socket'
    """
    return _read("rf_plug")


def plug(slug: str) -> Plug:
    """A plug's profile by its connector's slug.

    Parameters
    ----------
    slug
        A connector slug with a detailed plug, such as ``lc``.

    Returns
    -------
    Plug

    Raises
    ------
    ICTDesignError
        For a connector with no detailed plug.
    """
    try:
        return plugs().get(slug) or rf_plugs()[slug]
    except KeyError:
        raise ICTDesignError(f"No detailed plug for “{slug}”.") from None


def tone_for(cable_type: str, polish: str = "") -> str:
    """The TIA-568 housing color key for a NetBox cable type and a polish.

    Parameters
    ----------
    cable_type
        The NetBox cable type.
    polish
        The polish.

    Returns
    -------
    str
        The color key.
    """
    if cable_type.startswith("smf"):
        return "smf-apc" if polish == "apc" else "smf-upc"
    if cable_type in ("mmf-om3", "mmf-om4", "mmf-om5"):
        return cable_type
    if cable_type.startswith("mmf"):
        return "mmf"
    return "copper"


def fiber_positions(positions: int) -> list[int]:
    """Which of an MT ferrule's places carry fibers: all of them, except an MPO-8, which uses
    the outer four of each side of a twelve-fiber row (IEEE 802.3 parallel optics).

    Parameters
    ----------
    positions
        The ferrule's places.

    Returns
    -------
    list[int]
        The places that carry fibers.
    """
    return [1, 2, 3, 4, 9, 10, 11, 12] if positions == 8 else list(range(1, positions + 1))


def _row_layout(positions: int) -> tuple[int, int]:
    """Columns and rows of an MT ferrule's fiber places."""
    if positions == 8:
        return 12, 1
    if positions > 16:
        return (positions + 1) // 2, 2
    return positions, 1


def _angled(x: float, y: float, length: float, d: float, tilt: float) -> Polygon:
    """A ferrule from the side, from ``x`` back ``length``, ``d`` across on ``y``, its end
    face cut at ``tilt`` (the tangent of the polish angle): the top stands furthest out."""
    run = d * tilt
    return Polygon(((x, y - d / 2), (x + length, y - d / 2), (x + length, y + d / 2),
                    (x + run, y + d / 2)), style="ferrule")  # fmt: skip


@cache
def plug_side(slug: str, tone: str = "") -> Component:
    """A plug from the side, mating face at x = 0 pointing left (-x), the boot to the right,
    ending at x = body_mm + boot_mm where the drawing's cable joins it; its center line on
    y = 0. The cable is not part of the plug, so it can be drawn to any length or curve. With
    the ``smf-apc`` tone the ferrule's end face is cut at the APC angle, to scale."""
    p = plug(slug)
    h, body, boot = p.housing_h_mm, p.body_mm, p.boot_mm
    items: list = []
    # What stands out of the mating face. An APC end face is cut at its polish angle, to
    # scale, falling away toward the bottom of the drawing.
    tilt = math.tan(math.radians(polishes()["apc"].angle_deg)) if tone == "smf-apc" else 0.0
    if p.ferrule == "round":
        d = p.ferrule_mm
        # Seen from the side, ferrules side by side hide one another.
        for y in sorted({y for _, y in p.ferrule_offsets()}):
            if tilt:
                items.append(_angled(-2.2, y, 3.2, d, tilt))
            else:
                items.append(Rect(-2.2, y - d / 2, 3.2, d, rx=d * 0.2, style="ferrule"))
    elif p.ferrule == "mt":
        fh = p.ferrule_h_mm
        if tilt:
            items.append(_angled(-1.0, 0.0, 2.0, fh, tilt))
        else:
            items.append(Rect(-1.0, -fh / 2, 2.0, fh, style="ferrule"))
    elif p.ferrule == "pin":
        items.append(Rect(-3.0, -p.ferrule_mm / 2, 3.2, p.ferrule_mm, style="pin"))
    housing = f"housing-{tone or 'plain'}"
    clear = p.ferrule == "contacts"  # a modular plug is clear: its contacts show through
    shell = "clear" if clear else housing
    items.append(Rect(0, -h / 2, body, h, rx=min(0.6, h * 0.1), style=shell))
    if clear:
        # The gold contact blades in their slots along the top front, seen edge-on through the
        # clear body, and the four pairs running back from them to the cable.
        top = -h / 2
        blade_w, blade_h = body * 0.17, h * 0.42
        for k in range(p.contacts // 2):
            x = 0.7 + k * 0.22
            items.append(Rect(x, top + 0.35, blade_w, blade_h, rx=0.15, style="contact"))
        # The blade's insulation-displacement teeth, pressed down into the conductors.
        x, y = 0.7 + 3 * 0.22, top + 0.35 + blade_h
        for k in range(2):
            tx = x + blade_w * (0.2 + 0.45 * k)
            items.append(Polygon(((tx, y - 0.1), (tx + blade_w * 0.3, y - 0.1),
                                  (tx + blade_w * 0.15, y + 0.9)), style="contact"))  # fmt: skip
        for k in range(4):
            y = top + 0.35 + blade_h * (0.25 + 0.17 * k)
            items.append(Polyline(((0.7 + blade_w, y), (body * 0.55, y),
                                   (body, (k - 1.5) * h * 0.09)), style="pair"))  # fmt: skip
    if p.latch == "latch":  # LC, SN: a lever over the top, free at the back
        # A molded arm, about a millimeter thick, rising from the front of the housing to a
        # free end over the back; the catches stand on it part way, the thumb pad at the end.
        top, t = -h / 2, 1.0
        rise = min(1.9, h * 0.42)
        x0, x1 = body * 0.06, body * 0.88
        items.append(Polygon(((x0, top), (x0 + 1.2, top - t), (x1, top - rise - t),
                              (x1 + body * 0.08, top - rise - t), (x1 + body * 0.08, top - rise),
                              (x0 + 2.4, top)), style=housing))  # fmt: skip
        cx = x0 + (x1 - x0) * 0.32  # the catches that hold the plug in the adapter
        cy = top - t - rise * (cx - x0 - 1.2) / (x1 - x0 - 1.2)
        items.append(Polygon(((cx, cy + 0.1), (cx + 0.5, cy - 0.55), (cx + 1.3, cy - 0.55),
                              (cx + 1.5, cy + 0.1)), style=housing))  # fmt: skip
    elif p.latch == "tab":  # RJ45: the tab under the plug
        # A molded lever as wide as the plug, rooted at the front of the underside and
        # sloping back to a free end; the shoulders part way along hold it in the jack.
        bottom, t = h / 2, 1.2
        drop = h * 0.32
        x0, x1 = body * 0.04, body * 0.72
        items.append(Polygon(((x0, bottom), (x0 + 1.4, bottom + t), (x1, bottom + drop + t),
                              (x1 + body * 0.06, bottom + drop + t),
                              (x1 + body * 0.06, bottom + drop), (x0 + 2.8, bottom)),
                             style=shell))  # fmt: skip
        cx = x0 + (x1 - x0) * 0.3  # the shoulders that catch in the jack
        cy = bottom + t + drop * (cx - x0 - 1.4) / (x1 - x0 - 1.4)
        items.append(Polygon(((cx, cy - 0.1), (cx + 0.6, cy + 0.8), (cx + 1.8, cy + 0.8),
                              (cx + 2.1, cy - 0.1)), style=shell))  # fmt: skip
    elif p.latch == "key":  # MPO, MMC: the key on top of the inner housing
        items.append(Rect(body * 0.08, -h / 2 - 0.7, body * 0.35, 0.7, style="key"))
        # The pull-back coupling sleeve's grip: ridges across the rear of the housing.
        x0, x1 = body * 0.52, body * 0.92
        n = max(4, round((x1 - x0) / 1.1))
        for k in range(n):
            x = x0 + (x1 - x0) * k / (n - 1)
            items.append(Rect(x - 0.2, -h / 2 + 0.35, 0.4, h - 0.7, rx=0.15,
                              style=f"recess-{tone or 'plain'}"))  # fmt: skip
    elif p.latch == "grip":  # SC: the key on top, then the outer grip's ribs
        # The inner housing's key stands up through the grip's slot at the front, as the
        # mating face shows it; it sets the plug's orientation in the adapter.
        items.append(Rect(0.4, -h / 2 - 0.7, body * 0.36, 0.7, rx=0.15, style=housing))
        for k in range(4):
            x = body * (0.45 + 0.1 * k)
            items.append(Polyline(((x, -h / 2), (x, h / 2)), style="thread"))
    elif p.latch == "pull-tab":  # CS, MDC: a tab along the top, running back over the boot
        top = -h / 2
        x0, x1 = body * 0.25, body + boot * 0.55
        items.append(Polygon(((x0, top), (x0, top - 0.5), (x1, top - 0.9), (x1, top - 0.3)),
                             style=housing))  # fmt: skip
        items.append(Rect(x1 - 0.2, top - 1.8, 1.6, 1.8, rx=0.4, style=housing))  # the grip
    elif p.latch == "shutter":  # E2000: the grip's ribs, the latch lever and the shutter
        items.append(Rect(0.2, -h / 2 - 0.5, 1.2, 0.5, style="key"))  # the shutter's hinge
        x0, x1 = body * 0.3, body * 0.82
        items.append(Polygon(((x0, -h / 2), (x0 + 1.0, -h / 2 - 0.8), (x1, -h / 2 - 1.2),
                              (x1, -h / 2 - 0.5), (x0 + 2.0, -h / 2)), style=housing))  # fmt: skip
        for k in range(3):
            x = body * (0.6 + 0.1 * k)
            items.append(Polyline(((x, -h / 2), (x, h / 2)), style="thread"))
    elif p.latch in ("thread", "bayonet") and p.ferrule == "round":  # FC, ST: a coupling nut
        nut = body * 0.55
        items.append(Rect(0, -h / 2, nut, h, rx=0.4, style="nut"))
        if p.latch == "thread":  # knurled
            for k in range(1, 9):
                x = nut * k / 9
                items.append(Polyline(((x, -h / 2), (x, h / 2)), style="thread"))
        else:  # the bayonet's slot, turning back from the front of the nut
            items.append(Polyline(((0.4, -h * 0.12), (nut * 0.45, -h * 0.12),
                                   (nut * 0.62, h * 0.12)), style="latch"))  # fmt: skip
    elif p.latch in ("bayonet", "snap"):  # BNC, QMA: the coupling sleeve, ribbed to grip
        sleeve = body * 0.5
        items.append(Rect(0, -h / 2, sleeve, h, rx=0.4, style="nut"))
        for k in range(1, 6):
            x = sleeve * k / 6
            items.append(Polyline(((x, -h / 2), (x, h / 2)), style="thread"))
    elif p.latch == "thread":  # F: the hex nut and its thread
        t = p.thread_mm
        for k in range(6):
            x = 0.6 + k * 0.9
            items.append(Polyline(((x, -t / 2), (x + 0.45, t / 2)), style="thread"))
    # The boot tapers from the body to the cord: wide at the plug, narrowing to just over the
    # cable, however thick the cable is against the plug.
    c = p.cable_mm
    tail = c * 0.5 + 0.2
    head = min(max(h * 0.36, tail + 0.5), h * 0.48)
    items.append(Polygon(((body, -head), (body + boot, -tail),
                          (body + boot, tail), (body, head)), style="boot"))  # fmt: skip
    for k in range(1, 6):  # the boot's flexible rear part is ribbed
        x = body + boot * (0.4 + 0.11 * k)
        half = head + (tail - head) * (x - body) / boot
        items.append(Polyline(((x, -half), (x, half)), style="boot-rib"))
    return Component(f"plug-side-{slug}-{tone or 'plain'}", tuple(items), title=f"{p.name} plug")


@cache
@keywords("pins", "tone", "numbers")
def plug_face(slug: str, positions: int = 0, *, pins: str = "", tone: str = "",
              numbers: bool = True, lit: tuple[int, ...] = ()) -> Component:  # fmt: skip
    """A plug's mating face, centered, as a person sees it looking into the plug with the key
    up: the housing in its color with the opening shaded, white zirconia ferrules with the
    fiber's cladding and core, an MT ferrule's dark face with its fibers as light points
    (unused places as faint rings, 1 and the last numbered), steel guide pins or dark guide
    holes, the key on top, an RJ45's gold contacts in their slots with the tab underneath, or
    an F connector's hex nut, dielectric and center conductor. ``lit`` names the MT places that
    carry fibers where they are not the ones ``fiber_positions`` gives."""
    p = plug(slug)
    w, h = p.housing_w_mm, p.housing_h_mm
    housing, recess = f"housing-{tone or 'plain'}", f"recess-{tone or 'plain'}"
    items: list = []
    small = 0.45
    if p.ferrule == "round":
        d = p.ferrule_mm
        if p.latch in ("thread", "bayonet"):  # FC, ST: the round nut, the plug body inside
            items.append(Circle(0, 0, w / 2, style="nut"))
            if p.latch == "thread":
                items.append(Circle(0, 0, w / 2 * 0.86, style="thread-ring"))
            else:  # the bayonet's two lugs, either side
                for x in (-w / 2, w / 2):
                    items.append(Rect(x - 0.5, -0.6, 1.0, 1.2, rx=0.2, style="nut"))
            items.append(Circle(0, 0, w / 2 * 0.62, style=housing))
            items.append(Rect(-0.6, -w / 2 * 0.62 - 0.6, 1.2, 0.9, rx=0.15, style=housing))
        else:
            items.append(Rect(-w / 2, -h / 2, w, h, rx=min(0.9, w * 0.14), style=housing))
        if p.latch in ("grip", "shutter"):  # SC, MU, E2000: the inner housing in the grip
            inset = min(2.2, w * 0.24)
            iw, ih = w - inset, h - inset * 0.8
            items.append(Rect(-iw / 2, -ih / 2, iw, ih, rx=0.4, style=recess))
            items.append(Rect(-iw / 2 + 0.5, -ih / 2 + 0.5, iw - 1.0, ih - 1.0, rx=0.3,
                              style=housing))  # fmt: skip
            items.append(Rect(-1.0, -h / 2 - 0.5, 2.0, 0.5, style=housing))
            if p.latch == "shutter":  # the shutter, swung up and open, above the ferrule
                items.append(Rect(-iw / 2 + 0.7, -ih / 2 + 0.6, iw - 1.4, 0.7, rx=0.2,
                                  style="key"))  # fmt: skip
        elif p.latch == "pull-tab":  # CS, MDC: the pull tab seen end on, above the housing
            lw = min(w * 0.7, 3.0)
            items.append(Rect(-lw / 2, -h / 2 - 1.8, lw, 1.8, rx=0.4, style=housing))
        elif p.latch == "latch":  # LC, SN: the latch arm seen end on, above the housing
            lw = min(w * 0.55, 2.2)
            items.append(Rect(-lw / 2, -h / 2 - 1.1, lw, 1.1, rx=0.2, style=housing))
        for x, y in p.ferrule_offsets():
            items.append(Circle(x, y, d * 0.72, style=recess))  # the bore round the ferrule
            items.append(Circle(x, y, d / 2, style="ferrule"))
            items.append(Circle(x, y, d / 2 * 0.82, style="ferrule-face"))  # past the chamfer
            items.append(Circle(x, y, 0.0625, style="cladding"))  # 125 µm
            items.append(Circle(x, y, 0.02, style="core"))
    elif p.ferrule == "mt":
        fw, fh = p.ferrule_w_mm, p.ferrule_h_mm
        items.append(Rect(-w / 2, -h / 2, w, h, rx=min(0.8, h * 0.12), style=housing))
        ow, oh = min(fw + 2.4, w - 1.2), min(fh + 1.6, h - 1.0)
        items.append(Rect(-ow / 2, -oh / 2, ow, oh, rx=0.3, style=recess))
        items.append(Rect(-fw / 2, -fh / 2, fw, fh, rx=0.15, style="mt"))
        n = positions or 12
        cols, nrows = _row_layout(n)
        used = set(lit or fiber_positions(n))
        r = min(p.fiber_pitch_mm * 0.38, 0.0625)
        place = 0
        for row in range(nrows):
            y = (row - (nrows - 1) / 2) * p.row_pitch_mm
            for col in range(cols):
                place += 1
                x = (col - (cols - 1) / 2) * p.fiber_pitch_mm
                items.append(Circle(x, y, r, style="fiber" if place in used else "fiber-dark"))
        for x in (-p.guide_pitch_mm / 2, p.guide_pitch_mm / 2):
            if pins == "pinned":
                items.append(Circle(x, 0, p.pin_mm / 2, style="pin"))
                items.append(Circle(x - p.pin_mm * 0.12, -p.pin_mm * 0.12, p.pin_mm * 0.16,
                                    style="pin-shine"))  # fmt: skip
            else:
                items.append(Circle(x, 0, p.pin_mm / 2, style="hole"))
        items.append(Rect(-1.4, -h / 2 - 0.7, 2.8, 0.7, rx=0.15, style=housing))  # key up
        if numbers:
            ty = -fh / 2 - 0.2
            x1 = -(cols - 1) / 2 * p.fiber_pitch_mm
            items.append(Text(x1, ty, "1", small, style="part-label-light"))
            items.append(Text(-x1, ty, str(cols), small, style="part-label-light"))
    elif p.ferrule == "contacts":
        # The clear plug: slots across the top, each holding a gold blade, the tab below.
        items.append(Rect(-w / 2, -h / 2, w, h, rx=0.6, style="clear"))
        pitch = p.contact_pitch_mm
        sw, cw = pitch * 0.8, pitch * 0.32
        for k in range(p.contacts):
            x = (k - (p.contacts - 1) / 2) * pitch
            items.append(Rect(x - sw / 2, -h / 2 + 0.25, sw, h * 0.36, rx=0.1, style="slot"))
            items.append(Rect(x - cw / 2, -h / 2 + 0.35, cw, h * 0.3, style="contact"))
        items.append(Rect(-w / 2 + 0.6, h * 0.05, w - 1.2, h * 0.3, rx=0.4, style="slot"))
        items.append(Rect(-w * 0.22, h / 2, w * 0.44, 1.0, rx=0.2, style="clear"))  # the tab
        if numbers:
            x1 = -(p.contacts - 1) / 2 * pitch
            items.append(Text(x1, -h / 2 + 0.6 + h * 0.36 + small, "1", small,
                              style="part-label"))  # fmt: skip
    elif p.ferrule == "pin":
        # F: the hex nut (flats top and bottom), its thread, the dielectric and the center pin.
        a = w / 3**0.5  # side of the hexagon, from the width across flats
        hexagon = tuple(
            (a * c, a * s)
            for c, s in (
                (1, 0),
                (0.5, 0.866),
                (-0.5, 0.866),
                (-1, 0),
                (-0.5, -0.866),
                (0.5, -0.866),
            )
        )
        if p.latch == "thread":
            items.append(Polygon(hexagon, style="nut"))
        else:  # BNC, QMA: a round coupling sleeve, a bayonet's two lugs either side
            items.append(Circle(0, 0, w / 2, style="nut"))
            if p.latch == "bayonet":
                for sx in (-1, 1):
                    items.append(Rect(sx * w / 2 - 0.9, -0.9, 1.8, 1.8, rx=0.3, style="nut"))
        items.append(Circle(0, 0, p.thread_mm / 2, style="thread-ring"))
        items.append(Circle(0, 0, p.thread_mm / 2 * 0.72, style="dielectric"))
        items.append(Circle(0, 0, p.ferrule_mm / 2, style="conductor"))
        if p.center == "socket":  # reverse polarity: a hollow contact
            items.append(Circle(0, 0, p.ferrule_mm / 4, style="dielectric"))
    name = f"plug-face-{slug}-{positions}-{pins or 'none'}-{tone or 'plain'}-{int(numbers)}"
    if lit:
        name += f"-lit{'.'.join(map(str, lit))}"
    return Component(name, tuple(items), title=f"{p.name} plug face")


@dataclass(frozen=True, slots=True)
class Polish:
    """A ferrule end-face polish: its ``angle_deg`` from square, the TIA-568 ``tone`` its
    plugs take, and which mated return loss of ``data/joins.toml`` applies (``mm``, ``upc``
    or ``apc``)."""

    slug: str
    name: str
    title: str
    angle_deg: float
    tone: str
    return_loss: str
    source: str


@cache
@read_only
def polishes() -> dict[str, Polish]:
    """The end-face polishes in ``data/plugs.toml``, by slug.

    >>> [(p.name, p.angle_deg) for p in polishes().values()]
    [('PC', 0), ('UPC', 0), ('APC', 8)]
    """
    return {r["slug"]: Polish(**r) for r in rows("plugs", "polish")}


@cache
@keywords("ferrule_mm")
def polish_profile(slug: str, length_mm: float = 4.5, *, ferrule_mm: float = 2.5) -> Component:
    """A ferrule's tip in profile, end face at x = 0 to the left, the fiber along y = 0: square
    with a dome for PC and UPC (UPC's drawn rounder, as it is polished finer), tilted by the
    polish's angle for APC. The dome is exaggerated to show; the angle is to scale."""
    po = pick(polishes(), slug, "polish")
    r = ferrule_mm / 2
    tilt = math.tan(math.radians(po.angle_deg))
    dome = {"pc": 0.25, "upc": 0.5}.get(slug, 0.2)
    n = 16
    face = []
    for k in range(n + 1):  # the end face from top to bottom: a dome on a tilted line
        y = -r + 2 * r * k / n
        bulge = dome * (1 - (y / r) ** 2)
        face.append((y * tilt - bulge, y))
    outline = ((length_mm, -r), *face, (length_mm, r))
    items: list = [
        Polygon(outline, style="ferrule"),
        Polyline(((face[n // 2][0], 0.0), (length_mm, 0.0)), style="fiber-line"),
    ]
    if po.angle_deg:
        items.append(Polyline(((0.0, -r * 1.25), (0.0, r * 1.25)), style="guide"))
    return Component(f"polish-profile-{slug}", tuple(items), title=f"{po.name} end face")


def catalog() -> object:
    """Every plug from the side and from its face, with its tone, for review."""
    from ..draw import Drawing, Use, scale, translate

    rows_ = list(plugs().values())
    pitch = 36.0
    d = Drawing(view=(-8, -14, 220, pitch * len(rows_) + 4), units="mm", stroke=0.2, font=3,
                title="Detailed plugs", styles=dict(PART_STYLES),
                desc="Side views at 1:1 and faces enlarged as marked. Plug bodies are "
                "schematic; ferrules, pitches and contacts follow the cited sources.")  # fmt: skip
    for k, p in enumerate(rows_):
        y = k * pitch + 8
        copper = p.ferrule in ("contacts", "pin")
        mag = min(3.0, (pitch - 8) / max(p.housing_w_mm, p.housing_h_mm + 1.6))
        multi = 12 if p.ferrule == "mt" else 0
        d.add(Text(-6, y - 12, f"{p.name} ({p.slug})", 3, anchor="start", style="part-label"))
        d.add(Use(plug_side(p.slug, "copper" if copper else "smf-upc"), translate(8, y)))
        tone = "copper" if copper else "smf-upc"
        d.add(
            Use(
                plug_face(p.slug, multi, pins="unpinned", tone=tone), translate(120, y) @ scale(mag)
            )
        )
        d.add(Text(120, y + pitch / 2 - 1, f"face view, {mag:.3g}× zoom", 2.4, style="part-label"))
        if p.ferrule == "mt":
            d.add(Use(plug_face(p.slug, 8, pins="pinned", tone="smf-apc", numbers=False),
                      translate(180, y) @ scale(mag)))  # fmt: skip
            d.add(Text(180, y + pitch / 2 - 1, "8 fibers, pinned, APC", 2.4,
                       style="part-label"))  # fmt: skip
    return d


__all__ = [
    "PART_STYLES", "TONES", "TONE_LABELS", "TONE_SOURCE", "Plug", "Polish", "catalog",
    "fiber_positions", "plug", "plug_face", "plug_side", "plugs", "polish_profile", "polishes",
    "tone_for",
]  # fmt: skip
