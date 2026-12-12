"""Hybrid cables: fiber and copper under one jacket, one length, as one assembly.

A ``Hybrid`` holds a unit for each medium: a fiber unit, and a twisted-pair or coax unit,
each an ordinary ``Assembly`` with its own plugs, profile and polarity, all of the same
length. It is written as one line, as ``cabling.build`` writes an assembly, with each end's
plugs and the cable types joined by ``+``::

    2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m, type B

Each plug goes to the unit of its medium: LC, SC, SN, MPO and MMC to the fiber, RJ45 to the
twisted pair, F to the coax. ``type`` is the fiber unit's polarity (copper is straight
through, type A); ``legs`` and ``stagger`` go to the units that fan out; ``color``,
``label``, ``name`` and ``cable`` are the hybrid's own. The part number joins the units'
codes the same way: ``2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B``.

>>> h = parse("2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m, type B")
>>> h.part_number, [u.part_number for u in h.units]
('2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B', ['2LCU-2LCU-OS2-30M-B', 'RJ45-RJ45-C6A-30M-A'])
>>> describe(h)
'2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m, type B'
>>> from_part_number("2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B") == h
True

Power conductors ride along as a count and a conductor from ``power.conductors``, bare at
both ends, so the cable's resistance and voltage drop come from the same data as PoE and
bonding:

>>> feed = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m")
>>> feed.part_number, feed.conductors[0].conductor, feed.voltage_drop_v(1.5)
('2LCU-2LCU-OS2+2X16AWGCU-50M-B', '16awg-cu-solid', 1.98)

A unit takes its place in a channel like any assembly (``Hybrid.unit``), and NetBox, which
has no hybrid cable type, gets one cable per unit (``Hybrid.to_netbox``). Problems point at
the words they are about, as for any line:

>>> e = diagnose("2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 120 m")[0]
>>> print(e.message)
Twisted-pair unit: Twisted pair is limited to a 100 m channel (TIA-568.2).
>>> print(str(e).splitlines()[-1])
                                                      ^^^^^
"""

import re
from dataclasses import dataclass, field, replace
from typing import Literal

from ..draw import Drawing
from ..lines import LineError, Word, fields, strip, suggest, unquote
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from .assemblies import LENGTH_UNITS, Assembly
from .build import ARROWS, OPTIONS, _checked, _color, _end, _media, _option, _read, color_names
from .build import describe as _describe_assembly
from .catalog import _END, _SLUGS, _is_fiber, _parse_end, check, media_code
from .catalog import from_part_number as _assembly_from_part_number

Kind = Literal["fiber", "twisted-pair", "coax"]
KINDS: tuple[Kind, ...] = ("fiber", "twisted-pair", "coax")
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


_CONDUCTOR_CODE = re.compile(r"^(\d+)X(.+?)(CCA|CCS|CU|TC|AL)(SOL|STR|FLX)?$")
_STRANDING_CODES = {"solid": "SOL", "stranded": "STR", "flexible": "FLX"}


@dataclass(frozen=True, slots=True)
class Conductors:
    """A hybrid's power conductors: ``count`` of one conductor, by its ``power.conductors``
    slug (``16awg-cu-solid``), bare at both ends for terminating in the field."""

    count: int
    conductor: str

    def __post_init__(self):
        if self.count < 1:
            raise ValueError("Power conductors come one or more at a time.")
        self.spec  # noqa: B018 (a known conductor, or a ConductorError)

    @property
    def spec(self):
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
            spec = conductor(size, mat, by_code[strand] if strand else None)
            return cls(int(count), spec.slug)
        n = _COUNT_WORDS.match(text.strip())
        count, rest = (int(n.group(1)), n.group(2)) if n else (1, text.strip())
        return cls(count, conductor(rest).slug)


_COUNT_WORDS = re.compile(r"^(\d+)\s*[×xX*]\s*(.+)$", re.S)


@dataclass(frozen=True, slots=True)
class Hybrid:
    """A hybrid cable assembly: one unit for each medium under one jacket, in the order the
    line names them, all of one length, and any power ``conductors`` beside them. ``label``,
    ``color`` (hex, as NetBox stores it) and ``cable`` (a ``cables.CABLE_TYPES`` key) are the
    whole cable's."""

    name: str
    units: tuple[Assembly, ...]
    conductors: tuple[Conductors, ...] = ()  # power, bare at both ends
    label: str = ""
    color: str = ""
    cable: str = ""
    part_number: str = ""
    slug: str = ""
    source: str = ""
    problems: tuple[str, ...] = field(default=(), compare=False)

    def __post_init__(self):
        who = self.name or self.part_number or "Hybrid"
        if len(self.units) + len(self.conductors) < 2:
            raise ValueError(f"{who}: a hybrid has two units or more, or a unit and power "
                             "conductors; one unit alone is an assembly.")  # fmt: skip
        kinds = [medium_kind(u.type) for u in self.units]
        if None in kinds:
            bad = self.units[kinds.index(None)].type
            raise ValueError(f"{who}: {bad} can't be a hybrid's unit (fiber, twisted pair or "
                             "coax).")  # fmt: skip
        if len(set(kinds)) != len(kinds):
            raise ValueError(f"{who}: one unit for each medium; join same-medium plugs in "
                             "one unit.")  # fmt: skip
        if not self.units or "fiber" not in kinds:
            raise ValueError(f"{who}: a hybrid carries fiber and copper; this one has no "
                             "fiber unit.")  # fmt: skip
        if len({c.conductor for c in self.conductors}) != len(self.conductors):
            raise ValueError(f"{who}: give each conductor once, with its count.")
        lengths = {(u.length, u.length_unit) for u in self.units}
        if len(lengths) > 1:
            raise ValueError(f"{who}: every unit has the cable's length.")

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
            raise ValueError(f"{self.name}: a voltage drop needs one conductor size, an even "
                             "count of it.")  # fmt: skip
        c = self.conductors[0]
        return voltage_drop_v(c.spec, current_a, self.length_m, temperature_c,
                              sets=c.count // 2)  # fmt: skip

    def unit(self, kind: str) -> Assembly:
        """The unit of a medium, ``fiber``, ``twisted-pair`` or ``coax``, to take its place in
        a channel as any assembly does (see ``unit_of``)."""
        return unit_of(self, kind)

    def to_netbox(self) -> list[dict]:
        """NetBox has no hybrid cable type, so one cable per unit, and one of type ``power``
        for the power conductors: its ``type``, ``profile``,
        ``length``, ``length_unit``, the hybrid's ``label`` and ``color``, and the hybrid's line
        in the custom field ``ictdesign_assembly``, so the units read back as one cable."""
        from .build import NETBOX_FIELD

        line = describe(self)
        out = []
        for kind, u in zip(self.kinds, self.units, strict=True):
            row = {"type": u.type, "length": u.length, "length_unit": u.length_unit,
                   "label": f"{self.label} ({kind})" if self.label else "",
                   "color": self.color, "custom_fields": {NETBOX_FIELD: line}}  # fmt: skip
            if u.profile.netbox:
                row["profile"] = u.profile.netbox
            out.append(row)
        if self.conductors:
            out.append({"type": "power", "length": self.length, "length_unit": self.length_unit,
                        "label": f"{self.label} (power)" if self.label else "",
                        "color": self.color, "custom_fields": {NETBOX_FIELD: line}})  # fmt: skip
        return out

    def to_dict(self) -> dict:
        """The hybrid as plain data for JSON (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Hybrid:
        return _from_dict(data, cls)


_SOURCE = "hybrid unit: "


def unit_of(h: Hybrid, kind: str) -> Assembly:
    """The unit of a medium, named for the cable it is in and with the cable's label. Its
    ``source`` names the hybrid, so a channel writes it back as ``unit KIND, LINE``.

    >>> h = parse("2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m")
    >>> fiber = unit_of(h, "fiber")
    >>> fiber.name, fiber.part_number
    ('Hybrid cable, OS2 + C6A, 30 m, fiber unit', '2LCU-2LCU-OS2-30M-B')
    """
    if kind not in h.kinds:
        raise ValueError(f"{h.name} has no {kind} unit; it has {' and '.join(h.kinds)}.")
    u = h.units[list(h.kinds).index(kind)]
    return replace(u, name=f"{h.name}, {kind} unit", label=h.label,
                   source=f"{_SOURCE}{kind}, {describe(h)}")  # fmt: skip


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
    return "-".join(out + ([legs] if legs else []))


def from_part_number(pn: str, **extra) -> Hybrid:
    """The hybrid a part number describes; ``extra`` sets ``name``, ``label``, ``color`` and
    ``cable``."""
    tokens = pn.strip().upper().split("-")
    if len(tokens) not in (5, 6) or "+" not in tokens[2]:
        raise ValueError(f"{pn}: a hybrid's part number joins its media with +, as "
                         "2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B.")  # fmt: skip
    from .catalog import _MEDIA

    media, power = [], []
    for code in tokens[2].split("+"):
        if code in _MEDIA:
            media.append(code)
        elif _CONDUCTOR_CODE.match(code):
            power.append(Conductors.read(code))
        else:
            raise ValueError(f"{pn}: “{code}” is not a cable type code (OS2, OM4, C6A, ...) "
                             "or power conductors (2X16AWGCU).")  # fmt: skip
    kinds = [medium_kind(_MEDIA[c]) for c in media]

    def groups(token: str) -> dict:
        out: dict = {}
        for g in token.split("+"):
            if not _END.match(g):
                raise ValueError(f"{pn}: “{g}” is not an end ([count]CODE[positions]...).")
            out.setdefault(plug_kind(_SLUGS[_END.match(g).group(2)]), []).append(g)  # type: ignore[union-attr]
        return out

    a, b = groups(tokens[0]), groups(tokens[1])
    for kind in sorted({*a, *b} - set(kinds), key=str):
        raise ValueError(f"{pn}: a {kind} plug needs a {kind} cable type.")
    units = []
    for code, kind in zip(media, kinds, strict=True):
        if kind not in a or kind not in b:
            raise ValueError(f"{pn}: the {code} unit needs its plugs on both ends.")
        ea, eb = _parse_end(a[kind][0], pn), [_parse_end(g, pn) for g in b[kind]]
        fans = (ea[1], ea[2]) != (sum(e[1] for e in eb), eb[0][2])
        polarity = tokens[4] if kind == "fiber" else "A"
        legs = [tokens[5]] if len(tokens) == 6 and fans else []
        unit_pn = "-".join(["+".join(a[kind]), "+".join(b[kind]), code, tokens[3], polarity,
                            *legs])  # fmt: skip
        units.append(_assembly_from_part_number(unit_pn))
    h = Hybrid(name=extra.get("name", ""), units=tuple(units), conductors=tuple(power),
               label=extra.get("label", ""), color=extra.get("color", ""),
               cable=extra.get("cable", ""))  # fmt: skip
    return replace(h, name=extra.get("name") or _name(h), part_number=part_number(h))


def _name(h: Hybrid) -> str:
    """A description from the fields: ``Hybrid cable, OS2 + C6A, 30 m``."""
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
            "Write it as 2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m.",
        )
    if len(parts) < 3:
        raise LineError(
            "A line needs the cable types and the length after the ends.",
            line,
            (len(line), len(line) + 1),
            "Add them: , OS2 + Cat6A, 30 m",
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
                suggest(w.text, ["OS2", "OM4", "OM5", "Cat6A", "Cat6", "RG6"])
                or "Use OS2, OM4, Cat6A, RG6 or a NetBox cable type.",
            )
        kind = medium_kind(t)
        if kind is None:
            raise LineError(
                f"{w.text} can't be a hybrid's unit.",
                line,
                (w.start, w.end),
                "Use a fiber, twisted-pair or coax cable type.",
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
            if kind not in kinds:
                want = {"fiber": "OS2 or OM4", "twisted-pair": "Cat6A", "coax": "RG6"}
                raise LineError(
                    f"End {side}: {w.text} has no {kind} cable type to go with.",
                    line,
                    (w.start, w.end),
                    f"Add + {want.get(str(kind), '')} to the cable types, or drop the plug.",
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
    opts: dict[str, Word] = {}
    for f in parts[3:]:
        key = _option(f)[0]
        key = {"a-to-b": "type", "a-to-a": "type"}.get(key, key)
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
    try:
        h = Hybrid(name="", units=tuple(units), conductors=tuple(power), label=val["label"],
                   color=color, cable=val["cable"])  # fmt: skip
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
    return len(tokens) in (5, 6) and "+" in tokens[2]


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
        out.append(("Power conductors", _power_row(c, h.length_m)))
    for name, v in (("Label", h.label), ("Color", h.color), ("Part number", h.part_number)):
        if v:
            out.append((name, v))
    return out


def _power_row(c: Conductors, length_m: float) -> str:
    """``2 × 16 AWG Cu, 13.17 Ω/km at 20 °C, 1.32 Ω out and back``, or where the resistance
    is not published, the conductors and why."""
    from ..power.conductors import ConductorError, loop_ohm

    try:
        ohm = c.spec.ohm_per_km_20c
    except ConductorError as e:
        return f"{c.text} ({e})"
    row = f"{c.text}, {ohm:.4g} Ω/km at 20 °C"
    if c.count % 2 == 0:
        row += f", {loop_ohm(c.spec, length_m, sets=c.count // 2):.3g} Ω out and back"
    return row


def _restyled(items, prefix: str, local: set[str], done: dict | None = None) -> tuple:
    """``items`` with the styles named in ``local``, and the components that use them,
    renamed under ``prefix``."""
    from ..draw import Component, Group, Use

    done = {} if done is None else done
    out = []
    for it in items:
        if isinstance(it, Group):
            it = replace(it, items=_restyled(it.items, prefix, local, done))
        elif isinstance(it, Use):
            c = it.component
            if c.name not in done:
                done[c.name] = Component(prefix + c.name, _restyled(c.items, prefix, local, done),
                                         c.title)  # fmt: skip
            it = replace(it, component=done[c.name])
        elif getattr(it, "style", "") in local:
            it = replace(it, style=prefix + it.style)
        out.append(it)
    return tuple(out)


POWER_COLORS = ("#c8102e", "#1a1a1a")  # out and back: red and black, as DC feeds mark them


def _draw_power(d: Drawing, h: Hybrid, y: float, width: float) -> float:
    """The power conductors under the units: each drawn bare-ended, red and black in turn,
    with its row of the spec; returns the y under them."""
    from ..draw import Line, Style, Text

    d.styles = {**d.styles, **{f"power-{k}": Style(stroke=c, width=1.2)
                               for k, c in enumerate(POWER_COLORS)}}  # fmt: skip
    d.add(Text(0, y, "Power conductors, bare ends", 3.0, anchor="start", style="label"))
    y += 8
    x0, x1 = 20.0, width - 20.0
    for c in h.conductors:
        for k in range(c.count):
            d.add(Line(x0, y, x1, y, style=f"power-{k % 2}"))
            y += 3
        d.add(Text(0, y + 3, _power_row(c, h.length_m), 2.8, anchor="start", style="quiet"))
        y += 10
    return y + 4


def hybrid_drawing(h: Hybrid, detail: str = "detailed") -> Drawing:
    """The hybrid from the side: each unit drawn as ``assemblies.assembly_drawing`` draws an
    assembly, one under the other, each under its own heading, with the whole cable's line,
    length and part number at the top."""
    from ..draw import Group, Text, translate
    from .assemblies import assembly_drawing

    parts = [assembly_drawing(u, detail) for u in h.units]
    width = max(d.view[2] for d in parts)
    out = Drawing(units="mm", stroke=0.35, font=3.0, title=h.name,
                  desc=f"{describe(h)} ({h.part_number})")  # fmt: skip
    out.add(Text(0, 0, describe(h), 3.2, anchor="start", style="label"))
    out.add(Text(0, 6, f"{h.part_number} · one jacket, {h.length:g} {h.length_unit} · "
                 "cable length not to scale", 2.6, anchor="start", style="quiet"))  # fmt: skip
    y = 16.0
    for kind, d in zip(h.kinds, parts, strict=True):
        vx, vy, _, vh = d.view
        # Each unit's own styles (its cable's color among them) under its kind's name, so
        # one unit's do not stand in for another's.
        prefix = f"{kind}-"
        out.styles = {**{prefix + k: v for k, v in d.styles.items()}, **out.styles}
        items = _restyled(d.items, prefix, set(d.styles))
        out.add(Text(0, y, f"{_KIND_NAMES[kind]} unit", 3.0, anchor="start", style="label"))
        out.add(Group(items, translate(-vx, y + 6 - vy), title=f"{kind} unit"))
        y += vh + 14
    if h.conductors:
        y = _draw_power(out, h, y, width)
    out.view = (-4, -8, width + 8, y + 4)
    return out


def checks(h: Hybrid) -> list[str]:
    """What ``catalog.check`` finds in each unit, prefixed with the unit."""
    return [f"{_KIND_NAMES[k]} unit: {m}" for k, u in zip(h.kinds, h.units, strict=True)
            for m in check(u)]  # fmt: skip


__all__ = [
    "KINDS", "POWER_COLORS", "Conductors", "Hybrid", "Kind", "checks", "describe", "diagnose",
    "from_part_number", "hybrid_drawing", "is_hybrid", "medium_kind", "parse", "part_number",
    "plug_kind", "spec", "unit_of", "unit_source",
]  # fmt: skip
