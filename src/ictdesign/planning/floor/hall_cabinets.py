"""Your own cabinets for a hall's brief: what each kind is, and what joins them (#1187).

``planning.floor.hall_brief`` knows the GPU systems whose reference architecture is published. For
any other, ``HallCabinets`` describes the cabinets themselves:

* ``ComputeCabinet``: its name, size, power, the share of its heat the coolant takes, its weight,
  and how many cables go to each kind of network cabinet;
* ``NetworkCabinet``: how many there are for how many compute cabinets, and its own cables on to
  other network cabinets.

Either can say which ``devices`` stand in it instead of its power and weight: ``Contents`` then adds
those up, with the ports and the GPUs, from the device types of ``spaces.racks``.

The network cabinets that serve the fewest compute cabinets set the size of a scalable unit: they
stand in it, and the others are shared by its pod.

A description is one TOML file (``format = "ictdesign.hall-cabinets"``), so that it can be used in
another hall. ``load`` reads it, ``HallCabinets.save`` writes it, and ``ictutils hall-brief
--cabinets`` plans with it. The how-to guide
[Start a hall from a short brief](https://www.ictdesign.dev/howto/hall-brief/) has one.

>>> own = HallCabinets(
...     ComputeCabinet("RENDER", it_kw=40, liquid_pct=70, cables={"LEAF": 16}),
...     (NetworkCabinet("LEAF", count=1, serves=8, cables={"CORE": 64}),
...      NetworkCabinet("CORE", count=2, serves=32)))
>>> own.unit, own.kinds(), own.shared(pod_sus=4)
(8, ('LEAF', 'RENDER1', 'RENDER2', 'RENDER3', 'RENDER4', 'RENDER5', 'RENDER6', 'RENDER7', \
'RENDER8'), {'CORE': 2})
>>> loads(own.text()) == own
True
>>> dgx = ComputeCabinet("DGX", devices={"nvidia-dgx-b200": 4}, cables={"LEAF": 32})
>>> dgx.power_kw, dgx.full_kg, dgx.gpu_count
(57.2, 733.0, 32)
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from ...cabling.build import parse
from ...errors import ICTDesignError
from ...network.rail import superpods
from ...routing.tray_study import TrayAssembly
from ...serialize import SerializationError, decode
from ...spaces.racks import RackError, device_type, device_types
from ..reference import default, systems
from .hall_file import SCHEMA, HallCabinet, _table
from .hall_services import KEPT
from .rules import RuleError

__all__ = ["FORMAT", "PLACE_MM", "ComputeCabinet", "Contents", "HallCabinets", "NetworkCabinet",
           "load", "loads"]  # fmt: skip

FORMAT = "ictdesign.hall-cabinets"
PLACE_MM = (600.0, 1070.0, 2000.0)  # a cabinet's size, until it is known
_NAME = re.compile(r"[A-Z]{2,12}")
_TAKEN = ("SU", "MDA", KEPT)  # what a hall's plan calls other things
_PASSIVE = ("blank", "patching", "cable-management", "shelf")  # roles that draw nothing


@dataclass(frozen=True, slots=True)
class Contents:
    """What the devices in a cabinet come to: the rack units they take (``u_height``), the most they
    draw (``kw``), what they weigh (``kg``, without the cabinet), their network ``ports`` without
    those for management, and their ``gpus``.

    ``no_draw`` are the devices nobody has given a draw for, and ``kw`` is then None; ``no_weight``
    is the same for ``kg``. ``taken_kw`` are the switches that count at the planning default, as the
    library has no draw for them."""

    u_height: float
    kw: float | None
    kg: float | None
    ports: int
    gpus: int
    no_draw: tuple[str, ...] = ()
    no_weight: tuple[str, ...] = ()
    taken_kw: tuple[str, ...] = ()

    @classmethod
    def of(cls, devices: dict[str, int]) -> Contents:
        """Add up some devices.

        Parameters
        ----------
        devices
            How many of each device type, by its slug in ``spaces.racks``.

        Returns
        -------
        Contents
            What they come to.

        Raises
        ------
        RuleError
            There is no such device type, or fewer than one of it.
        """
        u_height = watts = kg = 0.0
        ports = gpus = 0
        no_draw, no_weight, taken = [], [], []
        for slug, many in devices.items():
            if many < 1:
                raise RuleError(f"devices: give 1 {slug} or more, or leave it out.")
            try:
                t = device_type(slug)
            except RackError:
                near = get_close_matches(slug, device_types(), 3)
                raise RuleError(f"devices: there is no “{slug}” in the device library"
                                f"{', only such as ' + ', '.join(near) if near else ''}. Use "
                                "it_kw and weight_kg for it instead.") from None  # fmt: skip
            node_w, node_gpus = _node(slug)
            role = t.role.slug if t.role else ""
            each = t.maximum_draw if t.maximum_draw is not None else node_w
            if each is None and (role in _PASSIVE or t.power_outlets):
                each = 0
            elif each is None and role == "network":
                each = default("switch-kw").value * 1000
                taken.append(slug)
            if each is None:
                no_draw.append(slug)
            if t.weight_kg is None:
                no_weight.append(slug)
            u_height += many * t.u_height
            watts += many * (each or 0)
            kg += many * (t.weight_kg or 0)
            ports += many * sum(i.count for i in t.interfaces if not i.mgmt_only)
            gpus += many * node_gpus
        return cls(u_height, None if no_draw else watts / 1000, None if no_weight else round(kg, 2),
                   ports, gpus, tuple(no_draw), tuple(no_weight), tuple(taken))  # fmt: skip


def _node(slug: str) -> tuple[float | None, int]:
    """The power in watts, if known, and the GPUs of a device that is a node of a GPU system."""
    known = systems()
    for system, row in superpods().items():
        if row.get("node_type") == slug:
            kw = known[system].node_kw if system in known else None
            return (kw * 1000 if kw else None), row["gpus_per_node"]
    return None, 0


class _Cabinet:
    """What a cabinet of either sort says of itself, or its devices say for it."""

    __slots__ = ()

    it_kw: float | None
    weight_kg: float | None
    devices: dict[str, int]

    @property
    def contents(self) -> Contents | None:
        """What its devices come to, if it says which they are."""
        return Contents.of(self.devices) if self.devices else None

    @property
    def power_kw(self) -> float | None:
        """What it draws: ``it_kw``, or else the most its devices do. None when neither is
        known."""
        inside = self.contents
        return self.it_kw if self.it_kw is not None or not inside else inside.kw or None

    @property
    def full_kg(self) -> float | None:
        """What it weighs when full: ``weight_kg``, or else its devices and an empty cabinet. None
        when neither is known."""
        inside = self.contents
        if self.weight_kg is not None or not inside or inside.kg is None:
            return self.weight_kg
        return round(inside.kg + default("empty-cabinet-kg").value, 2)


def _check(c: ComputeCabinet | NetworkCabinet) -> None:
    """What a cabinet of either sort needs."""
    name = c.name
    if not _NAME.fullmatch(name) or name in _TAKEN:
        raise RuleError(f"“{name}” can't name a cabinet: give 2 to 12 capital letters, such as "
                        f"RENDER, and not {', '.join(_TAKEN)}.")  # fmt: skip
    if c.it_kw is not None and not 0 < c.it_kw < math.inf:
        raise RuleError(f"{name}: it_kw is over 0.")
    if not 0 <= c.liquid_pct <= 100:
        raise RuleError(f"{name}: liquid_pct is from 0 to 100.")
    try:
        power_kw = c.power_kw
    except RuleError as e:
        raise RuleError(f"{name}: {e}") from None
    if c.liquid_pct and power_kw is None:
        raise RuleError(f"{name}: liquid_pct is a share of it_kw: give that too.")
    if c.weight_kg is not None and not 0 < c.weight_kg < math.inf:
        raise RuleError(f"{name}: weight_kg is over 0.")
    if none := [k for k, n in c.cables.items() if n < 1]:
        raise RuleError(f"{name}: give 1 cable or more to {none[0]}, or leave it out.")


@dataclass(frozen=True, slots=True)
class ComputeCabinet(_Cabinet):
    """A cabinet the hall is built for. ``name`` is 2 to 12 capital letters, ``it_kw`` what it
    draws, of which the coolant takes ``liquid_pct``, and ``weight_kg`` what it weighs when full, if
    known. ``cables`` is how many go from one of them to each kind of network cabinet, shared evenly
    among those of that kind that serve it. ``size_mm`` is its width, depth and height, and ``gpus``
    how many it holds, if any.

    ``devices`` is how many of each device type stand in it, by the slug in ``spaces.racks``. The
    power, the weight and the GPUs that you leave out are then added up from them."""

    name: str
    it_kw: float | None = None
    cables: dict[str, int] = field(default_factory=dict)
    liquid_pct: float = 0
    weight_kg: float | None = None
    size_mm: tuple[float, float, float] | None = None
    gpus: int = 0
    devices: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check(self)
        if self.power_kw is None:
            inside = self.contents
            why = f": the library has no draw for {', '.join(inside.no_draw)}" if (
                inside and inside.no_draw) else ", or the devices that draw it"  # fmt: skip
            raise RuleError(f"{self.name}: give its it_kw{why}.")
        if not self.cables:
            raise RuleError(f"{self.name}: say how many cables go to which network cabinet.")
        if self.gpus < 0:
            raise RuleError(f"{self.name}: gpus is 0 or more.")
        if self.size_mm:
            try:
                HallCabinet(*self.size_mm)
            except RuleError as e:
                raise RuleError(f"{self.name}: {e}") from None

    @property
    def gpu_count(self) -> int:
        """The GPUs in it: ``gpus``, or else those of its devices."""
        inside = self.contents
        return self.gpus or (inside.gpus if inside else 0)


@dataclass(frozen=True, slots=True)
class NetworkCabinet(_Cabinet):
    """A cabinet of switches: there are ``count`` of them for every ``serves`` compute cabinets.
    ``cables`` is how many go from one of them on to each other kind of network cabinet. The rest is
    as ``ComputeCabinet`` has it; without ``it_kw`` or ``devices`` it takes the planning default."""

    name: str
    count: int
    serves: int
    cables: dict[str, int] = field(default_factory=dict)
    it_kw: float | None = None
    liquid_pct: float = 0
    weight_kg: float | None = None
    devices: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _check(self)
        if min(self.count, self.serves) < 1:
            raise RuleError(f"{self.name}: give 1 cabinet or more, for 1 compute cabinet or more.")


@dataclass(frozen=True, slots=True)
class HallCabinets:
    """The ``compute`` cabinet and every kind of ``network`` cabinet. All of them take a place of
    the compute cabinet's size, as a hall has one size of place.

    ``cord`` is the line that describes the cables between them (``cabling.build``), such as
    ``"LC/UPC -> LC/UPC, OS2, 20 m"``, and ``cord_od_mm`` their diameter; an MPO-12 cord of
    singlemode fiber when left out."""

    compute: ComputeCabinet
    network: tuple[NetworkCabinet, ...]
    cord: str = ""
    cord_od_mm: float | None = None

    def __post_init__(self) -> None:
        if not self.network:
            raise RuleError("Give at least one kind of network cabinet.")
        names = [c.name for c in self.every]
        for i, a in enumerate(names):
            # LEAF* stands for LEAF1 and LEAF2, and would for LEAFTWO too
            if also := [b for j, b in enumerate(names) if j != i and b.startswith(a)]:
                raise RuleError(f"{a} and {also[0]}: no cabinet's name may start with another's.")
        for c in self.every:
            for to in c.cables:
                if to not in names[1:] or to == c.name:
                    raise RuleError(f"{c.name}: its cables go to another kind of network cabinet, "
                                    f"not {to}; there are: {', '.join(names[1:])}.")  # fmt: skip
        room = HallCabinet(*(self.compute.size_mm or PLACE_MM)).rack_type().u_height
        for c in self.every:
            if (inside := c.contents) and inside.u_height > room:
                raise RuleError(f"{c.name}: its devices take {inside.u_height:g} units, and the "
                                f"cabinet has {room}.")  # fmt: skip
        if self.cord_od_mm is not None and not (self.cord and 0 < self.cord_od_mm < math.inf):
            raise RuleError("cord_od_mm is over 0, and goes with a cord.")
        if self.cord:
            try:
                TrayAssembly.of(parse(self.cord), self.cord_od_mm)
            except ICTDesignError as e:
                raise RuleError(f"cord: {e}") from None

    @property
    def every(self) -> tuple[ComputeCabinet | NetworkCabinet, ...]:
        """The compute cabinet, then each network cabinet."""
        return (self.compute, *self.network)

    @property
    def unit(self) -> int:
        """The compute cabinets of a scalable unit: the fewest that a network cabinet serves."""
        return min(n.serves for n in self.network)

    def kinds(self) -> tuple[str, ...]:
        """The cabinets of a scalable unit, from the corridor out.

        Returns
        -------
        tuple[str, ...]
            Its network cabinets, then its compute cabinets.
        """
        own = [f"{n.name}{i}" if n.count > 1 else n.name for n in self.network
               if n.serves == self.unit for i in range(1, n.count + 1)]  # fmt: skip
        return (*own, *(f"{self.compute.name}{i}" for i in range(1, self.unit + 1)))

    def shared(self, pod_sus: int) -> dict[str, int]:
        """The network cabinets that a pod's scalable units share.

        Parameters
        ----------
        pod_sus
            The scalable units of a pod.

        Returns
        -------
        dict[str, int]
            How many of each: a full ``count`` for every ``serves`` compute cabinets begun, so that
            a pair stays a pair in a small pod.
        """
        return {n.name: n.count * math.ceil(pod_sus * self.unit / n.serves)
                for n in self.network if n.serves > self.unit}  # fmt: skip

    def cables(self, pod_sus: int) -> list[tuple[str, str, int, str]]:
        """The cables of a pod, as ``[[cable]]`` of a hall's file has them.

        Parameters
        ----------
        pod_sus
            The scalable units of a pod.

        Returns
        -------
        list[tuple[str, str, int, str]]
            From which cabinets, to which, how many from each to each, rounded up, and whether they
            stay within the ``su`` or the ``pod``.
        """
        shared, out = self.shared(pod_sus), []
        many = {n.name: n.count for n in self.network}
        for c in self.every:
            for to, cables in c.cables.items():
                inside = c.name not in shared and to not in shared
                there = many[to] if inside else shared.get(to, many[to] * pod_sus)
                out.append((self.pattern(c.name), self.pattern(to), math.ceil(cables / there),
                            "su" if inside else "pod"))  # fmt: skip
        return out

    def ends(self, pod_sus: int) -> dict[str, int]:
        """The cable ends in one cabinet of each kind, to hold against its ports.

        Parameters
        ----------
        pod_sus
            The scalable units of a pod.

        Returns
        -------
        dict[str, int]
            How many by the cabinet's name, without the trunks to the distribution areas.
        """
        shared = self.shared(pod_sus)
        unit = {self.compute.name: self.unit} | {n.name: n.count for n in self.network}
        out = dict.fromkeys(unit, 0)
        for a, b, quantity, within in self.cables(pod_sus):
            here, there = a.rstrip("*"), b.rstrip("*")
            sus = 1 if within == "su" else pod_sus
            out[here] += quantity * shared.get(there, unit[there] * sus)
            out[there] += quantity * shared.get(here, unit[here] * sus)
        return out

    def pattern(self, name: str) -> str:
        """What a hall's file calls every cabinet of a kind.

        Parameters
        ----------
        name
            The kind.

        Returns
        -------
        str
            Its name, with ``*`` for the numbers when a scalable unit has several.
        """
        several = {self.compute.name} | {n.name for n in self.network
                                         if n.serves == self.unit and n.count > 1}  # fmt: skip
        return f"{name}*" if name in several else name

    def renamed(self, names: Mapping[str, str]) -> HallCabinets:
        """The same cabinets under other names, with their cables.

        Parameters
        ----------
        names
            What some of them are called now, by what they were.

        Returns
        -------
        HallCabinets
            Them.
        """

        def of(cabinet: Any) -> Any:
            cables = {names.get(k, k): n for k, n in cabinet.cables.items()}
            return replace(cabinet, name=names.get(cabinet.name, cabinet.name), cables=cables)

        return replace(self, compute=of(self.compute), network=tuple(map(of, self.network)))

    def text(self) -> str:
        """The description as a TOML file.

        Returns
        -------
        str
            What ``loads`` reads.
        """
        out = [f'format = "{FORMAT}"', f"schema = {SCHEMA}"]
        if self.cord:
            out.append(f"cord = {_said(self.cord)}")
        if self.cord_od_mm is not None:
            out.append(f"cord_od_mm = {_said(self.cord_od_mm)}")
        out += ["", "[compute]", *_lines(self.compute)]
        for n in self.network:
            out += ["", "[[network]]", *_lines(n)]
        return "\n".join(out) + "\n"

    def save(self, path: str | Path) -> Path:
        """Write the description to a file, for ``load``.

        Parameters
        ----------
        path
            The file.

        Returns
        -------
        Path
            The file.

        Raises
        ------
        RuleError
            It is there already: nothing is written over.
        """
        path = Path(path)
        if path.exists():
            raise RuleError(f"{path} is there already: nothing was written.")
        path.write_text(self.text(), encoding="utf-8")
        return path


def _said(value: object) -> str:
    """A value as TOML writes it."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {_said(v)}" for k, v in value.items()) + " }"
    if isinstance(value, tuple):
        return f"[{', '.join(map(_said, value))}]"
    return repr(value)


def _lines(cabinet: ComputeCabinet | NetworkCabinet) -> list[str]:
    """What a cabinet's table says: all it was given."""
    given = [(k, getattr(cabinet, k)) for k in cabinet.__dataclass_fields__]
    return [f"{k} = {_said(v)}" for k, v in given if v not in (None, 0, {})]


def loads(text: str, what: str = "The cabinets") -> HallCabinets:
    """Read a description from the text of its file.

    Parameters
    ----------
    text
        The TOML.
    what
        What an error calls it.

    Returns
    -------
    HallCabinets
        The cabinets.

    Raises
    ------
    RuleError
        It can't be read, or something in it is missing, unknown or can't be. The message names it.
    """
    try:
        made: HallCabinets = decode(
            _table(text, what, "a description of cabinets", FORMAT), HallCabinets
        )
    except SerializationError as e:
        raise RuleError(f"{what}: {e}") from None
    return made


def load(path: str | Path) -> HallCabinets:
    """Read a description from its file.

    Parameters
    ----------
    path
        The TOML file.

    Returns
    -------
    HallCabinets
        The cabinets.

    Raises
    ------
    RuleError
        As ``loads``.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise RuleError(f"{path} can't be read: {e}") from None
    return loads(text, str(path))
