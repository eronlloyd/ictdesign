"""Power as NetBox keeps it: power panels, the feeds on them, and the power cables from a feed
to a PDU's inlet and from its outlets to each device's power supplies (#324).

A ``PowerPlan`` holds the panels, the feeds (``power.circuits.Feed``), the devices with their
types, and the power connections between them. An end is written as a port is in TRACE:

* ``"feed PP-1A-12"``: a power feed;
* ``"PDU-A01-A power Input"``: a device's power port (an inlet or power supply);
* ``"PDU-A01-A outlet 3"``: a device's power outlet.

A connection joins a feed or an outlet to a power port. ``problems()`` checks that each end
exists and is used once, that no feed is over its available power, and that a device's power
supplies don't all reach one feed (``feeds_of()`` traces each to its feed through the PDUs).
``utilization()`` works out what each feed carries as NetBox
does: the allocated draw of every power port plugged into the outlets of the PDU the feed
supplies, against the feed's available power.

>>> from ictdesign.power.circuits import Feed
>>> from ictdesign.spaces.racks import device_type
>>> pdu, server = device_type("pdu-1u"), device_type("server-1u")
>>> plan = PowerPlan(
...     panels=[PowerPanel("PP-1A", site="hq"), PowerPanel("PP-1B", site="hq")],
...     feeds=[Feed("PP-1A-12", 208, 20, power_panel="PP-1A"),
...            Feed("PP-1B-12", 208, 20, power_panel="PP-1B", kind="redundant")],
...     devices={"PDU-A": pdu, "PDU-B": pdu, "SRV-1": server, "SRV-2": server},
...     connections=[PowerConnection("feed PP-1A-12", "PDU-A power Input"),
...                  PowerConnection("feed PP-1B-12", "PDU-B power Input"),
...                  PowerConnection("PDU-A outlet 1", "SRV-1 power PSU1"),
...                  PowerConnection("PDU-B outlet 1", "SRV-1 power PSU2"),
...                  PowerConnection("PDU-A outlet 2", "SRV-2 power PSU1"),
...                  PowerConnection("PDU-A outlet 3", "SRV-2 power PSU2")],
... )
>>> u = plan.utilization()["PP-1A-12"]
>>> u.allocated_w, u.available_w, u.pct
(600.0, 3328, 18.0)
>>> plan.feeds_of()["SRV-1"]
{'PSU1': 'PP-1A-12', 'PSU2': 'PP-1B-12'}
>>> plan.problems()
["SRV-2's 2 power supplies all take power from feed PP-1A-12: put them on two feeds."]
>>> data = plan.to_netbox()
>>> [len(data[k]) for k in ("power_panels", "power_feeds", "power_cables")]
[2, 2, 6]
>>> data["power_cables"][0]["a_terminations"]
[{'object_type': 'dcim.powerfeed', 'power_panel': 'PP-1A', 'name': 'PP-1A-12'}]

The device types' power port and outlet templates come with
``spaces.racks.DeviceType.to_netbox``. This module only shapes data; it does not talk to a
NetBox server.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from ..errors import ICTDesignError
from ..spaces.racks import DeviceType
from .circuits import Feed

__all__ = ["PowerNetboxError", "PowerPanel", "PowerConnection", "PowerEnd", "end",
           "PowerPlan", "FeedUse"]  # fmt: skip

_END = re.compile(r"^(?:feed (?P<feed>.+)|(?P<device>.+?) (?P<kind>power|outlet) (?P<name>.+))$")


class PowerNetboxError(ICTDesignError):
    """A power end that cannot be read."""


@dataclass(frozen=True, slots=True)
class PowerPanel:
    """A NetBox power panel: its name, site and location."""

    name: str
    site: str = ""
    location: str = ""


@dataclass(frozen=True, slots=True)
class PowerEnd:
    """One end of a power connection: a feed, or a device's power port or outlet."""

    kind: str  # feed, power or outlet
    name: str
    device: str = ""

    def __str__(self) -> str:
        return (
            f"feed {self.name}" if self.kind == "feed" else f"{self.device} {self.kind} {self.name}"
        )


def end(text: str) -> PowerEnd:
    """An end from its text: ``"feed PP-1A-12"``, ``"PDU-A power Input"`` or
    ``"PDU-A outlet 3"``."""
    m = _END.match(text.strip())
    if m is None:
        raise PowerNetboxError(f"“{text}” is not “feed <name>” or “<device> power|outlet "
                               "<name>”.")  # fmt: skip
    if m["feed"]:
        return PowerEnd("feed", m["feed"])
    return PowerEnd(m["kind"], m["name"], m["device"])


@dataclass(frozen=True, slots=True)
class PowerConnection:
    """A power cable from ``a`` (a feed or an outlet) to ``b`` (a power port), with its label,
    NetBox cable type (``power`` by default) and length."""

    a: str
    b: str
    label: str = ""
    type: str = "power"
    length_m: float | None = None
    status: str = "planned"


@dataclass(frozen=True, slots=True)
class FeedUse:
    """A feed's load as NetBox works it out: the allocated draw downstream of it, against its
    available power."""

    feed: str
    allocated_w: float
    available_w: float

    @property
    def pct(self) -> float:
        return round(100 * self.allocated_w / self.available_w, 1)


def _ports(dt: DeviceType, kind: str) -> dict[str, Any]:
    if kind == "power":
        return {n: t for t in dt.power_ports for n in t.names()}
    return {n: t for t in dt.power_outlets for n in t.names()}


@dataclass
class PowerPlan:
    """Power panels, their feeds, the devices and the power connections between them."""

    panels: list[PowerPanel] = field(default_factory=list)
    feeds: list[Feed] = field(default_factory=list)
    devices: dict[str, DeviceType] = field(default_factory=dict)
    connections: list[PowerConnection] = field(default_factory=list)
    racks: dict[str, str] = field(default_factory=dict)  # feed or device -> rack

    def _check_end(self, e: PowerEnd) -> str | None:
        if e.kind == "feed":
            return None if any(f.name == e.name for f in self.feeds) else (
                f"there is no feed {e.name}.")  # fmt: skip
        dt = self.devices.get(e.device)
        if dt is None:
            return f"there is no device {e.device}."
        if e.name not in _ports(dt, e.kind):
            what = "power port" if e.kind == "power" else "power outlet"
            return f"{e.device} ({dt.model}) has no {what} {e.name}."
        return None

    def problems(self) -> list[str]:
        """Ends that are unknown, the wrong way round or used twice, feeds on no panel, and
        then feeds allocated more than they make available."""
        out = []
        panels = {p.name for p in self.panels}
        for f in self.feeds:
            if f.power_panel not in panels:
                out.append(f"Feed {f.name}: there is no power panel “{f.power_panel}”.")
        seen: dict[str, int] = {}
        for c in self.connections:
            who = f"Power cable {c.a} to {c.b}"
            try:
                a, b = end(c.a), end(c.b)
            except PowerNetboxError as exc:
                out.append(f"{who}: {exc}")
                continue
            if b.kind != "power" and a.kind == "power":
                a, b = b, a
            if b.kind != "power" or a.kind == "power":
                out.append(f"{who}: a power cable joins a feed or an outlet to a power port.")
            for e in (a, b):
                problem = self._check_end(e)
                if problem:
                    out.append(f"{who}: {problem}")
                seen[str(e)] = seen.get(str(e), 0) + 1
        out += [f"{e} is connected {n} times." for e, n in seen.items() if n > 1]
        if out:
            return out
        for u in self.utilization().values():
            if u.allocated_w > u.available_w:
                out.append(f"Feed {u.feed} carries {u.allocated_w:g} W allocated; it makes "
                           f"{u.available_w:g} W available ({u.pct:g} %).")  # fmt: skip
        for device, feeds in self.feeds_of().items():
            ports = len(_ports(self.devices[device], "power"))
            known = [f for f in feeds.values() if f]
            if ports > 1 and len(known) == ports and len(set(known)) == 1:
                out.append(f"{device}'s {ports} power supplies all take power from feed "
                           f"{known[0]}: put them on two feeds.")  # fmt: skip
        return out

    def feed_of(self, device: str, port: str) -> str:
        """The feed a device's power port takes power from, through any PDUs between; ""
        when it reaches none."""
        pairs = self._pairs()
        into = {(dst.device, dst.name): src for src, dst in pairs}
        seen = set()
        key = (device, port)
        while key in into and key not in seen:
            seen.add(key)
            src = into[key]
            if src.kind == "feed":
                return src.name
            outlet = next((t for t in self.devices[src.device].power_outlets
                           if src.name in t.names()), None)  # fmt: skip
            inlets = _ports(self.devices[src.device], "power")
            inlet = outlet.power_port if outlet and outlet.power_port else (
                next(iter(inlets), ""))  # fmt: skip
            key = (src.device, inlet)
        return ""

    def feeds_of(self) -> dict[str, dict[str, str]]:
        """For each device with a power port plugged in, the feed each of its ports reaches."""
        out: dict[str, dict[str, str]] = {}
        for _, dst in self._pairs():
            out.setdefault(dst.device, {})[dst.name] = self.feed_of(dst.device, dst.name)
        return out

    def _pairs(self) -> list[tuple[PowerEnd, PowerEnd]]:
        """Each connection as (feed or outlet, power port)."""
        out = []
        for c in self.connections:
            a, b = end(c.a), end(c.b)
            out.append((b, a) if a.kind == "power" else (a, b))
        return out

    def utilization(self) -> dict[str, FeedUse]:
        """Each connected feed's allocated draw: the power ports plugged into the outlets of
        the device it feeds, fed from the inlet it lands on, as NetBox counts it."""
        pairs = self._pairs()
        plugged = {(src.device, src.name): dst for src, dst in pairs if src.kind == "outlet"}
        out = {}
        for f in self.feeds:
            inlet = next((dst for src, dst in pairs if src.kind == "feed" and src.name == f.name),
                         None)  # fmt: skip
            if inlet is None:
                continue
            dt = self.devices[inlet.device]
            total = 0.0
            for t in dt.power_outlets:
                if t.power_port and t.power_port != inlet.name:
                    continue
                for n in t.names():
                    dst = plugged.get((inlet.device, n))
                    if dst is not None:
                        port = _ports(self.devices[dst.device], "power")[dst.name]
                        total += port.allocated_draw or port.maximum_draw or 0
            out[f.name] = FeedUse(f.name, round(total, 2), f.available_w)
        return out

    def to_netbox(self) -> dict[str, list[dict[str, Any]]]:
        """The panels, feeds and power cables as NetBox objects, in the order they are
        created, referring to each other by name. Device types and devices come from
        ``spaces.netbox`` or ``network.netbox``."""
        out: dict[str, list[dict[str, Any]]] = {"power_panels": [], "power_feeds": [],
                                                "power_cables": []}  # fmt: skip
        for p in self.panels:
            panel: dict[str, Any] = {"name": p.name, "site": p.site}
            if p.location:
                panel["location"] = p.location
            out["power_panels"].append(panel)
        for f in self.feeds:
            feed: dict[str, Any] = {**f.to_netbox(), "power_panel": f.power_panel}
            if self.racks.get(f.name):
                feed["rack"] = self.racks[f.name]
            out["power_feeds"].append(feed)
        panel_of = {f.name: f.power_panel for f in self.feeds}
        for c in self.connections:
            row: dict[str, Any] = {
                "a_terminations": [self._termination(end(c.a), panel_of)],
                "b_terminations": [self._termination(end(c.b), panel_of)],
                "type": c.type, "status": c.status,
            }  # fmt: skip
            if c.label:
                row["label"] = c.label
            if c.length_m:
                row.update(length=c.length_m, length_unit="m")
            out["power_cables"].append(row)
        return out

    @staticmethod
    def _termination(e: PowerEnd, panel_of: dict[str, str]) -> dict[str, str]:
        if e.kind == "feed":
            return {"object_type": "dcim.powerfeed", "power_panel": panel_of.get(e.name, ""),
                    "name": e.name}  # fmt: skip
        kind = "dcim.powerport" if e.kind == "power" else "dcim.poweroutlet"
        return {"object_type": kind, "device": e.device, "name": e.name}
