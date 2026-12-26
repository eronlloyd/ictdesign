"""The transceivers and cables inside a fitted rack: what is seated in which cage, what is
patched to what, how long each cable has to be, and what can't work (#519, #1041).

A ``Seated`` puts a transceiver (``optical.transceivers``) in a cage and a ``Link`` puts a cable
assembly (``cabling.assemblies``) between two ports. A port or a cage is named by its unit and its
own name: ``10/net1`` is port ``net1`` of the tray at unit 10. A link with no far end leaves the
rack at the top, ``to`` whatever it is for.

>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> rack = fitted_rack("mgx-1.2-cabled")
>>> len(rack.modules), len(rack.links), len(uplinks(rack))
(74, 131, 74)
>>> for row in link_rows(rack)[::58]:
...     print(row)
('3/mgmt', '45/1', '', 'RJ45-RJ45-C6A-3M-A', 2.94, 3.0)
('10/net2', 'leaf switches', '800GBASE-DR8 OSFP', 'MPO16AF-MPO16AF-OS2-15M-B', 2.44, 15.0)
('33/net4', 'leaf switches', '800GBASE-DR8 OSFP', 'MPO16AF-MPO16AF-OS2-15M-B', 1.12, 15.0)

``link_up`` adds links and picks each cable from the stock lengths (``data/stock_lengths.toml``),
the shortest that reaches. A cable runs from its port to an upright, copper on the left and fiber
on the right, up or down it, and back; ``SLACK_M`` is added at each end. The places of the ports
across a face are schematic, so take a length from here for planning and confirm it on the rack.

``cabling_elevation`` draws the front with every cable in its lane.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING

from ..data import by_slug
from ..optical.transceivers import Transceiver, fits_cage
from ..parts.assembly import Line, PartType
from ..parts.formfactors import by_netbox, form_factor
from ..problems import Problem
from .rack_equipment import port_places
from .racks import InterfaceTemplate, RackError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.assemblies import Assembly
    from ..cabling.connections import Cable
    from ..draw import Drawing
    from .fitted_racks import FittedRack, Placed

__all__ = ["SLACK_M", "Link", "Seated", "cabling_elevation", "cabling_parts", "cabling_problems",
           "link_path", "link_rows", "link_up", "needed_m", "rack_cables", "uplinks"]  # fmt: skip

SLACK_M = 0.15
"""Cable left at each end, to dress it and to pull the tray's plug: a planning allowance."""
_BEND_MM = 45.0  # how far a cable stands out in front of its plug before it turns
_ROWS, _ROW_MM = 6, 6.0  # cables on an upright lie in rows, one behind the other
_RJ45_MM = 20.0  # how far an RJ45 plug stands out of its jack


@dataclass(frozen=True, slots=True)
class Seated:
    """A transceiver in a cage, such as ``10/osfp1``."""

    cage: str
    transceiver: Transceiver


@dataclass(frozen=True, slots=True)
class Link:
    """A cable from port ``a`` to port ``b``. With no ``b`` it leaves the rack at the top, and
    ``to`` says where it goes."""

    a: str
    b: str
    assembly: Assembly
    to: str = ""

    @property
    def media(self) -> str:
        """``fiber`` or ``copper``."""
        return "fiber" if self.assembly.type.startswith(("smf", "mmf", "aoc")) else "copper"

    @property
    def name(self) -> str:
        return f"{self.a} to {self.b or self.to or 'outside the rack'}"


def _find(rack: FittedRack, ref: str) -> tuple[Placed, str]:
    """The piece and the name after the slash of a port or cage reference."""
    unit, _, name = ref.partition("/")
    for p in rack.placed:
        if str(p.unit) == unit and name:
            return p, name
    raise RackError(f"“{ref}” is not in the rack: name a port as its unit and its own name, "
                    "such as 10/net1.")  # fmt: skip


def _port(rack: FittedRack, ref: str) -> tuple[Placed, InterfaceTemplate, str]:
    """The piece, the group of ports and the cage ("" for a jack) of a port."""
    p, name = _find(rack, ref)
    for t in p.item.ports:
        if name in t.names():
            return p, t, t.cage_of(name)
    names = [n for t in p.item.ports for n in t.names()]
    raise RackError(f"{p.item.name} has no port “{name}”"
                    + (f": it has {names[0]} to {names[-1]}." if names else "."))  # fmt: skip


def _modules(rack: FittedRack) -> dict[str, Transceiver]:
    return {s.cage: s.transceiver for s in rack.modules}


def _start(rack: FittedRack, ref: str) -> tuple[float, float, float]:
    """The end of the plug in a port, in mm to the right, back and up from the rack's own lower
    front left corner."""
    p, t, cage = _port(rack, ref)
    x0, y0, z0 = rack.at_mm(p)
    x, z, _, _ = port_places(p.item)[cage or ref.partition("/")[2]]
    out = _RJ45_MM
    if cage:
        ff = by_netbox(t.type)
        out = ff.length_mm - ff.in_cage_mm
    return x0 + x, y0 - out, z0 + z


def _path(rack: FittedRack, link: Link, share: float = 0.0, row: int = _ROWS) -> tuple[tuple, ...]:
    """The path in the lane ``share`` of the way across the upright, from its outer edge, and in
    ``row`` from the back. The defaults are the longest way round."""
    w, h, _, side, *_ = rack.frame_sizes_mm()
    a = _start(rack, link.a)
    lane = side * share if link.media == "copper" else w - side * share
    if not link.b:
        y = a[1] - _BEND_MM - row * _ROW_MM
        points = [a, (a[0], y, a[2]), (lane, y, a[2]), (lane, y, h)]
    else:
        b = _start(rack, link.b)
        y = min(a[1], b[1]) - _BEND_MM - row * _ROW_MM
        points = [a, (a[0], y, a[2]), (lane, y, a[2]), (lane, y, b[2]), (b[0], y, b[2]), b]
    return tuple(tuple(round(v, 3) for v in p) for p in points)


def link_path(rack: FittedRack, n: int) -> tuple[tuple, ...]:
    """The corners of link ``n``'s path, in mm to the right, back and up from the rack's lower
    front left corner. Each cable on an upright has a lane of its own.

    Parameters
    ----------
    rack
        The rack.
    n
        The link's index in ``rack.links``.

    Returns
    -------
    tuple[tuple, ...]
        The points.
    """
    link = rack.links[n]
    beside = [i for i, k in enumerate(rack.links) if k.media == link.media]
    at = beside.index(n)
    return _path(rack, link, 0.08 + 0.84 * (at + 0.5) / len(beside), at % _ROWS)


def needed_m(rack: FittedRack, link: Link) -> float:
    """The length a link takes inside the rack, by the longest way round, with ``SLACK_M``
    at each end in the rack.

    Parameters
    ----------
    rack
        The rack.
    link
        The link.

    Returns
    -------
    float
        The length in meters, to the rack's top for a link that leaves it.
    """
    run = sum(math.dist(p, q) for p, q in pairwise(_path(rack, link))) / 1000
    return round(run + SLACK_M * (2 if link.b else 1), 2)


def uplinks(rack: FittedRack) -> list[Link]:
    """The links that leave the rack: what the hall's cabling has to connect.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    list[Link]
        The links.
    """
    return [k for k in rack.links if not k.b]


def link_rows(rack: FittedRack) -> list[tuple[str, str, str, str, float, float]]:
    """A row for each link: from, to, the transceiver at the near end, the cable's part number,
    the length needed in the rack and the cable's length, in meters.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    list[tuple[str, str, str, str, float, float]]
        The rows, in the order of ``rack.links``.
    """
    seated = _modules(rack)
    out = []
    for k in rack.links:
        p, _, cage = _port(rack, k.a)
        module = seated.get(f"{p.unit}/{cage}")
        out.append((k.a, k.b or k.to, module.name if module else "", k.assembly.part_number,
                    needed_m(rack, k), float(k.assembly.length_m)))  # fmt: skip
    return out


def link_up(rack: FittedRack, pairs: Iterable[tuple[str, str]], cable: str, *, stock: str = "",
            length_m: float | None = None, to: str = "") -> FittedRack:  # fmt: skip
    """The rack with a link for each pair of ports added.

    Parameters
    ----------
    rack
        The rack.
    pairs
        The ports at each end; an empty far end for a link that leaves the rack.
    cable
        The cable as ``cabling.build`` reads it, with ``{m}`` for its length in meters:
        ``8P8C → 8P8C, Cat6A, {m} m``.
    stock
        A slug of ``data/stock_lengths.toml``: each cable is the shortest of its lengths that
        reaches.
    length_m
        One length for them all, in place of ``stock``.
    to
        Where a link with no far end goes.

    Returns
    -------
    FittedRack
        The new rack.

    Raises
    ------
    RackError
        No length is given, no stock length reaches, or a port is not in the rack.

    Examples
    --------
    >>> from ictdesign.spaces.fitted_racks import fitted_rack
    >>> rack = link_up(fitted_rack("mgx-1.2-example"), [("10/mgmt", "45/1")],
    ...                "8P8C → 8P8C, Cat6A, {m} m", stock="cat6a-patch")
    >>> rack.links[0].name, rack.links[0].assembly.length_m
    ('10/mgmt to 45/1', 3.0)
    """
    from ..cabling.build import parse

    if (length_m is None) == (not stock):
        raise RackError("Give a stock part to pick lengths from, or one length for them all.")
    parts = by_slug("stock_lengths", "part")
    if stock and stock not in parts:
        raise RackError(f"No stock part “{stock}”: use {', '.join(parts)}.")
    lengths: Sequence[float] = parts[stock]["lengths_m"] if stock else (length_m or 0,)
    made: dict[float, Assembly] = {}

    def cut(m: float) -> Assembly:
        if m not in made:
            made[m] = parse(cable.format(m=f"{m:g}"))
        return made[m]

    new = []
    for a, b in pairs:
        link = Link(a, b, cut(lengths[0]), "" if b else to)
        need = needed_m(rack, link)
        if stock:
            fits = [m for m in lengths if m >= need]
            if not fits:
                raise RackError(f"{link.name} needs {need:g} m: the longest stock length is "
                                f"{max(lengths):g} m.")  # fmt: skip
            link = replace(link, assembly=cut(min(fits)))
        new.append(link)
    return replace(rack, links=(*rack.links, *new))


def cabling_parts(rack: FittedRack) -> tuple[Line, ...]:
    """The transceivers and cables as lines of an assembly, one for each part number.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    tuple[Line, ...]
        The lines: transceivers, then cables, each in the order first used.
    """
    modules = Counter(s.transceiver.slug for s in rack.modules)
    by = {s.transceiver.slug: s.transceiver for s in rack.modules}
    cables = Counter(k.assembly.part_number for k in rack.links)
    of = {k.assembly.part_number: k.assembly for k in rack.links}
    return (
        *(Line(PartType(f"generic:{slug}", by[slug].name, "transceiver", "accessory",
                        source=by[slug].source), n) for slug, n in modules.items()),
        *(Line(PartType(f"generic:{pn.lower()}", of[pn].name, "cable", "accessory",
                        source=of[pn].source), n) for pn, n in cables.items()),
    )  # fmt: skip


def cabling_problems(rack: FittedRack) -> list[Problem]:
    """What can't work in the rack's cabling: a port or cage that isn't there (``port``), used
    twice (``double``), a module or plug that doesn't go in (``cage``, ``connector``,
    ``polish``), a fiber with no transceiver (``module``), the wrong fiber or too long a run for
    the optic (``fiber``, ``reach``), and a cable too short for its path (``length``). Refs are
    indexes into ``rack.links``, or into ``rack.modules`` for a module's own problems.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    seated: dict[str, Transceiver] = {}
    for i, s in enumerate(rack.modules):
        try:
            p, name = _find(rack, s.cage)
        except RackError as exc:
            out.append(Problem("port", str(exc), (i,)))
            continue
        group = next((t for t in p.item.ports if name in t.cages()), None)
        if group is None:
            out.append(Problem("port", f"{p.item.name} has no cage “{name}”.", (i,)))
            continue
        if s.cage in seated:
            out.append(Problem("double", f"Two transceivers in {s.cage}.", (i,)))
        seated[s.cage] = s.transceiver
        out += [replace(x, message=f"{s.cage}: {x.message}", refs=(i,))
                for x in s.transceiver.check(cage=by_netbox(group.type).slug)]  # fmt: skip
    used: dict[str, int] = {}
    for i, k in enumerate(rack.links):
        try:
            for ref, end in ((k.a, k.assembly.a), (k.b, k.assembly.b)):
                if ref:
                    out += _end_problems(rack, i, k, ref, end, seated)
                    if ref in used:
                        out.append(Problem("double", f"Two cables in {ref}.", (used[ref], i)))
                    used[ref] = i
            need = needed_m(rack, k)
        except RackError as exc:
            out.append(Problem("port", f"{k.name}: {exc}", (i,)))
            continue
        if k.assembly.length_m < need:
            out.append(Problem("length", f"{k.name} needs {need:g} m and its cable is "
                               f"{k.assembly.length_m:g} m.", (i,)))  # fmt: skip
    return out


def _end_problems(rack: FittedRack, i: int, k: Link, ref: str, end, seated) -> list[Problem]:
    p, t, cage = _port(rack, ref)
    if not cage:
        if end.connector != "8p8c":
            what = end.connector.upper() if end.connector else "a module"
            return [Problem("connector", f"{ref} is an RJ45 jack: the cable ends in {what}.", (i,))]
        return []
    ff = by_netbox(t.type)
    if end.module:  # a direct attach or active optical cable brings its own module
        if fits_cage(end.module, ff.slug):
            return []
        return [Problem("cage", f"{ref}: the cable's {form_factor(end.module).name} end doesn't "
                        f"fit a {ff.name} cage.", (i,), source=ff.source)]  # fmt: skip
    module = seated.get(f"{p.unit}/{cage}")
    if module is None:
        return [Problem("module", f"{ref} has a cable and no transceiver in {cage}.", (i,))]
    grade = k.assembly.type.partition("-")[2]
    found = module.check(fiber=grade if grade.startswith("o") else None,
                         length_m=k.assembly.length_m, connector=end.connector,
                         polish=end.polish or None)  # fmt: skip
    return [replace(x, message=f"{ref}: {x.message}", refs=(i,)) for x in found]


def rack_cables(rack: FittedRack, devices: Mapping[str, str]) -> list[Cable]:
    """The links between two ports of the rack as ``cabling.connections`` cables, for a plant
    or for NetBox. A link that leaves the rack has no far end yet, so it is left out.

    Parameters
    ----------
    rack
        The rack.
    devices
        The name of the device at each unit, by the unit as text.

    Returns
    -------
    list[Cable]
        The cables.
    """
    from ..cabling.connections import Cable, Termination

    def end(ref: str) -> tuple[Termination, ...]:
        unit, _, port = ref.partition("/")
        return (Termination(devices[unit], "interface", port),)

    return [Cable(end(k.a), end(k.b), k.assembly, status="planned", label=k.name)
            for k in rack.links if k.b]  # fmt: skip


def cabling_elevation(rack: FittedRack) -> Drawing:
    """The front of the rack at full size in mm with its transceivers and every cable, each in
    a lane of its own: copper on the left upright, fiber on the right. A cable that leaves the
    rack goes out at the top, under a note of how many go to each place outside. A rack with
    interconnect cartridges has its rear beside it: they join its trays and are not cables.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    Drawing
        The drawing.
    """
    from ..draw import Polyline, Rect, Style, Text
    from .fitted_racks import _drawing, _face_items

    w, h, *_ = rack.frame_sizes_mm()
    d = _drawing(rack, "cabling")
    looks = {"singlemode": ("#e0b400", "Singlemode fiber"), "multimode": ("#1ba6a6",
             "Multimode fiber"), "copper": ("#2a62c9", "Copper")}  # fmt: skip
    d.styles |= {
        f"cable-{k}": Style(layer="equipment", stroke=c, width=1.0) for k, (c, _) in looks.items()
    }
    d.styles |= {f"{k}-key": Style(layer="notes", fill=c) for k, (c, _) in looks.items()}
    d.add(*_face_items(rack, rear=False))
    counts: Counter[str] = Counter()
    for n, k in enumerate(rack.links):
        kind = k.assembly.type
        look = "singlemode" if kind.startswith("smf") else (
            "multimode" if kind.startswith(("mmf", "aoc")) else "copper")  # fmt: skip
        counts[look] += 1
        points = [(x, h - z) for x, _, z in link_path(rack, n)]
        if not k.b:
            points[-1] = (points[-1][0], -60.0)
        d.add(Polyline(tuple(dict.fromkeys(points)), style=f"cable-{look}", title=k.name))
    d.add(Text(w / 2, h + 70, f"{rack.name}, cabling", 34.0))
    for i, (look, count) in enumerate(counts.items()):
        y = h + 125 + i * 45
        words = f"{looks[look][1]}: {count}"
        d.add(Rect(0, y - 9, 50, 18, style=f"{look}-key"),
              Text(66, y, words, 28, anchor="start", style="note"))  # fmt: skip
    outside = Counter(k.to or "outside" for k in uplinks(rack))
    for i, (to, count) in enumerate(reversed(outside.items())):
        where = f"to {to}, outside this rack" if to != "outside" else "to outside this rack"
        d.add(Text(w / 2, -95 - i * 42, f"{count} {where}", 28, style="note"))
    if cartridges := len(rack.cartridges_mm()):
        x = w + 420
        d.add(*_face_items(rack, rear=True, x=x),
              Text(x + w / 2, h + 70, "Rear", 34.0),
              Text(x + w / 2, h + 125, f"{cartridges} interconnect cartridges join the", 28,
                   style="note"),
              Text(x + w / 2, h + 165, "compute trays to the interconnect switches", 28,
                   style="note"))  # fmt: skip
    return d.fit(40)
