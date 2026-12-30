"""Parts that join cable assemblies in a channel: adapters (couplers), cassettes, splitters,
fusion and mechanical splices, and copper jacks (an 8P8C socket on solid cable punched down at
the back), from ``data/joins.toml``, each drawn from the side as an engine
component for ``cabling.channels``.

A part's side view starts at its A face (x = 0) and ends at its B face (x = ``length_mm``),
with one row per port at the heights a drawing gives it, so plugs drawn with
``parts.plugs.plug_side`` meet it at ``depth_mm`` inside each face. Adapters take the TIA-568
connector colors like the plugs; cassettes and splitters show their internal fibers fanning
from the rear ports to the front.

>>> j = join("cassette-mpo12-lc12")
>>> j.kind, j.a, j.b, j.a_ports, j.b_ports, j.connections
('cassette', 'mpo', 'lc', 1, 12, 2)
>>> join("plc-splitter-1x8").loss_db
10.7
"""

import math
from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from .._frozen import read_only
from ..data import rows
from ..draw import Circle, Component, Polyline, Rect, Style, Text, Use, translate
from ..draw.route import s_curve
from ..errors import ICTDesignError
from .plugs import TONES, Plug, _row_layout, _shade, fiber_positions, plug, tone_for

KINDS = ("adapter", "cassette", "splitter", "fusion-splice", "mechanical-splice", "jack")
SPLICES = ("fusion-splice", "mechanical-splice")

JOIN_STYLES = {
    **{f"adapter-{k or 'plain'}": Style(fill=_shade(v, 0.86), stroke="#2b2a27", width=0.15)
       for k, v in TONES.items()},
    "flange": Style(fill="#77766e", stroke="#2b2a27", width=0.12),
    "module": Style(fill="#3a3936", stroke="#1d1c1a", width=0.2),
    "module-light": Style(fill="#d9d8d2", stroke="#55534d", width=0.2),
    "inner-fiber": Style(stroke="#b9b8b0", width=0.25),
    "sleeve": Style(fill="#e3ebee", stroke="#7d8a8d", width=0.15),
    "rod": Style(stroke="#8f8e84", width=0.6),
    "clamp": Style(fill="#c9c8c2", stroke="#55534d", width=0.15),
    "idc": Style(fill="#f1f0ea", stroke="#55534d", width=0.15),
    "module-open": Style(fill="#e9e7e0", stroke="#55534d", width=0.3),
    "opening": Style(fill="#1d1c1a", stroke="#0e0e0d", width=0.1),
    "opening-sleeve": Style(fill="#f6f4ec", stroke="#8f8e84", width=0.08),
    "opening-bore": Style(fill="#34332f"),
    "opening-ferrule": Style(fill="#5f5e58", stroke="#c9c8c2", width=0.1),
    "opening-fiber": Style(fill="#eef4f8"),
    "chip": Style(fill="#8fa9b8", stroke="#2b2a27", width=0.2),
    "fiber-case": Style(stroke="#55534d", width=0.85),
    **{f"fiber-{r['position']}": Style(stroke=r["hex"], width=0.55)
       for r in rows("fiber_colors", "color")},
    "port-number": Style(color="#2b2a27"),
    "port-number-light": Style(color="#f1f0ea"),
}  # fmt: skip

_OPENING_CLEARANCE_MM = 0.3  # an adapter's opening is this much larger than its plug
_DUPLEX_PITCH_MM = 6.25  # between the two ferrules of a duplex LC adapter (IEC 61754-20)
WALL_MM = 1.2  # an adapter's wall round its opening, schematic
_FACE_COLUMNS = 8  # adapters side by side on a module's face before a new row, schematic


@dataclass(frozen=True, slots=True)
class Join:
    """A part that joins two things, from ``data/joins.toml``: an adapter, a splice, a jack or a
    converter, with what each side takes, its size, port and position counts, and its source."""

    slug: str
    name: str
    kind: str
    a: str  # a connectors.toml slug, "fiber" at a splice, or "wire" at a jack's back
    b: str
    length_mm: float
    height_mm: float
    source: str
    depth_mm: float = 0.0  # a splice has no face to enter
    a_ports: int = 1
    b_ports: int = 1
    a_positions: int = 0
    connections: int = 0
    splices: int = 0
    loss_db: float = 0.0
    keying: str = ""
    transition: str = ""
    schematic: tuple[str, ...] = ()
    category: str = ""  # a copper part's category, a copper_cables slug
    # The least return loss of each mated pair, by "mm", "upc" or "apc", and the part's own
    # (a splitter body, a fusion splice); None where none is known (0 dB would be total
    # reflection, not an unknown).
    mated_return_loss_db: tuple[tuple[str, float], ...] = ()
    return_loss_db: float | None = None
    return_loss_source: str = ""
    # The polish of its ports where the part comes with one ("apc" for a PON splitter), and
    # why; "" where it follows the fiber ordered.
    polish: str = ""
    polish_source: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ICTDesignError(f"{self.slug}: a join is one of {', '.join(KINDS)}.")
        if self.a_ports < 1 or self.b_ports < 1:
            raise ICTDesignError(f"{self.slug}: a join has at least one port on each side.")

    @property
    def splice(self) -> bool:
        return self.kind in SPLICES

    @property
    def tone(self) -> str:
        """The TIA-568 color key of its adapters where it comes with a polish, else ""."""
        return tone_for("smf", self.polish) if self.polish else ""

    def mated_return_loss(self, multimode: bool, polish: str = "upc") -> float | None:
        """The least return loss of one of the part's mated pairs, dB: multimode, or single-mode
        by ``polish`` (``pc`` counts as ``upc``); None when the part gives none."""
        key = "mm" if multimode else ("apc" if polish == "apc" else "upc")
        return dict(self.mated_return_loss_db).get(key)


@cache
@read_only
def joins() -> dict[str, Join]:
    """The parts in ``data/joins.toml``, by slug."""
    out = {}
    for r in rows("joins", "join"):
        r = dict(r)
        r["schematic"] = tuple(r.get("schematic", ()))
        r["mated_return_loss_db"] = tuple(r.get("mated_return_loss_db", {}).items())
        out[r["slug"]] = Join(**r)
    return out


def join(slug: str) -> Join:
    """A join part by its slug.

    Parameters
    ----------
    slug
        Its slug in ``data/joins.toml``.

    Returns
    -------
    Join

    Raises
    ------
    ICTDesignError
        For a slug the table doesn't have.
    """
    try:
        return joins()[slug]
    except KeyError:
        raise ICTDesignError(f"No join part “{slug}”.") from None


def _opening(p: Plug, x: float, cy: float, w: float, h: float, positions: int,
             pins: bool) -> list:  # fmt: skip
    """An empty opening ``w`` by ``h`` for a plug, its middle at ``x``, ``cy`` and the slot for
    its key or latch over it, with what the plug meets inside."""
    slot_w, slot_h = _slot_size(p)
    items: list = [Rect(x - slot_w / 2, cy - h / 2 - slot_h, slot_w, slot_h + 0.4, rx=0.2,
                        style="opening"),
                   Rect(x - w / 2, cy - h / 2, w, h, rx=0.4, style="opening")]  # fmt: skip
    if p.ferrule == "round":
        return [*items, Circle(x, cy, p.ferrule_mm * 0.82, style="opening-sleeve"),
                Circle(x, cy, p.ferrule_mm / 2, style="opening-bore")]  # fmt: skip
    fw, fh = p.ferrule_w_mm, p.ferrule_h_mm
    items.append(Rect(x - fw / 2, cy - fh / 2, fw, fh, rx=0.2, style="opening-ferrule"))
    n = positions or 12
    cols, lines = _row_layout(n)
    for k in fiber_positions(n):
        row, col = divmod(k - 1, cols)
        items.append(Circle(x + (col - (cols - 1) / 2) * p.fiber_pitch_mm,
                            cy + (row - (lines - 1) / 2) * p.row_pitch_mm,
                            p.fiber_pitch_mm * 0.38, style="opening-fiber"))  # fmt: skip
    for gx in (-p.guide_pitch_mm / 2, p.guide_pitch_mm / 2):
        items.append(Circle(x + gx, cy, p.pin_mm / 2,
                            style="opening-sleeve" if pins else "opening"))  # fmt: skip
    return items


def _slot_size(p: Plug) -> tuple[float, float]:
    return {"latch": (2.4, 1.3), "key": (3.0, 0.9)}.get(p.latch, (2.2, 0.7))


@cache
@keywords("duplex", "positions", "room_mm")
def module_opening(slug: str, *, positions: int = 0, duplex: bool = False,
                   room_mm: tuple[float, float] = (math.inf, math.inf)) -> Component:  # fmt: skip
    """The empty optical port of a pluggable module, looking in, with its key up and its fibers
    centered: the opening a plug enters, with the ceramic sleeve of each fiber for a round
    ferrule, or the ferrule and its two alignment pins for an MPO.

    Parameters
    ----------
    slug
        The connector, such as ``lc`` or ``mpo``.
    positions
        The ferrule's fiber places, for an MPO.
    duplex
        Two openings side by side, for a transmit and a receive fiber.
    room_mm
        The width and height there is for it on the module. The sizes of plug housings are
        schematic, so an opening that would be larger is drawn smaller.

    Returns
    -------
    Component
        The opening, in mm.
    """
    p = plug(slug)
    if p.ferrule not in ("round", "mt"):
        raise ICTDesignError(f"No module opening for “{slug}”: it is drawn for fiber connectors.")
    slot_h = _slot_size(p)[1]
    h = min(p.housing_h_mm + _OPENING_CLEARANCE_MM, room_mm[1] - 2 * slot_h)
    pitch = max(_DUPLEX_PITCH_MM, p.housing_w_mm + 1.0) if duplex else 0.0
    w = min(p.housing_w_mm + _OPENING_CLEARANCE_MM, room_mm[0] - pitch)
    items = [i for x in ((-pitch / 2, pitch / 2) if duplex else (0.0,))
             for i in _opening(p, x, 0.0, w, h, positions, True)]  # fmt: skip
    size = f"{w:.4g}x{h:.4g}".replace(".", "-")
    return Component(f"module-opening-{slug}-{positions}-{int(duplex)}-{size}", tuple(items),
                     title=f"{p.name}{' duplex' if duplex else ''} port, looking in")  # fmt: skip


@cache
@keywords("positions", "tone")
def adapter_face(slug: str, *, positions: int = 0, tone: str = "") -> Component:
    """An empty adapter as a person sees it looking into it, centered, with its key up: its
    body in the TIA-568 color of ``tone`` and the opening a plug enters. An LC adapter is
    duplex, two square openings each with the slot for its latch; an SC opening has its key
    slot; both show the ceramic sleeve that lines the ferrules up. An MPO opening is wide, with
    the key slot over it and the far plug's ferrule at its back.

    Parameters
    ----------
    slug
        The connector: ``lc``, ``sc`` or ``mpo``, or another plug of the same ferrule.
    positions
        The ferrule's fiber places, for an MPO.
    tone
        The housing color key (``parts.plugs.tone_for``); gray when not given.

    Returns
    -------
    Component
        The adapter's face, in mm.
    """
    p = plug(slug)
    if p.ferrule not in ("round", "mt"):
        raise ICTDesignError(f"No adapter face for “{slug}”: it is drawn for fiber connectors.")
    w, h = p.housing_w_mm + _OPENING_CLEARANCE_MM, p.housing_h_mm + _OPENING_CLEARANCE_MM
    centers = (-_DUPLEX_PITCH_MM / 2, _DUPLEX_PITCH_MM / 2) if slug == "lc" else (0.0,)
    slot_h = _slot_size(p)[1]
    body_w = (centers[-1] - centers[0]) + w + 2 * WALL_MM
    body_h = h + 2 * WALL_MM + slot_h
    items: list = [Rect(-body_w / 2, -body_h / 2, body_w, body_h, rx=0.8,
                        style=f"adapter-{tone or 'plain'}")]  # fmt: skip
    cy = slot_h / 2  # the opening sits lower, its slot over it
    for x in centers:
        items += _opening(p, x, cy, w, h, positions, False)
    return Component(f"adapter-face-{slug}-{positions}-{tone or 'plain'}", tuple(items),
                     title=f"{p.name} adapter, looking in")  # fmt: skip


def _bounds(c: Component) -> tuple[float, float]:
    body = c.items[0]  # adapter_face draws its body first
    return body.w, body.h


def _adapters_on(j: Join, side: str) -> int:
    """How many adapters a cassette's or splitter's ``a`` or ``b`` side has: one for each
    duplex LC, one for each port of any other connector."""
    ports, slug = (j.a_ports, j.a) if side == "a" else (j.b_ports, j.b)
    return -(-ports // 2) if slug == "lc" else ports


@cache
@keywords("tone")
def join_face(slug: str, side: str = "b", *, tone: str = "") -> Component:
    """One end of a cassette or splitter as a person facing it sees it, centered: the plate
    with an open adapter for each port (``adapter_face``), numbered. Both ends of a part have
    the same plate. The table gives no places for the ports, so they are drawn in rows of up
    to eight adapters.

    Parameters
    ----------
    slug
        The cassette or splitter.
    side
        ``a``, the rear of a cassette or the input of a splitter, or ``b``, its front or
        outputs.
    tone
        The adapters' color key; by default from the part's own polish, else gray.

    Returns
    -------
    Component
        The face, in mm.

    Raises
    ------
    ICTDesignError
        For a part that is not a cassette or a splitter, or a side other than ``a`` or ``b``.
    """
    j = join(slug)
    if j.kind not in ("cassette", "splitter"):
        raise ICTDesignError(f"{j.name} has no face of ports: draw it with join_side.")
    if side not in ("a", "b"):
        raise ICTDesignError(f"A join has sides a and b, not “{side}”.")
    tone = tone or j.tone
    faces = {s: adapter_face(c, positions=j.a_positions if c == "mpo" else 0, tone=tone)
             for s, c in (("a", j.a), ("b", j.b))}  # fmt: skip
    pitch_x = max(_bounds(f)[0] for f in faces.values()) + 1.6
    pitch_y = max(_bounds(f)[1] for f in faces.values()) + 4.0  # room for a number under each
    most = max(_adapters_on(j, "a"), _adapters_on(j, "b"))
    cols = min(most, _FACE_COLUMNS)
    w, h = cols * pitch_x + 5.0, -(-most // cols) * pitch_y + 2.0
    cassette = j.kind == "cassette"
    items: list = [Rect(-w / 2, -h / 2, w, h, rx=1.2,
                        style="module" if cassette else "module-light")]  # fmt: skip
    face, n = faces[side], _adapters_on(j, side)
    each = (j.a if side == "a" else j.b) == "lc"
    used = min(n, cols)
    lines = -(-n // used)
    ink = "port-number-light" if cassette else "port-number"
    for k in range(n):
        row, col = divmod(k, used)
        x = (col - (used - 1) / 2) * pitch_x
        y = (row - (lines - 1) / 2) * pitch_y - 1.2
        items.append(Use(face, translate(x, y)))
        under = y + _bounds(face)[1] / 2 + 1.5
        numbers = ((2 * k + 1, -_DUPLEX_PITCH_MM / 2), (2 * k + 2, _DUPLEX_PITCH_MM / 2))
        for number, dx in numbers if each else ((k + 1, 0.0),):
            items.append(Text(x + dx, under, str(number), 2.0, style=ink))
    return Component(f"join-face-{slug}-{side}-{tone or 'plain'}", tuple(items),
                     title=f"{j.name}, side {side.upper()}")  # fmt: skip


def _side_ports(j: Join, side: str, ys: tuple[float, ...], tone: str) -> list:
    """The adapters on one side of an open part, cut through so each opening shows: a duplex LC
    body holds two, and an opening is as high as its connector's."""
    conn = j.a if side == "a" else j.b
    p = plug(conn)
    out_x, way = (0.0, 1) if side == "a" else (j.length_mm, -1)
    deep, over = j.depth_mm, 1.5

    def rect(depth0: float, depth1: float, top: float, height: float, style: str, rx=0.3):
        x0, x1 = sorted((out_x + way * depth0, out_x + way * depth1))
        return Rect(x0, top, x1 - x0, height, rx=rx, style=style)

    step = 2 if conn == "lc" and len(ys) % 2 == 0 else 1
    hole = p.housing_h_mm + _OPENING_CLEARANCE_MM
    out: list = []
    for k in range(0, len(ys), step):
        group = ys[k : k + step]
        top, bottom = group[0] - hole / 2 - WALL_MM, group[-1] + hole / 2 + WALL_MM
        out.append(rect(-over, deep + 2.0, top, bottom - top, f"adapter-{tone or 'plain'}", 0.6))
        out.append(rect(1.2, 2.4, top - 0.8, bottom - top + 1.6, "flange", 0.2))
        for y in group:
            out.append(rect(-over, deep, y - hole / 2, hole, "opening"))
            if p.ferrule == "round":
                d = p.ferrule_mm
                out.append(rect(deep * 0.35, deep + 2.0, y - d * 0.8, d * 1.6, "opening-sleeve"))
                out.append(rect(deep * 0.35, deep * 0.8, y - d / 2, d, "opening-bore", 0.1))
            else:
                out.append(rect(deep * 0.6, deep + 2.0, y - p.ferrule_h_mm / 2, p.ferrule_h_mm,
                                "opening-ferrule"))  # fmt: skip
    return out


@cache
@keywords("fibers", "tone")
def join_open(slug: str, a_rows: tuple[float, ...], b_rows: tuple[float, ...], *,
              fibers: tuple[int, ...] = (), tone: str = "") -> Component:  # fmt: skip
    """A cassette or splitter from the side with its cover off, in the frame of ``join_side``:
    each port's opening at its connector's size, duplex LC ports in one body, and the fibers
    inside. A cassette's fibers take their TIA-598 colors; a splitter's leave its chip.

    Parameters
    ----------
    slug
        The cassette or splitter.
    a_rows
        The height of each port on side A.
    b_rows
        The height of each port on side B.
    fibers
        For a cassette, the array position each side B port is wired to, from 1; in order when
        not given.
    tone
        The adapters' color key; by default from the part's own polish, else gray.

    Returns
    -------
    Component
        The part, its A face at x = 0.
    """
    j = join(slug)
    if j.kind not in ("cassette", "splitter"):
        raise ICTDesignError(f"{j.name} has no cover to take off: draw it with join_side.")
    tone = tone or j.tone
    ys, L = a_rows + b_rows, j.length_mm
    top, bottom = min(ys) - j.height_mm / 2 - 3, max(ys) + j.height_mm / 2 + 3
    items: list = [Rect(0, top, L, bottom - top, rx=1.0, style="module-open")]
    x0, x1 = j.depth_mm + 2.0, L - j.depth_mm - 2.0
    n = len(b_rows)

    def fiber(points: tuple, style: str) -> None:
        items.append(Polyline(points, style="fiber-case"))
        items.append(Polyline(points, style=style))

    if j.kind == "cassette":
        order = fibers or tuple(range(1, n + 1))
        per = -(-n // len(a_rows))
        for k, (y, at) in enumerate(zip(b_rows, order, strict=True)):
            ya = a_rows[k // per] + ((at - 1) % per - (per - 1) / 2) * 0.3
            fiber(tuple(s_curve((x0, ya), (x1, y), steps=20)), f"fiber-{(at - 1) % 12 + 1}")
    else:  # the input runs to the chip, the outputs fan from it
        ya = sum(a_rows) / len(a_rows)
        chip, long = x0 + (x1 - x0) * 0.22, 14.0
        high = min(max(4.0, n * 0.35), 12.0)
        for y in a_rows:
            fiber(tuple(s_curve((x0, y), (chip, ya), steps=8)), "fiber-9")
        for k, y in enumerate(b_rows):
            leaves = ya + ((k + 0.5) / n - 0.5) * (high - 1.0)
            fiber(tuple(s_curve((chip + long, leaves), (x1, y), steps=20)), "fiber-9")
        items.append(Rect(chip, ya - high / 2, long, high, rx=0.5, style="chip"))
    items += _side_ports(j, "a", a_rows, tone) + _side_ports(j, "b", b_rows, tone)
    return Component(f"join-open-{slug}-{tone or 'plain'}-"
                     f"{hash((a_rows, b_rows, fibers)) & 0xFFFFFF:06x}",
                     tuple(items), title=f"{j.name}, cover off")  # fmt: skip


@cache
@keywords("tone")
def join_side(slug: str, a_rows: tuple[float, ...], b_rows: tuple[float, ...],
              *, tone: str = "") -> Component:  # fmt: skip
    """A join from the side, A face at x = 0 and B face at ``length_mm``, with a port at each
    height in ``a_rows`` and ``b_rows`` (one row each for an adapter or a splice)."""
    j = join(slug)
    L, h = j.length_mm, j.height_mm
    items: list = []
    adapter = f"adapter-{tone or 'plain'}"
    if j.kind == "adapter":
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L, h, rx=0.6, style=adapter))
            items.append(Rect(L / 2 - 0.9, y - h / 2 - 1.6, 1.8, h + 3.2, style="flange"))
    elif j.kind in ("cassette", "splitter"):
        ys = a_rows + b_rows
        top, bottom = min(ys) - h / 2 - 3, max(ys) + h / 2 + 3
        box = "module" if j.kind == "cassette" else "module-light"
        items.append(Rect(0, top, L, bottom - top, rx=1.0, style=box))
        port = 7.0
        for ya in a_rows:  # the fibers inside, fanning from the rear ports to the front
            for yb in b_rows:
                items.append(Polyline(tuple(s_curve((port, ya), (L - port, yb), steps=16)),
                                      style="inner-fiber"))  # fmt: skip
        for y in a_rows:
            items.append(Rect(-1.0, y - h / 2, port + 1.0, h, rx=0.4, style=adapter))
        for y in b_rows:
            items.append(Rect(L - port, y - h / 2, port + 1.0, h, rx=0.4, style=adapter))
    elif j.kind == "fusion-splice":
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L, h, rx=h / 2, style="sleeve"))
            items.append(Polyline(((2.0, y - h * 0.22), (L - 2.0, y - h * 0.22)), style="rod"))
    elif j.kind == "jack":  # the socket at A, the punch-down block behind it
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L * 0.6, h, rx=0.6, style=adapter))
            items.append(Rect(L * 0.6, y - h / 2 + 1.0, L * 0.4, h - 2.0, rx=0.4, style="idc"))
            items.append(Rect(L * 0.5 - 0.9, y - h / 2 - 1.6, 1.8, h + 3.2, style="flange"))
    elif j.kind == "mechanical-splice":
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L, h, rx=0.6, style="clamp"))
            items.append(Rect(L * 0.3, y - h / 2 - 1.0, L * 0.4, 1.0, rx=0.3, style="flange"))
    return Component(f"join-{slug}-{tone or 'plain'}-{hash((a_rows, b_rows)) & 0xFFFFFF:06x}",
                     tuple(items), title=j.name)  # fmt: skip


__all__ = [
    "JOIN_STYLES", "KINDS", "SPLICES", "Join", "adapter_face", "join", "join_face", "join_open",
    "join_side", "module_opening", "joins",
]  # fmt: skip
