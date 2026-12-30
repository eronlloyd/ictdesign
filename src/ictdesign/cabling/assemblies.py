"""Cable assemblies: a cable type and what is on each end, modeled as NetBox models cables.

An ``Assembly`` is a patch cord, a trunk or a breakout. Its ``profile`` follows NetBox 4.5's
cable profiles: the connectors on each end and the positions (lanes: a fiber, a pair) on each
connector, written ``single-1c12p`` (one 12-position connector each end), ``trunk-2c1p`` (two
single-position connectors each end, a duplex LC cord) or ``breakout-1c8p-8c1p`` (an MPO-8
fanned out to eight single-position connectors). ``polarity`` says which A lane meets which B
lane, by the TIA-568 connectivity types: ``A`` straight through, ``B`` reversed, ``C`` pairs
flipped. A duplex cord made A-to-B is type B (or C, the same for two lanes); an A-to-A cord is
type A. ``lanes()`` lists the map, so a path can be traced lane by lane through the cable, as
NetBox traces it.

A hybrid cable is an assembly with ``power``: DC power pairs (``Conductors``) under the fiber's
jacket, bare at both ends, written after the cable type with ``+`` (``OS2 + 2 × 12 AWG Cu
stranded``, part number ``…-OS2+2X12AWGCUSTR-…``). ``Assembly.fiber`` is the assembly without
them and ``Assembly.voltage_drop_v`` what they drop.

Ends name a connector from ``data/connectors.toml`` with its polish and, for MPO and MMC, its
pins; breakouts carry their legs. ``spec`` gives the rows of a spec sheet and ``bom`` the lines
of a bill of materials; ``assembly_drawing`` draws it with the same connector components the
panels use, and carries its line (``cabling.build``) and part number. Generic assemblies come
from ``data/assemblies.toml`` (``assemblies()``).

An assembly ordered with a pulling head carries it as ``head`` (``PullingHead``): the maker's
diameter, or an estimate from its plugs and its ``cable_od_mm`` (``cabling.pulling``). The spec
sheet lists it and the drawing shows it.

>>> cord = assembly("lc-lc-duplex-om4-2m")
>>> cord.profile.slug, cord.polarity, [(l.a, l.b) for l in cord.lanes()]
('trunk-2c1p', 'B', [((1, 1), (2, 1)), ((2, 1), (1, 1))])
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from math import ceil, cos, pi, sin
from typing import TYPE_CHECKING, Literal, get_args

from .._compat import keywords
from .._frozen import read_only
from ..data import rows
from ..draw import (
    INK,
    MUTED,
    Dim,
    Drawing,
    Meta,
    Polyline,
    Rect,
    Style,
    Text,
    Transform,
    Use,
    scale,
    translate,
    truncate,
    wrap,
)  # fmt: skip
from ..draw import Line as DrawLine
from ..draw.route import least_radius_mm, s_bend, s_bend_run_mm
from ..errors import ICTDesignError
from ..parts.assembly import Line, PartType
from ..precision import COINCIDENT_MM, fmt
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from .connectors import connector, connector_component

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..power.conductors import Conductor
    from .bends import BendRadii


class AssemblyError(ICTDesignError):
    """An assembly, end or part number the library can't use."""


# NetBox's cable types (dcim CableTypeChoices), the values a NetBox cable's ``type`` takes.
NETBOX_CABLE_TYPES = (
    "cat3", "cat5", "cat5e", "cat6", "cat6a", "cat7", "cat7a", "cat8", "mrj21-trunk",
    "dac-active", "dac-passive", "coaxial", "rg-6", "rg-8", "rg-11", "rg-59", "rg-62", "rg-213",
    "lmr-100", "lmr-200", "lmr-400", "mmf", "mmf-om1", "mmf-om2", "mmf-om3", "mmf-om4",
    "mmf-om5", "smf", "smf-os1", "smf-os2", "aoc", "power", "usb",
)  # fmt: skip
# NetBox's cable profiles (dcim CableProfileChoices, netbox/dcim/choices.py on main, NetBox 4.5
# and later): the values a NetBox cable's ``profile`` takes. ``Profile.netbox`` checks a slug.
NETBOX_CABLE_PROFILES = (
    "single-1c1p", "single-1c2p", "single-1c4p", "single-1c6p", "single-1c8p", "single-1c12p",
    "single-1c16p", "trunk-2c1p", "trunk-2c2p", "trunk-2c4p", "trunk-2c4p-shuffle",
    "trunk-2c6p", "trunk-2c8p", "trunk-2c12p", "trunk-3c8p", "trunk-3c12p", "trunk-4c1p",
    "trunk-4c2p", "trunk-4c4p", "trunk-4c4p-shuffle", "trunk-4c6p", "trunk-4c8p", "trunk-4c12p",
    "trunk-8c1p", "trunk-8c4p", "trunk-12c1p", "trunk-24c1p", "breakout-1c2p-2c1p",
    "breakout-1c4p-4c1p", "breakout-1c6p-6c1p", "breakout-1c8p-8c1p",
    "breakout-2c4p-8c1p-shuffle",
)  # fmt: skip
LENGTH_UNITS = {"km": 1000.0, "m": 1.0, "cm": 0.01, "mi": 1609.344, "ft": 0.3048, "in": 0.0254}
Polarity = Literal["A", "B", "C"]  # TIA-568 connectivity: straight, reversed, pairs flipped
Polish = Literal["", "pc", "upc", "apc"]  # "" for copper and coax
Pins = Literal["", "pinned", "unpinned"]  # MPO and MMC: pinned (male) or unpinned (female)
POLARITIES: tuple[Polarity, ...] = get_args(Polarity)
POLISHES: tuple[Polish, ...] = get_args(Polish)
# NetBox cable types of a cable that ends in pluggable modules: a direct-attach copper cable
# (passive or active) or an active optical cable.
MODULE_TYPES = ("dac-passive", "dac-active", "aoc")
PINS: tuple[Pins, ...] = get_args(Pins)

_PROFILE = re.compile(r"^(single|trunk|breakout)-(\d+)c(\d+)p(?:-(\d+)c(\d+)p)?(-shuffle)?$")


@dataclass(frozen=True, slots=True)
class Profile:
    """Connectors and positions on each end, as a NetBox cable profile. ``fibers`` is how many
    fibers the cable has when they don't fill its plugs' positions, as in a cord for parallel
    optics: eight fibers between two MPO-12 plugs, or from one to two of four fibers each.

    >>> Profile(1, 12, 2, 12, fibers=8).lit("A"), Profile(1, 12, 2, 12, fibers=8).lit("B")
    ((1, 2, 3, 4, 9, 10, 11, 12), (1, 2, 11, 12))
    """

    a_connectors: int
    a_positions: int
    b_connectors: int
    b_positions: int
    fibers: int | None = None  # None: every position carries one

    def __post_init__(self):
        if min(self.a_connectors, self.a_positions, self.b_connectors, self.b_positions) < 1:
            raise AssemblyError("A cable profile needs at least one connector and position a side.")
        if self.fibers is not None:
            self._check_fibers(self.fibers)
            return
        if self.lanes != self.b_connectors * self.b_positions:
            a = f"{self.a_connectors}C{self.a_positions}P"
            b = f"{self.b_connectors}C{self.b_positions}P"
            raise AssemblyError(f"{a} cannot meet {b}: the lanes differ.")

    def _check_fibers(self, fibers: int) -> None:
        """Refuse a fiber count the plugs can't share evenly, half on each side of a row."""
        a, b = self.a_connectors, self.b_connectors
        if b % a:
            raise AssemblyError(f"{a} plugs on end A can't split evenly over {b} on end B.")
        for side, n, positions in (("A", a, self.a_positions), ("B", b, self.b_positions)):
            if fibers < 1 or fibers % (2 * n):
                raise AssemblyError(f"{fibers} fibers do not give each of the {n} plug(s) on end "
                                    f"{side} an even count, half for each direction.")  # fmt: skip
            if fibers // n > positions:
                raise AssemblyError(f"{fibers} fibers do not fit the {n} plug(s) of {positions} "
                                    f"positions on end {side}.")  # fmt: skip
            if positions > 16:
                raise AssemblyError(f"A plug of {positions} positions has two rows, and which "
                                    "ones a part-filled plug uses is not modeled.")  # fmt: skip
        if fibers == a * self.a_positions == b * self.b_positions:
            raise AssemblyError(f"{fibers} fibers fill every position: leave the count out.")

    @property
    def lanes(self) -> int:
        return self.fibers or self.a_connectors * self.a_positions

    def lit(self, side: str) -> tuple[int, ...]:
        """The positions of each plug on end ``A`` or ``B`` that carry a fiber: all of them, or
        with ``fibers`` the outer ones, half from each end of the row, as parallel optics use
        them."""
        n, positions = ((self.a_connectors, self.a_positions) if side == "A"
                        else (self.b_connectors, self.b_positions))  # fmt: skip
        half = (self.fibers or 0) // n // 2
        if not half:
            return tuple(range(1, positions + 1))
        return (*range(1, half + 1), *range(positions - half + 1, positions + 1))

    @property
    def kind(self) -> str:
        if (self.a_connectors, self.a_positions) != (self.b_connectors, self.b_positions):
            return "breakout"
        return "single" if self.a_connectors == 1 else "trunk"

    @property
    def slug(self) -> str:
        a = f"{self.a_connectors}c{self.a_positions}p"
        if self.kind == "breakout":
            return f"breakout-{a}-{self.b_connectors}c{self.b_positions}p"
        return f"{self.kind}-{a}"

    @property
    def netbox(self) -> str | None:
        """The profile's slug when NetBox has that profile (``NETBOX_CABLE_PROFILES``), else
        None: NetBox has no single profile over 16 positions, nor a breakout of an MPO-12.

        >>> Profile(2, 1, 2, 1).netbox, Profile(1, 12, 12, 1).netbox
        ('trunk-2c1p', None)
        """
        return self.slug if self.slug in NETBOX_CABLE_PROFILES else None

    @classmethod
    def parse(cls, slug: str) -> Profile:
        """A profile from its NetBox slug. Shuffle profiles are not modeled yet: NetBox remaps
        their positions by its own tables, so they are refused rather than guessed."""
        m = _PROFILE.match(slug)
        if not m:
            raise AssemblyError(f"“{slug}” is not a NetBox cable profile (single-1c12p, "
                             "trunk-2c1p, breakout-1c8p-8c1p).")  # fmt: skip
        kind, ac, ap, bc, bp, shuffle = m.groups()
        if shuffle:
            raise AssemblyError(f"Shuffle profiles such as “{slug}” are not modeled yet.")
        if (kind == "breakout") != (bc is not None):
            raise AssemblyError(f"“{slug}”: a breakout names both ends, a single or trunk one.")
        p = cls(int(ac), int(ap), int(bc or ac), int(bp or ap))
        if p.kind != kind:
            raise AssemblyError(f"“{slug}” is a {p.kind} profile by its counts.")
        return p


@dataclass(frozen=True, slots=True)
class Lane:
    """One lane of a cable: (connector, position) on end A, and where it lands on end B."""

    a: tuple[int, int]
    b: tuple[int, int]


@dataclass(frozen=True, slots=True)
class End:
    """One end of an assembly: its connector (a slug of ``data/connectors.toml``), the
    ferrule polish (``pc``, ``upc``, ``apc``; empty for copper and coax) and, for MPO and
    MMC, whether it is ``pinned`` (male) or ``unpinned`` (female). A direct-attach or active
    optical cable ends in a pluggable ``module`` instead (a form factor of
    ``parts.formfactors``, such as ``qsfp28``), with no connector, polish or pins:
    ``End.of_module("qsfp28")``."""

    connector: str  # a slug of data/connectors.toml; "" for a module end
    polish: Polish = ""  # pc, upc, apc ("" for copper and coax)
    pins: Pins = ""  # MPO and MMC: pinned (male) or unpinned (female)
    module: str = ""  # a form factor: the end is a pluggable module (DAC, AOC)

    @classmethod
    def of_module(cls, form_factor: str) -> End:
        """A module end: ``End.of_module("sfp28")``."""
        return cls("", module=form_factor)

    def __post_init__(self):
        if self.module:
            from ..parts.formfactors import form_factor

            form_factor(self.module)  # known
            if self.connector or self.polish or self.pins:
                raise AssemblyError("A module end has no connector, polish or pins.")
            return
        connector(self.connector)  # known
        if self.polish not in POLISHES:
            raise AssemblyError(f"Polish must be one of {', '.join(p for p in POLISHES if p)}.")
        if self.pins not in PINS:
            raise AssemblyError("Pins must be pinned or unpinned.")

    def label(self, positions: int = 0) -> str:
        """The plug, its polish and pins: ``LC/UPC``, ``MPO-8/APC/pinned`` (a multi-fiber
        connector given its positions)."""
        if self.module:
            from ..parts.formfactors import form_factor

            return form_factor(self.module).name
        c = connector(self.connector)
        name = re.split(r"[ -]", c.name)[0]
        if positions and c.positions > 2:
            name += f"-{positions}"
        extra = [self.polish.upper()] if self.polish else []
        return "/".join([name, *extra, *([self.pins] if self.pins else [])])


@dataclass(frozen=True, slots=True)
class Legs:
    """A breakout's legs: where the cable fans out, how long each leg is, and the stagger
    between successive legs (0 for even legs)."""

    leg_length_m: float
    stagger_m: float = 0.0

    def __post_init__(self):
        if self.leg_length_m <= 0 or self.stagger_m < 0:
            raise AssemblyError("Legs need a positive length and a stagger of 0 or more.")


@dataclass(frozen=True, slots=True)
class Breakout:
    """Where a hybrid cable's shared jacket ends at one end: how far the fiber unit runs past
    it to its plugs, and how far the power pairs run to their bare ends, as factory breakouts
    are made (a short fiber leg into a radio, a longer power leg to a surge protector). The
    assembly's ``length`` is overall, end to end: the legs are inside it."""

    fiber_m: float
    power_m: float

    def __post_init__(self):
        if self.fiber_m <= 0 or self.power_m <= 0:
            raise AssemblyError("A breakout's fiber and power legs need positive lengths.")

    @property
    def text(self) -> str:
        """``fiber 1 m power 3 m``, as a line writes it."""
        return f"fiber {self.fiber_m:g} m power {self.power_m:g} m"


def breakout_rows(breakouts: tuple[Breakout, ...]) -> list[tuple[str, str]]:
    """A spec sheet's rows for a hybrid cable's breakouts: one for both ends when they are
    the same, else one for each end.

    Parameters
    ----------
    breakouts
        ``Assembly.breakouts``.

    Returns
    -------
    list[tuple[str, str]]
        The rows, as (field, value).

    Examples
    --------
    >>> breakout_rows((Breakout(1, 3), Breakout(0.5, 2)))
    [('Breakout, end A', 'fiber 1 m, power 3 m'), ('Breakout, end B', 'fiber 0.5 m, power 2 m')]
    """
    if not breakouts:
        return []
    row = [f"fiber {b.fiber_m:g} m, power {b.power_m:g} m" for b in breakouts]
    if row[0] == row[1]:
        return [("Breakout, both ends", row[0])]
    return [("Breakout, end A", row[0]), ("Breakout, end B", row[1])]


@dataclass(frozen=True, slots=True)
class PullingHead:
    """The pulling head on an assembly pulled in with its connectors on: the grip or eye over
    the plugs of ``end`` (``A`` or ``B``). ``od_mm`` is its outside diameter as the maker
    gives it (None to have ``cabling.pulling`` estimate it), and ``stations`` the steps along
    the head its plugs are staggered in (1: all side by side)."""

    end: Literal["A", "B"]
    od_mm: float | None = None
    stations: int = 1

    def __post_init__(self):
        if self.end not in ("A", "B"):
            raise AssemblyError("A pulling head is on end A or end B.")
        if self.od_mm is not None and self.od_mm <= 0:
            raise AssemblyError("A pulling head's diameter must be above 0.")
        if self.stations < 1:
            raise AssemblyError("A pulling head has its plugs in one station or more.")

    @property
    def text(self) -> str:
        """``A 50.8 mm``, or ``A in 6 stations``, as a line writes it."""
        out = self.end if self.od_mm is None else f"{self.end} {self.od_mm:g} mm"
        return f"{out} in {self.stations} stations" if self.stations > 1 else out


@dataclass(frozen=True, slots=True)
class Plugs:
    """``count`` plugs of one kind on an end that has more than one kind: four LC/UPC legs of
    a breakout whose other four are SC/UPC."""

    count: int
    end: End

    def __post_init__(self):
        if self.count < 1:
            raise AssemblyError("A group of plugs has at least one plug.")


_CONDUCTOR_CODE = re.compile(r"^(\d+)X(.+?)(CCA|CCS|CU|TC|AL)(SOL|STR|FLX)?$")
_STRANDING_CODES = {"solid": "SOL", "stranded": "STR", "flexible": "FLX"}


@dataclass(frozen=True, slots=True)
class Conductors:
    """Power conductors under an assembly's jacket, as a hybrid cable carries them:
    ``count`` of one conductor, by its ``power.conductors`` slug (``16awg-cu-solid``), bare
    at both ends for terminating in the field."""

    count: int
    conductor: str

    def __post_init__(self):
        if self.count < 1:
            raise AssemblyError("Power conductors come one or more at a time.")
        self.spec  # noqa: B018 (a known conductor, or a ConductorError)

    @property
    def spec(self) -> Conductor:
        """The ``power.conductors.Conductor``: size, material, stranding and resistance."""
        from ..power.conductors import conductor

        return conductor(self.conductor)

    @property
    def text(self) -> str:
        """``2 × 16 AWG Cu``, as a line writes them."""
        t = self.spec.text
        return f"{self.count} × {t}" if self.count > 1 else t

    @property
    def code(self) -> str:
        """``2X16AWGCU``, as a part number writes them (``STR``, ``SOL`` or ``FLX`` after the
        material when the stranding isn't the size's usual one)."""
        c = self.spec
        size = c.size.text.upper().replace(" ", "").replace("²", "2")
        extra = "" if c.stranding == c.size.stranding else _STRANDING_CODES[c.stranding]
        return f"{self.count}X{size}{c.material_code}{extra}"

    @classmethod
    def read(cls, text: str) -> Conductors:
        """Conductors from a line's words (``2 × 16 AWG Cu``) or a part number's code
        (``2X16AWGCU``). Raises ``ValueError`` (a ``ConductorError``) when they are neither."""
        from ..power.conductors import conductor, materials

        m = _CONDUCTOR_CODE.match(text.strip().upper())
        if m:
            count, size, code, strand = m.groups()
            mat = next(x for x in materials() if x.code == code)
            by_code = {v: k for k, v in _STRANDING_CODES.items()}
            spec = conductor(size, mat, stranding=by_code[strand] if strand else None)
            return cls(int(count), spec.slug)
        n = _COUNT_WORDS.match(text.strip())
        count, rest = (int(n.group(1)), n.group(2)) if n else (1, text.strip())
        return cls(count, conductor(rest).slug)


_COUNT_WORDS = re.compile(r"^(\d+)\s*[×xX*]\s*(.+)$", re.S)


@dataclass(frozen=True, slots=True)
class Assembly:
    """A cable assembly, with NetBox's cable field names where NetBox has them (``type``,
    ``length``, ``length_unit``, ``label``, ``color``, ``profile``)."""

    name: str
    type: str  # a NetBox cable type
    profile: Profile
    a: End
    b: End
    length: float
    length_unit: str = "m"
    polarity: Polarity = "A"
    legs: Legs | None = None  # breakouts: on end B
    label: str = ""
    color: str = ""  # hex, as NetBox stores it, without the #
    cable: str = ""  # a key of cables.CABLE_TYPES, for OD, weight and bend radius
    part_number: str = ""
    slug: str = ""
    source: str = ""
    problems: tuple[str, ...] = field(default=(), compare=False)
    # End B's plugs, in order, when they differ from leg to leg; then ``b`` is the first.
    b_mixed: tuple[Plugs, ...] = ()
    # DC power pairs under the same jacket, bare at both ends: a hybrid cable (fiber only).
    power: tuple[Conductors, ...] = ()
    # A hybrid cable's breakout at end A and end B, or () for none given.
    breakouts: tuple[Breakout, ...] = ()
    # The jacket's outside diameter, where no key of cables.CABLE_TYPES gives it.
    cable_od_mm: float | None = None
    # The pulling head it is ordered with, or None for one laid in or pulled by its jacket.
    head: PullingHead | None = None

    def __post_init__(self):
        # the name is filled in after this runs when built from a part number
        who = self.name or self.part_number or "Assembly"
        if self.type not in NETBOX_CABLE_TYPES:
            raise AssemblyError(f"{who}: “{self.type}” is not a NetBox cable type.")
        if self.length <= 0 or self.length_unit not in LENGTH_UNITS:
            raise AssemblyError(f"{who}: length must be positive, in "
                             f"{', '.join(LENGTH_UNITS)}.")  # fmt: skip
        if self.polarity not in POLARITIES:
            raise AssemblyError(f"{who}: polarity is type A, B or C (TIA-568).")
        if self.polarity == "C" and self.profile.lanes % 2:
            raise AssemblyError(f"{who}: type C flips pairs, so it needs an even lane count.")
        if (self.legs is not None) != (self.profile.kind == "breakout"):
            raise AssemblyError(f"{who}: legs go with a breakout profile, and only there.")
        if self.b_mixed:
            kinds = [g.end for g in self.b_mixed]
            if len(kinds) < 2 or len(set(kinds)) != len(kinds):
                raise AssemblyError(f"{who}: mixed plugs on end B are two or more different "
                                 "plugs; one kind is an ordinary end.")  # fmt: skip
            if sum(g.count for g in self.b_mixed) != self.profile.b_connectors:
                raise AssemblyError(f"{who}: the plugs on end B add up to "
                                 f"{sum(g.count for g in self.b_mixed)}, not the profile's "
                                 f"{self.profile.b_connectors}.")  # fmt: skip
            if self.b != kinds[0]:
                raise AssemblyError(f"{who}: end B is its first group of plugs.")
        if self.cable_od_mm is not None and self.cable_od_mm <= 0:
            raise AssemblyError(f"{who}: the cable's diameter must be above 0.")
        if self.power and (self.head or self.cable_od_mm):
            raise AssemblyError(f"{who}: a hybrid cable's diameter and pulling head are not "
                                "modeled yet.")  # fmt: skip
        if self.head and self.head.od_mm and self.head.od_mm < (self.cable_od_mm or 0):
            raise AssemblyError(f"{who}: the pulling head is narrower than the cable.")
        if self.head and self.head.od_mm is None and self.od_mm is None:
            raise AssemblyError(f"{who}: estimating a pulling head needs the cable's diameter: "
                                "give cable_od_mm, or the maker's head diameter.")  # fmt: skip
        if self.power:
            if not self.type.startswith(("smf", "mmf")):
                raise AssemblyError(f"{who}: power pairs go under a fiber cable's jacket, a "
                                    "hybrid cable; a twisted-pair or coax cable is its own "
                                    "assembly.")  # fmt: skip
            if self.profile.fibers:
                raise AssemblyError(f"{who}: a hybrid cable with part-filled plugs is not "
                                    "modeled yet.")  # fmt: skip
            if len({c.conductor for c in self.power}) != len(self.power):
                raise AssemblyError(f"{who}: give each power conductor once, with its count.")
            for c in self.power:
                if c.count % 2:
                    raise AssemblyError(f"{who}: power conductors come in pairs, out and "
                                        f"back; {c.text} is an odd count.")  # fmt: skip
        if self.breakouts:
            if not self.power:
                raise AssemblyError(f"{who}: only a hybrid cable (an assembly with power) has "
                                    "a breakout of fiber and power legs.")  # fmt: skip
            if len(self.breakouts) != 2:
                raise AssemblyError(f"{who}: give a breakout for end A and one for end B.")
            if sum(max(b.fiber_m, b.power_m) for b in self.breakouts) >= self.length_m:
                raise AssemblyError(f"{who}: the breakouts' legs leave no shared jacket; the "
                                    "length is end to end, legs included.")  # fmt: skip
        ends = (
            ("A", self.a, self.profile.a_positions),
            *(("B", e, self.profile.b_positions) for e in dict.fromkeys(self.ends("B"))),
        )
        modules = [bool(e.module) for _, e, _ in ends]
        if any(modules):
            from ..parts.formfactors import form_factor

            if not all(modules):
                raise AssemblyError(f"{who}: a cable with a module at one end has modules at "
                                    "both: a DAC, an active copper cable or an AOC.")  # fmt: skip
            if self.type not in MODULE_TYPES:
                raise AssemblyError(f"{who}: a cable between modules is "
                                    f"{', '.join(MODULE_TYPES)}, not {self.type}.")  # fmt: skip
            if self.power or self.b_mixed:
                raise AssemblyError(f"{who}: a module cable has no power pairs or mixed ends.")
            for side, end, positions in ends:
                ff = form_factor(end.module)
                if positions > ff.lanes:
                    raise AssemblyError(f"{who}: a {ff.name} on end {side} has {ff.lanes} "
                                        f"lane(s), not the profile's {positions}.")  # fmt: skip
            return
        for side, end, positions in ends:
            c = connector(end.connector)
            if self.profile.fibers and c.positions <= 2:
                raise AssemblyError(f"{who}: only multi-fiber plugs (MPO, MMC) can be part "
                                    f"filled, and end {side} is {c.name}.")  # fmt: skip
            # Fixed connectors carry their own positions (an LC is one fiber, an SN two);
            # multi-fiber ones (MPO, MMC) come in several counts.
            if c.positions <= 2 and c.positions != positions:
                raise AssemblyError(f"{who}: an {c.name} on end {side} has {c.positions} "
                                 f"position(s), not the profile's {positions}.")  # fmt: skip

    @property
    def modules(self) -> bool:
        """Whether the cable ends in pluggable modules (a DAC, active copper cable or AOC)."""
        return bool(self.a.module)

    def ends(self, side: str) -> tuple[End, ...]:
        """``A`` or ``B``: the plug on each connector of that end, in order."""
        p = self.profile
        if side == "A":
            return (self.a,) * p.a_connectors
        if self.b_mixed:
            return tuple(g.end for g in self.b_mixed for _ in range(g.count))
        return (self.b,) * p.b_connectors

    def end_label(self, side: str) -> str:
        """``A`` or ``B``: how many of which plug, as ``8 × LC/UPC``, or
        ``4 × LC/UPC + 4 × SC/UPC`` for mixed plugs."""
        p = self.profile
        if side == "B" and self.b_mixed:
            return " + ".join(f"{g.count} × {g.end.label(p.b_positions)}" for g in self.b_mixed)
        end, n, positions = ((self.a, p.a_connectors, p.a_positions) if side == "A"
                             else (self.b, p.b_connectors, p.b_positions))  # fmt: skip
        return f"{n} × {end.label(positions)}"

    @property
    def length_m(self) -> float:
        return self.length * LENGTH_UNITS[self.length_unit]

    @property
    def od_mm(self) -> float | None:
        """The cable's outside diameter: ``cable_od_mm``, or its cable type's typical one
        (``cables.CABLE_TYPES``); None when neither gives it, as for a fiber cord."""
        from .cables import CABLE_TYPES

        kind = CABLE_TYPES.get(self.cable or self.type)
        return self.cable_od_mm or (kind.od_mm if kind else None)

    @property
    def fiber(self) -> Assembly:
        """The assembly without its power pairs: what a channel's light goes through. An
        assembly without power is its own fiber."""
        if not self.power:
            return self
        from .catalog import _name, part_number

        bare = replace(self, power=(), breakouts=(), label="", color="", cable="", slug="",
                       source="")  # fmt: skip
        return replace(bare, name=_name(bare), part_number=part_number(bare))

    def voltage_drop_v(self, current_a: float, temperature_c: float = 20.0) -> float:
        """What the power pairs drop over the cable's length carrying ``current_a``, out on
        half of the conductors and back on the other half (``power.conductors``), as for a
        DC feed to a radio or a camera. Needs one conductor size.

        >>> from ictdesign.cabling.build import parse
        >>> parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m").voltage_drop_v(1.5)
        1.98
        """
        from ..power.conductors import voltage_drop_v

        if len(self.power) != 1:
            raise AssemblyError(f"{self.name}: a voltage drop needs power pairs of one "
                                "conductor size.")  # fmt: skip
        c = self.power[0]
        return voltage_drop_v(c.spec, current_a, self.length_m, temperature_c=temperature_c,
                              sets=c.count // 2)  # fmt: skip

    def parts(self) -> tuple[Line, ...]:
        """What the assembly is made of, as ``parts.assembly`` lines: the plugs on end A, then
        on end B, the cable by length in meters, a furcation kit where a breakout fans out,
        and any power pairs by length (one line per conductor, so a pair is twice the
        length). This makes an assembly explode and count like any assembly type.

        >>> from ictdesign.parts.assembly import Occurrence, bom
        >>> cord = assembly("lc-lc-duplex-om4-2m")
        >>> for row in bom([Occurrence("cable:PP-A01:12", cord)] * 3):
        ...     print(row)
        (6, 'm', 'generic:cable-mmf-om4', 'mmf-om4 cable', 'element')
        (12, 'each', 'generic:plug-lc-upc', 'LC/UPC plug', 'accessory')
        """
        p = self.profile
        plugs: dict[str, int] = {}
        for side, positions in (("A", p.a_positions), ("B", p.b_positions)):
            for end in self.ends(side):
                label = end.label(positions)
                plugs[label] = plugs.get(label, 0) + 1
        out = [Line(_part("plug", label, f"{label} plug", "accessory"), n)
               for label, n in plugs.items()]  # fmt: skip
        cable = self.cable or self.type
        out.append(Line(_part("cable", cable, f"{cable} cable", "element", "m",
                              "IfcCableSegment"), _len(self.length_m)))  # fmt: skip
        if self.legs:
            out.append(
                Line(
                    _part(
                        "furcation",
                        f"{p.b_connectors}-legs",
                        f"Furcation kit, {p.b_connectors} legs",
                        "accessory",
                    )
                )
            )
        for c in self.power:
            out.append(
                Line(
                    _part("conductor", c.conductor, f"{c.spec.text} conductor", "element", "m"),
                    _len(c.count * self.length_m),
                )
            )
        return tuple(out)

    def lanes(self) -> list[Lane]:
        """Each lane from end A to end B, by the profile and the polarity: lanes are counted
        connector by connector, position by position, on both ends; type A keeps the count,
        type B reverses it, type C swaps each pair.

        A cable with fewer fibers than positions (``Profile.fibers``) gives each leg its share of
        both directions, from the outside of the row in, and applies the polarity leg by leg:

        >>> from ictdesign.cabling.build import parse
        >>> split = parse("MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 30 m, type B, "
        ...               "legs 0.5 m, fibers 8")
        >>> [(k.a[1], k.b) for k in split.lanes()][:4]
        [(1, (1, 12)), (2, (1, 11)), (3, (2, 12)), (4, (2, 11))]
        """
        p = self.profile
        n = p.lanes
        if p.fibers:
            return self._part_filled_lanes()

        def at(k: int, positions: int) -> tuple[int, int]:
            return k // positions + 1, k % positions + 1

        out = []
        for k in range(n):
            j = {"A": k, "B": n - 1 - k, "C": k ^ 1}[self.polarity]
            out.append(Lane(at(k, p.a_positions), at(j, p.b_positions)))
        return out

    def _part_filled_lanes(self) -> list[Lane]:
        """``lanes`` where fibers don't fill the plugs, in end A's order."""
        p = self.profile
        a_lit, b_lit = p.lit("A"), p.lit("B")
        legs, half, n = p.b_connectors // p.a_connectors, len(b_lit) // 2, len(b_lit)
        out = []
        for a in range(p.a_connectors):
            for leg in range(legs):
                cut = leg * half
                mine = (
                    *a_lit[cut : cut + half],
                    *a_lit[len(a_lit) - cut - half : len(a_lit) - cut],
                )
                for k, position in enumerate(mine):
                    j = {"A": k, "B": n - 1 - k, "C": k ^ 1}[self.polarity]
                    out.append(Lane((a + 1, position), (a * legs + leg + 1, b_lit[j])))
        return sorted(out, key=lambda lane: lane.a)

    def to_netbox(self) -> list[dict]:
        """The NetBox cable fields for the assembly: its ``type``, ``profile`` (where NetBox
        has it), ``length``, ``length_unit``, ``label`` and ``color``, and its line in the
        custom field ``ictdesign_assembly`` (``build.NETBOX_FIELD``). NetBox has no hybrid
        cable type, so an assembly with ``power`` is a fiber cable and one of type ``power``,
        their labels ending ``(fiber)`` and ``(power)``, the same line on both so they read
        back as one cable.

        >>> from ictdesign.cabling.build import parse
        >>> rows = parse("LC/UPC → LC/UPC, OS2 + 2 × 16 AWG Cu, 20 m, label \"RRH\"").to_netbox()
        >>> [(r["type"], r["label"]) for r in rows]
        [('smf-os2', 'RRH (fiber)'), ('power', 'RRH (power)')]
        """
        from .build import NETBOX_FIELD, describe

        line = describe(self)
        kinds = ("fiber", "power") if self.power else ("",)
        out: list[dict] = []
        for kind in kinds:
            label = f"{self.label} ({kind})" if self.label and kind else self.label
            row: dict = {"type": "power" if kind == "power" else self.type,
                         "length": self.length, "length_unit": self.length_unit,
                         "label": label, "color": self.color,
                         "custom_fields": {NETBOX_FIELD: line}}  # fmt: skip
            if kind != "power" and self.profile.netbox:
                row["profile"] = self.profile.netbox
            out.append(row)
        return out

    def to_dict(self) -> dict:
        """The assembly as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Assembly:
        """The assembly from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


def _assembly(r: dict) -> Assembly:
    legs = r.get("legs")
    return Assembly(
        name=r["name"], type=r["type"],
        profile=replace(Profile.parse(r["profile"]), fibers=r.get("fibers")),
        a=End(**r["a"]), b=End(**r["b"]), length=r["length"],
        length_unit=r.get("length_unit", "m"), polarity=r.get("polarity", "A"),
        legs=Legs(**legs) if legs else None, label=r.get("label", ""),
        color=r.get("color", ""), cable=r.get("cable", ""), cable_od_mm=r.get("cable_od_mm"),
        head=PullingHead(**r["head"]) if r.get("head") else None,
        part_number=r.get("part_number", ""), slug=r["slug"], source=r["source"],
    )  # fmt: skip


def _part(kind: str, what: str, name: str, level: str, unit: str = "each",
          ifc_class: str = "") -> PartType:  # fmt: skip
    """A generic part type of an assembly: ``generic:plug-lc-upc``."""
    slug = re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")
    return PartType(f"generic:{kind}-{slug}", name, kind, level, unit, ifc_class)  # type: ignore[arg-type]


def _len(length_m: float) -> float:
    r = round(length_m, 6)
    return int(r) if r == int(r) else r


@cache
@read_only
def assemblies() -> dict[str, Assembly]:
    """The generic assemblies in ``data/assemblies.toml``, by slug."""
    return {r["slug"]: _assembly(r) for r in rows("assemblies", "assembly")}


def assembly(slug: str) -> Assembly:
    """A generic assembly from ``data/assemblies.toml`` by its slug.

    Parameters
    ----------
    slug
        Its slug, such as ``lc-lc-duplex-om4-2m``.

    Returns
    -------
    Assembly

    Raises
    ------
    AssemblyError
        For a slug the table doesn't have.
    """
    try:
        return assemblies()[slug]
    except KeyError:
        raise AssemblyError(f"Unknown assembly “{slug}”.") from None


def spec(asm: Assembly) -> list[tuple[str, str]]:
    """The rows of a spec sheet, as (field, value).

    Parameters
    ----------
    asm
        The assembly.

    Returns
    -------
    list[tuple[str, str]]
        The rows.
    """
    p = asm.profile
    out = [
        ("Name", asm.name),
        ("Cable type", asm.type),
        ("Profile", f"{p.slug} ({p.lanes} {'fibers' if p.fibers else 'lanes'})"),
        ("End A", asm.end_label("A")),
        ("End B", asm.end_label("B")),
        ("Length", f"{asm.length:g} {asm.length_unit}"),
        ("Polarity", f"Type {asm.polarity} (TIA-568)"),
    ]
    if asm.modules:  # lanes run module to module: no TIA-568 fiber polarity
        out[-1] = ("Lanes", f"{p.lanes}, end A lane n to its end B lane in order")
    if asm.legs:
        stagger = f", staggered {asm.legs.stagger_m:g} m" if asm.legs.stagger_m else ""
        out.append(("Legs", f"{asm.legs.leg_length_m:g} m{stagger}"))
    for c in asm.power:
        out.append(("Power conductors", power_row(c, asm.length_m)))
    out += breakout_rows(asm.breakouts)
    if asm.cable_od_mm:
        out.append(("Cable diameter", f"{asm.cable_od_mm:g} mm"))
    if asm.head:
        from .pulling import head_rows

        out += head_rows(asm)
    for name, v in (("Label", asm.label), ("Color", asm.color),
                    ("Part number", asm.part_number)):  # fmt: skip
        if v:
            out.append((name, v))
    return out


def power_row(c: Conductors, length_m: float) -> str:
    """``2 × 16 AWG Cu, 13.17 Ω/km at 20 °C, 1.32 Ω out and back``, or where the resistance
    is not published, the conductors and why.

    Parameters
    ----------
    c
        The power conductors.
    length_m
        The cable's length.

    Returns
    -------
    str
        The row's text.
    """
    from ..power.conductors import ConductorError, loop_ohm

    try:
        ohm = c.spec.ohm_per_km_20c
    except ConductorError as e:
        return f"{c.text} ({e})"
    row = f"{c.text}, {ohm:.4g} Ω/km at 20 °C"
    if c.count % 2 == 0:
        row += f", {loop_ohm(c.spec, length_m, sets=c.count // 2):.3g} Ω out and back"
    return row


BOM_HEADER = ("Quantity", "Assembly", "Cable type", "Profile", "End A", "End B", "Length",
              "Part number")  # fmt: skip


def bom(items: list[Assembly]) -> list[tuple]:
    """Bill of materials lines: one per distinct assembly, with its count (see ``BOM_HEADER``).

    Parameters
    ----------
    items
        The assemblies, repeats included.

    Returns
    -------
    list[tuple]
        One line per distinct assembly.
    """
    counts = Counter(items)
    return [
        (n, a.name, a.type, a.profile.slug, a.end_label("A"), a.end_label("B"),
         f"{a.length:g} {a.length_unit}", a.part_number)
        for a, n in counts.items()
    ]  # fmt: skip


# --- drawing -----------------------------------------------------------------------------------

BOOT_MM, BODY_MM = 18.0, 14.0
CABLE_MM = 120.0  # drawn length of the cable, not to scale
_LEG_MM = 46.0
_PAGE_TEXT_MM = 60.0  # ``assembly_pages``: how much narrower than the page notes are set
NOTE_MM = 120.0  # and no narrower than this
BEND_MM = 14.0  # where a cord curves into its neighbor at a split
SLACK_OVER_M = 3.0  # an assembly longer than this is drawn with a slack coil
SLACK_MAX_LOOPS = 8  # the most loops a slack coil is drawn with, however long the cable


def slack_loops(length_m: float, over_m: float | None = SLACK_OVER_M) -> int:
    """How many loops the slack coil of a cable ``length_m`` long is drawn with: none up to
    ``over_m``, then one loop for each further ``over_m`` or part of it, up to
    ``SLACK_MAX_LOOPS``. ``over_m=None`` draws no coil.

    Parameters
    ----------
    length_m
        The cable's length.
    over_m
        The length past which a coil is drawn, or None for no coil.

    Returns
    -------
    int
        The number of loops, 0 for no coil.

    Examples
    --------
    >>> [slack_loops(m) for m in (2, 3, 5, 6, 10, 30, 2000)]
    [0, 0, 1, 1, 3, 8, 8]
    >>> slack_loops(10, over_m=None), slack_loops(10, over_m=1)
    (0, 8)
    """
    if over_m is None:
        return 0
    if over_m <= 0:
        raise AssemblyError(f"slack_over_m is a length past 0 m, not {over_m:g}.")
    if length_m <= over_m:
        return 0
    return min(SLACK_MAX_LOOPS, ceil(round((length_m - over_m) / over_m, 6)))


def slack_radius_mm(cord_mm: float, bend_mm: float = 0.0) -> float:
    """The radius of a slack coil's loops, to the center line of a cord ``cord_mm`` wide that
    may bend no tighter than ``bend_mm`` (its least inside radius, ``assembly_bend``): the coil
    rises twice this above the cable.

    Parameters
    ----------
    cord_mm
        The drawn width of the cord.
    bend_mm
        The cord's least bend radius, to the inside of the bend; 0 for none.

    Returns
    -------
    float
        The radius.

    Examples
    --------
    >>> slack_radius_mm(2.0), slack_radius_mm(3.0, 30.0)
    (6.0, 31.5)
    """
    return max(6.0, 1.6 * cord_mm, bend_mm + cord_mm / 2)


def _coil(x0_mm: float, x1_mm: float, loops: int, cord_mm: float,
          r: float) -> tuple[int, float, float]:  # fmt: skip
    """How a coil of ``loops`` loops of radius ``r`` fits between x0 and x1: the loops drawn,
    the step between them and the first loop's foot; (0, 0, 0) when none fits."""
    room = x1_mm - x0_mm - 8.0 - 2 * r  # what the loops can advance over, 4 mm clear each side
    least = 1.5 * cord_mm + 0.8  # loops this far apart stay apart
    if loops <= 0 or room < 0:
        return 0, 0.0, 0.0
    loops = min(loops, 1 + int(room // least))
    # Loops a little under a radius apart read as one coil; more loops draw closer, down to
    # 0.4 of a radius at SLACK_MAX_LOOPS, so a longer cable's coil is denser.
    most = r * (0.9 - 0.5 * (loops - 1) / (SLACK_MAX_LOOPS - 1))
    step = max(least, min(most, room / max(1, loops - 1)))
    start = (x0_mm + x1_mm) / 2 - step * (loops - 1) / 2  # the coil centered
    return loops, step, start


def slack_coil(x0_mm: float, x1_mm: float, y_mm: float, loops: int, cord_mm: float,
               radius_mm: float | None = None) -> tuple[tuple[float, float], ...]:  # fmt: skip
    """The points of a level cable from ``(x0_mm, y_mm)`` to ``(x1_mm, y_mm)`` with a coil of
    ``loops`` loops in its middle, as slack lies coiled on a bench, the loops above the cable
    and the cable running level into and out of them. Each loop is a circle of ``radius_mm``
    (to the cord's center line), so the coil bends the cable no tighter than that anywhere;
    give the cable's least bend radius (``slack_radius_mm`` with ``assembly_bend``). The loops
    draw closer as they grow in number, but never closer than the cord's width allows, so a
    long cable's coil stays legible: where the room runs out it is drawn with fewer loops. A
    cable too short to coil is drawn straight.

    Parameters
    ----------
    x0_mm, x1_mm
        Where the cable starts and ends, in the drawing.
    y_mm
        Its height.
    loops
        The loops to draw (``slack_loops``).
    cord_mm
        The drawn width of the cord.
    radius_mm
        Each loop's radius to the cord's center line; ``slack_radius_mm(cord_mm)`` if not given.

    Returns
    -------
    tuple
        The points.

    Examples
    --------
    >>> pts = slack_coil(0, 100, 0, 3, 2.0)
    >>> pts[0], pts[-1], round(min(y for _, y in pts), 3), max(y for _, y in pts)
    ((0, 0), (100, 0), -12.0, 0)
    >>> pts = slack_coil(0, 160, 0, 2, 3.0, 31.5)
    >>> round(least_radius_mm(pts), 1), round(min(y for _, y in pts), 3)
    (31.5, -63.0)
    """
    r = slack_radius_mm(cord_mm) if radius_mm is None else float(radius_mm)
    loops, step, start = _coil(x0_mm, x1_mm, loops, cord_mm, r)
    if not loops:
        return ((x0_mm, y_mm), (x1_mm, y_mm))
    pts = [(x0_mm, y_mm)]
    n = 72
    for k in range(loops):  # each loop a circle rising from the cable and back to it
        foot = start + k * step
        for i in range(n + 1):
            v = 2 * pi * i / n
            pts.append((round(foot + r * sin(v), 4), round(y_mm - r * (1 - cos(v)), 4)))
    pts.append((x1_mm, y_mm))
    return tuple(pts)


def coil_radius(d: Drawing, x0_mm: float, x1_mm: float, y_mm: float, loops: int,
                cord_mm: float, radius_mm: float, inside_mm: float) -> None:  # fmt: skip
    """Dimension the least bend radius on a slack coil's last loop (as ``slack_coil`` draws
    it with the same values): an arrow from the loop's center to the inside of the cord,
    ``inside_mm`` long, and a leader out past the loop to ``R <inside_mm> min``. ``d`` needs
    ``radius``, ``radius-leader`` and ``quiet`` styles. Nothing is drawn for no coil.

    Parameters
    ----------
    d
        The drawing to draw on.
    x0_mm, x1_mm, y_mm, loops, cord_mm, radius_mm
        The coil, as given to ``slack_coil``.
    inside_mm
        The least bend radius, to the inside of the bend.
    """
    from .bends import length_text

    drawn, step, start = _coil(x0_mm, x1_mm, loops, cord_mm, radius_mm)
    if not drawn:
        return
    cx, cy = start + (drawn - 1) * step, y_mm - radius_mm
    c = 0.7071  # up and right, at 45 degrees
    tip = (cx + (radius_mm + 6) * c, cy - (radius_mm + 6) * c)
    d.add(DrawLine(cx, cy, cx + inside_mm * c, cy - inside_mm * c, style="radius", arrow="end"))
    d.add(DrawLine(cx + radius_mm * c, cy - radius_mm * c, *tip, style="radius-leader"))
    d.add(Text(tip[0] + 1, tip[1], f"R {length_text(inside_mm)} min", 2.4, anchor="start",
               style="quiet"))  # fmt: skip


def spare_width_mm(least_mm: float, width_mm: float | None) -> float:
    """How much straight cable to add for a drawing ``least_mm`` wide to be ``width_mm`` wide.

    Parameters
    ----------
    least_mm
        The width the drawing takes by itself.
    width_mm
        The width asked for; None for its own.

    Returns
    -------
    float
        The length to add, 0 for none.

    Raises
    ------
    AssemblyError
        The width asked for is less than the drawing takes.

    Examples
    --------
    >>> spare_width_mm(180.0, 200.0), spare_width_mm(180.0, None)
    (20.0, 0.0)
    """
    if width_mm is None:
        return 0.0
    spare_mm = round(width_mm - least_mm, 6)  # its own width leaves nothing over
    if not spare_mm >= 0:
        raise AssemblyError(f"This drawing takes at least {ceil(least_mm * 10) / 10:g} mm; "
                            f"width_mm is {width_mm:g}.")  # fmt: skip
    return spare_mm


RADIUS_STYLES = {
    "radius": Style(stroke=INK, width=0.25),
    "radius-leader": Style(stroke=INK, width=0.25),
}


def bend_meta(meta: Meta, radius_mm: float, od_mm: float) -> Meta:
    """``meta`` with the least bend radius of the run it marks and the run's drawn outside
    diameter added to its data (``min-bend-radius-mm``, ``od-mm``), for ``bend_problems``.

    Parameters
    ----------
    meta
        The run's meta.
    radius_mm
        Its least bend radius, to the inside of a bend.
    od_mm
        Its outside diameter as drawn.

    Returns
    -------
    Meta
        The meta, with the two values.
    """
    return replace(meta, data=(*meta.data, ("min-bend-radius-mm", f"{radius_mm:g}"),
                               ("od-mm", f"{od_mm:g}")))  # fmt: skip


def bend_problems(d: Drawing, *, tolerance: float = 0.01) -> list[str]:
    """Each cable run in an assembly drawing (``assembly_drawing``, a hybrid's too) drawn
    with a bend tighter than its least bend radius: a run marked with ``bend_meta`` whose
    tightest bend, measured on the drawing to the inside of the cord, is under that radius by
    more than ``tolerance`` of it (the steps a curve is drawn in). An empty list: every bend
    on the drawing is at least as wide as the cable allows.

    Parameters
    ----------
    d
        The drawing.
    tolerance
        The share of the radius a drawn bend may fall short by, for drawing in steps.

    Returns
    -------
    list[str]
        One line for each run bent too tight.

    Examples
    --------
    >>> from ictdesign.cabling.build import parse
    >>> fan = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 9 m, legs 0.5 m")
    >>> bend_problems(assembly_drawing(fan))
    []
    >>> tight = Drawing()
    >>> _ = tight.add(Polyline(slack_coil(0, 100, 0, 1, 3.0, 8.0),
    ...                        meta=bend_meta(Meta(kind="cord"), 30.0, 3.0)))
    >>> bend_problems(tight)
    ['A cord bends to R 6.5 mm, under its least bend radius of R 30 mm.']
    """
    out = []
    for item in d.items:
        if not isinstance(item, Polyline):
            continue
        data = dict(item.meta.data)
        if "min-bend-radius-mm" not in data:
            continue
        need = float(data["min-bend-radius-mm"])
        drawn = least_radius_mm(item.points) - float(data["od-mm"]) / 2
        if drawn < need * (1 - tolerance):
            what = item.title or f"A {item.meta.kind or 'run'}"
            out.append(f"{what} bends to R {fmt(drawn, 'mm')}, under its least bend radius of "
                       f"R {need:g} mm.")  # fmt: skip
    return out


def bend_rule_for(asm: Assembly, *, cord: bool = False) -> str:
    """The bend radius rule (``bends.bend_rules``) an assembly's cable follows, or with
    ``cord=True`` the rule for one of its legs or cords: fiber of up to 4 fibers bends to a
    fixed radius, more fibers to a multiple of the cable's diameter (TIA-568.3); twisted pair
    to TIA-568.2's; twinax, coax and power to their families'.

    Parameters
    ----------
    asm
        The assembly.
    cord
        The rule for one leg or cord of the assembly rather than for its whole cable.

    Returns
    -------
    str
        The rule's slug.

    Examples
    --------
    >>> from ictdesign.cabling.build import parse
    >>> fan = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, legs 0.5 m")
    >>> bend_rule_for(fan), bend_rule_for(fan, cord=True)
    ('fiber-indoor', 'fiber-indoor-2-4')
    """
    t = asm.type
    if t.startswith(("smf", "mmf")) or t == "aoc":
        fibers = len(asm.profile.lit("B")) if cord else asm.profile.lanes
        return "fiber-indoor-2-4" if fibers <= 4 else "fiber-indoor"
    if t.startswith("dac"):
        return "twinax-dac"
    if t == "mrj21-trunk" and not cord:
        return "multipair"
    if t.startswith(("rg-", "lmr-")) or t == "coaxial":
        return "coax-drop"
    if t == "power":
        return "power-tc"
    return "utp-4pair"  # twisted pair, and USB, which bends as a patch cord does


def assembly_bend(asm: Assembly, od_mm: float | None = None, *, cord: bool = False) -> BendRadii:
    """An assembly's least bend radius at rest and while pulled (``bends.BendRadii``), by its
    cable's rule (``bend_rule_for``) and outside diameter: its own ``cable_od_mm`` where it
    gives one, else the diameter of its ``cable`` type, else ``od_mm`` (as a drawing draws the
    cord), else the rule's typical cable. ``cord=True`` gives a leg's or cord's bend, at ``od_mm``.

    Parameters
    ----------
    asm
        The assembly.
    od_mm
        The cable's (or cord's) outside diameter, where the assembly gives neither its own
        diameter nor a cable type.
    cord
        One leg or cord rather than the whole cable.

    Returns
    -------
    BendRadii
        The bends.

    Examples
    --------
    >>> from ictdesign.cabling.build import parse
    >>> fan = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, legs 0.5 m")
    >>> b = assembly_bend(fan, 3.0)
    >>> b.installed.radius_mm, b.installed.basis, b.pulling.radius_mm
    (30.0, '10 × OD', 60.0)
    >>> assembly_bend(fan, 2.0, cord=True).installed.basis
    '25 mm'
    >>> trunk = parse("12 × MPO-12/APC/unpinned → 12 × MPO-12/APC/unpinned, OS2, 20 m, od 10.7 mm")
    >>> assembly_bend(trunk, 3.0).installed.radius_mm
    107.0
    """
    from .bends import bend_radii
    from .cables import CABLE_TYPES

    od = od_mm
    if not cord and asm.cable_od_mm:
        od = asm.cable_od_mm
    elif not cord and asm.cable in CABLE_TYPES:
        od = CABLE_TYPES[asm.cable].od_mm
    return bend_radii(bend_rule_for(asm, cord=cord), od)


def bend_note(asm: Assembly, cable: BendRadii, cords: BendRadii | None = None) -> str:
    """The note an assembly drawing carries of its least bend radii: the cable's at rest and
    while pulled, and its legs' or cords' where they differ.

    Parameters
    ----------
    asm
        The assembly.
    cable
        The cable's bends (``assembly_bend``).
    cords
        Its legs' or cords' bends, or None.

    Returns
    -------
    str
        The note.

    Examples
    --------
    >>> from ictdesign.cabling.build import parse
    >>> fan = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, legs 0.5 m")
    >>> note = bend_note(fan, assembly_bend(fan, 3.0), assembly_bend(fan, 2.0, cord=True))
    >>> for part in note.split("; "):
    ...     print(part)
    Least bend radius: cable R 30 mm (1.18 in) at rest (10 × OD), R 60 mm (2.36 in) pulled (20 × OD)
    legs R 25 mm (0.98 in) at rest. Bends drawn 1:1, none tighter.
    """
    from .bends import length_text

    def one(b, name: str) -> str:
        i = b.installed
        text = f"{name} R {length_text(i.radius_mm)} at rest"
        if not i.basis.endswith(" mm"):
            text += f" ({i.basis})"
        if b.pulling is not None:
            text += f", R {length_text(b.pulling.radius_mm)} pulled"
            if not b.pulling.basis.endswith(" mm"):
                text += f" ({b.pulling.basis})"
        return text

    parts = [one(cable, "cable")]
    if cords is not None and cords.installed.radius_mm != cable.installed.radius_mm:
        i = cords.installed
        parts.append(f"{'legs' if asm.legs else 'cords'} R {length_text(i.radius_mm)} at rest")
    return f"Least bend radius: {'; '.join(parts)}. Bends drawn 1:1, none tighter."


def assembly_drawing(asm: Assembly, detail: str = "detailed", *,
                     slack_over_m: float | None = SLACK_OVER_M,
                     width_mm: float | None = None) -> Drawing:  # fmt: skip
    """The assembly from the side, cable length not to scale: end A's connectors on the left,
    the cable, and end B's connectors (on legs from the breakout for a breakout) on the right,
    the length dimensioned, and the lane map under it. An assembly with ``power`` (a hybrid
    cable) is drawn as one jacket breaking out at each end into the fiber and a leg for each
    power conductor, ending bare.

    ``detail="detailed"`` draws each plug from ``parts.plugs`` at 1:1 (its housing in the
    TIA-568 color for the cable type and polish) with each end's mating face enlarged below,
    fiber positions numbered; ``"simple"`` draws plain bodies with the panel footprints. The
    cable takes its TIA-598 jacket color (``splices.jacket``); copper takes the assembly's
    ``color``, or gray.

    An assembly longer than ``slack_over_m`` is drawn with a slack coil on its cable, with
    more loops the longer it is (``slack_loops``), so a long run reads as long although its
    length is not to scale.

    ``width_mm`` lines drawings up in a table: the drawing is made that wide by lengthening
    only its straight cable, so plugs, legs, breakouts and the coil keep their size and shape:

    >>> from ictdesign.cabling.build import parse
    >>> cords = [parse("LC/UPC → LC/UPC, OS2, 30 m"), parse("8P8C → 8P8C, Cat6, 2 m")]
    >>> [round(assembly_drawing(c, width_mm=400).view[2], 3) for c in cords]
    [400.0, 400.0]

    Parameters
    ----------
    asm
        The assembly.
    detail
        ``detailed`` or ``simple``.
    slack_over_m
        The length past which the cable is drawn coiled, 3 m by default; None for no coil.
    width_mm
        The drawing's width (its ``view``'s), no less than it takes by itself; None for that.

    Returns
    -------
    Drawing
        The assembly drawing.

    Raises
    ------
    AssemblyError
        ``detail`` is neither of the two, or ``width_mm`` is less than the drawing needs.
    """
    if detail not in ("detailed", "simple"):
        raise AssemblyError("detail is detailed or simple.")
    if asm.power:
        from ._hybrid import from_assembly, hybrid_drawing

        return hybrid_drawing(from_assembly(asm), detail, slack_over_m=slack_over_m,
                              width_mm=width_mm)  # fmt: skip
    return _assembly_drawing(asm, detail, slack_over_m, width_mm=width_mm)


@dataclass
class _ToScale:
    """How ``assembly_pages`` has an assembly drawn: its cable at ``scale`` millimeters per
    meter, no more than ``coil_over_m`` of it drawn out, its notes no wider than ``text_mm``.
    The drawing sets ``span``, where the cable starts and ends in it, and ``coil``, the part of
    that its slack coil takes, which no page may cut."""

    scale: float
    coil_over_m: float
    text_mm: float
    span: tuple[float, float] = (0.0, 0.0)
    coil: tuple[tuple[float, float], ...] = ()

    def cable_mm(self, length_m: float) -> float:
        """The length to draw the cable."""
        return min(length_m, self.coil_over_m) * self.scale

    def text_width(self, coil_x: float) -> float:
        """How wide the notes under the drawing may be: clear of a coil that starts at
        ``coil_x``, so that a page can end between them, but wide enough to read."""
        return min(self.text_mm, max(NOTE_MM, coil_x - 14.0))

    def drew(self, x0: float, x1: float, points: Sequence[tuple[float, float]],
             y: float) -> None:  # fmt: skip
        """Note the cable drawn along ``points`` from ``x0`` to ``x1``: its coil is what
        leaves ``y``, the line it runs along."""
        self.span = (x0, x1)
        off = [px for px, py in points if abs(py - y) > COINCIDENT_MM]
        self.coil = ((min(off) - 4.0, max(off) + 4.0),) if off else ()


def _assembly_drawing(asm: Assembly, detail: str, slack_over_m: float | None,
                      to_scale: _ToScale | None = None,
                      width_mm: float | None = None) -> Drawing:  # fmt: skip
    """``assembly_drawing`` of an assembly with no power, its cable drawn ``to_scale``
    or widened to ``width_mm``."""
    loops = slack_loops(asm.length_m, slack_over_m)
    from ..parts.plugs import PART_STYLES, plug, plug_side, plugs, tone_for

    p = asm.profile
    ends_b = asm.ends("B")
    detailed = detail == "detailed" and all(e.connector in plugs() for e in (asm.a, *ends_b))
    if detailed:
        pa, pb = plug(asm.a.connector), plug(asm.b.connector)
        others = [plug(e.connector) for e in dict.fromkeys(ends_b)]
        len_a = pa.body_mm + pa.boot_mm
        len_b = max(o.body_mm + o.boot_mm for o in others)
        pitch = max(pa.housing_h_mm, *(o.housing_h_mm for o in others)) + 6.0
        cord_a, cord_b = pa.cable_mm, pb.cable_mm  # the cable meets each boot at its size
    elif asm.modules:  # a DAC, active copper cable or AOC: a module at each end, 1:1
        from ..parts.formfactors import form_factor

        fa, fbs = form_factor(asm.a.module), [form_factor(e.module) for e in ends_b]
        len_a, len_b = fa.length_mm, max(f.length_mm for f in fbs)
        pitch = max(fa.height_mm, *(f.height_mm for f in fbs)) + 8.0
        cord_a = cord_b = 2.0 if asm.type == "aoc" else 4.0  # twinax is thicker than fiber
    else:
        len_a = len_b = BODY_MM + BOOT_MM
        pitch = 16.0
        cord_a = cord_b = 2.2
    n = max(p.a_connectors, p.b_connectors)
    height = n * pitch
    from .splices import jacket

    # The TIA-598 jacket color for fiber; otherwise the assembly's own color, or gray.
    color = (jacket(asm.type) or ("", f"#{asm.color}" if asm.color else "#5f5e58"))[1]
    leg_w = cord_b if asm.legs else cord_a
    styles = {
        # Each cord in its color inside a thin dark outline, as channel drawings draw them.
        "cable-edge": Style(stroke="#5f5e58", width=cord_a),
        "cable": Style(stroke=color, width=max(cord_a - 0.5, cord_a * 0.6)),
        "leg-edge": Style(stroke="#5f5e58", width=leg_w),
        "leg": Style(stroke=color, width=max(leg_w - 0.5, leg_w * 0.6)),
        "boot": Style(fill="#d6d5cf", stroke=MUTED, width=0.35),
        "body": Style(fill="#f1f0ec", stroke=INK, width=0.35),
        "furcation": Style(fill="#3c3b37", stroke=INK, width=0.35),
        "label": Style(color=INK),
        "quiet": Style(color=MUTED),
        **RADIUS_STYLES,
        "port": Style(fill="#1d1c1a", stroke="#8f8e84", width=0.3),
        "port-core": Style(fill="#5f5e58"),
        **(PART_STYLES if detailed else {}),
        **(_module_styles() if asm.modules else {}),
    }
    lanes = asm.lanes()
    lane_rows = (len(lanes) + 3) // 4
    face_h = 46.0 if detailed else 0.0
    # Every bend at no less than the cable's least bend radius at rest, to scale with the
    # plugs: the slack coil's loops, a trunk's cords where they split, a breakout's legs.
    bend = assembly_bend(asm, cord_a)
    split_cords = asm.legs is not None or p.a_connectors > 1 or p.b_connectors > 1
    cords = assembly_bend(asm, leg_w if asm.legs else cord_a, cord=True) if split_cords else None
    rc = slack_radius_mm(cord_a, bend.installed.radius_mm)  # to the cable's center line
    rc_cord = cords.installed.radius_mm + cord_a / 2 if cords else 0.0
    rc_leg = cords.installed.radius_mm + leg_w / 2 if cords else 0.0
    rise_a = (p.a_connectors - 1) / 2 * pitch
    rise_b = (p.b_connectors - 1) / 2 * pitch
    bend_a = max(BEND_MM, s_bend_run_mm(rise_a, rc_cord)) if p.a_connectors > 1 else 0.0
    bend_b = (max(BEND_MM, s_bend_run_mm(rise_b, rc_cord))
              if p.b_connectors > 1 and not asm.legs else 0.0)  # fmt: skip
    split_a = max(CABLE_MM * 0.3, bend_a + 4) if bend_a else 0.0
    split_b = max(CABLE_MM * 0.3, bend_b + 4) if bend_b else 0.0
    leg_mm = max(_LEG_MM, s_bend_run_mm(rise_b, rc_leg) + 2) if asm.legs else 0.0
    coil_mm = 2 * rc + 8 + (loops - 1) * max(1.5 * cord_a + 0.8, 0.3 * rc) if loops else 0.0
    cable_mm = max(CABLE_MM, split_a + split_b + coil_mm)
    if to_scale:
        cable_mm = max(cable_mm, to_scale.cable_mm(asm.length_m))
    spare_mm = spare_width_mm(2 * 22 + len_a + len_b + cable_mm + leg_mm + 8, width_mm)
    cable_mm += spare_mm
    width = 2 * 22 + len_a + len_b + cable_mm + leg_mm
    coil_x = 22 + len_a + (cable_mm - coil_mm) / 2
    text_w = min(width, to_scale.text_width(coil_x)) if to_scale else width
    note = wrap(bend_note(asm, bend, cords), 2.6, text_w)
    total_h = height + 34 + face_h + lane_rows * 5 + 10 + 4.5 * len(note)
    if asm.head:
        from .pulling import _draw_head, head_height_mm, head_styles

        total_h += head_height_mm(asm)
        styles |= head_styles()
    from .build import describe  # build reads assemblies from here
    from .catalog import part_number

    line = describe(asm)
    # The title over the plugs, and over the slack coil where it rises higher.
    title_y = min(-8.0, height / 2 - 2 * rc - 4) if loops else -8.0
    d = Drawing(view=(-4, title_y - 6, width + 8, total_h - title_y + 6), units="mm",
                stroke=0.35, font=3.0,
                title=asm.name, desc=f"{line} ({p.slug}). "
                f"{'Cable to scale' if to_scale else 'Cable length not to scale'}"
                f"{', its slack drawn coiled' if loops else ''}"
                f"{'; plugs 1:1, bodies schematic' if detailed else ''}.",
                styles=styles)  # fmt: skip
    if not to_scale:  # a page has its own title
        d.add(Text(0, title_y, truncate(asm.name, 4.0, width), 4.0, anchor="start",
                   style="label"))  # fmt: skip
    mid = height / 2

    def simple(x: float, y: float, end: End, k: int, left: bool) -> None:
        """A connector: face, body and boot, pointing outwards; a module, its front (where
        the cable leaves it) towards the cable and its card edge outwards."""
        if end.module:
            from ..parts.formfactors import form_factor, module_side

            f = form_factor(end.module)
            nose = f.front_mm * (0.45 if f.family.startswith("sfp") else 0.4)  # as drawn
            t = (translate(ea - nose, y) @ Transform.mirror_x() if left
                 else translate(xb + nose, y))  # fmt: skip
            d.add(Use(module_side(end.module), t, title=f"{end.label()} {k}"))
            lx = x - 4 if left else x + 4
            d.add(Text(lx, y + 1, str(k), 2.4, anchor="end" if left else "start",
                       style="quiet"))  # fmt: skip
            return
        face = connector_component(end.connector)
        c = connector(end.connector)
        scale_h = min(c.height_mm, pitch - 4)
        fx = x - 6 if left else x + 6
        d.add(Use(face, translate(fx, y), title=f"{end.label()} {k}"))
        # Face outwards, then body, then the boot towards the cable.
        body = x if left else x - BODY_MM
        boot = x + BODY_MM if left else x - BODY_MM - BOOT_MM
        d.add(Rect(body, y - scale_h / 2, BODY_MM, scale_h, rx=1, style="body"))
        d.add(Rect(boot, y - scale_h / 3, BOOT_MM, scale_h * 2 / 3, rx=2, style="boot"))
        d.add(Text(fx, y + pitch / 2 - 0.5, str(k), 2.4, style="quiet"))

    def fine(x: float, y: float, end: End, k: int, left: bool, positions: int) -> None:
        """A detailed plug at 1:1, its mating face at x, pointing outwards."""
        tone = tone_for(asm.type, end.polish)
        side = plug_side(end.connector, tone)
        t = translate(x, y) if left else translate(x, y) @ Transform.mirror_x()
        d.add(Use(side, t, title=f"{end.label(positions)} {k}"))
        lx = x - 4 if left else x + 4
        d.add(Text(lx, y + 1, str(k), 2.4, anchor="end" if left else "start", style="quiet"))

    xa = 22.0
    ea = xa + len_a  # where the cable leaves end A
    ys_a = [mid + (i - (p.a_connectors - 1) / 2) * pitch for i in range(p.a_connectors)]
    xb = ea + cable_mm + leg_mm  # where end B's boots start
    ys_b = [mid + (i - (p.b_connectors - 1) / 2) * pitch for i in range(p.b_connectors)]
    for i, y in enumerate(ys_a, 1):
        if detailed:
            fine(xa, y, asm.a, i, True, p.a_positions)
        else:
            simple(xa, y, asm.a, i, True)
    for i, y in enumerate(ys_b, 1):
        if detailed:
            own = plug(ends_b[i - 1].connector)  # each plug's boot meets its leg at xb
            fine(xb + own.body_mm + own.boot_mm, y, ends_b[i - 1], i, False, p.b_positions)
        else:
            simple(xb + len_b, y, ends_b[i - 1], i, False)
    # The cable, joining the boots: a trunk bundles at each end, a breakout at its furcation.
    # A multi-cord trunk (a duplex zipcord) runs its cords apart for a third of the way, then
    # joins: at least 0.3 of the cable from each end, each cord curving in at its least bend
    # radius, over BEND_MM or more.
    join_a, join_b = ea + split_a, (ea + cable_mm if asm.legs else xb - split_b)
    if p.a_connectors == 1:  # one plug: the cable runs straight out of its boot
        join_a = ea
    if p.b_connectors == 1:
        join_b = xb
    # Legs and bundled cords leave and arrive level, curving between, as they lie on a bench.
    leg = "leg" if asm.legs else "cable"
    # (points, style, least bend radius, drawn OD): outlines first, then the color
    runs: list[tuple[tuple, str, float, float]] = []
    r_cord = cords.installed.radius_mm if cords else 0.0
    for y in ys_a if join_a > ea else ():
        runs.append((((ea, y),) + tuple(s_bend((join_a - bend_a, y), (join_a, mid), rc_cord)),
                     "cable", r_cord, cord_a))  # fmt: skip
    trunk = len(runs)  # the cable itself, which carries the assembly's line and part number
    coil_a, coil_b = join_a + spare_mm / 2, join_b - spare_mm / 2  # the coil keeps its shape
    coil = slack_coil(coil_a, coil_b, mid, loops, cord_a, rc)
    coiled = ((join_a, mid), *coil[1:-1], (join_b, mid))
    if to_scale:
        to_scale.drew(ea, ea + cable_mm, coiled, mid)
    runs.append((coiled, "cable",
                 bend.installed.radius_mm, cord_a))  # fmt: skip
    for y in ys_b if join_b < xb else ():
        if asm.legs:  # legs fan out from the furcation all the way to their plugs
            runs.append((tuple(s_bend((join_b, mid), (xb, y), rc_leg)), leg, r_cord, leg_w))
        else:
            runs.append((tuple(s_bend((join_b, mid), (join_b + bend_b, y), rc_cord))
                         + ((xb, y),), leg, r_cord, cord_a))  # fmt: skip
    meta = Meta(id=asm.slug or "assembly", kind="assembly",
                data=(("line", line), ("part-number", part_number(asm))))  # fmt: skip
    for suffix in ("-edge", ""):
        for k, (pts, style, r_in, od) in enumerate(runs):
            if suffix:
                d.add(Polyline(pts, style=style + suffix))
            elif k == trunk:
                d.add(Polyline(pts, style=style, title=line, meta=bend_meta(meta, r_in, od)))
            else:
                d.add(Polyline(pts, style=style, meta=bend_meta(Meta(kind="cord"), r_in, od)))
    if asm.legs:
        d.add(Rect(join_b - 7, mid - 2.6, 14, 5.2, rx=2.6, style="furcation", title="Furcation"))
        legs = f"Legs {asm.legs.leg_length_m:g} m"
        if asm.legs.stagger_m:
            legs += f", staggered {asm.legs.stagger_m:g} m"
        d.add(Text((join_b + xb) / 2, mid - height / 2 - 3, legs, 2.6, style="quiet"))
    d.add(Dim(xa, height + 6, xb + len_b, height + 6,
              f"{asm.length:g} {asm.length_unit}", -4))  # fmt: skip
    coil_radius(d, coil_a, coil_b, mid, loops, cord_a, rc, bend.installed.radius_mm)
    y = height + 18
    if detailed:
        y = draw_faces(d, asm, xa + 10, xb + len_b - 10, y, face_h=face_h)
    for k, text in enumerate(note):
        d.add(Text(0, y + k * 4.5, text, 2.6, anchor="start", style="quiet"))
    y += 4.5 * len(note)
    if asm.head:
        y = _draw_head(d, asm, 0, y, text_w)
    draw_lane_map(d, asm, 0, y + 2, text_w)
    return d


def assembly_pages(asm: Assembly, paper: str = "letter", *, orientation: str = "landscape",
                   scale: float = 10.0, detail: str = "detailed", title: str = "",
                   overlap_mm: float = 6.0, coil_over_m: float = 15.0,
                   sheets: Sequence[str] = ()) -> list[Drawing]:  # fmt: skip
    """The assembly with its cable drawn at ``scale`` millimeters of paper per meter (10:
    1:100) and spread over pages of ``paper`` (``draw.paginate``), cut only along plain cable,
    never through a plug, a leg, a label or a coil. A hybrid cable is drawn the same way.

    A cable longer than ``coil_over_m`` is drawn that long with the rest in its slack coil.
    Plugs, legs and bends stay 1:1. Each cut is a lettered continuation mark on both pages,
    naming the other page and how far along the cable it is from end A.

    Parameters
    ----------
    asm
        The assembly.
    paper
        The paper: a ``draw.sheets`` paper's name, ``letter`` or ``tabloid``.
    orientation
        ``landscape`` or ``portrait``.
    scale
        Millimeters of paper per meter of cable.
    detail
        ``detailed`` or ``simple``, as ``assembly_drawing`` takes it.
    title
        The title, the assembly's name when empty.
    overlap_mm
        How far each page reaches back past the cut it continues from.
    coil_over_m
        The length past which the cable is coiled; ``math.inf`` for no coil.
    sheets
        The sheet numbers the pages go on in a sheet set, as ``draw.paginate`` takes them.

    Returns
    -------
    list of Drawing
        The pages, each the size of the paper in mm, for ``draw.pdf.pdf_pages``.

    Raises
    ------
    PaginateError
        When the drawing is taller than the page, or an end with its legs is wider.
    """
    from ..draw.paginate import page_size, paginate

    if detail not in ("detailed", "simple"):
        raise AssemblyError("detail is detailed or simple.")
    if scale <= 0 or coil_over_m <= 0:
        raise AssemblyError("scale and coil_over_m are more than 0.")
    fit = _ToScale(scale, coil_over_m, page_size(paper, orientation)[0] - _PAGE_TEXT_MM)
    if asm.power:
        from ._hybrid import from_assembly, hybrid_drawing

        d = hybrid_drawing(from_assembly(asm), detail, slack_over_m=coil_over_m, to_scale=fit)
    else:
        d = _assembly_drawing(asm, detail, coil_over_m, fit)
    x0, x1 = fit.span
    drawn_mm = fit.cable_mm(asm.length_m)
    true = x1 - x0 <= drawn_mm + COINCIDENT_MM  # a short cable is drawn longer, for its bends

    def at(x: float) -> str:
        if not true:
            return ""
        near_a = x < (x0 + x1) / 2  # the coil is in the middle: measure from the nearer end
        along_m = (x - x0) / scale if near_a else asm.length_m - (x1 - x) / scale
        return f"{fmt(along_m, 'm')} from end A"

    words = f"Cable 1:{1000 / scale:g}, plugs and bends 1:1" if true else "Cable not to scale"
    if asm.length_m > coil_over_m:
        words += f", over {coil_over_m:g} m coiled"
    return paginate(d, paper, orientation=orientation, at=at, keep=fit.coil,
                    title=title or asm.name, scale_label=words, overlap_mm=overlap_mm,
                    anchor="assembly", sheets=sheets)  # fmt: skip


def _module_styles() -> dict:
    from ..parts.formfactors import MODULE_STYLES

    return dict(MODULE_STYLES)


def zoom_label(name: str, mag: float) -> str:
    """``End A face view, 3× zoom``: how much a face view is enlarged, worded so that it
    does not read as a count of faces.

    Parameters
    ----------
    name
        What the view shows, such as ``End A face view``.
    mag
        How much it is enlarged.

    Returns
    -------
    str
        The label.
    """
    return f"End {name} face view, {mag:.3g}× zoom"


@keywords("face_h")
def draw_faces(d: Drawing, asm: Assembly, xa: float, xb: float, y: float,
               *, face_h: float = 46.0) -> float:  # fmt: skip
    """Each end's mating face, enlarged, key up, as seen looking into the plug, centered on
    ``xa`` and ``xb`` from ``y`` down, each labeled with its zoom; returns the y under them.
    ``d`` needs ``parts.plugs.PART_STYLES`` and a ``quiet`` style.

    Parameters
    ----------
    d
        The drawing to draw on.
    asm
        The assembly.
    xa
        End A's center.
    xb
        End B's center.
    y
        The top of the faces.
    face_h
        The height each face takes.

    Returns
    -------
    float
        The y under the faces.
    """
    from ..parts.plugs import plug, plug_face, tone_for

    p = asm.profile
    ends = ((xa, asm.a, p.a_positions, "A"), (xb, asm.b, p.b_positions, "B"))
    for x, end, positions, name in ends:
        pl = plug(end.connector)
        mag = min(3.0, (face_h - 8) / max(pl.housing_w_mm, pl.housing_h_mm + 1.6))
        face = plug_face(end.connector, positions if pl.ferrule == "mt" else 0,
                         pins=end.pins, tone=tone_for(asm.type, end.polish),
                         lit=p.lit(name) if p.fibers else ())  # fmt: skip
        d.add(Use(face, translate(x, y + face_h / 2 - 4) @ scale(mag),
                  title=f"End {name} face"))  # fmt: skip
        d.add(Text(x, y + face_h - 6, zoom_label(name, mag), 2.4, style="quiet"))
    return y + face_h


@keywords("heading")
def draw_lane_map(d: Drawing, asm: Assembly, x: float, y: float, width: float,
                  *, heading: str = "") -> float:  # fmt: skip
    """The assembly's ends, profile, polarity and type on one line at ``y``, ``heading``
    before them, and its lane map under it, four to a row: A connector.position →
    B connector.position; returns the y under them. ``d`` needs ``label`` and ``quiet``.

    Parameters
    ----------
    d
        The drawing to draw on.
    asm
        The assembly.
    x
        The left edge.
    y
        The first line's y.
    width
        The width the map takes.
    heading
        Text before the line.

    Returns
    -------
    float
        The y under the map.
    """
    p = asm.profile
    d.add(Text(x, y, f"{heading}A: {asm.end_label('A')} · B: {asm.end_label('B')} · "
               f"{p.slug} · type {asm.polarity} · {asm.type}", 2.8,
               anchor="start", style="label"))  # fmt: skip
    lanes = asm.lanes()
    for k, lane in enumerate(lanes):
        r, c = divmod(k, 4)
        text = f"A{lane.a[0]}.{lane.a[1]} → B{lane.b[0]}.{lane.b[1]}"
        d.add(Text(x + c * (width / 4), y + 8 + r * 5, text, 2.6, anchor="start",
                   style="quiet"))  # fmt: skip
    return y + 8 + ((len(lanes) + 3) // 4) * 5


__all__ = ["AssemblyError",
    "BOM_HEADER", "LENGTH_UNITS", "MODULE_TYPES", "NETBOX_CABLE_TYPES", "PINS", "POLARITIES",
    "POLISHES",
    "Assembly", "Breakout", "Conductors", "End", "Lane", "Legs", "Pins", "Plugs", "Polarity",
    "Polish", "Profile", "PullingHead", "SLACK_MAX_LOOPS", "SLACK_OVER_M", "assemblies", "assembly",
    "assembly_drawing", "assembly_pages", "bom", "breakout_rows", "draw_faces", "draw_lane_map",
    "power_row",
    "slack_coil", "slack_loops", "slack_radius_mm", "spare_width_mm", "RADIUS_STYLES",
    "assembly_bend", "bend_meta", "bend_note", "bend_problems", "bend_rule_for", "coil_radius",
    "spec", "zoom_label",
]  # fmt: skip
