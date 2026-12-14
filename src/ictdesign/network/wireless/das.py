"""Passive DAS trees: a source (a BDA or a head-end port) feeding coax, splitters, couplers,
pads and in-line two-ports out to antennas, with the level at every node in both directions,
couplers balanced for an even spread, and the problems a design review looks for.

A tree is written as one line, the way a riser diagram reads, and reads back from it. Each
element is a token; ``>`` runs one into the next, and a splitter or coupler opens a group with
a branch per output, ``|`` between them (a coupler's tap first, then its through port):

>>> t = parse("BDA 33dBm/4 > coax:7/8:30 > tap:10(coax:1/2:15 > ant:ceiling-omni:A1 | "
...           "coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A2 | "
...           "coax:1/2:12 > ant:ceiling-omni:A3))")
>>> str(t) == ("BDA 33dBm/4 > coax:7/8:30 > tap:10(coax:1/2:15 > ant:ceiling-omni:A1 | "
...            "coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A2 | "
...            "coax:1/2:12 > ant:ceiling-omni:A3))")
True

Downlink, the source's composite power is shared by its carriers; each antenna gets what the
path leaves, and radiates that plus its gain:

>>> d = downlink(t, mhz=860)
>>> [(a.name, a.per_channel_dbm, a.eirp_per_channel_dbm) for a in d.antennas]
[('A1', 14.79, 17.79), ('A2', 20.13, 23.13), ('A3', 20.0, 23.0)]
>>> d.spread_db
5.34

``balance()`` chooses each coupler's value from the ones the library has, for the least spread:

>>> b = balance(t, mhz=860)
>>> str(b.tree).split(" > ")[2][:6], b.spread_db
('tap:6(', 0.54)

Uplink, the same path runs backward at the uplink frequency, ahead of the BDA's own noise
figure, so each antenna sees the BDA through the path's loss:

>>> u = uplink(t, mhz=815, bda_noise_figure_db=5.0)
>>> [(a.name, a.path_gain_db, a.noise_figure_db) for a in u.antennas]
[('A1', -12.14, 17.14), ('A2', -6.77, 11.77), ('A3', -6.9, 11.9)]

``check()`` finds what a review would: parts outside their band or overdriven, unrated or
poor PIM where the power is high, antennas outside their band, and a spread over the target:

>>> [p.kind for p in check(t, downlink_mhz=860, max_spread_db=3.0)]
['spread']
"""

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace

from ...copper.media import CableError
from ...errors import ICTDesignError
from .antennas import AntennaError, AntennaType, antenna
from .passives import Attenuator, PassiveError, coax, coupler, couplers, pim_dbm, splitter
from .passives import check as check_part
from .problems import Problem
from .rf import Stage, cascade, noise_floor_dbm, per_channel_dbm

__all__ = [
    # elements
    "Source", "Cable", "Loss", "Pad", "Amp", "Split", "Tap", "Ant", "Element", "Tree",
    # results
    "AntennaLevel", "Downlink", "UplinkLevel", "Uplink", "Balance",
    # functions
    "parse", "downlink", "uplink", "balance", "check", "tolerance_spread_db", "intermod",
    "DASError",
]  # fmt: skip


class DASError(ICTDesignError):
    """A tree that can't be built, read or worked out."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


def _num(x: float) -> str:
    return f"{x:g}"


# --- elements ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Source:
    """What feeds the tree: a BDA or head-end port with its downlink composite power, shared by
    ``carriers`` equal carriers."""

    name: str
    composite_dbm: float
    carriers: int = 1

    def __post_init__(self):
        if self.carriers < 1 or not re.fullmatch(r"[\w.-]+", self.name):
            raise DASError("A source has a one-word name and at least one carrier.")

    @property
    def per_channel_dbm(self) -> float:
        return per_channel_dbm(self.composite_dbm, self.carriers)

    def __str__(self) -> str:
        return f"{self.name} {_num(self.composite_dbm)}dBm/{self.carriers}"


@dataclass(frozen=True, slots=True)
class Cable:
    """``length_m`` of coax (a ``passives.coax`` size or a maker's row), then ``next``."""

    coax: str
    length_m: float
    next: Element

    def __post_init__(self):
        if self.length_m < 0:
            raise DASError("A cable length cannot be negative.")
        try:
            coax(self.coax)
        except PassiveError as e:
            raise DASError(str(e)) from None

    def loss_db(self, mhz: float) -> float:
        try:
            return coax(self.coax).insertion_loss_db(mhz, self.length_m)
        except (PassiveError, CableError) as e:
            raise DASError(str(e)) from None

    def token(self) -> str:
        return f"coax:{self.coax}:{_num(self.length_m)}"


@dataclass(frozen=True, slots=True)
class Loss:
    """A fixed loss with no rating of its own (connectors, a jumper, a surge arrester)."""

    loss_db: float
    next: Element

    def __post_init__(self):
        if self.loss_db < 0:
            raise DASError("A loss cannot be negative; use an Amp for gain.")

    def token(self) -> str:
        return f"loss:{_num(self.loss_db)}"


@dataclass(frozen=True, slots=True)
class Pad:
    """A fixed attenuator, rated for ``power_w``."""

    loss_db: float
    power_w: float
    next: Element

    @property
    def part(self) -> Attenuator:
        return Attenuator(f"{_num(self.loss_db)} dB pad", self.loss_db, self.power_w)

    def token(self) -> str:
        return f"pad:{_num(self.loss_db)}:{_num(self.power_w)}"


@dataclass(frozen=True, slots=True)
class Amp:
    """An in-line two-port, both ways (a line amplifier, a fiber-fed remote, an RF over fiber
    link): its gain, noise figure and input IP3 (uplink), and the most composite power it puts
    out (downlink). In the text form, ``amp:gain:nf[:max_output[:iip3]]``, with ``-`` for a
    maximum output not given."""

    gain_db: float
    noise_figure_db: float
    next: Element
    max_output_dbm: float | None = None
    iip3_dbm: float | None = None

    def token(self) -> str:
        out = f"amp:{_num(self.gain_db)}:{_num(self.noise_figure_db)}"
        if self.max_output_dbm is not None or self.iip3_dbm is not None:
            out += ":" + ("-" if self.max_output_dbm is None else _num(self.max_output_dbm))
        return out + (f":{_num(self.iip3_dbm)}" if self.iip3_dbm is not None else "")


@dataclass(frozen=True, slots=True)
class Split:
    """A splitter of ``len(branches)`` ways, of a ``passives`` family."""

    branches: tuple[Element, ...]
    family: str = "das"

    def __post_init__(self):
        try:
            splitter(len(self.branches), self.family)
        except PassiveError as e:
            raise DASError(str(e)) from None

    @property
    def part(self):
        return splitter(len(self.branches), self.family)

    def token(self) -> str:
        fam = "" if self.family == "das" else f":{self.family}"
        return f"split:{len(self.branches)}{fam}"


@dataclass(frozen=True, slots=True)
class Tap:
    """A directional coupler of ``coupling_db``: ``tap`` takes the coupled share, ``through``
    the rest."""

    coupling_db: float
    tap: Element
    through: Element
    family: str = "das"

    def __post_init__(self):
        try:
            coupler(self.coupling_db, self.family)
        except PassiveError as e:
            raise DASError(str(e)) from None

    @property
    def part(self):
        return coupler(self.coupling_db, self.family)

    def token(self) -> str:
        fam = "" if self.family == "das" else f":{self.family}"
        return f"tap:{_num(self.coupling_db)}{fam}"


@dataclass(frozen=True, slots=True)
class Ant:
    """An antenna of a type (an ``antennas`` slug, or an ``AntennaType`` you read from a file),
    named so its levels can be found, and the ``offset_db`` its EIRP is meant to sit above (or,
    negative, below) the others: a stairwell or elevator antenna set apart on purpose. Balance
    and spread count EIRP less the offset. In the text form, ``ant:type:name[:offset]``."""

    type: str | AntennaType
    name: str
    offset_db: float = 0.0

    def __post_init__(self):
        if not re.fullmatch(r"[\w.-]+", self.name):
            raise DASError(f"An antenna name is one word: {self.name!r}.")
        if isinstance(self.type, str):
            try:
                antenna(self.type)
            except AntennaError as e:
                raise DASError(str(e)) from None

    @property
    def antenna(self) -> AntennaType:
        return antenna(self.type) if isinstance(self.type, str) else self.type

    def token(self) -> str:
        slug = self.type if isinstance(self.type, str) else self.type.slug
        offset = f":{_num(self.offset_db)}" if self.offset_db else ""
        return f"ant:{slug}:{self.name}{offset}"


Element = Cable | Loss | Pad | Amp | Split | Tap | Ant


def _children(e: Element) -> tuple[Element, ...]:
    if isinstance(e, Split):
        return e.branches
    if isinstance(e, Tap):
        return (e.tap, e.through)
    if isinstance(e, Ant):
        return ()
    return (e.next,)


def _text(e: Element) -> str:
    if isinstance(e, Ant):
        return e.token()
    kids = _children(e)
    if isinstance(e, Split | Tap):
        return e.token() + "(" + " | ".join(_text(k) for k in kids) + ")"
    return e.token() + " > " + _text(kids[0])


@dataclass(frozen=True, slots=True)
class Tree:
    """A source and what it feeds."""

    source: Source
    root: Element

    def __post_init__(self):
        names = [a.name for a in self.antennas()]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise DASError(f"Antenna names must be unique: {', '.join(dupes)}.")

    def __str__(self) -> str:
        return f"{self.source} > {_text(self.root)}"

    def antennas(self) -> list[Ant]:
        """Every antenna, in the order the text form lists them."""
        return [e for e, _ in _walk(self.root) if isinstance(e, Ant)]


def _next_ref(ref: str) -> str:
    head, _, last = ref.rpartition(".")
    return f"{head}.{int(last) + 1}" if head else str(int(last) + 1)


def _branch_ref(ref: str, i: int) -> str:
    return f"{ref}.{i}.1"


def _walk(e: Element, ref: str = "1") -> Iterator[tuple[Element, str]]:
    """Every element with its position: ``1``, ``2`` … down the line from the source, and
    ``3.2.1`` for the first element of a splitter's or coupler's second branch at ``3``."""
    yield e, ref
    kids = _children(e)
    if isinstance(e, Split | Tap):
        for i, k in enumerate(kids, 1):
            yield from _walk(k, _branch_ref(ref, i))
    elif kids:
        yield from _walk(kids[0], _next_ref(ref))


# --- the text form ----------------------------------------------------------------------------

_TOKEN = re.compile(r"\s*(\(|\)|\||>|[^\s()|>]+)")


def _tokens(text: str) -> list[str]:
    out, pos = [], 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            break
        out.append(m.group(1))
        pos = m.end()
    if text[pos:].strip():
        raise DASError(f"Can't read the tree from {text[pos:]!r}.")
    return out


def _floats(fields: list[str], token: str, count: tuple[int, int]) -> list[float]:
    if not count[0] <= len(fields) <= count[1]:
        raise DASError(f"{token!r} has the wrong number of fields.")
    try:
        return [float(f) for f in fields]
    except ValueError:
        raise DASError(f"{token!r} gives a value that is not a number.") from None


class _Reader:
    def __init__(self, tokens: list[str]):
        self.t, self.i = tokens, 0

    def peek(self) -> str | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, want: str | None = None) -> str:
        tok = self.peek()
        if tok is None or (want is not None and tok != want):
            raise DASError(f"Expected {want or 'more'} at {' '.join(self.t[self.i :])!r}.")
        self.i += 1
        return tok

    def chain(self) -> Element:
        tok = self.take()
        kind, _, rest = tok.partition(":")
        fields = rest.split(":") if rest else []
        if kind in ("split", "tap"):
            family = fields[1] if len(fields) > 1 else "das"
            self.take("(")
            branches = [self.chain()]
            while self.peek() == "|":
                self.take("|")
                branches.append(self.chain())
            self.take(")")
            if kind == "split":
                if int(_floats(fields[:1], tok, (1, 1))[0]) != len(branches):
                    raise DASError(f"{tok!r} has {len(branches)} branches.")
                return Split(tuple(branches), family)
            if len(branches) != 2:
                raise DASError(f"{tok!r} has a tap and a through branch, not {len(branches)}.")
            return Tap(_floats(fields[:1], tok, (1, 1))[0], branches[0], branches[1], family)
        if kind == "ant":
            if len(fields) not in (2, 3):
                raise DASError(f"An antenna is ant:type:name[:offset_db], not {tok!r}.")
            offset = _floats(fields[2:], tok, (1, 1))[0] if len(fields) == 3 else 0.0
            return Ant(fields[0], fields[1], offset)
        self.take(">")
        nxt = self.chain()
        if kind == "coax":
            if len(fields) != 2:
                raise DASError(f"A cable is coax:size:length_m, not {tok!r}.")
            return Cable(fields[0], _floats(fields[1:], tok, (1, 1))[0], nxt)
        if kind == "loss":
            return Loss(_floats(fields, tok, (1, 1))[0], nxt)
        if kind == "pad":
            db, w = _floats(fields, tok, (2, 2))
            return Pad(db, w, nxt)
        if kind == "amp":
            if not 2 <= len(fields) <= 4:
                raise DASError(f"An amplifier is amp:gain:nf[:max_output[:iip3]], not {tok!r}.")
            gain, nf = _floats(fields[:2], tok, (2, 2))
            extra: list[float | None] = [
                None if f == "-" else _floats([f], tok, (1, 1))[0] for f in fields[2:]
            ]
            return Amp(gain, nf, nxt, *extra)
        raise DASError(f"Unknown element {tok!r}.")


def parse(text: str) -> Tree:
    """A tree from its one-line text form: ``NAME <dBm>dBm/<carriers> > …``."""
    tokens = _tokens(text)
    if len(tokens) < 3:
        raise DASError("A tree is a source, '>', then what it feeds.")
    m = re.fullmatch(r"(-?[\d.]+)dBm/(\d+)", tokens[1])
    if not m:
        raise DASError(f"A source gives its power as <dBm>dBm/<carriers>, not {tokens[1]!r}.")
    r = _Reader(tokens[2:])
    r.take(">")
    root = r.chain()
    if r.peek() is not None:
        raise DASError(f"Can't read the tree from {' '.join(r.t[r.i :])!r}.")
    return Tree(Source(tokens[0], float(m.group(1)), int(m.group(2))), root)


# --- levels -----------------------------------------------------------------------------------


def _step_gain_db(e: Element, mhz: float, branch: int = 0) -> float:
    """The gain (negative for a loss) from an element's input to its ``branch`` output."""
    if isinstance(e, Cable):
        return -e.loss_db(mhz)
    if isinstance(e, Loss | Pad):
        return -e.loss_db
    if isinstance(e, Amp):
        return e.gain_db
    if isinstance(e, Split):
        return -e.part.loss_db()
    if isinstance(e, Tap):
        return -e.part.loss_db("tap" if branch == 0 else "through")
    return 0.0


def _paths_from(e: Element, trail: list, ref: str = "1"
                ) -> Iterator[tuple[Ant, list[tuple[Element, int, str]]]]:  # fmt: skip
    """Each antenna with the elements (and branch taken) from the source down to it."""
    if isinstance(e, Ant):
        yield e, trail
        return
    kids = _children(e)
    if isinstance(e, Split | Tap):
        for i, k in enumerate(kids):
            yield from _paths_from(k, [*trail, (e, i, ref)], _branch_ref(ref, i + 1))
    else:
        yield from _paths_from(kids[0], [*trail, (e, 0, ref)], _next_ref(ref))


@dataclass(frozen=True, slots=True)
class AntennaLevel:
    """One antenna's downlink: the composite and per-channel power at its port, what it
    radiates per channel at its peak gain, and the offset it is meant to sit at."""

    name: str
    composite_dbm: float
    per_channel_dbm: float
    eirp_per_channel_dbm: float
    offset_db: float = 0.0

    @property
    def balanced_dbm(self) -> float:
        """The EIRP per channel less the antenna's offset: what balance evens out."""
        return _round(self.eirp_per_channel_dbm - self.offset_db)


@dataclass(frozen=True, slots=True)
class Downlink:
    """The downlink of a tree at ``mhz``: every antenna's level, and the composite power at the
    input of every element (by its position)."""

    mhz: float
    antennas: tuple[AntennaLevel, ...]
    inputs_dbm: dict[str, float]

    @property
    def spread_db(self) -> float:
        """The difference between the strongest and the weakest antenna's EIRP, each less its
        offset."""
        e = [a.balanced_dbm for a in self.antennas]
        return _round(max(e) - min(e)) if e else 0.0

    def antenna(self, name: str) -> AntennaLevel:
        for a in self.antennas:
            if a.name == name:
                return a
        raise DASError(f"No antenna {name!r} in the tree.")


def downlink(tree: Tree, *, mhz: float) -> Downlink:
    """The downlink levels at ``mhz`` (check a band at its highest downlink frequency, where
    coax loses most)."""
    inputs: dict[str, float] = {}
    out = []
    for ant, trail in _paths_from(tree.root, []):
        level = tree.source.composite_dbm
        for el, branch, ref in trail:
            inputs.setdefault(ref, _round(level))
            level += _step_gain_db(el, mhz, branch)
        a = ant.antenna
        per_ch = level - (tree.source.composite_dbm - tree.source.per_channel_dbm)
        gain = a.peak_gain_dbi(mhz) if a.covers(mhz) else a.gain_dbi
        out.append(AntennaLevel(ant.name, _round(level), _round(per_ch), _round(per_ch + gain),
                                ant.offset_db))  # fmt: skip
    return Downlink(mhz, tuple(out), inputs)


@dataclass(frozen=True, slots=True)
class UplinkLevel:
    """One antenna's uplink: the gain of the path from its port to the source (negative for a
    loss), the noise figure of everything from its port on, the source included (with the
    noise every other branch funnels into the BDA), and the input IP3 of the two-ports on the
    way (None where none gives one)."""

    name: str
    path_gain_db: float
    noise_figure_db: float
    iip3_dbm: float | None = None

    def noise_floor_dbm(self, bandwidth_hz: float) -> float:
        """The uplink noise floor referred to this antenna's port: kTB raised by its noise
        figure, the level a talk-back signal there is graded against."""
        return noise_floor_dbm(bandwidth_hz=bandwidth_hz, noise_figure_db=self.noise_figure_db)


@dataclass(frozen=True, slots=True)
class Uplink:
    """The uplink of a tree at ``mhz``: every antenna's path gain and noise figure, and how far
    the noise the tree delivers to the BDA's input rises above kTB (``funneling_db``: 0 for a
    passive tree, which delivers kTB whatever its loss)."""

    mhz: float
    antennas: tuple[UplinkLevel, ...]
    funneling_db: float = 0.0

    def antenna(self, name: str) -> UplinkLevel:
        for a in self.antennas:
            if a.name == name:
                return a
        raise DASError(f"No antenna {name!r} in the tree.")


def _excess_noise(e: Element, mhz: float) -> float:
    """The noise ``e`` delivers at its source-side port above kT, in units of kT. A passive
    part at ambient passes kT on whatever its loss, so only amplified noise is excess, and
    branches that meet at a splitter or coupler add (noise funneling)."""
    if isinstance(e, Ant):
        return 0.0
    kids = _children(e)
    if isinstance(e, Split | Tap):
        return sum(
            _excess_noise(k, mhz) * 10 ** (_step_gain_db(e, mhz, i) / 10)
            for i, k in enumerate(kids)
        )
    below = _excess_noise(kids[0], mhz)
    g = 10 ** (_step_gain_db(e, mhz) / 10)
    if isinstance(e, Amp):
        return (below + 10 ** (e.noise_figure_db / 10)) * g - 1
    return below * g


def uplink(tree: Tree, *, mhz: float, bda_noise_figure_db: float) -> Uplink:
    """The uplink at ``mhz``: each antenna's path back to the source, its losses and two-ports
    ahead of the source's (the BDA's) ``bda_noise_figure_db``. Passive loss ahead of a receiver
    adds to its noise figure decibel for decibel. Where amplified branches meet, their noise
    adds at the BDA (N equal branches raise it about 10·log N), so each antenna's noise figure
    counts the noise of the whole tree, not only its own path."""
    excess = _excess_noise(tree.root, mhz)
    total = excess + 10 ** (bda_noise_figure_db / 10)  # at the BDA's output, in kT·G units
    out = []
    for ant, trail in _paths_from(tree.root, []):
        stages = []
        for el, branch, ref in reversed(trail):
            g = _step_gain_db(el, mhz, branch)
            if isinstance(el, Amp):
                stages.append(Stage(ref, g, el.noise_figure_db, el.iip3_dbm))
            else:
                stages.append(Stage.loss(ref, -g))
        stages.append(Stage(tree.source.name, 0.0, bda_noise_figure_db))
        c = cascade(stages)
        nf_db = _round(10 * math.log10(total) - c.gain_db)
        out.append(UplinkLevel(ant.name, c.gain_db, nf_db, c.iip3_dbm))
    return Uplink(mhz, tuple(out), _round(10 * math.log10(1 + excess)))


# --- balance ----------------------------------------------------------------------------------


def _taps(e: Element) -> Iterator[str]:
    for el, r in _walk(e):
        if isinstance(el, Tap):
            yield r


def _replace_at(e: Element, target: str, coupling_db: float, ref: str = "1") -> Element:
    if ref == target and isinstance(e, Tap):
        return replace(e, coupling_db=coupling_db)
    if isinstance(e, Split):
        return replace(e, branches=tuple(_replace_at(k, target, coupling_db, _branch_ref(ref, i))
                                         for i, k in enumerate(e.branches, 1)))  # fmt: skip
    if isinstance(e, Tap):
        tap = _replace_at(e.tap, target, coupling_db, _branch_ref(ref, 1))
        through = _replace_at(e.through, target, coupling_db, _branch_ref(ref, 2))
        return replace(e, tap=tap, through=through)
    if isinstance(e, Ant):
        return e
    return replace(e, next=_replace_at(e.next, target, coupling_db, _next_ref(ref)))


def _tap_at(root: Element, ref: str) -> Tap:
    for e, r in _walk(root):
        if r == ref and isinstance(e, Tap):
            return e
    raise DASError(f"No coupler at {ref}.")


@dataclass(frozen=True, slots=True)
class Balance:
    """A balanced tree, its spread, the couplers changed (position: new value), and the most
    its spread can reach within the couplers' tolerance."""

    tree: Tree
    spread_db: float
    changed: dict[str, float]
    worst_spread_db: float = 0.0


def balance(tree: Tree, *, mhz: float, passes: int = 10) -> Balance:
    """The tree with each coupler's value chosen, from those its family has, for the least
    spread of antenna EIRP at ``mhz``: one coupler at a time, until no change helps."""
    current = tree
    best = downlink(current, mhz=mhz).spread_db
    changed: dict[str, float] = {}
    for _ in range(passes):
        improved = False
        for ref in list(_taps(current.root)):
            el = _tap_at(current.root, ref)
            for c in couplers(el.family):
                if c.coupling_db == el.coupling_db:
                    continue
                trial = Tree(current.source, _replace_at(current.root, ref, c.coupling_db))
                spread = downlink(trial, mhz=mhz).spread_db
                if spread < best - 1e-9:
                    best, current, improved = spread, trial, True
                    changed[ref] = c.coupling_db
                    el = _tap_at(current.root, ref)
        if not improved:
            break
    return Balance(current, best, changed, tolerance_spread_db(current, mhz=mhz))


# --- checks -----------------------------------------------------------------------------------


def check(tree: Tree, *, downlink_mhz: float, uplink_mhz: float | None = None,
          max_spread_db: float = 6.0, pim_required_dbc: float | None = None,
          pim_power_dbm: float = 33.0,
          min_eirp_dbm: float | None = None) -> list[Problem]:  # fmt: skip
    """What a review of the tree would find at ``downlink_mhz`` (and ``uplink_mhz``): parts
    outside their band or fed more than their rating, PIM worse than ``pim_required_dbc``, a
    part with no PIM rating fed more than ``pim_power_dbm``, an amplifier driven past its
    output, antennas that don't cover the band or radiate under ``min_eirp_dbm`` per channel,
    and an antenna spread over ``max_spread_db``."""
    found: list[Problem] = []
    for el, ref in _walk(tree.root):
        if isinstance(el, Cable):
            top = getattr(coax(el.coax), "max_mhz", None)  # a maker's row has none
            for mhz in (downlink_mhz, uplink_mhz):
                if mhz is not None and top is not None and mhz > top:
                    msg = f"The {el.coax} coax at {ref} is used up to {top:g} MHz, not {mhz:g}."
                    found.append(Problem("frequency", msg, (ref,)))
    if found:
        return found  # no levels to work out through a cable used past its cutoff
    d = downlink(tree, mhz=downlink_mhz)
    for el, ref in _walk(tree.root):
        composite = d.inputs_dbm.get(ref)
        part = el.part if isinstance(el, Split | Tap | Pad) else None
        if part is not None and composite is not None:
            problems = check_part(part, mhz=downlink_mhz, composite_dbm=composite,
                                  pim_required_dbc=pim_required_dbc)  # fmt: skip
            if uplink_mhz is not None:
                problems += check_part(part, mhz=uplink_mhz)
            found += [replace(p, refs=(ref, *p.refs)) for p in problems]
            unrated = pim_required_dbc is None and part.pim_dbc is None
            if unrated and composite > pim_power_dbm:
                msg = (f"{part.name} at {ref} has no PIM rating and is fed {composite:g} dBm; "
                       f"use a PIM-rated part above {pim_power_dbm:g} dBm.")  # fmt: skip
                found.append(Problem("pim", msg, (ref,)))
        if isinstance(el, Amp) and el.max_output_dbm is not None and composite is not None:
            out = composite + el.gain_db
            if out > el.max_output_dbm:
                msg = (
                    f"The amplifier at {ref} would put out {out:g} dBm composite; it is "
                    f"rated {el.max_output_dbm:g} dBm. Pad its input or lower the source."
                )
                found.append(Problem("overdrive", msg, (ref,)))
        if isinstance(el, Ant):
            kind = el.antenna
            for mhz in (downlink_mhz, uplink_mhz):
                if mhz is not None and not kind.covers(mhz):
                    lo_mhz, hi_mhz = kind.mhz
                    msg = (f"{el.name} ({kind.name}) covers {lo_mhz:g} to {hi_mhz:g} MHz, "
                           f"not {mhz:g} MHz.")  # fmt: skip
                    found.append(Problem("frequency", msg, (el.name,)))
    if min_eirp_dbm is not None:
        for lvl in d.antennas:
            if lvl.balanced_dbm < min_eirp_dbm:
                need = min_eirp_dbm + lvl.offset_db
                msg = (f"{lvl.name} radiates {lvl.eirp_per_channel_dbm:g} dBm per channel; the "
                       f"design needs {need:g} dBm.")  # fmt: skip
                found.append(Problem("level", msg, (lvl.name,)))
    if d.spread_db > max_spread_db:
        hi = max(d.antennas, key=lambda x: x.balanced_dbm)
        lo = min(d.antennas, key=lambda x: x.balanced_dbm)
        msg = (f"Antenna EIRP spreads {d.spread_db:g} dB ({hi.name} to {lo.name}); the target "
               f"is {max_spread_db:g} dB. balance() can choose the couplers.")  # fmt: skip
        found.append(Problem("spread", msg, (hi.name, lo.name), "warning"))
    else:
        worst = tolerance_spread_db(tree, mhz=downlink_mhz)
        if worst > max_spread_db:
            msg = (
                f"Antenna EIRP spreads {d.spread_db:g} dB nominally, but up to {worst:g} dB "
                f"within the couplers' tolerance; the target is {max_spread_db:g} dB."
            )
            found.append(Problem("tolerance", msg, severity="warning"))
    return found


# --- coupler tolerance --------------------------------------------------------------------------


def _through_db(coupling_db: float, excess_db: float) -> float:
    return -10 * math.log10(1 - 10 ** (-coupling_db / 10)) + excess_db


def tolerance_spread_db(tree: Tree, *, mhz: float) -> float:
    """The most the antennas' EIRP (less offsets) can spread when each coupler's coupling is
    anywhere within its ``tolerance_db``: each antenna's best and worst case taken alone, so
    an upper bound on the spread a built system can show."""
    d = downlink(tree, mhz=mhz)
    highs, lows = [], []
    for ant, trail in _paths_from(tree.root, []):
        level = d.antenna(ant.name).balanced_dbm
        up = down = 0.0
        for el, branch, _ in trail:
            if not isinstance(el, Tap):
                continue
            part = el.part
            tol, excess = part.tolerance_db, part.excess_db
            if branch == 0:  # the tap: coupling ± tolerance
                up += tol
                down += tol
            else:  # through: the tap taking less leaves more
                nominal = _through_db(part.coupling_db, excess)
                up += nominal - _through_db(part.coupling_db + tol, excess)
                down += _through_db(max(part.coupling_db - tol, 0.1), excess) - nominal
        highs.append(level + up)
        lows.append(level - down)
    return _round(max(highs) - min(lows)) if highs else 0.0


# --- intermodulation into the uplink ------------------------------------------------------------


def _products(carriers_mhz) -> list[tuple[float, float, float]]:
    """Every third-order product 2f1 − f2 of two carriers, with the carriers that make it."""
    found = []
    for f1 in carriers_mhz:
        for f2 in carriers_mhz:
            if f1 != f2:
                found.append((_round(2 * f1 - f2), f1, f2))
    return sorted(set(found))


def intermod(tree: Tree, *, carriers_mhz, uplink_mhz, bandwidth_hz: float,
             bda_noise_figure_db: float, margin_db: float = 0.0) -> list[Problem]:  # fmt: skip
    """The third-order PIM products (2f1 − f2, 2f2 − f1) of the downlink ``carriers_mhz`` that
    fall in an ``uplink_mhz`` band (a list of ``(low, high)``) and reach the BDA's uplink within
    ``margin_db`` of its noise floor in ``bandwidth_hz``: each rated part's product at its
    per-carrier input level (``passives.pim_dbm``), carried back to the BDA by the path's loss
    at the product's frequency. Parts with no PIM rating are ``check()``'s concern."""
    carriers = sorted({float(f) for f in carriers_mhz})
    if len(carriers) < 2:
        return []
    bands = [(float(lo), float(hi)) for lo, hi in uplink_mhz]
    floor = noise_floor_dbm(bandwidth_hz=bandwidth_hz, noise_figure_db=bda_noise_figure_db)
    in_band = [(f, f1, f2) for f, f1, f2 in _products(carriers)
               if any(lo <= f <= hi for lo, hi in bands)]  # fmt: skip
    if not in_band:
        return []
    src = tree.source
    down = downlink(tree, mhz=carriers[0])
    found = []
    for f, f1, f2 in in_band:
        back = downlink(tree, mhz=f)
        for el, ref in _walk(tree.root):
            part = el.part if isinstance(el, Split | Tap | Pad) else None
            rating = getattr(part, "pim_dbc", None)
            if part is None or rating is None or ref not in down.inputs_dbm:
                continue
            tone = down.inputs_dbm[ref] - (src.composite_dbm - src.per_channel_dbm)
            at_bda = pim_dbm(rating, tone) + back.inputs_dbm[ref] - src.composite_dbm
            if at_bda > floor - margin_db:
                msg = (
                    f"{part.name} at {ref} makes {at_bda:.1f} dBm at {f:g} MHz (2×{f1:g} − "
                    f"{f2:g}) at the BDA's uplink, against a noise floor of {floor:g} dBm."
                )
                found.append(Problem("im3", msg, (ref, f"{f:g} MHz")))
    return found
