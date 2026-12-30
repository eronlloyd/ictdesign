"""The wiring of an access controlled door: the conductors each device takes, the cables that
carry them, one per device or a composite cable under one jacket, the cable schedule, and the
door's wiring detail drawn in elevation.

A door's groups of conductors follow from its hardware set and readers, by ``[[wire]]`` in
``data/security_access.toml``: two 18 AWG for an electrified lock, a shielded pair of pairs for
an OSDP reader, two 22 AWG for a door position switch, four for a request to exit:

>>> from ictdesign.security.access import Door, Reader
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> hs = HardwareSet("10", (
...     Hardware("hinge", quantity=3),
...     Hardware("power-transfer"),
...     Hardware("electrified-lock", function="electrified", fail="secure", height_mm=1016),
...     Hardware("door-position-switch"),
...     Hardware("request-to-exit"),
...     Hardware("power-supply"),
... ))
>>> door = Door(Opening("120", width_mm=915, height_mm=2134, hardware_set="10",
...                     from_space="Corridor", to_space="Lab 120"), hs, readers=(Reader(),))
>>> [g.spec for g in groups(door)]
['2C 18 AWG', '2 pr 22 AWG shielded', '2C 22 AWG', '4C 22 AWG']

``cables`` runs them to the door, each as its own cable, or as one composite cable:

>>> for c in cables(door, length_m=45):
...     print(c.tag, c.use, c.spec, c.length_m)
120-1 Lock power 2C 18 AWG 45
120-2 Reader, OSDP 2 pr 22 AWG shielded 45
120-3 Door position switch 2C 22 AWG 45
120-4 Request to exit 4C 22 AWG 45
>>> (c,) = cables(door, length_m=45, composite=True)
>>> c.tag, c.conductors, c.spec
('120-1', 12, 'Composite: 2C 18 AWG + 2 pr 22 AWG shielded + 2C 22 AWG + 4C 22 AWG')

``cable_schedule`` lists them as a ``draw.sheets.Table`` that draws and writes CSV, and
``wiring_detail`` draws the door from its secure side with each device, its junction box above
the head and the home runs to the controller and the lock power supply:

>>> print(cable_schedule(cables(door, length_m=45)).csv().splitlines()[1])
120-1,120,Lock power,2C 18 AWG,2,45,Access control panel
>>> d = wiring_detail(door)
>>> sorted({t.text for t in d.items if type(t).__name__ == "Text"})[:3]
['120: Corridor side', 'DPS', 'J-box']

Every conductor count and gauge is a planning value marked ``needs_validation``: take the device
maker's, and size lock power for its voltage drop with ``security.lock_power``.
"""

from dataclasses import dataclass, field
from functools import cache

from ..data import rows
from ..draw import Drawing
from ..draw.drawing import standard_layers
from ..draw.shapes import Line, Rect, Text
from ..draw.sheets import Column, Table
from .access import Door
from .doors import DoorError

__all__ = ["Group", "Cable", "group", "groups", "cables", "cable_schedule", "wiring_detail"]

_LOCKS = ("electrified-lock", "electric-strike", "electromagnetic-lock")
INK, PAPER, RUN = "#1a1a1a", "#ffffff", "#2b6cb0"


@dataclass(frozen=True, slots=True)
class Group:
    """One device's conductors: ``conductors`` of ``awg``, twisted in ``pairs`` or not, under an
    overall shield or not, for a ``use`` (``device`` names what it serves)."""

    slug: str
    name: str
    conductors: int
    awg: int
    pairs: bool
    shielded: bool
    source: str
    needs_validation: bool = False
    device: str = ""

    @property
    def spec(self) -> str:
        """As a cable schedule writes it: ``2C 18 AWG`` or ``2 pr 22 AWG shielded``."""
        count = f"{self.conductors // 2} pr" if self.pairs else f"{self.conductors}C"
        return f"{count} {self.awg} AWG" + (" shielded" if self.shielded else "")


@cache
def _wires() -> dict[str, dict]:
    return {r["slug"]: r for r in rows("security_access", "wire")}


def group(slug: str, device: str = "") -> Group:
    """The conductors a kind of device takes, by ``[[wire]]`` slug."""
    try:
        r = _wires()[slug]
    except KeyError:
        raise DoorError(f"No wire group {slug!r}; choose from {', '.join(_wires())}.") from None
    keys = set(Group.__slots__) - {"device"}
    return Group(**{k: v for k, v in r.items() if k in keys}, device=device or slug)


def groups(door: Door) -> list[Group]:
    """A door's conductor groups, in the order its hardware set lists the devices, then its
    readers after the lock."""
    found: list[Group] = []
    for h in door.hardware.ordered:
        slug = "lock-power" if h.category in _LOCKS else h.category
        if slug in _wires() and slug.startswith(("lock", "delayed")):
            found.extend(group(slug, h.category) for _ in range(h.quantity))
    for r in door.readers:
        found.append(group(f"reader-{r.protocol}", r.name or f"{r.side} reader"))
    for h in door.hardware.ordered:
        if h.category in ("door-position-switch", "request-to-exit"):
            found.extend(group(h.category) for _ in range(h.quantity))
    return found


@dataclass(frozen=True, slots=True)
class Cable:
    """A cable to a door: its ``tag``, the ``groups`` of conductors it carries, ``length_m``,
    and where it comes from (``source_end``)."""

    tag: str
    door: str
    groups: tuple[Group, ...] = field(default_factory=tuple)
    length_m: float = 0.0
    source_end: str = "Access control panel"

    @property
    def composite(self) -> bool:
        return len(self.groups) > 1

    @property
    def use(self) -> str:
        return "Composite" if self.composite else self.groups[0].name

    @property
    def conductors(self) -> int:
        return sum(g.conductors for g in self.groups)

    @property
    def spec(self) -> str:
        specs = " + ".join(g.spec for g in self.groups)
        return f"Composite: {specs}" if self.composite else specs


def cables(
    door: Door,
    *,
    length_m: float,
    composite: bool = False,
    source_end: str = "Access control panel",
) -> list[Cable]:
    """The cables of ``door``'s wiring, ``length_m`` each from ``source_end``: one per device,
    or one composite cable with them all. Tags are the door's, numbered."""
    if length_m < 0:
        raise DoorError("A cable's length_m can't be negative.")
    gs = groups(door)
    if not gs:
        return []
    sets = [tuple(gs)] if composite else [(g,) for g in gs]
    return [Cable(f"{door.tag}-{n}", door.tag, s, length_m, source_end)
            for n, s in enumerate(sets, 1)]  # fmt: skip


_CABLE_COLUMNS = (
    Column("Cable", 16, key="tag"),
    Column("Door", 14, key="door"),
    Column("Use", 30, key="use"),
    Column("Conductors", 70, key="spec"),
    Column("Count", 14, "end", key="count"),
    Column("Length", 18, "end", unit="m", key="length", format="g"),
    Column("From", 36, key="from"),
)


def cable_schedule(all_cables: list[Cable], *, title: str = "Cable schedule",
                   size: float = 2.0) -> Table:  # fmt: skip
    """One row per cable: its tag, door, use, conductors, count, length and where it starts."""
    records = [{"tag": c.tag, "door": c.door, "use": c.use, "spec": c.spec,
                "count": c.conductors, "length": c.length_m, "from": c.source_end}
               for c in all_cables]  # fmt: skip
    return Table.from_records(title, list(_CABLE_COLUMNS), records, size=size)


_LABELS = {
    "electrified-lock": "Lock",
    "electric-strike": "Strike",
    "electromagnetic-lock": "Mag lock",
    "delayed-egress": "Delayed egress",
    "door-position-switch": "DPS",
    "request-to-exit": "REX",
    "power-transfer": "Power transfer",
}


def wiring_detail(door: Door, *, title: str = "", hinge: str = "left") -> Drawing:
    """``door`` in elevation from its secure side, in mm with y down the page and the floor at
    0: the frame and leaf, the hinge edge on ``hinge``, each device at its place (the lock at
    its height, the door position switch at the head, the request to exit above it inside, the
    power transfer above mid-height on the hinge edge, readers beside the latch jamb), a junction
    box above the head and each device's run to it, and the home runs to the controller and
    the lock power supply. A lock on the leaf is fed across the leaf from the power transfer,
    when the set has one."""
    if hinge not in ("left", "right"):
        raise DoorError(f"hinge is 'left' or 'right', not {hinge!r}.")
    o = door.opening
    w, h = o.width_mm, o.height_mm
    leaf = w / o.leaves
    latch = w if hinge == "left" else 0.0
    out = 1 if hinge == "left" else -1
    d = Drawing(units="mm", title=title or f"Door {o.tag}: wiring detail",
                layers=standard_layers("spaces", "labels"))  # fmt: skip
    frame = 50.0
    d.add(
        Rect(
            -frame,
            -h - frame,
            w + 2 * frame,
            h + frame,
            fill="none",
            stroke=INK,
            width=12,
            layer="spaces/doors",
        )
    )
    for i in range(o.leaves):
        d.add(Rect(i * leaf, -h, leaf, h, fill="none", stroke=INK, width=12, layer="spaces/doors"))
    d.add(Line(-frame - 600, 0, w + frame + 600, 0, stroke=INK, width=20, layer="spaces/doors"))
    jb = (latch - out * 150, -h - 650)
    d.add(Rect(jb[0] - 75, jb[1] - 75, 150, 150, fill=PAPER, stroke=INK, width=10,
               layer="security/access"))  # fmt: skip
    font = 60.0

    header = jb[1] + 75 + 175  # the horizontal run under the junction box

    transfer = (w - latch + out * 80, -0.6 * h)
    transferred = any(i.category == "power-transfer" for i in door.hardware.items)

    def device(x: float, y: float, label: str, side: int) -> None:
        if transferred and label == _LABELS["electrified-lock"]:  # across the leaf, underneath
            tx, ty = transfer
            low = max(y, ty) + 160
            across = ((tx, ty + 40, tx, low), (tx, low, x, low), (x, low, x, y + 40))
            d.add(*(Line(*s, stroke=RUN, width=6, layer="security/access") for s in across))
        else:
            d.add(Line(x, y - 40, x, header, stroke=RUN, width=6, layer="security/access"))
        d.add(Rect(x - 40, y - 40, 80, 80, fill=PAPER, stroke=INK, width=8,
                   layer="security/access"))  # fmt: skip
        if side:
            d.add(Text(x + side * 70, y, label, font, anchor="start" if side > 0 else "end",
                       layer="labels"))  # fmt: skip
        else:  # under the box
            d.add(Text(x, y + 70, label, font, valign="top", layer="labels"))

    placed: list[tuple[float, float, str, int]] = []
    for item in door.hardware.ordered:
        label = _LABELS.get(item.category)
        if not label:
            continue
        if item.category in _LOCKS or item.category == "delayed-egress":
            z = item.height_mm or 1016.0
            x = latch - out * 100 if item.category != "electromagnetic-lock" else latch - out * 150
            y = -z if item.category != "electromagnetic-lock" else -h + 60
            placed.append((x, y, label, -out))
        elif item.category == "door-position-switch":
            placed.append((latch - out * 300, -h - frame - 60, label, -out))
        elif item.category == "request-to-exit":
            placed.append((latch - out * 515, -h - 230, label, out))
        elif item.category == "power-transfer":
            placed.append((*transfer, label, out))
    for n, r in enumerate(door.readers):
        placed.append((latch + out * (frame + 250), -1067.0 - 200 * n,
                       f"Reader ({r.protocol.upper()}, {r.side})", out))  # fmt: skip
    for x, y, label, side in placed:
        device(x, y, label, side)
    if placed:
        xs = [p[0] for p in placed] + [jb[0]]
        d.add(Line(min(xs), header, max(xs), header, stroke=RUN, width=6,
                   layer="security/access"))  # fmt: skip
        d.add(Line(jb[0], header, jb[0], jb[1] + 75, stroke=RUN, width=6, layer="security/access"))
    d.add(Text(jb[0] - out * 120, jb[1], "J-box", font, anchor="end" if out > 0 else "start",
               layer="labels"))  # fmt: skip
    top = jb[1] - 75
    for i, dest in enumerate(("To access control panel", "To lock power supply")):
        x = jb[0] + (i - 0.5) * 60
        tip = top - 300 - 150 * i
        d.add(Line(x, top, x, tip, stroke=RUN, width=8, arrow="end",
                   layer="security/access"))  # fmt: skip
        d.add(Text(jb[0] + 120, tip, dest, font, anchor="start", layer="labels"))
    d.add(Text(w / 2, 120, f"{o.tag}: {o.from_space or 'outside'} side", font,
               valign="top", layer="labels"))  # fmt: skip
    return d.fit(200)
