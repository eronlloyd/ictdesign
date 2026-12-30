"""A/V symbols and the signal flow diagram drawn from an ``av.signal`` graph.

Each A/V device is a box with its type in a tab at its left (``SRC`` for a source, ``SW`` for
a switcher, ``DSP``, ``AMP``, ``SPK``, ``MIC``, ``CAM``, ``CODEC`` ...), so a diagram reads the
same whatever the device is called, and the legend lists the types used. ``symbol`` gives the
class for an ``av.signal.Device`` kind.

``from_av_signal`` lays a ``SignalGraph`` out from its sources at the left to the devices at
the end of each chain at the right, one column per step along the chain, and routes each link
across and up or down between the boxes. A link is drawn by its signal (video in blue, HDBaseT
in violet, audio in red, USB green, Ethernet black, control gray; the lower level of a pair
dashed) and labeled with its cable number and length. Problems ``av.signal.check`` finds are
numbered in red where they are and listed below:

>>> from ictdesign.av.signal import Device, Link, Port, SignalGraph
>>> g = SignalGraph((
...     Device("LT-1", "source", (Port("HDMI", "hdmi", "out"),)),
...     Device("SW-1", "switcher", (Port("IN 1", "hdmi", "in"), Port("OUT", "hdmi", "out"))),
...     Device("DISP-1", "display", (Port("HDMI 1", "hdmi", "in"),)),
... ), (Link("LT-1", "HDMI", "SW-1", "IN 1", "hdmi-passive", 3),
...     Link("SW-1", "OUT", "DISP-1", "HDMI 1", "hdmi-passive", 12)))
>>> d = from_av_signal(g)
>>> [type(e).__name__ for e in d.elements][:3]
['Source', 'Switcher', 'Display']
>>> d.title
'Signal flow'
>>> flags = [e.text for e in d.elements if type(e).__name__ == "Label"]
>>> flags[0], flags[1][:40]
('(1)', '1. C-002 SW-1 OUT to DISP-1 HDMI 1: 12 m')
"""

from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from ..av.signal import SignalGraph, check
from ..draw.shapes import Polyline, Rect, Text
from .elements import Box, Context, Element, Element2Term, Point, _r
from .schematic import Schematic
from .telecom import Route

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..av.problems import Problem


__all__ = [
    "SIGNALS",
    "SYMBOLS",
    "AVDevice",
    "Amplifier",
    "Camera",
    "Codec",
    "ControlProcessor",
    "Decoder",
    "Display",
    "Dsp",
    "Encoder",
    "Microphone",
    "NetworkSwitch",
    "Receiver",
    "RoomScheduler",
    "SignalLink",
    "SignalRoute",
    "Source",
    "Speaker",
    "Switcher",
    "TouchPanel",
    "Transmitter",
    "av_riser",
    "from_av_signal",
    "symbol",
]

_TAB_MM = 9.0  # the type tab at a device's left

#: Each signal's line: (color, dashed, name for the legend).
SIGNALS: dict[str, tuple[str, bool, str]] = {
    "hdmi": ("#1b64be", False, "HDMI video"),
    "displayport": ("#1b64be", True, "DisplayPort video"),
    "sdi": ("#0f8fa8", False, "SDI video"),
    "hdbaset": ("#6a3fb5", False, "HDBaseT"),
    "line-audio": ("#c0392b", False, "Line-level audio"),
    "mic-audio": ("#c0392b", True, "Microphone-level audio"),
    "speaker": ("#8e2b1f", False, "Loudspeaker line"),
    "usb": ("#2e8b57", False, "USB"),
    "ethernet": ("#0b0b0b", False, "Ethernet, AV over IP"),
    "rs232": ("#7a7a7a", True, "RS-232 control"),
}


def _signal_shapes(points, signal: str) -> list:
    color, dashed, _ = SIGNALS.get(signal, ("#0b0b0b", False, ""))
    pts = tuple((float(x), float(y)) for x, y in points)
    return [Polyline(pts, stroke=color, width=0.35, dash=dashed or None, style="wire")]


class AVDevice(Box):
    """An A/V device: a box with its type's ``badge`` in a tab at its left and its name
    beside it."""

    kind = "av-device"
    badge = "AV"
    legend_text = ""
    default_layer = "equipment"

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        return (_r(w + _TAB_MM) if self.w_mm is None else w), h

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        h = self.size(ctx)[1]
        shapes.append(Rect(0, 0, _TAB_MM, h, fill="#e8e8e8", style="box"))
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        items = [Text(_r(t.x + _TAB_MM / 2), t.y, t.text, t.size, layer=t.layer, style=t.style)
                 for t in super().text_items(ctx, anchors)]  # fmt: skip
        x0, cy = anchors["west"]
        items.append(Text(_r(x0 + _TAB_MM / 2), _r(cy), self.badge, _r(ctx.font_mm * 0.7),
                          layer=self._label_layer(), style="text"))  # fmt: skip
        return items

    def legend(self) -> tuple[str, Element] | None:
        return (self.legend_text, type(self)(" ")) if self.legend_text else None


def _symbol(cls_name: str, kind: str, badge: str, text: str) -> type[AVDevice]:
    doc = f"{text}: an A/V device box tabbed ``{badge}``."
    return type(cls_name, (AVDevice,), {"kind": kind, "badge": badge, "legend_text": text,
                                        "__doc__": doc, "__module__": __name__})  # fmt: skip


Source = _symbol("Source", "source", "SRC", "A/V source")
Display = _symbol("Display", "display", "DISP", "Display or projector")
Switcher = _symbol("Switcher", "switcher", "SW", "Switcher or matrix")
Transmitter = _symbol("Transmitter", "transmitter", "TX", "Extender transmitter")
Receiver = _symbol("Receiver", "receiver", "RX", "Extender receiver")
Encoder = _symbol("Encoder", "encoder", "ENC", "AV over IP encoder")
Decoder = _symbol("Decoder", "decoder", "DEC", "AV over IP decoder")
Dsp = _symbol("Dsp", "dsp", "DSP", "Audio DSP")
Amplifier = _symbol("Amplifier", "amplifier", "AMP", "Amplifier")
Speaker = _symbol("Speaker", "speaker", "SPK", "Loudspeaker")
Microphone = _symbol("Microphone", "microphone", "MIC", "Microphone")
Camera = _symbol("Camera", "camera", "CAM", "Camera")
Codec = _symbol("Codec", "codec", "CODEC", "Conferencing codec")
ControlProcessor = _symbol("ControlProcessor", "control", "CTRL", "Control processor")
TouchPanel = _symbol("TouchPanel", "touch-panel", "TP", "Touch panel")
RoomScheduler = _symbol("RoomScheduler", "scheduler", "SCHED", "Room scheduling panel")
NetworkSwitch = _symbol("NetworkSwitch", "network-switch", "NET", "Network switch")

#: The symbol for each ``av.signal.Device`` kind.
SYMBOLS: dict[str, type[AVDevice]] = {
    c.kind: c
    for c in (
        Source,
        Display,
        Switcher,
        Transmitter,
        Receiver,
        Encoder,
        Decoder,
        Dsp,
        Amplifier,
        Speaker,
        Microphone,
        Camera,
        Codec,
        ControlProcessor,
        TouchPanel,
        RoomScheduler,
        NetworkSwitch,
    )  # fmt: skip
}


def symbol(kind: str) -> type[AVDevice]:
    """The symbol class for a device ``kind`` (a plain ``AVDevice`` for a kind it does not
    know)."""
    return SYMBOLS.get(kind, AVDevice)


class SignalLink(Element2Term):
    """A straight A/V link drawn by its ``signal``, as in the legend."""

    kind = "av-link"
    default_layer = "cabling"

    def __init__(self, signal: str = "", *, label: str = "", **kw: Any):
        super().__init__(label, **kw)
        self.signal = signal
        if signal:
            self.data.setdefault("signal", signal)

    def legend(self) -> tuple[str, Element] | None:
        name = SIGNALS.get(self.signal, ("", False, ""))[2]
        return (name, SignalLink(self.signal)) if name else None

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        anchors = {"start": (0.0, 0.0), "end": (length_mm, 0.0), "center": (length_mm / 2, 0.0)}
        return _signal_shapes(((0.0, 0.0), (length_mm, 0.0)), self.signal), anchors


class SignalRoute(Route):
    """An A/V link along ``points``, routed as ``Schematic.route`` does, drawn by its
    ``signal``."""

    kind = "av-route"

    def __init__(self, points: Iterable[Point], signal: str = "", *, label: str = "", **kw: Any):
        super().__init__(points, "", label=label, **kw)
        self.signal = signal
        if signal:
            self.data.setdefault("signal", signal)

    def legend(self) -> tuple[str, Element] | None:
        return SignalLink(self.signal).legend()

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        _, anchors = super().local(ctx, length_mm)
        x0, y0 = self.points[0]
        rel = [(_r(x - x0), _r(y - y0)) for x, y in self.points]
        return _signal_shapes(rel, self.signal), anchors


COLUMN_MM = 60.0  # from one column's boxes to the next
ROW_MM = 20.0  # between boxes in a column


def _columns(g: SignalGraph) -> dict[str, int]:
    """Each device's column: 0 for a device nothing feeds, else one past its farthest
    feeder (a loop stops after as many passes as there are devices)."""
    col = {d.name: 0 for d in g.devices}
    names = set(col)
    for _ in range(len(g.devices)):
        moved = False
        for link in g.links:
            if link.source in names and link.destination in names:
                want = col[link.source] + 1
                if want > col[link.destination] and want < len(g.devices):
                    col[link.destination], moved = want, True
        if not moved:
            break
    return col


def from_av_signal(
    g: SignalGraph,
    *,
    title: str = "Signal flow",
    problems: "Sequence[Problem] | None" = None,
    legend: bool = True,
) -> Schematic:
    """A signal graph's flow diagram: each device as its A/V symbol, sources at the left and
    one column per step along the chain, each link routed between the boxes and drawn by its
    signal with its cable number and length, ``problems`` (by default what
    ``av.signal.check`` finds) numbered in red where they are and listed below, and a legend.

    Parameters
    ----------
    g
        The signal graph.
    title
        The drawing's title.
    problems
        The problems to draw; what ``av.signal.check`` finds by default.
    legend
        Whether to add the legend of symbols and signals.

    Returns
    -------
    Schematic
        The diagram.
    """
    from .models import _Marks

    if problems is None:
        problems = check(g)
    d = Schematic(title)
    marks = _Marks(d)
    cols = _columns(g)
    rows: dict[int, int] = {}
    boxes = {}
    for dev in g.devices:
        c = cols[dev.name]
        r = rows.get(c, 0)
        rows[c] = r + 1
        box = symbol(dev.kind)(dev.name, w_mm=34.0, id=f"av-{dev.name}", av_device=dev.name)
        d += box.at((c * COLUMN_MM, r * ROW_MM)).anchor("west")
        boxes[dev.name] = box
        marks.add((box.ne[0] + 1.0, box.ne[1] - 1.0),
                  [p for p in problems if dev.name in p.refs], align="start")  # fmt: skip
    for i, link in enumerate(g.links):
        a, b = boxes.get(link.source), boxes.get(link.destination)
        if a is None or b is None:
            continue
        cable = g.cable(i)
        try:
            sig = g.device(link.source).port(link.source_port).signal
        except Exception:
            sig = ""
        start, end = (a.east, b.west) if b.west[0] > a.east[0] else (a.south, b.north)
        found = d.route(start, end, label=f"{cable} · {link.length_m:g} m", id=f"av-{cable}")
        d.elements.remove(found)
        route = SignalRoute(found.points, sig, id=f"av-{cable}", cable=cable)
        d += route.label(f"{cable} · {link.length_m:g} m")
        marks.add((route.center[0], route.center[1] + 4.0),
                  [p for p in problems if cable in p.refs], align="middle")  # fmt: skip
    for p in problems:  # problems with no place on the drawing are listed, not placed
        if p.message not in marks.numbered:
            marks.numbered.append(p.message)
    bounds = d.bounds()
    if marks.numbered and bounds is not None:
        marks.list((bounds[0], bounds[3] + 8.0))
    if legend and d.elements:
        d.legend()
    return d


_RISER_ROW_MM = 34.0  # from one room's box to the next on a riser
_RISER_W_MM = 80.0


def av_riser(g: SignalGraph, rooms: Sequence[str] | None = None, *, title: str = "A/V riser",
             legend: bool = True) -> Schematic:  # fmt: skip
    """An A/V system's riser: each room (``av.signal.Device.room``) as a box listing its
    devices, top to bottom in ``rooms`` order (by default, as the graph first names them), and
    the cables between rooms bundled by signal, each bundle drawn by its signal and labeled
    with its count (the cable schedule names each cable's transport).

    Parameters
    ----------
    g
        The signal graph.
    rooms
        The rooms, top to bottom; devices with no room go in "Unassigned".
    title
        The drawing's title.
    legend
        Whether to add the legend of signals.

    Returns
    -------
    Schematic
        The riser.
    """
    room_of = {d.name: d.room or "Unassigned" for d in g.devices}
    order = list(dict.fromkeys(rooms or ())) + [r for r in dict.fromkeys(room_of.values())
                                                if r not in (rooms or ())]  # fmt: skip
    d = Schematic(title)
    boxes = {}
    for i, room in enumerate(order):
        names = [n for n, r in room_of.items() if r == room]
        lines = [", ".join(names[k : k + 4]) for k in range(0, len(names), 4)] or ["(no devices)"]
        box = Box("\n".join([room, *lines]), w_mm=_RISER_W_MM, id=f"av-room-{i}", room=room)
        d += box.at((0.0, i * _RISER_ROW_MM)).anchor("north")
        boxes[room] = box
    bundles: dict[tuple[str, str, str], list[str]] = {}
    for link in g.links:
        a, b = room_of.get(link.source), room_of.get(link.destination)
        if a is None or b is None or a == b:
            continue
        top, bottom = sorted((a, b), key=order.index)
        try:
            sig = g.device(link.source).port(link.source_port).signal
        except Exception:
            sig = ""
        bundles.setdefault((top, bottom, sig), []).append(link.transport)
    per_gap: dict[tuple[str, str], list[tuple[str, list[str]]]] = {}
    for (top, bottom, sig), kinds in bundles.items():
        per_gap.setdefault((top, bottom), []).append((sig, kinds))
    for (top, bottom), group in per_gap.items():
        ta, tb = boxes[top], boxes[bottom]
        for k, (sig, kinds) in enumerate(group, 1):
            x = ta.sw[0] + k * _RISER_W_MM / (len(group) + 1)
            found = d.route((x, ta.south[1]), (x, tb.north[1]))
            d.elements.remove(found)
            name = SIGNALS.get(sig, ("", False, sig or "Cable"))[2]
            route = SignalRoute(found.points, sig, id=f"av-bundle-{top}-{bottom}-{sig}",
                                cables=len(kinds))  # fmt: skip
            d += route.label(f"{len(kinds)} ×\n{name}", "right")
    if legend and d.elements:
        d.legend()
    return d
