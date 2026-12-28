"""How hybrid cables read, write and draw: the work behind an ``Assembly`` with ``power``.

Private: ``cabling.build``, ``cabling.catalog`` and ``assemblies.assembly_drawing`` read and
draw an assembly with power through here, and ``cabling.hybrids`` re-exports it, deprecated,
for one minor version. What follows is how the ``Hybrid`` view of one works.

A hybrid cable feeds a remote radio, a DAS remote, a small cell or a camera: its fibers carry
the signal and its copper pairs carry the DC that powers the far end, often −48 V, out on one
conductor of each pair and back on the other. It is not a data cable: a twisted-pair or coax
cable under the same jacket as fiber is written as its own assembly. A ``Hybrid`` holds the
fiber as an ordinary ``Assembly`` (its ``unit``, with its own plugs, profile and polarity) and
the power as ``Conductors``, a count of one conductor from ``power.conductors``, two for each
pair, bare at both ends where they land on a terminal block or a surge protector. It is
written as one line, as ``cabling.build`` writes an assembly, with the power conductors
joined to the cable type by ``+``::

    2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B

``type``, ``legs`` and ``stagger`` are the fiber's; ``breakout``, ``color``, ``label``,
``name`` and ``cable`` are the hybrid's own. ``breakout fiber 1 m power 3 m`` gives how far
the fiber unit and the power pairs run past the jacket at both ends, as a factory breakout has
them (``breakout A ...`` and ``breakout B ...`` when the ends differ); the length stays end to
end. The part number adds the conductors' code to the fiber's:
``2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B``. The power comes from the same data as PoE and bonding,
so the cable knows its resistance and voltage drop:

>>> h = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B")
>>> h.part_number, h.unit("fiber").part_number
('2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B', '2LCU-2LCU-OS2-30M-B')
>>> describe(h)
'2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B'
>>> from_part_number("2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B") == h
True
>>> h.conductors[0].conductor, h.voltage_drop_v(10)
('12awg-cu-stranded', 3.19)

The fiber takes its place in a channel like any assembly (``Hybrid.unit``), and NetBox, which
has no hybrid cable type, gets a fiber cable and a power cable (``Hybrid.to_netbox``).
Problems point at the words they are about, as for any line:

>>> e = diagnose("2 × LC/UPC → 2 × LC/UPC, OS2 + 3 × 12 AWG Cu stranded, 30 m")[0]
>>> print(e.message)
Power conductors come in pairs, out and back; 3 × 12 AWG Cu stranded is an odd count.
>>> print(str(e).splitlines()[-1])
                                 ^^^^^^^^^^^^^^^^^^^^^^
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Literal

from ..draw import Drawing
from ..errors import ICTDesignError
from ..lines import LineError, Word, fields, strip, suggest, unquote
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from .assemblies import (
    _CONDUCTOR_CODE,
    LENGTH_UNITS,
    SLACK_OVER_M,
    Assembly,
    AssemblyError,
    Breakout,
    Conductors,
    End,
    _ToScale,
    breakout_rows,
    power_row,
)
from .build import (
    ARROWS,
    OPTIONS,
    _checked,
    _color,
    _end,
    _media,
    _meters,
    _option,
    _read,
    color_names,
)
from .build import describe as _describe_assembly
from .catalog import (
    _END,
    _SLUGS,
    _is_fiber,
    _parse_end,
    _read_breakouts,
    breakout_code,
    check,
    media_code,
)
from .catalog import from_part_number as _assembly_from_part_number


class HybridError(ICTDesignError):
    """A hybrid cable the library can't use."""


Kind = Literal["fiber", "twisted-pair", "coax"]
KINDS: tuple[Kind, ...] = ("fiber",)  # the units a hybrid holds: its fiber alone
_KIND_NAMES = {"fiber": "Fiber", "twisted-pair": "Twisted-pair", "coax": "Coax"}
_COAX = ("coaxial", "rg-", "lmr-")


def medium_kind(cable_type: str) -> Kind | None:
    """Which unit a NetBox cable type makes: fiber, twisted pair or coax, or None for a cable
    that can't be a hybrid's unit (power, USB, DAC, AOC).

    >>> medium_kind("smf-os2"), medium_kind("cat6a"), medium_kind("rg-6"), medium_kind("usb")
    ('fiber', 'twisted-pair', 'coax', None)
    """
    if cable_type.startswith(("smf", "mmf")):
        return "fiber"
    if cable_type.startswith("cat"):
        return "twisted-pair"
    if cable_type.startswith(_COAX):
        return "coax"
    return None


def plug_kind(connector: str) -> Kind | None:
    """Which unit a plug (a connectors.toml slug) goes to."""
    if _is_fiber(connector):
        return "fiber"
    copper: dict[str, Kind] = {"8p8c": "twisted-pair", "f": "coax"}
    return copper.get(connector)


@dataclass(frozen=True, slots=True)
class Hybrid:
    """A hybrid cable assembly: one fiber unit and DC power ``conductors`` under one jacket,
    each conductor counted, two for each pair. ``units`` holds the fiber unit alone. ``label``,
    ``color`` (hex, as NetBox stores it) and ``cable`` (a ``cables.CABLE_TYPES`` key) are the
    whole cable's."""

    name: str
    units: tuple[Assembly, ...]
    conductors: tuple[Conductors, ...] = ()  # DC power pairs, bare at both ends
    breakouts: tuple[Breakout, ...] = ()  # end A's and end B's fiber and power legs
    label: str = ""
    color: str = ""
    cable: str = ""
    part_number: str = ""
    slug: str = ""
    source: str = ""
    problems: tuple[str, ...] = field(default=(), compare=False)

    def __post_init__(self):
        who = self.name or self.part_number or "Hybrid"
        kinds = [medium_kind(u.type) for u in self.units]
        if len(self.units) != 1 or kinds != ["fiber"]:
            raise HybridError(f"{who}: a hybrid cable is one fiber unit with DC power pairs; "
                             "a twisted-pair or coax cable is its own assembly.")  # fmt: skip
        if not self.conductors:
            raise HybridError(f"{who}: a hybrid cable carries DC power pairs with its fiber; "
                             "without them it is an assembly.")  # fmt: skip
        if len({c.conductor for c in self.conductors}) != len(self.conductors):
            raise HybridError(f"{who}: give each conductor once, with its count.")
        for c in self.conductors:
            if c.count % 2:
                raise HybridError(f"{who}: {_ODD.format(c.text)}")
        if self.breakouts and len(self.breakouts) != 2:
            raise HybridError(f"{who}: give a breakout for end A and one for end B.")
        if sum(max(b.fiber_m, b.power_m) for b in self.breakouts) >= self.length_m:
            raise HybridError(f"{who}: the breakouts' legs leave no shared jacket; the length "
                              "is end to end, legs included.")  # fmt: skip

    @property
    def kinds(self) -> tuple[Kind, ...]:
        return tuple(medium_kind(u.type) for u in self.units)  # type: ignore[misc]

    @property
    def length(self) -> float:
        return self.units[0].length

    @property
    def length_unit(self) -> str:
        return self.units[0].length_unit

    @property
    def length_m(self) -> float:
        return self.length * LENGTH_UNITS[self.length_unit]

    def voltage_drop_v(self, current_a: float, temperature_c: float = 20.0) -> float:
        """What the power conductors drop over the cable's length carrying ``current_a``,
        out on half of them and back on the other half (``power.conductors``), as for a
        DC feed to a radio or a camera. Needs an even count of one conductor.

        >>> h = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m, type B")
        >>> h.voltage_drop_v(1.5)
        1.98
        """
        from ..power.conductors import voltage_drop_v

        if len(self.conductors) != 1 or self.conductors[0].count % 2:
            raise HybridError(f"{self.name}: a voltage drop needs one conductor size, an even "
                             "count of it.")  # fmt: skip
        c = self.conductors[0]
        return voltage_drop_v(c.spec, current_a, self.length_m, temperature_c=temperature_c,
                              sets=c.count // 2)  # fmt: skip

    def unit(self, kind: str) -> Assembly:
        """The fiber unit (``kind="fiber"``), to take its place in
        a channel as any assembly does (see ``unit_of``)."""
        return unit_of(self, kind)

    def to_netbox(self) -> list[dict]:
        """``Assembly.to_netbox``: a fiber cable and a power cable."""
        return as_assembly(self).to_netbox()

    def to_dict(self) -> dict:
        """The hybrid as plain data for JSON (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Hybrid:
        return _from_dict(data, cls)


_ODD = "Power conductors come in pairs, out and back; {} is an odd count."
_SOURCE = "hybrid unit: "


def unit_of(h: Hybrid, kind: str) -> Assembly:
    """The unit of a medium, named for the cable it is in and with the cable's label. Its
    ``source`` names the hybrid, so a channel writes it back as ``unit KIND, LINE``.

    >>> h = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m")
    >>> fiber = unit_of(h, "fiber")
    >>> fiber.name, fiber.part_number
    ('Hybrid cable, OS2 + 2 × 12 AWG Cu stranded, 30 m, fiber unit', '2LCU-2LCU-OS2-30M-B')
    """
    if kind not in h.kinds:
        raise HybridError(f"{h.name} has no {kind} unit; it has {' and '.join(h.kinds)}.")
    u = h.units[list(h.kinds).index(kind)]
    return replace(u, name=f"{h.name}, {kind} unit", label=h.label,
                   source=f"{_SOURCE}{kind}, {describe(h)}")  # fmt: skip


def as_assembly(h: Hybrid) -> Assembly:
    """The hybrid as an assembly with ``power``: its fiber unit with the hybrid's name, label,
    color, cable, part number and conductors."""
    return replace(h.units[0], name=h.name, label=h.label, color=h.color, cable=h.cable,
                   part_number=h.part_number or part_number(h), slug=h.slug, source=h.source,
                   problems=h.problems, power=h.conductors,
                   breakouts=h.breakouts)  # fmt: skip


def from_assembly(asm: Assembly) -> Hybrid:
    """The hybrid an assembly with ``power`` makes, its fiber as the one unit."""
    h = Hybrid(name=asm.name, units=(asm.fiber,), conductors=asm.power,
               breakouts=asm.breakouts, label=asm.label,
               color=asm.color, cable=asm.cable, slug=asm.slug, source=asm.source,
               problems=asm.problems)  # fmt: skip
    return replace(h, name=asm.name or _name(h), part_number=asm.part_number or part_number(h))


def unit_source(asm: Assembly) -> str:
    """``KIND, LINE`` for a unit that ``unit_of`` took from a hybrid, else ""."""
    return asm.source[len(_SOURCE) :] if asm.source.startswith(_SOURCE) else ""


# --- part numbers ----------------------------------------------------------------------------


def part_number(h: Hybrid) -> str:
    """The part number: each end's and the media's codes joined by ``+``, unit by unit, then
    the length, the fiber unit's polarity and any legs, as an assembly's part number has them."""
    tokens = [u.part_number.split("-") for u in h.units]
    out = ["+".join(t[i] for t in tokens) for i in range(3)]
    out[2] = "+".join([out[2], *(c.code for c in h.conductors)])
    fiber = h.units[h.kinds.index("fiber")]
    out += [tokens[0][3], fiber.polarity]
    legs = next((t[5] for t in tokens if len(t) == 6), "")
    breakouts = breakout_code(h.breakouts)
    return "-".join(out + [t for t in (legs, breakouts) if t])


def from_part_number(pn: str, **extra) -> Hybrid:
    """The hybrid a part number describes; ``extra`` sets ``name``, ``label``, ``color`` and
    ``cable``."""
    tokens = pn.strip().upper().split("-")
    breakouts = _read_breakouts(tokens[-1]) if len(tokens) > 5 else None
    if breakouts:
        tokens = tokens[:-1]
    if len(tokens) not in (5, 6) or "+" not in tokens[2]:
        raise HybridError(f"{pn}: a hybrid's part number joins its media with +, as "
                         "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B.")  # fmt: skip
    from .catalog import _MEDIA

    media, power = [], []
    for code in tokens[2].split("+"):
        if code in _MEDIA:
            media.append(code)
        elif _CONDUCTOR_CODE.match(code):
            power.append(Conductors.read(code))
        else:
            raise HybridError(f"{pn}: “{code}” is not a fiber cable type code (OS2, OM4, ...) "
                             "or power conductors (2X16AWGCU).")  # fmt: skip
    kinds = [medium_kind(_MEDIA[c]) for c in media]

    def groups(token: str) -> dict:
        out: dict = {}
        for g in token.split("+"):
            if not _END.match(g):
                raise HybridError(f"{pn}: “{g}” is not an end ([count]CODE[positions]...).")
            out.setdefault(plug_kind(_SLUGS[_END.match(g).group(2)]), []).append(g)  # type: ignore[union-attr]
        return out

    a, b = groups(tokens[0]), groups(tokens[1])
    for kind in sorted({*a, *b} - set(kinds), key=str):
        raise HybridError(f"{pn}: a {kind} plug needs a {kind} cable type.")
    units = []
    for code, kind in zip(media, kinds, strict=True):
        if kind not in a or kind not in b:
            raise HybridError(f"{pn}: the {code} unit needs its plugs on both ends.")
        ea, eb = _parse_end(a[kind][0], pn), [_parse_end(g, pn) for g in b[kind]]
        fans = (ea[1], ea[2]) != (sum(e[1] for e in eb), eb[0][2])
        polarity = tokens[4] if kind == "fiber" else "A"
        legs = [tokens[5]] if len(tokens) == 6 and fans else []
        unit_pn = "-".join(["+".join(a[kind]), "+".join(b[kind]), code, tokens[3], polarity,
                            *legs])  # fmt: skip
        units.append(_assembly_from_part_number(unit_pn))
    h = Hybrid(name=extra.get("name", ""), units=tuple(units), conductors=tuple(power),
               breakouts=breakouts or (), label=extra.get("label", ""),
               color=extra.get("color", ""), cable=extra.get("cable", ""))  # fmt: skip
    return replace(h, name=extra.get("name") or _name(h), part_number=part_number(h))


def _name(h: Hybrid) -> str:
    """A description from the fields: ``Hybrid cable, OS2 + 2 × 12 AWG Cu stranded, 30 m``."""
    media = " + ".join([*(media_code(u.type) for u in h.units),
                        *(c.text for c in h.conductors)])  # fmt: skip
    return f"Hybrid cable, {media}, {h.length:g} {h.length_unit}"


# --- lines -----------------------------------------------------------------------------------


def _looks_like_conductors(text: str) -> bool:
    t = text.upper()
    return any(k in t for k in ("AWG", "KCMIL", "MCM", "MM", "#"))


def _groups(text: str, word: Word) -> list[Word]:
    out, start = [], word.start
    for k in [i for i in range(word.start, word.end) if text[i] == "+"] + [word.end]:
        out.append(strip(text, start, k))
        start = k + 1
    return out


@dataclass(frozen=True, slots=True)
class _Unit:
    parsed: object  # build._Parsed
    line: str  # the unit's own line
    medium: Word  # where its cable type is in the whole line
    a: tuple[Word, ...]  # where its plugs are on each end
    b: tuple[Word, ...]
    length: Word


@dataclass(frozen=True, slots=True)
class _Parsed:
    hybrid: Hybrid
    units: tuple[_Unit, ...]


_BREAKOUT_WORDS = re.compile(
    r"^breakout(?:\s+([AB]))?\s+fiber\s+(\S+\s*\S*?)\s+power\s+(\S+\s*\S*)$", re.I
)


def _breakout(f: Word, line: str) -> dict[str, Breakout]:
    """``breakout [A|B] fiber 1 m power 3 m``: the breakout at one end, or at both."""
    m = _BREAKOUT_WORDS.match(f.text.strip())
    hint = (
        "Write breakout fiber 1 m power 3 m, or one for each end: breakout A fiber 1 m power 3 m."
    )
    if not m:
        raise LineError(f"“{f.text}” is not a breakout.", line, (f.start, f.end), hint)
    side, fiber, power = m.groups()
    try:
        b = Breakout(_meters(fiber, "fiber leg", line, (f.start, f.end)),
                     _meters(power, "power leg", line, (f.start, f.end)))  # fmt: skip
    except AssemblyError as e:
        raise LineError(str(e), line, (f.start, f.end), hint) from None
    return dict.fromkeys(side.upper() if side else "AB", b)


def _read_hybrid(text: str) -> _Parsed:
    line = text.strip()
    parts = fields(line)
    head = parts[0]
    arrow = next((a for a in ARROWS if a in head.text), None)
    if arrow is None:
        raise LineError(
            "A line starts with end A, an arrow and end B.",
            line,
            (head.start, head.end),
            "Write it as 2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m.",
        )
    if len(parts) < 3:
        raise LineError(
            "A line needs the cable types and the length after the ends.",
            line,
            (len(line), len(line) + 1),
            "Add them: , OS2 + 2 × 12 AWG Cu stranded, 30 m",
        )
    cut = line.index(arrow, head.start)
    sides = {"A": _groups(line, strip(line, head.start, cut)),
             "B": _groups(line, strip(line, cut + len(arrow), head.end))}  # fmt: skip
    media: list[Word] = []
    power: list[Conductors] = []
    kinds: list[Kind] = []
    types = []
    for w in _groups(line, parts[1]):
        t = _media().get(w.text.upper())
        if t is None and _looks_like_conductors(w.text):
            try:
                found = Conductors.read(w.text)
            except ValueError as e:
                raise LineError(f"“{w.text}”: {e}", line, (w.start, w.end),
                                "Write power conductors as a count and a conductor, such as "
                                "2 × 16 AWG Cu or 2 × 2.5 mm² Cu.") from None  # fmt: skip
            if any(c.conductor == found.conductor for c in power):
                raise LineError(f"{found.spec.text} is given twice.", line, (w.start, w.end),
                                "Give each conductor once, with its count.")  # fmt: skip
            if found.count % 2:
                raise LineError(_ODD.format(found.text), line, (w.start, w.end),
                                f"Write {found.count + 1} × or {found.count - 1} × "
                                f"{found.spec.text}, two for each pair.")  # fmt: skip
            power.append(found)
            continue
        if t == "power":
            raise LineError("Power conductors need their size and material.", line,
                            (w.start, w.end), "Write them as 2 × 16 AWG Cu.")  # fmt: skip
        media.append(w)
        if t is None:
            raise LineError(
                f"“{w.text}” is not a cable type.",
                line,
                (w.start, w.end),
                suggest(w.text, ["OS2", "OM3", "OM4", "OM5"])
                or "Use OS2, OM4 or a NetBox fiber cable type.",
            )
        kind = medium_kind(t)
        if kind != "fiber":
            raise LineError(
                f"{w.text} can't go in a hybrid cable: a hybrid is fiber with DC power pairs.",
                line,
                (w.start, w.end),
                f"Write the {w.text} cable as its own assembly, and its plugs with it.",
            )
        if kind in kinds:
            raise LineError(
                f"Two {kind} cable types.",
                line,
                (w.start, w.end),
                "Give each medium once; its plugs go in one unit.",
            )
        kinds.append(kind)
        types.append(t)
    plugs: dict[str, dict[Kind, list[Word]]] = {"A": {}, "B": {}}
    for side, words in sides.items():
        for w in words:
            kind = plug_kind(_end(line, w).end.connector)
            if kind != "fiber":
                raise LineError(
                    f"End {side}: {w.text} is not a fiber plug; a hybrid's power pairs end bare.",
                    line,
                    (w.start, w.end),
                    "Drop it, and write a copper data cable as its own assembly.",
                )
            if kind not in kinds:
                raise LineError(
                    f"End {side}: {w.text} has no fiber cable type to go with.",
                    line,
                    (w.start, w.end),
                    "Add OS2 or OM4 to the cable types.",
                )
            plugs[side].setdefault(kind, []).append(w)
    for w, kind in zip(media, kinds, strict=True):
        for side in ("A", "B"):
            if kind not in plugs[side]:
                raise LineError(
                    f"End {side} has no plug for the {w.text} unit.",
                    line,
                    (w.start, w.end),
                    f"Add its plug on end {side}, or drop {w.text}.",
                )
    if not power:
        w = parts[1]
        raise LineError(
            "A hybrid cable carries DC power pairs with its fiber.",
            line,
            (w.start, w.end),
            f"Add them, as {w.text} + 2 × 12 AWG Cu stranded, or write it as an assembly.",
        )
    opts: dict[str, Word] = {}
    breakouts: dict[str, Breakout] = {}
    for f in parts[3:]:
        key = _option(f)[0]
        key = {"a-to-b": "type", "a-to-a": "type"}.get(key, key)
        if key == "breakout":
            for side, at in _breakout(f, line).items():
                if side in breakouts:
                    raise LineError(f"End {side}'s breakout is given twice.", line,
                                    (f.start, f.end))  # fmt: skip
                breakouts[side] = at
            continue
        if key in ("od", "head"):
            raise LineError("A hybrid cable's diameter and pulling head are not modeled yet.",
                            line, (f.start, f.end), "Leave it out.")  # fmt: skip
        if key == "fibers":
            raise LineError("A hybrid cable with part-filled plugs is not modeled yet.",
                            line, (f.start, f.end), "Leave it out.")  # fmt: skip
        if key not in OPTIONS:
            raise LineError(
                f"“{f.text}” is not an option.",
                line,
                (f.start, f.end),
                suggest(key, list(OPTIONS)) or f"Options are {', '.join(OPTIONS)}.",
            )
        if key in opts:
            raise LineError(f"{key} is given twice.", line, (f.start, f.end))
        opts[key] = f
    units, parsed = [], []
    for w, kind in zip(media, kinds, strict=True):
        a = " + ".join(x.text for x in plugs["A"][kind])
        b = " + ".join(x.text for x in plugs["B"][kind])
        extra = [opts[k].text for k in ("legs", "stagger") if k in opts]
        if kind == "fiber" and "type" in opts:
            extra.append(opts["type"].text)
        elif kind != "fiber":
            extra.append("type A")
        sub = ", ".join([f"{a} → {b}", w.text, parts[2].text, *extra])
        try:
            p = _read(sub)
        except LineError as e:
            if "legs" in e.message.lower() and "Only a breakout" in e.message:
                p = _read(
                    ", ".join(
                        [
                            f"{a} → {b}",
                            w.text,
                            parts[2].text,
                            *[x for x in extra if not x.lower().startswith(("legs", "stagger"))],
                        ]
                    )
                )
            else:
                u = _Unit(None, sub, w, tuple(plugs["A"][kind]), tuple(plugs["B"][kind]),
                          parts[2])  # fmt: skip
                raise LineError(
                    f"{_KIND_NAMES[kind]} unit: {e.message}", line, _map(e, u), e.hint
                ) from None
        units.append(p.asm)
        parsed.append(_Unit(p, sub, w, tuple(plugs["A"][kind]), tuple(plugs["B"][kind]),
                            parts[2]))  # fmt: skip
    if "legs" in opts and not any(u.legs for u in units):
        f = opts["legs"]
        raise LineError(
            "Only a breakout has legs, and no unit fans out.",
            line,
            (f.start, f.end),
            "Leave legs out.",
        )
    color = ""
    if "color" in opts:
        f = opts["color"]
        color = _color(unquote(_option(f)[1]), line, (f.start, f.end))
    val = {k: unquote(_option(opts[k])[1]) if k in opts else "" for k in ("label", "name",
                                                                          "cable")}  # fmt: skip
    if len(breakouts) == 1:
        (side,) = breakouts
        raise LineError(f"Only end {side}'s breakout is given.", line, (len(line), len(line) + 1),
                        f"Add end {'B' if side == 'A' else 'A'}'s, or write breakout without "
                        "an end for both.")  # fmt: skip
    ends = [breakouts[k] for k in "AB" if k in breakouts]
    if ends and sum(max(b.fiber_m, b.power_m) for b in ends) >= units[0].length_m:
        w = parts[2]
        raise LineError("The breakouts' legs leave no shared jacket.", line, (w.start, w.end),
                        "The length is end to end, legs included: make it longer, or the "
                        "legs shorter.")  # fmt: skip
    try:
        h = Hybrid(name="", units=tuple(units), conductors=tuple(power),
                   breakouts=tuple(breakouts[k] for k in "AB" if k in breakouts),
                   label=val["label"], color=color, cable=val["cable"])  # fmt: skip
    except ValueError as e:
        raise LineError(str(e), line, (parts[1].start, parts[1].end)) from None
    h = replace(h, name=val["name"] or _name(h), part_number=part_number(h))
    return _Parsed(h, tuple(parsed))


def _map(e: LineError, u: _Unit) -> tuple[int, int]:
    """Where in the whole line a unit's error is: its plugs, its cable type or the length."""
    if not e.span:
        return (u.medium.start, u.medium.end)
    s, sub = e.span[0], u.line
    if s < sub.index("→"):
        return (u.a[0].start, u.a[-1].end)
    if s < sub.index(","):
        return (u.b[0].start, u.b[-1].end)
    if sub[s:].startswith(u.length.text):
        return (u.length.start, u.length.end)
    return (u.medium.start, u.medium.end)


def diagnose(text: str) -> list[LineError]:
    """Every problem with a hybrid's line, each a ``LineError`` with its span and hint, the
    units' own checks (``catalog.check``) included; empty when the line is good."""
    line = text.strip()
    try:
        parsed = _read_hybrid(line)
    except LineError as e:
        return [e]
    out = []
    for u in parsed.units:
        name = _KIND_NAMES[medium_kind(u.parsed.asm.type)]  # type: ignore[attr-defined,index]
        for found in _checked(u.parsed, u.line):  # type: ignore[arg-type]
            out.append(LineError(f"{name} unit: {found.message}", line, _map(found, u),
                                 found.hint))  # fmt: skip
    return out


def parse(text: str) -> Hybrid:
    """The hybrid a line describes (see the module docs), with its part number and a name.
    Raises ``LineError`` for the first problem, with the words it is about and how to fix
    them."""
    found = diagnose(text)
    if found:
        raise found[0]
    return _read_hybrid(text.strip()).hybrid


def describe(h: Hybrid) -> str:
    """The canonical line for a hybrid, which ``parse`` reads back to an equal one."""
    lines = [_describe_assembly(replace(u, name="", label="", color="", cable=""))
             for u in h.units]  # fmt: skip
    heads = [ln.split(", ")[0].split(" → ") for ln in lines]
    out = [
        " + ".join(a for a, _ in heads) + " → " + " + ".join(b for _, b in heads),
        " + ".join([*(ln.split(", ")[1] for ln in lines), *(c.text for c in h.conductors)]),
        f"{h.length:g} {h.length_unit}",
    ]
    fiber = h.units[h.kinds.index("fiber")]
    out.append(f"type {fiber.polarity}")
    legs = next((u.legs for u in h.units if u.legs), None)
    if legs:
        out.append(f"legs {legs.leg_length_m:g} m")
        if legs.stagger_m:
            out.append(f"stagger {legs.stagger_m:g} m")
    if h.breakouts:
        at_a, at_b = h.breakouts
        out += ([f"breakout {at_a.text}"] if at_a == at_b else
                [f"breakout A {at_a.text}", f"breakout B {at_b.text}"])  # fmt: skip
    if h.color:
        by_hex = {hx: n for n, hx in color_names().items()}
        out.append(f"color {by_hex.get(h.color.lower(), h.color.lower())}")
    if h.label:
        out.append(f'label "{h.label}"')
    if h.name and h.name != _name(h):
        out.append(f'name "{h.name}"')
    if h.cable:
        out.append(f'cable "{h.cable}"')
    return ", ".join(out)


def is_hybrid(text: str) -> bool:
    """Whether a line or part number names a hybrid: its cable types are joined by ``+``."""
    s = text.strip()
    if any(a in s for a in ARROWS):
        parts = fields(s)
        return len(parts) > 1 and "+" in parts[1].text
    tokens = s.split("-")
    return len(tokens) in (5, 6, 7) and "+" in tokens[2]


def spec(h: Hybrid) -> list[tuple[str, str]]:
    """The rows of a spec sheet, as (field, value): the whole cable's, then a row for each
    unit with its ends, cable type, profile and polarity."""
    out = [("Name", h.name), ("Line", describe(h)),
           ("Cable types", " + ".join(u.type for u in h.units)),
           ("Length", f"{h.length:g} {h.length_unit}")]  # fmt: skip
    for kind, u in zip(h.kinds, h.units, strict=True):
        out.append((f"{_KIND_NAMES[kind]} unit",
                    f"{u.end_label('A')} → {u.end_label('B')}, {u.type}, {u.profile.slug}, "
                    f"type {u.polarity}"))  # fmt: skip
    for c in h.conductors:
        out.append(("Power conductors", power_row(c, h.length_m)))
    out += breakout_rows(h.breakouts)
    for name, v in (("Label", h.label), ("Color", h.color), ("Part number", h.part_number)):
        if v:
            out.append((name, v))
    return out


POWER_COLORS = ("#c8102e", "#1a1a1a")  # out and back: red and black, as DC feeds mark them
JACKET_COLOR = "#2b2a27"  # the shared outer jacket, black as hybrid cables mostly come
BARE_COLOR = "#b87333"  # a stripped copper end
JACKET_MM = 110.0  # drawn length of the shared jacket, not to scale
UNIT_LEG_MM = 34.0  # from a furcation to where a unit splits into its cords
CORD_MM = 26.0  # from that split to the plugs' boots
GROUP_GAP_MM = 5.0  # between one unit's legs and the next


@dataclass(frozen=True)
class _Leg:
    """One plug's or conductor's row at one end of the side view."""

    kind: str  # a Kind, or "power"
    k: int  # its number within its unit, from 1
    end: End | None = None  # the assembly End for a plug; None for a bare conductor
    style: str = ""  # for a conductor, its color's style


def _legs(h: Hybrid, side: str) -> list[list[_Leg]]:
    """Each unit's rows at ``side``, then the power conductors' as one more group."""
    groups = [[_Leg(kind, k, e) for k, e in enumerate(u.ends(side), 1)]
              for kind, u in zip(h.kinds, h.units, strict=True)]  # fmt: skip
    power = [_Leg("power", k + 1, None, f"power-{k % 2}")
             for c in h.conductors for k in range(c.count)]  # fmt: skip
    return groups + ([power] if power else [])


def hybrid_drawing(h: Hybrid, detail: str = "detailed", *,
                   slack_over_m: float | None = SLACK_OVER_M,
                   to_scale: _ToScale | None = None,
                   width_mm: float | None = None) -> Drawing:  # fmt: skip
    """The hybrid from the side, cable length not to scale: one shared jacket, its line and
    part number on it, breaking out at each end into the fiber unit's leg, splitting into its
    cords and plugs (drawn as ``assemblies.assembly_drawing`` draws them), and a leg for each
    power conductor, ending bare, red and black for each pair; the length dimensioned. Under
    it the fiber's end faces, with their zoom, and lane map, then the power pairs' size and
    resistance.

    ``detail="simple"`` draws plain plug bodies and no faces, as for an assembly. A hybrid
    longer than ``slack_over_m`` coils its jacket, as ``assembly_drawing`` coils a cable, and
    ``width_mm`` widens the drawing along the straight jacket, as it does there. ``to_scale`` is
    how ``assembly_pages`` has the jacket drawn."""
    if detail not in ("detailed", "simple"):
        raise HybridError("detail is detailed or simple.")
    from ..draw import (
        INK,
        MUTED,
        Dim,
        Meta,
        Polyline,
        Rect,
        Style,
        Text,
        Transform,
        Use,
        translate,
        wrap,
    )
    from ..draw.route import s_bend, s_bend_run_mm
    from ..parts.plugs import PART_STYLES, plug, plug_side, plugs, tone_for
    from .assemblies import (
        BODY_MM,
        BOOT_MM,
        RADIUS_STYLES,
        assembly_bend,
        bend_meta,
        coil_radius,
        draw_faces,
        draw_lane_map,
        slack_coil,
        slack_loops,
        slack_radius_mm,
        spare_width_mm,  # fmt: skip
    )
    from .bends import bend_radii, length_text
    from .splices import jacket

    units: dict[str, Assembly] = dict(zip(h.kinds, h.units, strict=True))
    # A unit's plugs are drawn in detail where every one of them has a detailed part.
    fine: dict[str, bool] = {
        kind: detail == "detailed"
        and all(e.connector in plugs() for e in (*u.ends("A"), *u.ends("B")))
        for kind, u in units.items()
    }

    def plug_len(leg: _Leg) -> float:
        if leg.end is None:
            return 8.0  # the stripped end
        if fine[leg.kind]:
            pl = plug(leg.end.connector)
            return pl.body_mm + pl.boot_mm
        return BODY_MM + BOOT_MM

    def pitch(leg: _Leg) -> float:
        if leg.end is None:
            return 3.0
        return plug(leg.end.connector).housing_h_mm + 6.0 if fine[leg.kind] else 16.0

    def cord_w(kind: str) -> float:
        if kind == "power":
            return 1.4
        u = units[kind]
        return plug(u.a.connector).cable_mm if fine[kind] else 2.2

    def color(kind: str) -> str:
        u = units[kind]
        return (jacket(u.type) or ("", f"#{u.color}" if u.color else "#5f5e58"))[1]

    sides = {side: _legs(h, side) for side in "AB"}
    stack = {side: sum(pitch(leg) for g in gs for leg in g) + GROUP_GAP_MM * (len(gs) - 1)
             for side, gs in sides.items()}  # fmt: skip
    height = max(stack.values())
    mid = height / 2
    len_a = max(plug_len(leg) for g in sides["A"] for leg in g)
    len_b = max(plug_len(leg) for g in sides["B"] for leg in g)
    jacket_w = max(7.0, *(cord_w(k) + 4 for k in units))

    def rows(side: str) -> list[tuple[list[_Leg], list[float]]]:
        """Each group at ``side`` with its rows' heights from the jacket's center line."""
        out_rows, y = [], -stack[side] / 2
        for group in sides[side]:
            ys = []
            for leg in group:
                ys.append(y + pitch(leg) / 2)
                y += pitch(leg)
            y += GROUP_GAP_MM
            out_rows.append((group, ys))
        return out_rows

    # Every bend at no less than its least bend radius at rest, to the center line: the
    # jacket's (a fiber cable of more than 4 fibers, 10 × OD), each unit's leg and cords
    # (``assemblies.assembly_bend``), and each power conductor's (as Type TC cable).
    jacket_bend = bend_radii("fiber-indoor", jacket_w)
    rc_jacket = slack_radius_mm(jacket_w, jacket_bend.installed.radius_mm)
    unit_bends = {k: assembly_bend(u, cord_w(k)) for k, u in units.items()}
    cord_bends = {k: assembly_bend(u, cord_w(k), cord=True) for k, u in units.items()}
    power_bend = bend_radii("power-tc", 1.4) if h.conductors else None
    power_r = power_bend.installed.radius_mm if power_bend else 0.0

    def rc_of(kind: str, cord: bool = False) -> float:
        if kind == "power":
            assert power_bend is not None
            return power_r + 0.9
        b = (cord_bends if cord else unit_bends)[kind]
        return b.installed.radius_mm + cord_w(kind) / 2

    unit_run, cord_run = UNIT_LEG_MM, CORD_MM * 0.6
    for side in "AB":
        for group, ys in rows(side):
            kind, yu = group[0].kind, (ys[0] + ys[-1]) / 2
            if kind == "power":
                unit_run = max(unit_run, *(s_bend_run_mm(yc, rc_of(kind)) + 2 for yc in ys))
                continue
            unit_run = max(unit_run, s_bend_run_mm(yu, rc_of(kind)) + 2)
            if len(ys) > 1:
                cord_run = max(cord_run, *(s_bend_run_mm(yc - yu, rc_of(kind, True)) for yc in ys))
    cord_mm = cord_run + CORD_MM * 0.4  # the cords bend, then run straight to the boots
    loops = slack_loops(h.length_m, slack_over_m)
    coil_mm = (2 * rc_jacket + 8 + 14 + (loops - 1) * max(1.5 * jacket_w + 0.8, 0.25 * rc_jacket)
               if loops else 0.0)  # fmt: skip
    jacket_mm = max(JACKET_MM, coil_mm)
    if to_scale:
        jacket_mm = max(jacket_mm, to_scale.cable_mm(h.length_m))
    around_mm = 2 * 22 + len_a + len_b + 2 * (cord_mm + unit_run) + 8  # all but the jacket
    spare_mm = spare_width_mm(around_mm + jacket_mm, width_mm)
    jacket_mm += spare_mm
    xa = 22.0  # end A's mating faces
    ea = xa + len_a  # its boots
    fa = ea + cord_mm + unit_run  # end A's furcation
    fb = fa + jacket_mm
    eb = fb + unit_run + cord_mm  # end B's boots
    xb = eb + len_b  # its mating faces
    width = xb + 22.0
    text_w = width
    if to_scale:
        text_w = min(width, to_scale.text_width((fa + fb - coil_mm) / 2))
    length_note = "cable to scale" if to_scale else "cable length not to scale"

    out = Drawing(units="mm", stroke=0.35, font=3.0, title=h.name,
                  desc=f"{describe(h)} ({h.part_number}). One jacket, broken out at each end "
                  f"into a leg for each unit. {length_note.capitalize()}.")  # fmt: skip
    styles = {
        "label": Style(color=INK), "quiet": Style(color=MUTED),
        "jacket-edge": Style(stroke="#5f5e58", width=jacket_w),
        "jacket": Style(stroke=JACKET_COLOR, width=jacket_w - 0.8),
        "furcation": Style(fill="#3c3b37", stroke=INK, width=0.35),
        "boot": Style(fill="#d6d5cf", stroke=MUTED, width=0.35),
        "body": Style(fill="#f1f0ec", stroke=INK, width=0.35),
        "bare": Style(stroke=BARE_COLOR, width=0.8),
        **{f"power-{k}": Style(stroke=c, width=1.4) for k, c in enumerate(POWER_COLORS)},
        "power-edge": Style(stroke="#5f5e58", width=1.8),
        **PART_STYLES,
        **RADIUS_STYLES,
    }  # fmt: skip
    for kind in units:  # each unit's legs in its own color: TIA-598 for fiber, else its own
        w = cord_w(kind)
        styles[f"{kind}-cable-edge"] = Style(stroke="#5f5e58", width=w)
        styles[f"{kind}-cable"] = Style(stroke=color(kind), width=max(w - 0.5, w * 0.6))
    out.styles = styles
    # where the side view starts: under the title, and the slack coil rising over the jacket
    top = max(18.0, 2 * rc_jacket + jacket_w / 2 + 14 - mid) if loops else 18.0
    out.add(Text(0, 0, describe(h), 3.2, anchor="start", style="label"))
    out.add(Text(0, 6, f"{h.part_number} · one jacket, {h.length:g} {h.length_unit} · "
                 f"{length_note}", 2.6, anchor="start", style="quiet"))  # fmt: skip

    # (points, style, least bend radius, drawn OD), each drawn outline first
    runs: list[tuple[tuple, str, float, float]] = []
    meta = Meta(id=h.part_number, kind="hybrid",
                data=(("line", describe(h)), ("part-number", h.part_number)))  # fmt: skip
    coil_a, coil_b = fa + spare_mm / 2, fb - spare_mm / 2  # the coil keeps its shape
    coil = slack_coil(coil_a, coil_b, top + mid, loops, jacket_w, rc_jacket)
    coiled = ((fa, top + mid), *coil[1:-1], (fb, top + mid))
    if to_scale:
        to_scale.drew(fa, fb, coiled, top + mid)
    runs.append((coiled, "jacket",
                 jacket_bend.installed.radius_mm, jacket_w))  # fmt: skip

    def side_view(side: str) -> None:
        left = side == "A"
        boots, furc = (ea, fa) if left else (eb, fb)
        out_dir = -1 if left else 1  # outwards, towards the plugs
        split = boots - out_dir * cord_mm  # where a unit's leg splits into its cords
        for group, rel in rows(side):
            ys = [top + mid + r for r in rel]
            yu = (ys[0] + ys[-1]) / 2
            kind = group[0].kind
            if kind == "power":  # each conductor its own leg, straight from the furcation
                for leg, yc in zip(group, ys, strict=True):
                    runs.append(((*s_bend((furc, top + mid), (split, yc), rc_of(kind)),
                                  (boots, yc)), leg.style, power_r, 1.8))  # fmt: skip
                    tip = boots + out_dir * 8.0
                    out.add(Polyline(((boots, yc), (tip, yc)), style="bare"))
            else:
                runs.append((tuple(s_bend((furc, top + mid), (split, yu), rc_of(kind))),
                             f"{kind}-cable", unit_bends[kind].installed.radius_mm,
                             cord_w(kind)))  # fmt: skip
                for yc in ys:  # the unit's cords, gathering into its leg
                    pts = ((split, yu), (boots, yc)) if len(ys) == 1 else (
                        *s_bend((split, yu), (split + out_dir * cord_run, yc), rc_of(kind, True)),
                        (boots, yc))  # fmt: skip
                    runs.append((pts, f"{kind}-cable", cord_bends[kind].installed.radius_mm,
                                 cord_w(kind)))  # fmt: skip
                if len(ys) > 1 and units[kind].legs:  # a breakout unit's own furcation
                    out.add(Rect(split - 4, yu - 2, 8, 4, rx=2, style="furcation",
                                 title=f"{_KIND_NAMES[kind]} unit furcation"))  # fmt: skip
                for leg, yc in zip(group, ys, strict=True):
                    draw_plug(leg, boots, yc, left)
            # The unit's name over its first cord, where the cords run straight to the boots.
            name = "DC power" if kind == "power" else f"{_KIND_NAMES[kind]} unit"
            out.add(Text(boots - out_dir * CORD_MM * 0.2, ys[0] - cord_w(kind) / 2 - 1.2,
                         name, 2.4, style="quiet"))  # fmt: skip
        out.add(Rect(furc - 7, top + mid - jacket_w / 2 - 0.8, 14, jacket_w + 1.6, rx=2,
                     style="furcation", title=f"End {side} breakout"))  # fmt: skip

    def draw_plug(leg: _Leg, boots: float, y: float, left: bool) -> None:
        """A plug, its boot at ``boots``, pointing outwards, numbered within its unit."""
        end = leg.end
        assert end is not None  # conductors have no plug
        n = plug_len(leg)
        face = boots - n if left else boots + n
        u = units[leg.kind]
        side = "A" if left else "B"
        positions = u.profile.a_positions if left else u.profile.b_positions
        title = f"{_KIND_NAMES[leg.kind]} unit, {end.label(positions)} {leg.k} (end {side})"
        if fine[leg.kind]:
            part = plug_side(end.connector, tone_for(u.type, end.polish))
            t = translate(face, y) if left else translate(face, y) @ Transform.mirror_x()
            out.add(Use(part, t, title=title))
            ph = plug(end.connector).housing_h_mm
        else:
            ph = min(9.0, 16.0 - 4)
            body = face if left else face - BODY_MM
            boot = face + BODY_MM if left else boots
            out.add(Rect(body, y - ph / 2, BODY_MM, ph, rx=1, style="body", title=title))
            out.add(Rect(boot, y - ph / 3, BOOT_MM, ph * 2 / 3, rx=2, style="boot"))
        lx = face - 4 if left else face + 4
        out.add(Text(lx, y + 1, str(leg.k), 2.4, anchor="end" if left else "start",
                     style="quiet"))  # fmt: skip

    side_view("A")
    side_view("B")
    for suffix in ("-edge", ""):
        for k, (pts, style, r_in, od) in enumerate(runs):
            if style.startswith("power-"):
                style = "power" if suffix else style
            if suffix:
                out.add(Polyline(pts, style=style + suffix))
            elif k == 0:
                out.add(Polyline(pts, style=style, title=describe(h),
                                 meta=bend_meta(meta, r_in, od)))  # fmt: skip
            else:
                out.add(Polyline(pts, style=style, meta=bend_meta(Meta(kind="cord"), r_in, od)))
    # The furcations over the runs they join.
    furcs = [it for it in out.items if isinstance(it, Rect) and it.style == "furcation"]
    out.items = [it for it in out.items if it not in furcs] + furcs
    # Over the jacket, or under it where its slack coils above it.
    label_y = top + mid + jacket_w / 2 + 4.5 if loops else top + mid - jacket_w / 2 - 2.5
    out.add(Text((fa + fb) / 2, label_y, "One jacket", 2.6, style="quiet"))
    for kind, u in units.items():
        if u.legs:
            text = f"{_KIND_NAMES[kind]} legs {u.legs.leg_length_m:g} m"
            if u.legs.stagger_m:
                text += f", staggered {u.legs.stagger_m:g} m"
            out.add(Text((eb + fb) / 2 + unit_run / 2, top - 3, text, 2.6, style="quiet"))
    out.add(Dim(xa, top + height + 6, xb, top + height + 6,
                f"{h.length:g} {h.length_unit}", -4))  # fmt: skip
    for side, x, b, anchor in zip("AB", (fa, fb), h.breakouts, ("end", "start"), strict=False):
        out.add(Text(x, top + height + 13, f"End {side} breakout: fiber leg {b.fiber_m:g} m, "
                     f"power leg {b.power_m:g} m", 2.6, anchor=anchor, style="quiet"))  # fmt: skip

    coil_radius(out, coil_a, coil_b, top + mid, loops, jacket_w, rc_jacket,
                jacket_bend.installed.radius_mm)  # fmt: skip
    y = top + height + 22
    parts = [
        f"jacket R {length_text(jacket_bend.installed.radius_mm)} at rest "
        f"({jacket_bend.installed.basis})"
    ]
    for kind in units:
        u_r, c_r = unit_bends[kind].installed, cord_bends[kind].installed
        parts.append(f"{_KIND_NAMES[kind].lower()} unit R {length_text(u_r.radius_mm)}")
        if c_r.radius_mm != u_r.radius_mm:
            parts.append(f"its cords R {length_text(c_r.radius_mm)}")
    if power_bend is not None:
        parts.append(f"power conductors R {length_text(power_bend.installed.radius_mm)}")
    note = f"Least bend radius: {'; '.join(parts)}. Bends drawn 1:1, none tighter."
    for line in wrap(note, 2.6, text_w):
        out.add(Text(0, y, line, 2.6, anchor="start", style="quiet"))
        y += 4.5
    y += 3
    for kind, u in units.items():
        if fine[kind]:
            y = draw_faces(out, u, xa + 10, xb - 10, y)
        y = draw_lane_map(out, u, 0, y, text_w, heading=f"{_KIND_NAMES[kind]} unit · ") + 8
    if h.conductors:
        out.add(Text(0, y, "DC power pairs, bare ends", 3.0, anchor="start", style="label"))
        y += 6
        for c in h.conductors:
            out.add(Text(0, y, power_row(c, h.length_m), 2.8, anchor="start", style="quiet"))
            y += 5
    out.view = (-4, -8, width + 8, y + 4)
    return out


def checks(h: Hybrid) -> list[str]:
    """What ``catalog.check`` finds in each unit, prefixed with the unit."""
    return [f"{_KIND_NAMES[k]} unit: {p.message}"
            for k, u in zip(h.kinds, h.units, strict=True) for p in check(u)]  # fmt: skip


__all__ = [
    "JACKET_COLOR", "KINDS", "POWER_COLORS", "Conductors", "Hybrid", "HybridError", "Kind",
    "as_assembly", "checks", "describe", "diagnose", "from_assembly", "from_part_number",
    "hybrid_drawing", "is_hybrid", "medium_kind", "parse", "part_number", "plug_kind", "spec",
    "unit_of", "unit_source",
]  # fmt: skip
