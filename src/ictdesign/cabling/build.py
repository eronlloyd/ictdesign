"""Cable assemblies from one line of text, or built up element by element like a schematic.

A line names end A, an arrow, end B, then the cable, in the words a spec sheet prints::

    2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B
    MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 15 m, type B
    MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m
    RJ45 → RJ45, Cat6A, 3 m, color Blue, label "PP-A01:12"

An end is ``[count ×] PLUG[-fibers][/polish][/pins]``: the plug (``LC``, ``SC``, ``SN``,
``MPO``, ``MMC``, ``RJ45``, ``F``), the fiber count of a multi-fiber plug (``MPO-8``,
``MPO-12``), its polish (``PC``, ``UPC``, ``APC``) and, for MPO and MMC, ``pinned`` or
``unpinned``. After the ends come the cable type (``OS2``, ``OM4``, ``Cat6A`` or a NetBox
slug such as ``smf-os2``) and the length (``3 m``, ``10 ft``), then options in any order:
``type`` (TIA-568 polarity A, B or C; for a two-fiber cord ``A-to-B`` is type B and
``A-to-A`` type A), ``legs`` and ``stagger`` for a breakout, ``breakout`` for a hybrid
cable's fiber and power legs (``cabling._hybrid``), ``color`` (a TIA-598 color name
such as ``Blue`` or ``Aqua``, or hex), ``label``, ``name``, ``cable`` (a key of
``cables.CABLE_TYPES``), ``od`` (the jacket's diameter, ``od 10.7 mm``), ``fibers`` (how many
the cable has when they don't fill its MPO or MMC plugs, ``fibers 8``) and ``head`` for a
pulling head: its end and the maker's diameter (``head A 50.8 mm``), or its end alone to have
it estimated, with the stations its plugs are staggered in (``head A in 6 stations``).
Without a ``type``, a two-fiber cord is type B and anything else type
A, as in catalog rows. Input may use ``->``, ``x`` and ``type=B``; ``describe`` always writes
the canonical form above.

``parse`` reads a line into an ``Assembly`` and checks it with ``catalog.check``; every line
has a part number. ``describe`` writes the line back:

>>> asm = parse("MPO-8/APC/pinned -> 8 x LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> asm.profile.slug, asm.part_number
('breakout-1c8p-8c1p', 'MPO8AM-8LCU-OS2-5M-A-L0.5')
>>> describe(asm)
'MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m'

A line it can't use raises ``BuildError``, which points at the words it is about and says how
to fix them; ``diagnose`` lists every problem instead of raising:

>>> print(diagnose("2 × LC/APC → 2 × LC/APC, OM4, 15 m")[0])
End A: APC is for single-mode fiber, not mmf-om4. Use PC or UPC, or a single-mode cable (OS2).
  2 × LC/APC → 2 × LC/APC, OM4, 15 m
  ^^^^^^^^^^

``Build`` makes the same assembly the way a ``Schematic`` makes a diagram: add end A, the
cable, a fanout for a breakout, and end B, in the order they are drawn, left to right:

>>> with Build() as b:
...     b += Plug("MPO-8").apc().pinned()
...     b += Cable("OS2").length(5).polarity("A")
...     b += Fanout(8).legs(0.5)
...     b += Plug("LC").upc()
>>> b.assembly() == asm
True
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import cache

from .._frozen import read_only
from ..lines import LineError, Word, fields, strip, suggest, unquote
from ..units import UnitError, length_m, length_mm, read_length
from .assemblies import (
    LENGTH_UNITS,
    NETBOX_CABLE_TYPES,
    POLARITIES,
    Assembly,
    End,
    Legs,
    Plugs,
    Profile,
    PullingHead,
)
from .catalog import _SLUGS, CODES, _is_mt, _name, check, media_code, part_number
from .connectors import connector
from .splices import colors, jacket

ARROWS = ("→", "->")
TIMES = ("×", "x", "X", "*")
OPTIONS = ("type", "legs", "stagger", "breakout", "color", "label", "name", "cable", "od",
           "head", "fibers")  # fmt: skip
_POLISHES = {"pc": "pc", "upc": "upc", "apc": "apc"}
_PINS = {"pinned": "pinned", "unpinned": "unpinned", "male": "pinned", "female": "unpinned"}
_PLUG = re.compile(r"^([A-Za-z0-9]+?)(?:-(\d+))?$")
_COUNT = re.compile(r"^(\d+)\s*[×xX*]\s*(.*)$", re.S)
_HEX = re.compile(r"^#?([0-9A-Fa-f]{6})$")


BuildError = LineError  # lines of text the library can't use: see ``ictdesign.lines``


def _plug_names() -> dict[str, str]:
    """Plug names as a line writes them (LC, MPO, RJ45), to connector slugs."""
    return {code.upper(): slug for code, slug in _SLUGS.items()} | {"8P8C": "8p8c"}


def media_name(cable_type: str) -> str:
    """How a line writes a NetBox cable type: ``OS2``, ``OM4``, ``SM``, ``Cat6A``, ``Cat5e``,
    and any other type by its NetBox slug (``coaxial``, ``rg-6``).

    Parameters
    ----------
    cable_type
        A NetBox cable type.

    Returns
    -------
    str
        The name a line writes.

    Examples
    --------
    >>> media_name("smf-os2"), media_name("cat6a"), media_name("cat5e"), media_name("rg-6")
    ('OS2', 'Cat6A', 'Cat5e', 'rg-6')
    """
    if cable_type.startswith(("smf", "mmf")):
        return media_code(cable_type)
    if cable_type.startswith("cat"):
        rest = cable_type[3:]
        return "Cat" + (rest.upper() if rest.endswith("a") else rest)
    return cable_type


@cache
def _media() -> dict[str, str]:
    out: dict[str, str] = {}
    for t in NETBOX_CABLE_TYPES:
        for key in (t, media_code(t), media_name(t)):
            out.setdefault(key.upper(), t)
    return out


@cache
@read_only
def color_names() -> dict[str, str]:
    """TIA-598 color names a line takes for ``color``, to hex without ``#`` as NetBox stores
    it: the twelve fiber colors, then the jacket colors (Lime green for OM5).

    >>> color_names()["Blue"], color_names()["Lime green"]
    ('0072ce', '8dc63f')
    """
    out = {name: hx.lstrip("#").lower() for name, _abbr, hx in colors()}
    for t in NETBOX_CABLE_TYPES:
        j = jacket(t)
        if j and j[0] not in out:
            out[j[0]] = j[1].lstrip("#").lower()
    return out


# --- reading a line ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _End:
    end: End
    count: int
    positions: int  # 0: a multi-fiber plug's count left out
    word: Word


def _module_names() -> dict[str, str]:
    """Form factor names, upper case, to their slugs: ``QSFP28``, ``QSFP-DD``, ``SFP+``."""
    from ..parts.formfactors import form_factors
    from .catalog import module_code

    names = {f.name.upper(): f.slug for f in form_factors().values()}
    return names | {module_code(s): s for s in form_factors()}  # SFPP, QSFPDD


def _plug(spec: str, text: str = "", word: Word | None = None) -> tuple[End, int]:
    """A plug as ``LC/UPC`` or ``MPO-8/APC/pinned``: its End and positions (0 when a
    multi-fiber plug's count is left out)."""
    span = (word.start, word.end) if word else None
    head, *attrs = [p.strip() for p in spec.split("/")]
    module = _module_names().get(head.upper())
    if module:  # a pluggable module: a DAC, active copper cable or AOC end
        if attrs:
            raise BuildError(f"A {head} module end takes no polish or pins.", text, span)
        from ..parts.formfactors import form_factor

        return End.of_module(module), form_factor(module).lanes
    m = _PLUG.match(head)
    names = _plug_names()
    if not m or m.group(1).upper() not in names:
        name = m.group(1) if m else head
        raise BuildError(f"“{name}” is not a plug.", text, span,
                         suggest(name, list(_SLUGS)) or
                         "Use LC, SC, SN, MPO, MMC, RJ45 or F.")  # fmt: skip
    slug = names[m.group(1).upper()]
    c = connector(slug)
    plug_name = CODES[slug]
    positions = int(m.group(2)) if m.group(2) else 0
    if positions and not _is_mt(slug):
        raise BuildError(f"Only a multi-fiber plug takes a fiber count, not {plug_name}.", text,
                         span, f"Write {plug_name}, or MPO-{positions}.")  # fmt: skip
    if not _is_mt(slug):
        positions = c.positions
    polish, pins = "", ""
    for a in attrs:
        key = a.lower()
        if key in _POLISHES and not polish:
            polish = _POLISHES[key]
        elif key in _PINS and not pins:
            pins = _PINS[key]
        else:
            choices = ["PC", "UPC", "APC", "pinned", "unpinned"]
            raise BuildError(f"“{a}” is not a polish or pins on {plug_name}, or is given twice.",
                             text, span, suggest(a, choices) or
                             "Use /PC, /UPC or /APC, and /pinned or /unpinned.")  # fmt: skip
    return End(slug, polish, pins), positions  # type: ignore[arg-type]


def _end(text: str, word: Word) -> _End:
    s = word.text
    count = 1
    m = _COUNT.match(s)
    if m:
        count = int(m.group(1))
        s = m.group(2)
        if count < 1:
            raise BuildError("An end has at least one plug.", text, (word.start, word.end))
    end, positions = _plug(s, text, word)
    return _End(end, count, positions, word)


def _mixed(text: str, word: Word) -> tuple[_End, tuple[Plugs, ...]]:
    """End B, which may join groups of different plugs with ``+``: the end as a whole (its
    first plug, all of them counted) and the groups, or () for one kind of plug."""
    words, start = [], word.start
    for k in [i for i in range(word.start, word.end) if text[i] == "+"] + [word.end]:
        words.append(strip(text, start, k))
        start = k + 1
    groups = [_end(text, w) for w in words]
    if len(groups) == 1:
        return groups[0], ()
    span = (word.start, word.end)
    for g in groups:
        if not g.positions:
            name = CODES[g.end.connector]
            raise BuildError(
                f"End B: give the {name} plug's fiber count.",
                text,
                (g.word.start, g.word.end),
                f"Write {name}-8 or {name}-12.",
            )
    if len({g.positions for g in groups}) > 1:
        raise BuildError(
            "Mixed plugs on end B need the same positions each.",
            text,
            span,
            "Mix plugs of one fiber each (LC, SC), or MPO and MMC of one count.",
        )
    if len({g.end for g in groups}) != len(groups):
        raise BuildError(
            "The same plug is given twice on end B.",
            text,
            span,
            "Add the counts up instead: 4 × LC/UPC + 4 × LC/UPC is 8 × LC/UPC.",
        )
    whole = _End(groups[0].end, sum(g.count for g in groups), groups[0].positions, word)
    return whole, tuple(Plugs(g.count, g.end) for g in groups)


def _option(field: Word) -> tuple[str, str]:
    s = field.text
    for sep in ("=", " ", ":"):
        key, found, value = s.partition(sep)
        if found and key.strip().lower() in OPTIONS:
            return key.strip().lower(), value.strip()
    return s.lower(), ""


def _meters(value: str, what: str, text: str, span: tuple[int, int]) -> float:
    try:
        return length_m(value)
    except UnitError:
        raise BuildError(f"“{value}” is not a {what}.", text, span,
                         "Write a number and a unit: 0.5 m or 1 ft 6 in.") from None  # fmt: skip


def cable_length(word: Word, line: str, example: str = "3 m or 10 ft") -> tuple[float | int, str]:
    """A cable's length as its line writes it, with the unit it is kept in: one of
    ``LENGTH_UNITS``, NetBox's cable length units. Feet and inches together (``3 ft 6 in``)
    are kept in feet, or in inches where feet would not be exact.

    Parameters
    ----------
    word
        The words that say the length, and where they are in the line.
    line
        The line, for the error to show.
    example
        A length to show in the error.

    Returns
    -------
    tuple[float | int, str]
        The number and the unit.

    Raises
    ------
    BuildError
        For words that aren't a length in one of those units.

    >>> cable_length(Word("3 ft 6 in", 0, 9), "3 ft 6 in")
    (3.5, 'ft')
    """
    try:
        value, unit = read_length(word.text)
    except UnitError:
        value, unit = 0.0, ""
    if unit not in LENGTH_UNITS:
        raise BuildError(f"“{word.text}” is not a length.", line, (word.start, word.end),
                         f"Write a number and a unit, such as {example} "
                         f"({', '.join(LENGTH_UNITS)}).")  # fmt: skip
    return (int(value) if value.is_integer() else value), unit


_HEAD = re.compile(r"^([AB])(?:\s+([\d.].*?))?(?:\s+in\s+(\d+)\s+stations?)?$", re.I)


def _millimeters(value: str, what: str, text: str, span: tuple[int, int]) -> float:
    try:
        if read_length(value)[1] not in ("mm", "cm", "in"):  # a diameter, not a run
            raise UnitError(value)
        return round(length_mm(value), 3)
    except UnitError:
        raise BuildError(f"“{value}” is not a {what}.", text, span,
                         "Write a number and a unit: 10.7 mm or 0.42 in.") from None  # fmt: skip


def _head(value: str, text: str, span: tuple[int, int]) -> PullingHead:
    m = _HEAD.match(value)
    if not m:
        raise BuildError(f"“{value}” is not a pulling head.", text, span,
                         "Write its end and, where the maker gives it, its diameter: "
                         "head A 50.8 mm.")  # fmt: skip
    od = _millimeters(m.group(2), "head diameter", text, span) if m.group(2) else None
    try:
        return PullingHead("A" if m.group(1).upper() == "A" else "B", od, int(m.group(3) or 1))
    except ValueError as e:
        raise BuildError(str(e), text, span) from None


def _color(value: str, text: str, span: tuple[int, int]) -> str:
    m = _HEX.match(value)
    if m:
        return m.group(1).lower()
    names = {n.lower(): hx for n, hx in color_names().items()}
    if value.lower() in names:
        return names[value.lower()]
    raise BuildError(f"“{value}” is not a TIA-598 color or a hex color.", text, span,
                     suggest(value, list(color_names())) or
                     f"Use {', '.join(color_names())}, or hex such as 0072ce.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class _Parsed:
    asm: Assembly
    spans: dict[str, tuple[int, int]]  # A, B, media, length: for checks to point at


def _read(text: str) -> _Parsed:
    line = text.strip()
    parts = fields(line)
    head = parts[0]
    arrow = next((a for a in ARROWS if a in head.text), None)
    if arrow is None:
        raise BuildError("A line starts with end A, an arrow and end B.", line,
                         (head.start, head.end),
                         "Write it as LC/UPC → LC/UPC, OS2, 3 m (-> works too).")  # fmt: skip
    cut = line.index(arrow, head.start)
    wa = strip(line, head.start, cut)
    if "+" in wa.text:
        raise BuildError(
            "Only end B can mix plugs.",
            line,
            (wa.start, wa.end),
            "Put the single plug on end A: MPO-8 → 4 × LC + 4 × SC.",
        )
    ea = _end(line, wa)
    eb, mixed = _mixed(line, strip(line, cut + len(arrow), head.end))
    if not ea.word.text or not eb.word.text:
        missing = ea.word if not ea.word.text else eb.word
        raise BuildError("Both ends need a plug.", line, (missing.start, missing.end + 1))
    rest = parts[1:]
    if len(rest) < 2:
        raise BuildError("A line needs the cable type and the length after the ends.", line,
                         (len(line), len(line) + 1), "Add them: , OS2, 3 m")  # fmt: skip
    media, length = rest[0], rest[1]
    cable_type = _media().get(media.text.upper())
    if cable_type is None:
        raise BuildError(f"“{media.text}” is not a cable type.", line,
                         (media.start, media.end),
                         suggest(media.text, ["OS1", "OS2", "OM1", "OM2", "OM3", "OM4", "OM5",
                                               "SM", "MM", "Cat5e", "Cat6", "Cat6A", "Cat8"]) or
                         "Use OS2, OM4, Cat6A or a NetBox cable type.")  # fmt: skip
    size, unit = cable_length(length, line)
    opts: dict[str, str] = {}
    for f in rest[2:]:
        key, value = _option(f)
        span = (f.start, f.end)
        if key in ("a-to-b", "a-to-a"):
            key, value = "type", {"a-to-b": "B", "a-to-a": "A"}[key]
            opts["_duplex"] = key
        if key == "breakout":
            raise BuildError("Only a hybrid cable has a breakout of fiber and power legs.",
                             line, span, "Leave it out, or add power pairs: OS2 + 2 × 12 AWG "
                             "Cu stranded.")  # fmt: skip
        if key not in OPTIONS:
            raise BuildError(f"“{f.text}” is not an option.", line, span,
                             suggest(key, list(OPTIONS)) or
                             f"Options are {', '.join(OPTIONS)}.")  # fmt: skip
        if key in opts:
            raise BuildError(f"{key} is given twice.", line, span)
        if not value:
            raise BuildError(f"{key} needs a value.", line, span)
        opts[key] = value
        opts[f"_{key}"] = f"{f.start}:{f.end}"

    def where(key: str) -> tuple[int, int]:
        s, e = opts[f"_{key}"].split(":")
        return int(s), int(e)

    for e, side in ((ea, "A"), (eb, "B")):
        if not e.positions:
            name = CODES[e.end.connector]
            raise BuildError(f"End {side}: give the {name} plug's fiber count.", line,
                             (e.word.start, e.word.end),
                             f"Write {name}-8, {name}-12, {name}-16 or {name}-24.")  # fmt: skip
    lanes_a, lanes_b = ea.count * ea.positions, eb.count * eb.positions
    part_filled = None
    if "fibers" in opts:
        if not re.fullmatch(r"\d+", opts["fibers"]):
            raise BuildError(f"“{opts['fibers']}” is not a fiber count.", line, where("fibers"),
                             "Give a whole number: fibers 8.")  # fmt: skip
        part_filled = int(opts["fibers"])
    elif lanes_a != lanes_b:
        what = "fibers" if cable_type.startswith(("smf", "mmf")) else "lanes"
        raise BuildError(f"End A has {lanes_a} {what} and end B {lanes_b}.", line,
                         (ea.word.start, eb.word.end),
                         "Make the counts meet: MPO-8 → 8 × LC. Or, for multi-fiber plugs that "
                         "are not full, say how many fibers there are: fibers 8.")  # fmt: skip
    try:
        profile = Profile(ea.count, ea.positions, eb.count, eb.positions, fibers=part_filled)
    except ValueError as e:
        raise BuildError(str(e), line, where("fibers")) from None
    polarity = opts.get("type", "").upper() or ("B" if profile.lanes == 2 else "A")
    if polarity not in POLARITIES:
        raise BuildError(f"“{opts['type']}” is not a polarity type.", line, where("type"),
                         "Use type A, B or C (TIA-568).")  # fmt: skip
    if "_duplex" in opts and profile.lanes != 2:
        raise BuildError("A-to-B and A-to-A name a two-fiber cord's polarity.", line,
                         where("type"), "Use type A, B or C.")  # fmt: skip
    legs = None
    if "legs" in opts:
        if profile.kind != "breakout":
            raise BuildError("Only a breakout has legs.", line, where("legs"),
                             "Leave legs out, or fan out to more plugs on end B.")  # fmt: skip
        stagger = _meters(opts["stagger"], "stagger", line, where("stagger")) \
            if "stagger" in opts else 0.0  # fmt: skip
        legs = Legs(_meters(opts["legs"], "leg length", line, where("legs")), stagger)
    elif profile.kind == "breakout":
        raise BuildError(
            "A breakout needs its legs.",
            line,
            (eb.word.start, eb.word.end),
            "Add , legs 0.5 m (and , stagger 0.1 m for staggered legs).",
        )
    elif "stagger" in opts:
        raise BuildError("A stagger goes with legs.", line, where("stagger"))
    color = _color(unquote(opts["color"]), line, where("color")) if "color" in opts else ""
    try:
        asm = Assembly(
            name="", type=cable_type, profile=profile, a=ea.end, b=eb.end, b_mixed=mixed,
            length=size, length_unit=unit, polarity=polarity,
            legs=legs, label=unquote(opts.get("label", "")), color=color,
            cable=unquote(opts.get("cable", "")),
            cable_od_mm=_millimeters(opts["od"], "diameter", line, where("od"))
            if "od" in opts else None,
            head=_head(opts["head"], line, where("head")) if "head" in opts else None,
        )  # fmt: skip
    except BuildError:
        raise
    except ValueError as e:
        raise BuildError(str(e), line) from None
    name = unquote(opts.get("name", "")) or _name(asm)
    asm = replace(asm, name=name, part_number=part_number(asm))
    spans = {
        "A": (ea.word.start, ea.word.end),
        "B": (eb.word.start, eb.word.end),
        "media": (media.start, media.end),
        "length": (length.start, length.end),
    }
    return _Parsed(asm, spans)


_FIXES = (
    ("APC is for single-mode", "Use PC or UPC, or a single-mode cable (OS2)."),
    ("is pinned or unpinned", "Add /pinned or /unpinned."),
    ("needs a polish", "Add /UPC, /APC or /PC."),
    ("has no polish", "Leave the polish off a copper plug."),
    ("only MPO and MMC plugs have pins", "Leave /pinned and /unpinned off."),
    ("is not a fiber connector", "Use a fiber plug (LC, SC, SN, MPO, MMC), or a copper cable."),
    ("is a fiber connector", "Use a fiber cable (OS2, OM4), or RJ45 plugs."),
    ("100 m channel", "Shorten it to 100 m or less, or use fiber."),
)


def _checked(parsed: _Parsed, line: str) -> list[BuildError]:
    out = []
    for p in check(parsed.asm):
        side = str(p.refs[0]) if p.refs else ""
        span = parsed.spans.get(side) or parsed.spans["length" if p.kind == "length" else "media"]
        hint = next((h for k, h in _FIXES if k.lower() in p.message.lower()), "")
        out.append(BuildError(p.message, line, span, hint))
    return out


def diagnose(text: str) -> list[BuildError]:
    """Every problem with a line, each a ``BuildError`` with its span and hint; empty when the
    line is good. A line that does not read stops at its first problem.

    Parameters
    ----------
    text
        The line.

    Returns
    -------
    list[LineError]
        Every problem found.
    """
    line = text.strip()
    if _has_power(line):
        from ._hybrid import diagnose as hybrid  # it reads the fiber through here

        return hybrid(line)
    try:
        parsed = _read(line)
    except BuildError as e:
        return [e]
    return _checked(parsed, line)


def parse(text: str) -> Assembly:
    """The assembly a line describes (see the module docs), with its part number and a name
    (given with ``name``, or made from the fields). Raises ``BuildError`` for the first
    problem, grammar or design, with the words it is about and how to fix them.

    Parameters
    ----------
    text
        The line.

    Returns
    -------
    Assembly
        The assembly.

    Raises
    ------
    BuildError
        The line does not read, or describes an assembly that does not work.

    Examples
    --------
    >>> parse("2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m, A-to-B").part_number
    '2LCU-2LCU-OS2-3M-B'
    """
    line = text.strip()
    if _has_power(line):
        from ._hybrid import as_assembly
        from ._hybrid import parse as hybrid

        return as_assembly(hybrid(line))
    parsed = _read(line)
    found = _checked(parsed, line)
    if found:
        raise found[0]
    return parsed.asm


def _has_power(line: str) -> bool:
    """Whether a line's cable types are joined by ``+``: fiber with power pairs."""
    if not any(a in line for a in ARROWS):
        return False
    try:
        parts = fields(line)
    except LineError:  # _read says what is wrong with it
        return False
    return len(parts) > 1 and "+" in parts[1].text


def _m(value_m: float) -> str:
    return f"{value_m:g} m"


def describe(asm: Assembly) -> str:
    """The canonical line for an assembly, which ``parse`` reads back to an equal one. The
    name is written only when it differs from the one made from the fields; a color that is a
    TIA-598 color is written by its name.

    Parameters
    ----------
    asm
        The assembly.

    Returns
    -------
    str
        The line.

    Examples
    --------
    >>> from ictdesign.cabling.assemblies import assembly
    >>> describe(assembly("lc-lc-duplex-os2-3m"))
    '2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B, name "LC-LC duplex OS2, 3 m"'
    """
    p = asm.profile

    def end(e: End, count: int, positions: int) -> str:
        plug = e.label(positions)
        if e.module and "+" in plug:  # SFP+ and QSFP+ by their codes: + joins mixed plugs
            from .catalog import module_code

            plug = module_code(e.module)
        return f"{count} × {plug}" if count > 1 else plug

    b = (" + ".join(end(g.end, g.count, p.b_positions) for g in asm.b_mixed) if asm.b_mixed
         else end(asm.b, p.b_connectors, p.b_positions))  # fmt: skip
    out = [f"{end(asm.a, p.a_connectors, p.a_positions)} → {b}",
           " + ".join([media_name(asm.type), *(c.text for c in asm.power)]),
           f"{asm.length:g} {asm.length_unit}",
           f"type {asm.polarity}"]  # fmt: skip
    if asm.legs:
        out.append(f"legs {_m(asm.legs.leg_length_m)}")
        if asm.legs.stagger_m:
            out.append(f"stagger {_m(asm.legs.stagger_m)}")
    if p.fibers:
        out.append(f"fibers {p.fibers}")
    if asm.breakouts:
        at_a, at_b = asm.breakouts
        out += ([f"breakout {at_a.text}"] if at_a == at_b else
                [f"breakout A {at_a.text}", f"breakout B {at_b.text}"])  # fmt: skip
    if asm.color:
        by_hex = {hx: n for n, hx in color_names().items()}
        out.append(f"color {by_hex.get(asm.color.lower(), asm.color.lower())}")
    if asm.label:
        out.append(f'label "{asm.label}"')
    if asm.name and asm.name != _name(asm):
        out.append(f'name "{asm.name}"')
    if asm.cable:
        out.append(f'cable "{asm.cable}"')
    if asm.cable_od_mm:
        out.append(f"od {asm.cable_od_mm:g} mm")
    if asm.head:
        out.append(f"head {asm.head.text}")
    for s in (asm.label, asm.name, asm.cable):
        if '"' in s:
            raise BuildError(f"“{s}” has a double quote, which a line can't carry.")
    return ", ".join(out)


NETBOX_FIELD = "ictdesign_assembly"  # the NetBox cable custom field that holds the line


def resolve(ref: str) -> Assembly:
    """An assembly from any of the ways a record names one: a generic assembly's slug
    (``data/assemblies.toml``), a line, or a part number. A TRACE connection's ``assembly``
    and the NetBox custom field ``NETBOX_FIELD`` both take these, so one string names the
    same assembly in a record, in NetBox and in a catalog.

    Parameters
    ----------
    ref
        A generic assembly's slug, a line or a part number.

    Returns
    -------
    Assembly
        The assembly.

    Examples
    --------
    >>> refs = ("lc-lc-duplex-os2-3m", "2LCU-2LCU-OS2-3M-B",
    ...         "2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B")
    >>> {part_number(resolve(r)) for r in refs}
    {'2LCU-2LCU-OS2-3M-B'}
    """
    from .assemblies import assemblies
    from .catalog import from_part_number

    text = ref.strip()
    if text in assemblies():
        return assemblies()[text]
    if any(a in text for a in ARROWS):
        return parse(text)
    try:
        asm = from_part_number(text)
    except ValueError:
        raise BuildError(f"No assembly “{text}”: name a generic assembly by slug, a part "
                         "number (2LCU-2LCU-OS2-3M-B) or a line "
                         "(2 × LC/UPC → 2 × LC/UPC, OS2, 3 m).",
                         hint=suggest(text, list(assemblies()))) from None  # fmt: skip
    found = check(asm)
    if found:
        raise BuildError(f"{text}: {found[0].message}")
    return asm


# --- building element by element --------------------------------------------------------------


class Plug:
    """A plug on an end: ``Plug("LC")``, ``Plug("MPO-8/APC/pinned")``, or ``count`` of them,
    as ``Plug("LC", 2)`` for a duplex cord. The polish and pins chain on:
    ``Plug("MPO-12").pc().unpinned()``."""

    def __init__(self, plug: str, count: int = 1):
        self.spec, self.count = plug, count
        self.end, self.positions = _plug(plug)

    def _like(self, other: Plug) -> Plug:
        """This plug with ``other``'s polish and pins."""
        self.end = other.end
        return self

    def _set(self, **kw) -> Plug:
        self.end = replace(self.end, **kw)
        return self

    def pc(self) -> Plug:
        return self._set(polish="pc")

    def upc(self) -> Plug:
        return self._set(polish="upc")

    def apc(self) -> Plug:
        return self._set(polish="apc")

    def pinned(self) -> Plug:
        return self._set(pins="pinned")

    def unpinned(self) -> Plug:
        return self._set(pins="unpinned")


class Cable:
    """The cable between the ends: its type (``OS2``, ``Cat6A`` or a NetBox slug), and chained
    on, its ``length``, ``polarity``, ``color``, ``label``, ``cable`` (a ``cables.CABLE_TYPES``
    key) and ``fibers``, how many it has when they don't fill its multi-fiber plugs."""

    def __init__(self, type: str):
        found = _media().get(type.upper())
        if found is None:
            raise BuildError(f"“{type}” is not a cable type.",
                             hint=suggest(type, ["OS2", "OM4", "OM5", "Cat6A"]) or
                             "Use OS2, OM4, Cat6A or a NetBox cable type.")  # fmt: skip
        self.type = found
        self.length_value: float = 0.0
        self.length_unit = "m"
        self.polarity_type = ""
        self.color_hex = self.label_text = self.cable_key = ""
        self.fiber_count = 0

    def length(self, value: float, unit: str = "m") -> Cable:
        self.length_value, self.length_unit = value, unit
        return self

    def polarity(self, kind: str) -> Cable:
        self.polarity_type = kind.upper()
        return self

    def color(self, name: str) -> Cable:
        """A TIA-598 color name (``Blue``, ``Aqua``) or hex."""
        self.color_hex = _color(name, "", (0, 0))
        return self

    def label(self, text: str) -> Cable:
        self.label_text = text
        return self

    def cable(self, key: str) -> Cable:
        self.cable_key = key
        return self

    def fibers(self, count: int) -> Cable:
        self.fiber_count = count
        return self


class Fanout:
    """Where a breakout fans out to ``plugs`` legs on end B, with chained ``legs`` and
    ``stagger`` in meters. One ``Plug`` after it goes on every leg; several, each with its
    count, give the legs different plugs."""

    def __init__(self, plugs: int):
        self.plugs, self.leg_m, self.stagger_m = plugs, 0.0, 0.0

    def legs(self, length_m: float) -> Fanout:
        self.leg_m = length_m
        return self

    def stagger(self, length_m: float) -> Fanout:
        self.stagger_m = length_m
        return self


class Build:
    """An assembly built by adding its elements in order, as a ``Schematic`` adds its own:
    end A's ``Plug``, the ``Cable``, a ``Fanout`` for a breakout, and end B's ``Plug``.
    ``assembly()`` makes it, with the same checks and messages as ``parse``; ``str()`` gives
    its line."""

    def __init__(self, name: str = ""):
        self.name = name
        self.elements: list[Plug | Cable | Fanout] = []

    def __enter__(self) -> Build:
        return self

    def __exit__(self, *exc) -> None:
        return None

    def __iadd__(self, element: Plug | Cable | Fanout) -> Build:
        self.add(element)
        return self

    def add(self, element: Plug | Cable | Fanout) -> Plug | Cable | Fanout:
        """Add the next element and return it."""
        kinds = [type(e) for e in self.elements]
        order: tuple[type, ...] = {0: (Plug,), 1: (Cable,), 2: (Fanout, Plug)}.get(len(kinds), ())
        if len(kinds) >= 3 and kinds[2] is Fanout:
            order = (Plug,)  # after a fanout, one Plug, or several for mixed legs
        if not isinstance(element, order):
            want = " or ".join(k.__name__ for k in order) or "nothing more"
            raise BuildError(
                f"Add end A's Plug, the Cable, a Fanout for a breakout, then end "
                f"B's Plug: next is {want}, not {type(element).__name__}."
            )
        self.elements.append(element)
        return element

    def line(self) -> str:
        """The line for what has been added, which ``parse`` reads (its checks come later)."""
        els = self.elements
        plugs = [e for e in els if isinstance(e, Plug)]
        cables = [e for e in els if isinstance(e, Cable)]
        fan = next((e for e in els if isinstance(e, Fanout)), None)
        if len(plugs) < 2 or not cables:
            raise BuildError("A build needs end A's Plug, the Cable and end B's Plug.")
        a, c = plugs[0], cables[0]
        ends_b = plugs[1:]
        if not c.length_value:
            raise BuildError("The cable needs a length.", hint="Chain .length(3) on the Cable.")
        if fan and len(ends_b) == 1:
            ends_b[0] = Plug(ends_b[0].spec, fan.plugs)._like(ends_b[0])
        elif fan and sum(p.count for p in ends_b) != fan.plugs:
            raise BuildError(f"The fanout has {fan.plugs} legs, and the plugs after it add up "
                             f"to {sum(p.count for p in ends_b)}.",
                             hint="Give each Plug its count: Plug(\"LC/UPC\", 4).")  # fmt: skip

        def end(p: Plug, n: int) -> str:
            e = p.end
            name = CODES[e.connector] + (f"-{p.positions}" if _is_mt(e.connector) and
                                          p.positions else "")  # fmt: skip
            return "/".join([f"{n} × {name}" if n > 1 else name,
                             *([e.polish.upper()] if e.polish else []),
                             *([e.pins] if e.pins else [])])  # fmt: skip

        b = " + ".join(end(p, p.count) for p in ends_b)
        out = [f"{end(a, a.count)} → {b}", media_name(c.type),
               f"{c.length_value:g} {c.length_unit}"]  # fmt: skip
        if c.polarity_type:
            out.append(f"type {c.polarity_type}")
        if fan and fan.leg_m:
            out.append(f"legs {_m(fan.leg_m)}")
        if fan and fan.stagger_m:
            out.append(f"stagger {_m(fan.stagger_m)}")
        if c.fiber_count:
            out.append(f"fibers {c.fiber_count}")
        if c.color_hex:
            out.append(f"color {c.color_hex}")
        for key, v in (("label", c.label_text), ("name", self.name), ("cable", c.cable_key)):
            if v:
                out.append(f'{key} "{v}"')
        return ", ".join(out)

    def assembly(self) -> Assembly:
        """The assembly, checked as ``parse`` checks a line."""
        return parse(self.line())

    def __str__(self) -> str:
        return describe(self.assembly())


__all__ = [
    "ARROWS", "NETBOX_FIELD", "OPTIONS", "TIMES", "Build", "BuildError", "Cable", "Fanout",
    "Plug", "color_names", "describe", "diagnose", "media_name", "parse", "resolve",
]  # fmt: skip
