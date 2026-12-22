"""An optical distribution network (ODN) as it is built: sites, splitters of every kind, the
length of each leg, and the outputs left spare.

``Odn`` builds the same graph ``gpon`` does (``role``, ``tier``, ``split`` on the nodes,
``length_m`` on the edges), so ``ont_losses``, ``ont_budgets``, ``odn_return_loss`` and
``port_reach`` all read it, and adds what a plan names:

* **Sites.** Each node has a ``kind`` (``co``, ``fdh``, ``cabinet``, ``closure``, ``terminal``,
  ``telecom-room``, ``premises``) and the ``site`` it stands in, so a split plan can be listed by
  where its parts go.
* **Splitters.** A balanced splitter takes a ``split`` of ``"1:n"`` or ``"2:n"`` and loses what
  ITU-T G.671 clause 6.6 allows. An unbalanced splitter or a tap takes ``ratios``, the
  percentage of the power each output gets (``(10, 90)`` for a 10/90 tap). G.671 leaves the
  losses of those for further study (clause 6.3), so each output loses its ideal share,
  ``-10·log10(ratio)``, plus the ``excess_loss_db`` from the part's data sheet, or the
  ``port_loss_db`` given for each output. A leg leaving an unbalanced splitter names its
  output with ``port``.
* **Spare legs.** Outputs with nothing on them, by splitter (``spare_legs``).

``centralized``, ``cascaded`` and ``tapped`` build the three usual shapes.

>>> from ictdesign.network.pon import Odn, ont_budgets
>>> odn = Odn(site="CO 1")
>>> odn.splitter("fdh-1", "olt", split="1:32", length_m=3000, kind="fdh", site="FDH 1")
'fdh-1'
>>> odn.ont("ont-1", "fdh-1", length_m=450)
'ont-1'
>>> odn.spare_legs()
{'fdh-1': 31}
>>> b = ont_budgets(odn.graph, pon_class="gpon-b-plus")["ont-1"]
>>> round(b.downstream.max_loss_db, 2), b.passes
(23.93, True)

A 10/90 tap whose data sheet gives 0.5 dB of excess loss:

>>> t = Odn()
>>> t.splitter("tap-1", "olt", ratios=(10, 90), excess_loss_db=0.5, length_m=1000, kind="closure")
'tap-1'
>>> [round(x, 2) for x in t.graph.nodes["tap-1"]["port_loss_db"]]
[10.5, 0.96]

Four taps along one fiber, each feeding a 1:4 terminal, and a fifth terminal at the end. The
far terminals see so little loss that they fall under the XGS-PON N1 floor of 14 dB:

>>> from ictdesign.network.pon import tapped
>>> chain = tapped([10, 15, 25, 50], 4, feeder_m=2000, spacing_m=500, excess_loss_db=0.5)
>>> b = ont_budgets(chain.graph, pon_class="xgs-pon-n1")
>>> [(n, round(b[n].min_loss_db, 1), b[n].passes) for n in ("ont-1", "ont-9", "ont-17")]
[('ont-1', 15.9, True), ('ont-9', 14.1, True), ('ont-17', 12.8, False)]
"""

from __future__ import annotations

import json
import math
from collections.abc import Hashable, Sequence
from typing import TYPE_CHECKING

from ...draw.graph import Graph
from ...optical.components import ComponentError, pon_splitter
from .classes import PonError

if TYPE_CHECKING:
    from ...cabling.splices import Splitter

SITE_KINDS = ("co", "fdh", "cabinet", "closure", "terminal", "telecom-room", "premises")


class Odn:
    """An ODN under construction from one OLT port. ``graph`` is the plan, ready for the
    analyses of ``network.pon``."""

    def __init__(self, olt: str = "olt", *, site: str = "", kind: str = "co",
                 name: str = "") -> None:  # fmt: skip
        _kind(kind)
        self.olt, self.site, self.kind, self.name = olt, site, kind, name
        self.steps: list[dict] = []  # each leg as added, for to_dict and describe
        self.graph = Graph()
        self.graph.add_node(olt, role="olt", tier=0, kind=kind, site=site, label=olt.upper())
        self._outputs: dict[Hashable, int] = {olt: 1}
        self._used: dict[Hashable, set[int]] = {olt: set()}

    def splitter(self, name: str, parent: Hashable, *, length_m: float, split: str = "",
                 ratios: Sequence[float] = (), excess_loss_db: float | None = None,
                 port_loss_db: Sequence[float] = (), port: int | None = None,
                 reach: str = "normal", kind: str = "fdh", site: str = "",
                 splices: int | None = None, connectors: int = 0,
                 attenuation_db: float = 0.0) -> str:  # fmt: skip
        """Add a splitter ``length_m`` of fiber from ``parent`` (on its output ``port``, which
        an unbalanced parent needs). Give a balanced ``split`` (``"1:32"``, ``"2:16"``) or the
        ``ratios`` of an unbalanced splitter or tap, in percent, with its data sheet's
        ``excess_loss_db`` or the ``port_loss_db`` of each output. ``splices`` counts the
        splices on the leg, in place of the budget's ``splices_per_run``, and ``connectors``
        the mated pairs along it besides the splitters' own (an ODF, a terminal's port);
        ``attenuation_db`` is a fixed attenuator on the leg, which every path through it loses
        at its most and at its least."""
        _kind(kind)
        if bool(split) == bool(ratios):
            raise PonError(f"Give splitter {name!r} a split such as 1:32 or the ratios of an "
                           "unbalanced splitter, not both.")  # fmt: skip
        attrs: dict = {"role": "splitter", "kind": kind, "site": site}
        if split:
            try:
                inputs, outputs = (int(x) for x in split.split(":"))
                pon_splitter(outputs, inputs=inputs)
            except ComponentError as e:
                raise PonError(f"Splitter {name!r}: {e}") from None
            except ValueError:
                raise PonError(
                    f"Splitter {name!r}: {split!r} is not a ratio such as 1:32."
                ) from None
            if reach not in ("normal", "extended"):
                raise PonError(f"“{reach}” is not a reach (use normal or extended).")
            attrs |= {"split": split, "reach": reach, "label": split}
        else:
            outputs = len(ratios)
            attrs |= {"ratios": tuple(float(r) for r in ratios),
                      "port_loss_db": _port_losses(name, ratios, excess_loss_db, port_loss_db),
                      "label": "/".join(f"{r:g}" for r in ratios)}  # fmt: skip
        used = self._attach(name, parent, length_m, port, splices, connectors, attenuation_db)
        self.graph.nodes[name].update(attrs)
        self._outputs[name] = outputs
        self._used[name] = set()
        step: dict = {"role": "splitter", "name": name, "parent": parent,
                      "length_m": float(length_m), "port": used}  # fmt: skip
        step |= _events(splices, connectors, attenuation_db)
        if split:
            step["split"] = split
            if reach != "normal":
                step["reach"] = reach
        else:
            step["ratios"] = [float(r) for r in ratios]
            if port_loss_db:
                step["port_loss_db"] = [float(x) for x in port_loss_db]
            else:
                step["excess_loss_db"] = float(excess_loss_db or 0.0)
        self.steps.append(step | _place(kind, site, "fdh"))
        return name

    def ont(self, name: str, parent: Hashable, *, length_m: float, port: int | None = None,
            kind: str = "premises", site: str = "", splices: int | None = None,
            connectors: int = 0, attenuation_db: float = 0.0) -> str:  # fmt: skip
        """Add an ONT ``length_m`` of fiber from ``parent``, on its output ``port``, with
        ``splices``, ``connectors`` and ``attenuation_db`` on the leg as ``splitter`` takes
        them."""
        _kind(kind)
        used = self._attach(name, parent, length_m, port, splices, connectors, attenuation_db)
        self.graph.nodes[name].update(role="ont", kind=kind, site=site, label=name.upper())
        self.steps.append({"role": "ont", "name": name, "parent": parent,
                           "length_m": float(length_m), "port": used}
                          | _events(splices, connectors, attenuation_db)
                          | _place(kind, site, "premises"))  # fmt: skip
        return name

    def spare_legs(self) -> dict[Hashable, int]:
        """The outputs with nothing on them, by splitter."""
        return {n: self._outputs[n] - len(self._used[n]) for n in self._outputs
                if n != self.olt and self._outputs[n] > len(self._used[n])}  # fmt: skip

    def splice_splitter(self, name: Hashable) -> Splitter:
        """Splitter ``name`` as equipment for a splice plan (``cabling.splices``): its inputs
        and outputs, and its ratios when it is unbalanced or a tap, so the splice diagram of
        its closure shows its pigtails.

        >>> odn = Odn()
        >>> odn.splitter("sp-1", "olt", split="2:32", length_m=2000, kind="cabinet")
        'sp-1'
        >>> odn.splitter("tap-1", "sp-1", ratios=(20, 80), excess_loss_db=0.4, length_m=300,
        ...              kind="closure")
        'tap-1'
        >>> odn.splice_splitter("sp-1").heading, odn.splice_splitter("tap-1").heading
        ('sp-1 · 2×32 splitter', 'tap-1 · 20/80 tap')
        """
        from ...cabling.splices import Splitter

        attrs = self.graph.nodes.get(name) if name in self.graph.nodes else None
        if attrs is None or attrs.get("role") != "splitter":
            raise PonError(f"{name!r} is not a splitter of this ODN.")
        if "ratios" in attrs:
            ratios = tuple(attrs["ratios"])
            return Splitter(str(name), len(ratios), ratios=ratios)
        inputs, outputs = (int(x) for x in str(attrs["split"]).split(":"))
        return Splitter(str(name), outputs, inputs)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Odn) and self._to_data() == other._to_data()

    __hash__ = None  # type: ignore[assignment]  # mutable, so unhashable

    def __repr__(self) -> str:
        return f"Odn({self.name or self.olt!r}, {len(self.steps)} legs)"

    def to_dict(self) -> dict:
        """The ODN as JSON-ready data under a ``format`` and ``schema`` header
        (``ictdesign.serialize``): the OLT, then each splitter and ONT in the order added."""
        from ...serialize import to_dict

        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Odn:
        """An ODN from ``to_dict`` data, rebuilt leg by leg, so every check runs again.
        Raises ``SerializationError``, a ``ValueError`` naming the leg that is wrong."""
        from ...serialize import from_dict

        return from_dict(data, cls)

    def to_json(self) -> str:
        """``to_dict()`` as JSON text."""
        return json.dumps(self.to_dict(), indent=1, ensure_ascii=False)

    def _to_data(self) -> dict:
        head = {"name": self.name} if self.name else {}
        head |= {"olt": self.olt} | _place(self.kind, self.site, "co")
        return head | {"legs": [dict(s) for s in self.steps]}

    @classmethod
    def _from_data(cls, data: dict, path: str) -> Odn:
        from ...serialize import SerializationError

        if not isinstance(data, dict):
            raise SerializationError(path, "expected an object (Odn).")
        unknown = set(data) - {"name", "olt", "kind", "site", "legs"}
        if unknown:
            raise SerializationError(path, f"unknown field(s) {', '.join(sorted(unknown))} "
                                           "for an Odn.")  # fmt: skip
        for key in ("name", "olt", "kind", "site"):
            if key in data and not isinstance(data[key], str):
                raise SerializationError(key, "expected text.")
        try:
            odn = cls(data.get("olt", "olt"), site=data.get("site", ""),
                      kind=data.get("kind", "co"), name=data.get("name", ""))  # fmt: skip
        except PonError as e:
            raise SerializationError("kind", str(e)) from None
        legs = data.get("legs", [])
        if not isinstance(legs, list):
            raise SerializationError("legs", "expected a list of legs.")
        for i, leg in enumerate(legs):
            where = f"legs[{i}]"
            if not isinstance(leg, dict):
                raise SerializationError(where, "a leg is an object.")
            leg = dict(leg)
            role = leg.pop("role", None)
            allowed = _SPLITTER_KEYS if role == "splitter" else _ONT_KEYS
            if role not in ("splitter", "ont"):
                raise SerializationError(f"{where}.role", "expected splitter or ont.")
            extra = set(leg) - allowed
            if extra:
                raise SerializationError(where, f"unknown field(s) {', '.join(sorted(extra))} "
                                                f"for a {role}.")  # fmt: skip
            try:
                (odn.splitter if role == "splitter" else odn.ont)(**leg)
            except PonError as e:
                raise SerializationError(where, str(e)) from None
            except TypeError as e:
                raise SerializationError(where, f"a {role} needs name, parent and length_m "
                                                f"({e}).") from None  # fmt: skip
        return odn

    @classmethod
    def _json_schema(cls) -> dict:
        text, number = {"type": "string"}, {"type": "number"}
        port = {"type": "integer", "minimum": 0}
        kind = {"enum": list(SITE_KINDS)}
        count = {"type": "integer", "minimum": 0}
        common = {"name": text, "parent": text, "length_m": number, "port": port, "kind": kind,
                  "site": text, "splices": count, "connectors": count,
                  "attenuation_db": number}  # fmt: skip
        splitter = {"type": "object", "required": ["role", "name", "parent", "length_m"],
                    "additionalProperties": False,
                    "properties": {"role": {"const": "splitter"}, **common, "split": text,
                                   "reach": {"enum": ["normal", "extended"]},
                                   "ratios": {"type": "array", "items": number},
                                   "excess_loss_db": number,
                                   "port_loss_db": {"type": "array", "items": number}}}  # fmt: skip
        ont = {"type": "object", "required": ["role", "name", "parent", "length_m"],
               "additionalProperties": False,
               "properties": {"role": {"const": "ont"}, **common}}  # fmt: skip
        return {"type": "object", "additionalProperties": False, "required": [],
                "properties": {"name": text, "olt": text, "kind": kind, "site": text,
                               "legs": {"type": "array",
                                        "items": {"anyOf": [splitter, ont]}}}}  # fmt: skip

    def _attach(self, name: str, parent: Hashable, length_m: float, port: int | None,
                splices: int | None = None, connectors: int = 0,
                attenuation_db: float = 0.0) -> int:  # fmt: skip
        if name in self.graph.nodes:
            raise PonError(f"There is already a node named {name!r}.")
        if parent not in self._outputs:
            raise PonError(f"{parent!r} is not the OLT or a splitter of this ODN.")
        if not 0 <= length_m <= 100_000:
            raise PonError(f"A leg of {length_m:g} m is out of range (0 to 100 km).")
        if (splices is not None and not 0 <= splices <= 100) or not 0 <= connectors <= 20:
            raise PonError(f"{name!r}: give 0 to 100 splices and 0 to 20 connectors on a leg.")
        if not 0 <= attenuation_db <= 30:
            raise PonError(f"{name!r}: an attenuator of {attenuation_db:g} dB is out of range "
                           "(0 to 30 dB).")  # fmt: skip
        used, outputs = self._used[parent], self._outputs[parent]
        unbalanced = "port_loss_db" in self.graph.nodes[parent]
        if port is None:
            if unbalanced:
                raise PonError(f"Name the output of unbalanced splitter {parent!r} that "
                               f"{name!r} hangs on (port 0 to {outputs - 1}).")  # fmt: skip
            port = min((p for p in range(outputs) if p not in used), default=outputs)
        if not 0 <= port < outputs:
            raise PonError(f"{parent!r} has no output {port} for {name!r}; it has {outputs}.")
        if port in used:
            raise PonError(f"Output {port} of {parent!r} is already in use.")
        used.add(port)
        tier = int(self.graph.nodes[parent].get("tier", 0)) + 1
        self.graph.add_node(name, tier=tier)
        self.graph.add_edge(parent, name, length_m=float(length_m), port=port,
                            **_events(splices, connectors, attenuation_db))  # fmt: skip
        return port


_SPLITTER_KEYS = {"name", "parent", "length_m", "port", "split", "ratios", "excess_loss_db",
                  "port_loss_db", "reach", "kind", "site", "splices", "connectors",
                  "attenuation_db"}  # fmt: skip
_ONT_KEYS = {"name", "parent", "length_m", "port", "kind", "site", "splices", "connectors",
             "attenuation_db"}  # fmt: skip


def _events(splices: int | None, connectors: int, attenuation_db: float = 0.0) -> dict:
    """A leg's own splice and connector counts and attenuator as data, each left out at its
    default."""
    return (({"splices": int(splices)} if splices is not None else {})
            | ({"connectors": int(connectors)} if connectors else {})
            | ({"attenuation_db": float(attenuation_db)} if attenuation_db else {}))  # fmt: skip


def _place(kind: str, site: str, default: str) -> dict:
    """The kind and site of a node as data, each left out at its default."""
    return ({"kind": kind} if kind != default else {}) | ({"site": site} if site else {})


def _kind(kind: str) -> None:
    if kind not in SITE_KINDS:
        raise PonError(f"“{kind}” is not a kind of site (use {', '.join(SITE_KINDS)}).")


def _port_losses(name, ratios, excess_loss_db, port_loss_db) -> list[float]:
    if len(ratios) < 2 or any(r <= 0 for r in ratios) or abs(sum(ratios) - 100) > 0.5:
        raise PonError(f"Splitter {name!r}: give two or more positive ratios that add up to "
                       "100 %.")  # fmt: skip
    if port_loss_db:
        if len(port_loss_db) != len(ratios):
            raise PonError(f"Splitter {name!r}: give one port_loss_db per output.")
        return [float(x) for x in port_loss_db]
    if excess_loss_db is None:
        raise PonError(f"Splitter {name!r}: G.671 sets no losses for an unbalanced splitter or "
                       "tap; give its data sheet's excess_loss_db or port_loss_db.")  # fmt: skip
    if not 0 <= excess_loss_db <= 5:
        raise PonError(f"Splitter {name!r}: an excess loss of {excess_loss_db:g} dB is out of "
                       "range (0 to 5 dB).")  # fmt: skip
    return [-10 * math.log10(r / 100) + excess_loss_db for r in ratios]


def centralized(outputs: int, feeder_m: float, *, distribution_m: float = 0.0,
                drop_m: float = 50.0, onts: int | None = None,
                olt: str = "olt") -> Odn:  # fmt: skip
    """One 1:``outputs`` splitter in a fiber distribution hub ``feeder_m`` from the OLT, and
    ``onts`` ONTs (all its outputs by default) each ``distribution_m`` plus ``drop_m`` away.
    The rest of the outputs are spare."""
    odn = Odn(olt, site="CO")
    odn.splitter("fdh-1", olt, split=f"1:{outputs}", length_m=feeder_m, kind="fdh",
                 site="FDH 1")  # fmt: skip
    count = outputs if onts is None else onts
    if not 0 < count <= outputs:
        raise PonError(f"A 1:{outputs} serves 1 to {outputs} ONTs, not {count}.")
    for i in range(1, count + 1):
        odn.ont(f"ont-{i}", "fdh-1", length_m=distribution_m + drop_m)
    return odn


def cascaded(splits: Sequence[int], feeder_m: float, *, distribution_m: Sequence[float] = (),
             drop_m: float = 50.0, onts: int | None = None, olt: str = "olt") -> Odn:  # fmt: skip
    """Splitters in stages, as ``gpon`` builds them: the first in a cabinet ``feeder_m`` from
    the OLT, each later stage on every output of the one before, ``distribution_m`` apart (one
    length per gap), the last in terminals; then ``onts`` ONTs (every output by default),
    ``drop_m`` from the terminals, filling one terminal before the next."""
    if not splits:
        raise PonError("Give at least one splitter stage.")
    if len(distribution_m) not in (0, len(splits) - 1):
        raise PonError("Give one distribution length per gap between splitter stages.")
    gaps = list(distribution_m) or [0.0] * (len(splits) - 1)
    odn = Odn(olt, site="CO")
    level: list[str] = [olt]
    for stage, ratio in enumerate(splits):
        last = stage == len(splits) - 1
        kind = "terminal" if last and len(splits) > 1 else ("cabinet" if stage == 0 else "closure")
        nxt: list[str] = []
        for parent in level:
            fan = 1 if parent == olt else splits[stage - 1]
            for _ in range(fan):
                name = f"s{stage + 1}-{len(nxt) + 1}"
                odn.splitter(name, parent, split=f"1:{ratio}",
                             length_m=feeder_m if stage == 0 else gaps[stage - 1], kind=kind,
                             site=name.upper())  # fmt: skip
                nxt.append(name)
        level = nxt
    capacity = len(level) * splits[-1]
    count = capacity if onts is None else onts
    if not 0 < count <= capacity:
        raise PonError(f"These stages serve 1 to {capacity} ONTs, not {count}.")
    for i in range(count):
        odn.ont(f"ont-{i + 1}", level[i // splits[-1]], length_m=drop_m)
    return odn


def tapped(taps: Sequence[float], terminal_split: int, *, feeder_m: float, spacing_m: float,
           excess_loss_db: float, drop_m: float = 50.0, olt: str = "olt") -> Odn:  # fmt: skip
    """A chain of taps along one fiber: the first ``feeder_m`` from the OLT, the rest
    ``spacing_m`` apart. Tap ``i`` sends ``taps[i]`` percent of its power (output 0) to a
    1:``terminal_split`` terminal beside it and the rest (output 1) on down the chain, whose
    end feeds one more terminal. Every terminal serves ``terminal_split`` ONTs ``drop_m``
    away. ``excess_loss_db`` is each tap's excess loss, from its data sheet."""
    if not taps:
        raise PonError("Give at least one tap ratio.")
    odn = Odn(olt, site="CO")
    parent, port = olt, None
    terminals = []
    for i, pct in enumerate(taps, 1):
        if not 0 < pct < 100:
            raise PonError(f"A tap sends 0 to 100 % of its power to its drop, not {pct:g} %.")
        tap = odn.splitter(f"tap-{i}", parent, ratios=(pct, 100 - pct),
                           excess_loss_db=excess_loss_db, port=port,
                           length_m=feeder_m if i == 1 else spacing_m, kind="closure",
                           site=f"CLOSURE {i}")  # fmt: skip
        terminals.append(odn.splitter(f"t{i}", tap, split=f"1:{terminal_split}", port=0,
                                      length_m=0.0, kind="terminal",
                                      site=f"CLOSURE {i}"))  # fmt: skip
        parent, port = tap, 1
    end = len(taps) + 1
    terminals.append(odn.splitter(f"t{end}", parent, split=f"1:{terminal_split}", port=port,
                                  length_m=spacing_m, kind="terminal",
                                  site=f"TERMINAL {end}"))  # fmt: skip
    n = 0
    for t in terminals:
        for _ in range(terminal_split):
            n += 1
            odn.ont(f"ont-{n}", t, length_m=drop_m)
    return odn


__all__ = ["SITE_KINDS", "Odn", "cascaded", "centralized", "tapped"]
