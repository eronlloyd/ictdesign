"""Signal flow for A/V systems: devices with ports by signal type, the links between them, the
transport each link uses and its longest run, and the cable labels for both ends.

A ``SignalGraph`` holds the devices and the links between their ports. ``check`` finds a link
between ports of different signals, a link that runs into an output or out of an input, a
transport that does not carry the ports' signal, a run longer than its transport plans on, and
an input fed twice:

>>> laptop = Device("LT-1", "source", (Port("HDMI", "hdmi", "out"),))
>>> tx = Device("TX-1", "transmitter", (Port("HDMI IN", "hdmi", "in"),
...                                     Port("HDBT OUT", "hdbaset", "out")))
>>> sw = Device("SW-1", "switcher", (Port("HDBT IN 1", "hdbaset", "in"),
...                                  Port("HDMI OUT 1", "hdmi", "out"),
...                                  Port("AUDIO OUT", "line-audio", "out")))
>>> display = Device("DISP-1", "display", (Port("HDMI 1", "hdmi", "in"),))
>>> dsp = Device("DSP-1", "dsp", (Port("IN 1", "line-audio", "in"),))
>>> links = (Link("LT-1", "HDMI", "TX-1", "HDMI IN", "hdmi-passive", 2),
...          Link("TX-1", "HDBT OUT", "SW-1", "HDBT IN 1", "hdbaset", 35),
...          Link("SW-1", "HDMI OUT 1", "DISP-1", "HDMI 1", "hdmi-passive", 12),
...          Link("SW-1", "AUDIO OUT", "DSP-1", "IN 1", "line-audio", 1))
>>> g = SignalGraph((laptop, tx, sw, display, dsp), links)
>>> [str(p) for p in check(g)]  # doctest: +NORMALIZE_WHITESPACE
['error (too-long): C-003 SW-1 HDMI OUT 1 to DISP-1 HDMI 1: 12 m of HDMI cable, passive,
 past the 5 m it plans on. Use a longer-reach transport, such as HDMI active optical cable.']

An active optical cable reaches, and the laptop's picture gets to the display:

>>> fixed = g.relink(2, transport="hdmi-aoc")
>>> check(fixed)
[]
>>> reaches(fixed, "LT-1")
['TX-1', 'SW-1', 'DISP-1', 'DSP-1']

Each cable is labeled at both ends with its number and the device and port at each end:

>>> for c in labels(fixed)[:2]:
...     print(c.number, "|", c.source_end, "|", c.destination_end)
C-001 | C-001 LT-1 HDMI > TX-1 HDMI IN | C-001 TX-1 HDMI IN < LT-1 HDMI
C-002 | C-002 TX-1 HDBT OUT > SW-1 HDBT IN 1 | C-002 SW-1 HDBT IN 1 < TX-1 HDBT OUT

Every value is pending validation (#411).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, Literal

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from .problems import Problem

__all__ = [
    "CableLabel",
    "Device",
    "Link",
    "Port",
    "SignalError",
    "SignalGraph",
    "Transport",
    "check",
    "labels",
    "reaches",
    "transport",
    "transports",
]


class SignalError(ICTDesignError):
    """A signal graph the library cannot make sense of."""


@dataclass(frozen=True, slots=True)
class Transport:
    """A transport for one signal: its ``medium`` and the longest run it plans on
    (``max_length_m``)."""

    slug: str
    name: str
    signal: str
    medium: str
    max_length_m: float
    source: str


@cache
def _transports() -> dict[str, Transport]:
    return {
        r["slug"]: Transport(
            r["slug"], r["name"], r["signal"], r["medium"], float(r["max_length_m"]), r["source"]
        )  # fmt: skip
        for r in data.rows("av_transport", "transport")
    }


@cache
def _label_rule() -> dict:
    return data.rows("av_transport", "label")[0]


def transports(signal: str | None = None) -> list[Transport]:
    """Every transport in ``data/av_transport.toml``, or those that carry ``signal``."""
    return [t for t in _transports().values() if signal is None or t.signal == signal]


def transport(slug: str) -> Transport:
    """A transport by its slug, such as ``"hdbaset"``."""
    try:
        return _transports()[slug]
    except KeyError:
        known = ", ".join(_transports())
        raise SignalError(f"Unknown transport “{slug}”; one of {known}.") from None


@dataclass(frozen=True, slots=True)
class Port:
    """A device's port: its ``name`` as printed on the device, the ``signal`` it carries (such
    as ``hdmi``, ``hdbaset``, ``line-audio``, ``ethernet``) and its ``direction``: ``in``,
    ``out`` or ``io`` for both, such as an Ethernet or USB port."""

    name: str
    signal: str
    direction: Literal["in", "out", "io"] = "io"
    connector: str = ""

    def __post_init__(self):
        if self.direction not in ("in", "out", "io"):
            raise SignalError(f"Port “{self.name}”: direction is 'in', 'out' or 'io'.")


@dataclass(frozen=True, slots=True)
class Device:
    """A device in the signal flow: its ``name`` (its tag, such as ``SW-1``), ``kind`` (source,
    switcher, dsp, display, ...) and ``ports``."""

    name: str
    kind: str
    ports: tuple[Port, ...] = ()
    room: str = ""

    def port(self, name: str) -> Port:
        """A port by its name."""
        for p in self.ports:
            if p.name == name:
                return p
        known = ", ".join(p.name for p in self.ports) or "none"
        raise SignalError(f"Device “{self.name}” has no port “{name}”; its ports: {known}.")


@dataclass(frozen=True, slots=True)
class Link:
    """A cable from one device's port to another's: the ``transport`` slug it uses, its
    ``length_m`` and its cable ``name`` (empty: numbered in order, ``C-001`` and on)."""

    source: str
    source_port: str
    destination: str
    destination_port: str
    transport: str
    length_m: float
    name: str = ""


@dataclass(frozen=True, slots=True)
class SignalGraph:
    """The devices of an A/V system and the links between their ports."""

    devices: tuple[Device, ...]
    links: tuple[Link, ...] = ()

    def __post_init__(self):
        names = [d.name for d in self.devices]
        if len(set(names)) != len(names):
            raise SignalError("Give every device its own name.")

    def device(self, name: str) -> Device:
        """A device by its name."""
        for d in self.devices:
            if d.name == name:
                return d
        raise SignalError(f"No device “{name}” in the signal graph.")

    def cable(self, index: int) -> str:
        """The cable number of the link at ``index``: its own name, or the next in order."""
        link = self.links[index]
        if link.name:
            return link.name
        rule = _label_rule()
        return f"{rule['prefix']}{index + 1:0{rule['digits']}d}"

    def relink(self, index: int, **changes: Any) -> SignalGraph:
        """A copy with the link at ``index`` changed, such as its ``transport`` or
        ``length_m``."""
        links = list(self.links)
        links[index] = replace(links[index], **changes)
        return replace(self, links=tuple(links))


def _ends(link: Link, cable: str) -> str:
    return f"{cable} {link.source} {link.source_port} to {link.destination} {link.destination_port}"


def check(g: SignalGraph) -> list[Problem]:
    """What is wrong with a signal graph: links to missing ports, between ports of different
    signals (``signal-mismatch``) or the wrong way (``direction``), a transport for another
    signal (``transport-mismatch``), a run past its transport's length (``too-long``), an input
    fed twice (``input-reused``) and devices nothing connects to (``unconnected``, a
    warning)."""
    out: list[Problem] = []
    fed: dict[tuple[str, str], str] = {}
    linked: set[str] = set()
    for i, link in enumerate(g.links):
        cable = g.cable(i)
        what = _ends(link, cable)
        try:
            a = g.device(link.source).port(link.source_port)
            b = g.device(link.destination).port(link.destination_port)
            t = transport(link.transport)
        except SignalError as e:
            out.append(Problem("unknown", f"{what}: {e}", refs=(cable,)))
            continue
        linked.update((link.source, link.destination))
        if a.signal != b.signal:
            out.append(Problem(
                "signal-mismatch",
                f"{what}: joins {a.signal} to {b.signal}. Add a converter or pick ports of one "
                "signal.",
                refs=(cable,), source=t.source,
            ))  # fmt: skip
        if a.direction == "in" or b.direction == "out":
            out.append(Problem(
                "direction",
                f"{what}: runs from {a.direction} to {b.direction}. Run each link from an "
                "output to an input.",
                refs=(cable,), source=t.source,
            ))  # fmt: skip
        if t.signal != a.signal and t.signal != b.signal:
            out.append(Problem(
                "transport-mismatch",
                f"{what}: {t.name} carries {t.signal}, not {a.signal}.",
                refs=(cable,), source=t.source,
            ))  # fmt: skip
        elif link.length_m > t.max_length_m + EPS:
            longer = [x for x in transports(t.signal) if x.max_length_m >= link.length_m - EPS]
            hint = f", such as {longer[0].name}" if longer else ", or an extender"
            out.append(Problem(
                "too-long",
                f"{what}: {link.length_m:g} m of {t.name}, past the {t.max_length_m:g} m it "
                f"plans on. Use a longer-reach transport{hint}.",
                refs=(cable,), source=t.source,
            ))  # fmt: skip
        if b.direction == "in":
            key = (link.destination, link.destination_port)
            if key in fed:
                out.append(Problem(
                    "input-reused",
                    f"{what}: {link.destination} {link.destination_port} is already fed by "
                    f"{fed[key]}. Feed each input once, or add a switcher.",
                    refs=(cable, fed[key]), source=t.source,
                ))  # fmt: skip
            else:
                fed[key] = cable
    for d in g.devices:
        if d.name not in linked:
            out.append(Problem(
                "unconnected",
                f"{d.name}: no link reaches this {d.kind}.",
                refs=(d.name,), severity="warning", source=_label_rule()["source"],
            ))  # fmt: skip
    return out


def reaches(g: SignalGraph, start: str) -> list[str]:
    """The devices a signal from device ``start`` reaches, following links from output to
    input, nearest first. A device passes what reaches it to its outputs."""
    g.device(start)
    seen, order, queue = {start}, [], deque([start])
    while queue:
        here = queue.popleft()
        for link in g.links:
            if link.source == here and link.destination not in seen:
                seen.add(link.destination)
                order.append(link.destination)
                queue.append(link.destination)
    return order


@dataclass(frozen=True, slots=True)
class CableLabel:
    """The label for one cable: its ``number`` and the text at each end, which names the near
    device and port first, then the far one (``>`` toward the destination, ``<`` back to the
    source)."""

    number: str
    source_end: str
    destination_end: str
    transport: str
    length_m: float


def labels(g: SignalGraph, links: Sequence[int] | None = None) -> list[CableLabel]:
    """The cable labels for both ends of each link (or of the links at ``links``)."""
    out = []
    for i in range(len(g.links)) if links is None else links:
        link, cable = g.links[i], g.cable(i)
        a = f"{link.source} {link.source_port}"
        b = f"{link.destination} {link.destination_port}"
        out.append(CableLabel(cable, f"{cable} {a} > {b}", f"{cable} {b} < {a}", link.transport,
                              link.length_m))  # fmt: skip
    return out
