"""Catalogs of cable assemblies and channel kits, generated from code.

A catalog starts as a list of SKUs, one row each, in TOML or CSV. A row is either a part
number or the fields that make one: the connectors on each end, their polish and pins, the cable
type, the fiber count, the length, the polarity and, for a breakout, the legs. ``read`` builds
an ``Assembly`` from each row and checks it (``check``): an LC/APC end on multimode fiber, a polish
on a copper plug or an MPO without pins is refused with the row it came from, never guessed.
Channel kits (``[[kit]]``) list their items by part number or join slug and get a loss budget.
A row whose line or part number joins power conductors to its cable type with ``+`` is a
hybrid cable, an assembly with ``power``: fiber and DC power pairs under one jacket.

Part numbers encode every field and parse back (``part_number``, ``from_part_number``)::

    2LCU-2LCU-OS2-3M-B            duplex LC/UPC cord, OS2, 3 m, type B
    MPO12PF-MPO12PF-OM4-15M-B     MPO-12/PC unpinned trunk, OM4, 15 m, type B
    MPO8AM-8LCU-OS2-5M-A-L0.5     MPO-8/APC pinned to 8 × LC/UPC, 0.5 m legs

An end is ``[count]CODE[positions][polish][pins]``: the count of plugs when more than one; the
connector code; the positions of a multi-fiber (MT) plug; ``U`` UPC, ``A`` APC, ``P`` PC; ``M``
pinned (male), ``F`` unpinned (female). Then the cable type (``OS2``, ``OM4``, ``C6A``), the
length and unit, the TIA-568 polarity type and, for a breakout, ``L`` leg length in meters with
an optional ``S`` stagger. ``F`` ends the number with the cable's fiber count when its multi-fiber
plugs are not full: ``MPO12AF-2MPO12AF-OM4-30M-B-L0.5-F8``. A breakout with different plugs on its
legs joins end B's groups with ``+``: ``MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5``. A hybrid cable with its
breakouts given ends with ``F`` fiber leg and ``P`` power leg in meters, once for both ends or end
A's then end B's: ``2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B-F1P3F0.5P2``.

A catalog holds more than cable assemblies. ``[[transceiver]]`` rows name an optic from
``optical.transceivers``, ``[[cable]]`` rows are SKU rows by another name (DAC and AOC cables
among them, ``cabling.assemblies`` with module ends) and ``[[passive]]`` rows name an
adapter, cassette, splitter, jack or splice from ``parts.joins``. Any row may carry
purchasing fields you supply (``vendor``, ``vendor_part``, ``price``, ``currency``,
``lead_time_days``): the library never fills them in, and ``standards_catalog`` builds a
sample catalog from the standards data alone.

``spec_sheet`` draws one page per SKU: the assembly drawing, its specification and performance,
and a title block, and for a hybrid cable its power conductors' resistance;
``kit_sheet`` does the same for a channel kit. ``write`` puts a whole
catalog in a folder: an index (CSV and HTML), an SVG per sheet and, with reportlab installed,
one multi-page PDF.

>>> asm = from_part_number("2LCU-2LCU-OS2-3M-B")
>>> asm.profile.slug, asm.type, asm.length_m, asm.polarity
('trunk-2c1p', 'smf-os2', 3.0, 'B')
>>> part_number(asm)
'2LCU-2LCU-OS2-3M-B'
>>> cat = read('''
... [[sku]]
... part_number = "2LCU-2LCU-OM4-2M-B"
... [[sku]]
... a = "lc"
... b = "lc"
... a_polish = "apc"
... b_polish = "upc"
... type = "mmf-om4"
... fibers = 2
... length = 1
... ''')
>>> [a.part_number for a in cat.assemblies], [p.message for p in cat.problems]
(['2LCU-2LCU-OM4-2M-B'], ['End A: APC is for single-mode fiber, not mmf-om4.'])
"""

import csv
import html
import io
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

from .._compat import alias, keywords
from .._reading import toml
from ..draw import INK, MUTED, Drawing, Group, Line, Rect, Style, Text, Use, scale, translate
from ..draw.svg import svg_file
from ..draw.text import text_width, truncate, wrap
from ..errors import ICTDesignError, UnknownNameError
from ..optical import components, media
from ..optical.transceivers import Transceiver, transceiver_drawing, transceivers
from ..parts.joins import JOIN_STYLES, Join, join, join_face, join_open, join_side, joins
from ..parts.plugs import fiber_positions, plugs, tone_for
from ..precision import fmt
from ..problems import Problem as BaseProblem
from .assemblies import (
    NETBOX_CABLE_TYPES,
    POLARITIES,
    Assembly,
    Breakout,
    End,
    Legs,
    Pins,
    Plugs,
    Polish,
    Profile,
    assemblies,
    assembly_drawing,
    breakout_rows,
    spec,
)
from .cables import CABLE_TYPES
from .channels import Channel, Part, channel_drawing
from .connectors import connector
from .splices import jacket


class CatalogError(ICTDesignError):
    """A catalog table or row the library can't use."""


# Connector codes in part numbers, longest first so that parsing tries them in order.
CODES = {"8p8c": "RJ45", "mpo": "MPO", "mmc": "MMC", "lc": "LC", "sc": "SC", "sn": "SN",
         "f": "F"}  # fmt: skip
_SLUGS = {v: k for k, v in CODES.items()}
_POLISH: dict[Polish, str] = {"upc": "U", "apc": "A", "pc": "P", "": ""}
_PINS: dict[Pins, str] = {"pinned": "M", "unpinned": "F", "": ""}
_END = re.compile(r"^(\d+)?(RJ45|MPO|MMC|LC|SC|SN|F)(\d+)?([UAP])?([MF])?$")
_LENGTH = re.compile(r"^(\d+(?:\.\d+)?)(KM|CM|MI|FT|IN|M)$")
_FIBERS = re.compile(r"^F(\d+)$")
_LEGS = re.compile(r"^L(\d+(?:\.\d+)?)(?:S(\d+(?:\.\d+)?))?$")
_N = r"(\d+(?:\.\d+)?)"
_BREAKOUT = re.compile(rf"^F{_N}P{_N}(?:F{_N}P{_N})?$")  # a hybrid's breakouts: A, then B


# Module cables (DAC, active copper, AOC): their type's code in a part number, and each form
# factor's code (its name without hyphens, + as P: QSFP28, QSFPDD, SFPP).
MODULE_MEDIA = {"dac-passive": "DAC", "dac-active": "ACC", "aoc": "AOC"}
_MODULE_MEDIA = {v: k for k, v in MODULE_MEDIA.items()}
_MODULE = re.compile(r"^(\d+)?([A-Z0-9]+)$")


def module_code(form_factor: str) -> str:
    """A form factor's code in a module cable's part number: ``QSFP28``, ``QSFPDD``,
    ``SFPP`` (SFP+).

    Parameters
    ----------
    form_factor
        The form factor's slug.

    Returns
    -------
    str
        The code.
    """
    from ..parts.formfactors import form_factor as ff

    return ff(form_factor).name.upper().replace("-", "").replace("+", "P")


def _module_slugs() -> dict[str, str]:
    from ..parts.formfactors import form_factors

    return {module_code(s): s for s in form_factors()}


def _module_part_number(asm: Assembly) -> str:
    p = asm.profile
    nb = f"{p.b_connectors}" if p.b_connectors > 1 else ""
    parts = [module_code(asm.a.module), f"{nb}{module_code(asm.b.module)}",
             MODULE_MEDIA[asm.type], f"{_num(asm.length)}{asm.length_unit.upper()}"]  # fmt: skip
    if asm.legs:
        stagger = f"S{_num(asm.legs.stagger_m)}" if asm.legs.stagger_m else ""
        parts.append(f"L{_num(asm.legs.leg_length_m)}{stagger}")
    return "-".join(parts)


def _module_from_part_number(pn: str, tokens: list[str], **extra) -> Assembly:
    """A module cable from its part number: ``QSFP28-4SFP28-DAC-3M-L0.5``."""
    from ..parts.formfactors import form_factor

    slugs = _module_slugs()
    if len(tokens) not in (4, 5):
        raise CatalogError(f"{pn}: a module cable is MODULE-[COUNT]MODULE-TYPE-LENGTH[-LEGS].")
    mb = _MODULE.match(tokens[1])
    if tokens[0] not in slugs or not mb or mb.group(2) not in slugs:
        raise CatalogError(f"{pn}: “{tokens[1]}” is not a form factor code (SFP28, QSFP28...).")
    a, b = slugs[tokens[0]], slugs[mb.group(2)]
    nb = int(mb.group(1) or 1)
    if tokens[2] not in _MODULE_MEDIA:
        raise CatalogError(f"{pn}: “{tokens[2]}” is not DAC, ACC or AOC.")
    m = _LENGTH.match(tokens[3])
    if not m:
        raise CatalogError(f"{pn}: “{tokens[3]}” is not a length (3M, 1.5M, 10FT).")
    legs = None
    if len(tokens) == 5:
        lm = _LEGS.match(tokens[4])
        if not lm:
            raise CatalogError(f"{pn}: “{tokens[4]}” is not legs (L0.5, L0.5S0.1).")
        legs = Legs(float(lm.group(1)), float(lm.group(2) or 0))
    per = min(form_factor(b).lanes, form_factor(a).lanes // nb) or 1
    asm = Assembly(
        name=extra.get("name", ""), part_number=pn.strip().upper(), type=_MODULE_MEDIA[tokens[2]],
        profile=Profile(1, per * nb, nb, per), a=End.of_module(a), b=End.of_module(b),
        length=_number(m.group(1)), length_unit=m.group(2).lower(), legs=legs,
        label=extra.get("label", ""), color=extra.get("color", ""), cable=extra.get("cable", ""),
    )  # fmt: skip
    return replace(asm, name=extra.get("name") or _name(asm), part_number=part_number(asm))


def breakout_code(breakouts: tuple[Breakout, ...]) -> str:
    """A hybrid cable's breakouts as a part number writes them: ``F1P3`` (fiber and power
    legs in m) when both ends are the same, else end A's then end B's (``F1P3F0.5P2``); ""
    for none.

    Parameters
    ----------
    breakouts
        ``Assembly.breakouts``: end A's and end B's, or none.

    Returns
    -------
    str
        The code.
    """
    if not breakouts:
        return ""
    codes = [f"F{_num(b.fiber_m)}P{_num(b.power_m)}" for b in breakouts]
    return codes[0] if codes[0] == codes[1] else "".join(codes)


def _read_breakouts(token: str) -> tuple[Breakout, ...] | None:
    """The breakouts a part number's last token gives, or None when it is not one."""
    m = _BREAKOUT.match(token)
    if not m:
        return None
    n = [float(v) for v in m.groups() if v is not None]
    a = Breakout(n[0], n[1])
    return (a, Breakout(n[2], n[3]) if len(n) == 4 else a)


# TIA-568 connector housing colors, by parts.plugs tone.
HOUSING_COLORS = {"smf-upc": "Blue", "smf-apc": "Green", "mmf": "Beige", "mmf-om3": "Aqua",
                   "mmf-om4": "Aqua", "mmf-om5": "Lime green", "copper": "Clear"}  # fmt: skip


def media_code(cable_type: str) -> str:
    """A NetBox cable type's code in a part number: ``smf-os2`` OS2, ``mmf-om4`` OM4, ``smf``
    SM, ``mmf`` MM, ``cat6a`` C6A, anything else its letters and digits.

    Parameters
    ----------
    cable_type
        A NetBox cable type.

    Returns
    -------
    str
        The code.
    """
    t = cable_type
    if t in ("smf", "mmf"):
        return t[0].upper() + "M"
    if t.startswith(("smf-", "mmf-")):
        return t[4:].upper()
    if t.startswith("cat"):
        return "C" + t[3:].upper()
    return re.sub(r"[^A-Z0-9]", "", t.upper())


_MEDIA = {media_code(t): t for t in NETBOX_CABLE_TYPES}


def _is_fiber(slug: str) -> bool:
    return slug in plugs() and plugs()[slug].ferrule in ("round", "mt")


def _is_mt(slug: str) -> bool:
    return slug in plugs() and plugs()[slug].ferrule == "mt"


def _num(v: float) -> str:
    return f"{v:g}"


def _end_code(end: End, count: int, positions: int) -> str:
    code = CODES.get(end.connector)
    if code is None:
        raise CatalogError(f"“{end.connector}” has no part-number code.")
    n = str(count) if count > 1 else ""
    pos = str(positions) if _is_mt(end.connector) else ""
    return f"{n}{code}{pos}{_POLISH[end.polish]}{_PINS[end.pins]}"


def part_number(asm: Assembly) -> str:
    """The part number that encodes the assembly (see the module docs).

    Parameters
    ----------
    asm
        The assembly.

    Returns
    -------
    str
        The part number.
    """
    if asm.modules:
        return _module_part_number(asm)
    p = asm.profile
    parts = [
        _end_code(asm.a, p.a_connectors, p.a_positions),
        "+".join(_end_code(g.end, g.count, p.b_positions) for g in asm.b_mixed)
        if asm.b_mixed
        else _end_code(asm.b, p.b_connectors, p.b_positions),
        "+".join([media_code(asm.type), *(c.code for c in asm.power)]),
        f"{_num(asm.length)}{asm.length_unit.upper()}",
        asm.polarity,
    ]
    if asm.legs:
        stagger = f"S{_num(asm.legs.stagger_m)}" if asm.legs.stagger_m else ""
        parts.append(f"L{_num(asm.legs.leg_length_m)}{stagger}")
    if p.fibers:
        parts.append(f"F{p.fibers}")
    if asm.breakouts:
        parts.append(breakout_code(asm.breakouts))
    return "-".join(parts)


def _parse_end(token: str, pn: str) -> tuple[End, int, int]:
    m = _END.match(token)
    if not m:
        raise CatalogError(f"{pn}: “{token}” is not an end ([count]CODE[positions][U|A|P][M|F]).")
    count, code, positions, polish, pins = m.groups()
    slug = _SLUGS[code]
    if positions and not _is_mt(slug):
        raise CatalogError(f"{pn}: only a multi-fiber plug takes a position count, not {code}.")
    rev_polish = {v: k for k, v in _POLISH.items()}
    rev_pins = {v: k for k, v in _PINS.items()}
    end = End(slug, rev_polish[polish or ""], rev_pins[pins or ""])
    n = int(count or 1)
    per = int(positions) if positions else connector(slug).positions
    return end, n, per


def _name(asm: Assembly) -> str:
    """A description from the fields: ``LC/UPC–LC/UPC duplex cord, OS2, 3 m``, or for one
    with power pairs ``Hybrid cable, OS2 + 2 × 12 AWG Cu stranded, 30 m``."""
    if asm.power:
        media = " + ".join([media_code(asm.type), *(c.text for c in asm.power)])
        return f"Hybrid cable, {media}, {asm.length:g} {asm.length_unit}"
    p = asm.profile
    if asm.modules:
        kind = {"dac-passive": "passive DAC", "dac-active": "active copper cable",
                "aoc": "AOC"}[asm.type]  # fmt: skip
        a, b = asm.a.label(), asm.b.label()
        length = f"{asm.length:g} {asm.length_unit}"
        if p.kind == "breakout":
            return f"{a} to {p.b_connectors} × {b} {kind} breakout, {length}"
        ends = a if a == b else f"{a} to {b}"
        return f"{ends} {kind}, {length}"
    a, b = asm.a.label(p.a_positions), asm.b.label(p.b_positions)
    kind = "breakout" if p.kind == "breakout" else "trunk" if p.lanes >= 8 else "cord"
    if p.a_connectors == p.b_connectors:
        ends = f"{a}–{b}" + (" duplex" if p.a_connectors == 2 else "")
    else:
        na = f"{p.a_connectors} × " if p.a_connectors > 1 else ""
        nb = f"{p.b_connectors} × " if p.b_connectors > 1 else ""
        ends = f"{na}{a} to " + (asm.end_label("B") if asm.b_mixed else f"{nb}{b}")
    return f"{ends} {kind}, {media_code(asm.type)}, {_num(asm.length)} {asm.length_unit}"


def from_part_number(pn: str, **extra: Any) -> Assembly:
    """The assembly a part number describes. ``extra`` sets the fields a part number does not
    carry: ``name`` (generated when left out), ``label``, ``color``, ``cable``.

    Parameters
    ----------
    pn
        The part number.
    **extra
        ``name``, ``label``, ``color`` or ``cable``.

    Returns
    -------
    Assembly
        The assembly.
    """
    tokens = pn.strip().upper().split("-")
    if tokens[0] in _module_slugs():  # a DAC, active copper cable or AOC
        return _module_from_part_number(pn, tokens, **extra)
    if len(tokens) in (5, 6, 7) and "+" in tokens[2]:  # fiber and power pairs: a hybrid cable
        from ._hybrid import as_assembly
        from ._hybrid import from_part_number as hybrid

        return as_assembly(hybrid(pn, **extra))
    fibers = None
    if len(tokens) in (6, 7) and (fm := _FIBERS.match(tokens[-1])):
        fibers = int(fm.group(1))
        tokens = tokens[:-1]
    if len(tokens) not in (5, 6):
        raise CatalogError(f"{pn}: a part number is END-END-MEDIA-LENGTH-POLARITY[-LEGS]"
                           "[-FIBERS].")  # fmt: skip
    a, na, pa = _parse_end(tokens[0], pn)
    groups = [_parse_end(t, pn) for t in tokens[1].split("+")]
    b, nb, pb = groups[0]
    if len(groups) > 1:
        if len({g[2] for g in groups}) > 1:
            raise CatalogError(f"{pn}: mixed plugs on end B need the same positions each.")
        nb = sum(g[1] for g in groups)
    mixed = tuple(Plugs(n, e) for e, n, _ in groups) if len(groups) > 1 else ()
    if tokens[2] not in _MEDIA:
        raise CatalogError(f"{pn}: “{tokens[2]}” is not a cable type code (OS2, OM4, C6A, ...).")
    m = _LENGTH.match(tokens[3])
    if not m:
        raise CatalogError(f"{pn}: “{tokens[3]}” is not a length (3M, 1.5M, 10FT).")
    if tokens[4] not in POLARITIES:
        raise CatalogError(f"{pn}: polarity is A, B or C.")
    legs = None
    if len(tokens) == 6:
        lm = _LEGS.match(tokens[5])
        if not lm:
            raise CatalogError(f"{pn}: “{tokens[5]}” is not legs (L0.5, L0.5S0.1).")
        legs = Legs(float(lm.group(1)), float(lm.group(2) or 0))
    asm = Assembly(
        name=extra.get("name", ""), part_number=pn.strip().upper(),  # for any error's subject
        type=_MEDIA[tokens[2]], profile=Profile(na, pa, nb, pb, fibers), a=a, b=b,
        length=_number(m.group(1)), length_unit=m.group(2).lower(), polarity=tokens[4],
        legs=legs, label=extra.get("label", ""), color=extra.get("color", ""),
        cable=extra.get("cable", ""), b_mixed=mixed,
    )  # fmt: skip
    return replace(asm, name=extra.get("name") or _name(asm), part_number=part_number(asm))


def _number(text: str) -> float | int:
    v = float(text)
    return int(v) if v.is_integer() else v


def check(asm: Assembly) -> list[BaseProblem]:
    """What is wrong with an assembly that its own checks let through: a fiber cable with a
    copper plug or no polish, an APC end on multimode (unless it is an MPO or MMC, which the
    400 Gb/s SR4 optics of ``data/transceivers.toml`` take angled), a copper plug with a polish,
    an MPO or MMC without pins (or pins on any other plug), and twisted pair past the 100 m channel.

    Parameters
    ----------
    asm
        The assembly.

    Returns
    -------
    list[Problem]
        The problems, each an ``ictdesign.problems.Problem`` with ``source="catalog"``: its
        ``kind`` is ``"connector"``, ``"polish"``, ``"pins"`` or ``"length"``, and its ``refs``
        hold the end (``"A"`` or ``"B"``) it is about, empty for the length.
    """
    out = []

    def bad(kind: str, side: str, message: str) -> None:
        refs = (side,) if side else ()
        out.append(BaseProblem(kind, message, refs, source="catalog"))

    if asm.modules:  # module ends carry no plug, polish or pins to check
        return out
    fiber = asm.type.startswith(("smf", "mmf"))
    for side, end in (("A", asm.a), *(("B", e) for e in dict.fromkeys(asm.ends("B")))):
        c = connector(end.connector)
        at = f"End {side}: "
        if fiber and not _is_fiber(end.connector):
            bad("connector", side, f"{at}{c.name} is not a fiber connector, for {asm.type}.")
            continue
        if not fiber and _is_fiber(end.connector):
            bad("connector", side, f"{at}{c.name} is a fiber connector, not for {asm.type}.")
            continue
        if fiber and not end.polish:
            bad("polish", side, f"{at}a fiber end needs a polish (PC, UPC or APC).")
        if not fiber and end.polish:
            bad("polish", side, f"{at}a copper plug has no polish.")
        # an MT plug may be angled on multimode: NVIDIA's NDR SR4 optics (transceivers.toml)
        if end.polish == "apc" and asm.type.startswith("mmf") and not _is_mt(end.connector):
            bad("polish", side, f"{at}APC is for single-mode fiber, not {asm.type}.")
        if _is_mt(end.connector) and not end.pins:
            bad("pins", side, f"{at}an {c.name.split()[0]} plug is pinned or unpinned.")
        if end.pins and not _is_mt(end.connector):
            bad("pins", side, f"{at}only MPO and MMC plugs have pins.")
    if asm.type.startswith("cat") and asm.length_m > 100:
        bad("length", "", "Twisted pair is limited to a 100 m channel (TIA-568.2).")
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A row that could not become a catalog entry, and why: its ``kind`` is the table the row
    is in (``"sku"`` or ``"kit"``), and its ``refs`` are the row's number (from 1, in its
    table) and its part number or what identifies it. ``table``, ``row`` and ``sku`` are the
    deprecated names of those."""

    table = alias("Problem", "table", "kind")
    row = alias("Problem", "row", "refs", lambda p: p.refs[0])
    sku = alias("Problem", "sku", "refs", lambda p: p.refs[1])


@dataclass(frozen=True, slots=True)
class Kit:
    """A channel kit: its assemblies and joins in order, sold under one part number."""

    name: str
    part_number: str
    channel: Channel
    wavelengths_nm: tuple[int, ...] = ()  # empty: by the fiber, see ``wavelengths_for``

    def __post_init__(self):
        if not self.wavelengths_nm:
            object.__setattr__(self, "wavelengths_nm", wavelengths_for(self.channel))


def wavelengths_for(ch: Channel) -> tuple[int, ...]:
    """The wavelengths a channel is budgeted at by default: 850 and 1300 nm when it carries
    multimode fiber, else 1310 and 1550 nm (the ANSI/TIA-568.3 tabulated wavelengths).

    Parameters
    ----------
    ch
        The channel.

    Returns
    -------
    tuple[int, ...]
        The wavelengths, in nm.
    """
    types = [getattr(it, "type", "") or "" for it in ch.items]
    return (850, 1300) if any(t.startswith("mmf") for t in types) else (1310, 1550)


VENDOR_FIELDS = ("vendor", "vendor_part", "price", "currency", "lead_time_days")


@dataclass(frozen=True, slots=True)
class Vendor:
    """Purchasing fields for one SKU, as you supply them: who sells it, under which of their
    part numbers, at what unit price and currency, and how many days it takes to arrive. The
    library never fills these in; they come from your own price lists."""

    vendor: str = ""
    vendor_part: str = ""
    price: float | None = None
    currency: str = "USD"
    lead_time_days: int | None = None

    def rows(self) -> list[tuple[str, str]]:
        """The rows of a spec sheet's purchasing table, those given."""
        out = [("Vendor", self.vendor), ("Vendor part number", self.vendor_part)]
        if self.price is not None:
            out.append(("Unit price", f"{self.price:,.2f} {self.currency}"))
        if self.lead_time_days is not None:
            out.append(("Lead time", f"{self.lead_time_days} days"))
        return [(k, v) for k, v in out if v]

    def columns(self) -> tuple[str, str, str, str]:
        """The index's purchasing columns (``VENDOR_HEADER``)."""
        price = "" if self.price is None else f"{self.price:.2f} {self.currency}"
        days = "" if self.lead_time_days is None else f"{self.lead_time_days} days"
        return (self.vendor, self.vendor_part, price, days)


def _vendor(r: dict) -> Vendor | None:
    """The purchasing fields of a row, or None when it has none. Raises ``CatalogError`` for
    a price or lead time that isn't a number."""
    given = {k: r[k] for k in VENDOR_FIELDS if r.get(k) not in ("", None)}
    if not given:
        return None
    try:
        price = float(given["price"]) if "price" in given else None
        days = int(given["lead_time_days"]) if "lead_time_days" in given else None
    except ValueError:
        raise CatalogError("price is a number and lead_time_days a whole number of days.") from None
    if (price or 0) < 0 or (days or 0) < 0:
        raise CatalogError("price and lead_time_days can't be negative.")
    return Vendor(str(given.get("vendor", "")), str(given.get("vendor_part", "")), price,
                  str(given.get("currency", "USD")), days)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Passive:
    """A passive part sold under a part number: an adapter, cassette, splitter, copper jack
    or splice from ``parts.joins``."""

    join: Join
    part_number: str
    name: str

    def spec(self) -> list[tuple[str, str]]:
        """The rows of a spec sheet: label and value."""
        j = self.join

        def side(conn: str, ports: int) -> str:
            what = {"fiber": "bare fiber", "wire": "solid copper"}.get(conn)
            polish = f"/{j.polish.upper()}" if j.polish else ""
            return what or f"{ports} × {CODES.get(conn, conn.upper())}{polish}"

        out = [("Kind", j.kind.replace("-", " ").capitalize()), ("Side A", side(j.a, j.a_ports)),
               ("Side B", side(j.b, j.b_ports)), ("Length", f"{j.length_mm:g} mm")]  # fmt: skip
        if j.connections:
            out.append(("Mated pairs", str(j.connections)))
        if j.splices:
            out.append(("Splices", str(j.splices)))
        if j.loss_db:
            out.append(("Insertion loss", f"≤ {j.loss_db:g} dB"))
        for k, v in j.mated_return_loss_db:
            if j.polish and k != j.polish:  # it comes with one polish: the others don't apply
                continue
            out.append((f"Return loss, {k.upper() if k != 'mm' else 'multimode'}", f"≥ {v:g} dB"))
        if j.kind == "splitter" and j.return_loss_db is not None:
            out.append(("Return loss, splitter", f"≥ {j.return_loss_db:g} dB"))
        if j.keying:
            out.append(("Keying", j.keying))
        if j.transition:
            out.append(("Transition", j.transition))
        if j.category:
            out.append(("Category", j.category))
        return out


def _passive(r: dict) -> Passive:
    if not r.get("slug"):
        raise CatalogError("A passive row needs the slug of a parts.joins part.")
    j = join(r["slug"])
    return Passive(j, str(r.get("part_number") or j.slug.upper()), str(r.get("name") or j.name))


def _transceiver(r: dict) -> Transceiver:
    from ..optical.transceivers import from_part_number as xcvr
    from ..optical.transceivers import transceiver

    if r.get("slug"):
        return transceiver(r["slug"])
    if r.get("part_number"):
        return xcvr(r["part_number"])
    raise CatalogError("A transceiver row needs a slug or a generic XCVR part number.")


@dataclass
class Catalog:
    """A catalog of assemblies and channel kits, with its title block (title, company,
    revision, date) and the problems found while it was built. ``read`` makes one from TOML
    or CSV. A ``notice`` (copyright and license) is shown in each sheet's footer and kept as
    the PDF's Subject."""

    title: str = "Cable assembly catalog"
    company: str = ""
    revision: str = "A"
    date: str = ""
    assemblies: list[Assembly] = field(default_factory=list)
    kits: list[Kit] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    transceivers: list[Transceiver] = field(default_factory=list)
    passives: list[Passive] = field(default_factory=list)
    vendors: dict[str, Vendor] = field(default_factory=dict)
    notice: str = ""

    @property
    def hybrids(self) -> list:
        """Deprecated: the hybrid cables are in ``assemblies``, those with ``power``. This
        gives them as ``cabling.hybrids.Hybrid``, for one minor version."""
        import warnings

        from ._hybrid import from_assembly

        warnings.warn("Catalog.hybrids is deprecated: hybrid cables are in Catalog.assemblies, "
                      "with power; 'hybrids' goes in the next minor version.",
                      DeprecationWarning, stacklevel=2)  # fmt: skip
        return [from_assembly(a) for a in self.assemblies if a.power]

    def sku(self, pn: str) -> Assembly | Kit | Transceiver | Passive:
        """The assembly, kit, transceiver or passive part sold under a part number. Raises
        ``UnknownNameError``."""
        found: list[Assembly | Kit | Transceiver | Passive] = [
            *self.assemblies, *self.kits, *self.transceivers, *self.passives]  # fmt: skip
        for x in found:
            if x.part_number == pn:
                return x
        raise UnknownNameError(f"No part number {pn!r} in the catalog.")


def _from_fields(r: dict) -> Assembly:
    """An assembly from a row's fields (see ``read``)."""
    polish = r.get("polish", "")
    a = End(r["a"], r.get("a_polish", polish), r.get("a_pins", r.get("pins", "")))
    b = End(r["b"], r.get("b_polish", polish), r.get("b_pins", r.get("pins", "")))
    lanes = int(r.get("fibers") or r.get("lanes") or 1)

    def side(end: End, count) -> tuple[int, int]:
        c = connector(end.connector)
        if not _is_mt(end.connector):
            if lanes % c.positions:
                raise CatalogError(f"{lanes} fibers do not divide into {c.name} plugs.")
            return lanes // c.positions, c.positions
        n = int(count or 1)
        if lanes % n:
            raise CatalogError(f"{lanes} fibers do not divide into {n} plugs.")
        return n, lanes // n

    na, pa = side(a, r.get("a_count"))
    nb, pb = side(b, r.get("b_count"))
    leg = r.get("leg_length_m")
    asm = Assembly(
        name="", type=r["type"], profile=Profile(na, pa, nb, pb), a=a, b=b,
        length=_number(str(r["length"])), length_unit=r.get("length_unit") or "m",
        polarity=r.get("polarity") or ("B" if lanes == 2 else "A"),
        legs=Legs(float(leg), float(r.get("stagger_m") or 0)) if leg else None,
        label=r.get("label", ""), color=r.get("color", ""), cable=r.get("cable", ""),
    )  # fmt: skip
    return asm


def _assembly_of(r: dict) -> Assembly:
    extra = {k: r[k] for k in ("name", "label", "color", "cable") if r.get(k)}
    if r.get("text"):
        from .build import parse  # build reads part numbers from here

        asm = parse(r["text"])
        return replace(asm, **extra) if extra else asm
    if r.get("part_number"):
        return from_part_number(r["part_number"], **extra)
    asm = _from_fields({k: v for k, v in r.items() if v not in ("", None)})
    return replace(asm, name=extra.get("name") or _name(asm), part_number=part_number(asm))


def _rows(text: str, fmt: str) -> tuple[dict, dict[str, list[dict]]]:
    if fmt == "toml":
        data = toml(text, "The catalog can't be read as TOML", CatalogError)
        tables = {k: data.get(k, []) for k in ("kit", "transceiver", "passive")}
        return data.get("catalog", {}), {"sku": [*data.get("sku", []), *data.get("cable", [])],
                                         **tables}  # fmt: skip
    if fmt == "csv":
        return {}, {"sku": list(csv.DictReader(io.StringIO(text.strip()))), "kit": [],
                    "transceiver": [], "passive": []}  # fmt: skip
    raise CatalogError("format is toml or csv.")


@keywords("catalog")
def read(text: str, format: str = "toml", *, catalog: Catalog | None = None) -> Catalog:
    """A catalog from TOML (``[catalog]`` with title, company, revision, date and notice;
    ``[[sku]]`` rows; ``[[kit]]`` rows) or CSV (SKU rows, one per line, the fields as columns).

    A SKU row is a ``text`` line (``cabling.build``: ``"2 × LC/UPC → 2 × LC/UPC, OS2, 3 m"``),
    a ``part_number``, or the fields: ``a`` and ``b`` (connector slugs),
    ``polish`` (or ``a_polish``, ``b_polish``), ``pins`` (or ``a_pins``, ``b_pins``), ``type``
    (a NetBox cable type), ``fibers``, ``a_count`` and ``b_count`` (multi-fiber plugs on each
    end, default 1), ``length``, ``length_unit`` (default m), ``polarity`` (default B for two
    fibers, else A), ``leg_length_m`` and ``stagger_m`` for a breakout; and ``name``, ``label``,
    ``color``, ``cable`` in either case. A ``text`` or ``part_number`` that joins DC power
    pairs to its fiber with ``+`` (``OS2 + 2 × 12 AWG Cu stranded``, ``OS2+2X12AWGCUSTR``) is a
    hybrid cable, an assembly with ``power``. A kit row has ``name``,
    ``part_number``, ``items`` (part numbers, assembly slugs or join slugs, in order) or
    ``text`` (the channel as text, as ``cabling.chain`` reads it), and ``wavelengths_nm``
    (default 850 and 1300 nm for multimode, else 1310 and 1550 nm).

    A ``[[cable]]`` row is read as a SKU row: use it for DAC and AOC cables
    (``"QSFP28 → 4 × SFP28, dac-passive, 3 m"``). A ``[[transceiver]]`` row has the ``slug``
    of an ``optical.transceivers`` module or its generic ``part_number`` (``XCVR-QSFP28-
    100GBASE-LR4``). A ``[[passive]]`` row has the ``slug`` of a ``parts.joins`` part, and
    optionally its own ``part_number`` (default the slug in capitals) and ``name``. Any SKU,
    cable, transceiver or passive row may add your purchasing fields, ``vendor``,
    ``vendor_part``, ``price``, ``currency`` (default USD) and ``lead_time_days``, kept in
    ``vendors`` by part number.

    Rows that fail become ``problems``; the rest are kept, duplicates once.

    Parameters
    ----------
    text
        The catalog, as TOML or CSV text.
    format
        ``toml`` or ``csv``.
    catalog
        A catalog to add the rows to.

    Returns
    -------
    Catalog
        The catalog, with the rows that failed as its ``problems``.
    """
    head, tables = _rows(text, format)
    cat = catalog or Catalog()
    for k in ("title", "company", "revision", "date", "notice"):
        if k in head:
            setattr(cat, k, str(head[k]))
    seen = {a.part_number for a in cat.assemblies}
    for i, r in enumerate(tables["sku"], 1):
        sku = r.get("part_number") or r.get("name") or f"row {i}"
        try:
            asm = _assembly_of(r)
            vendor = _vendor(r)
        except (ValueError, KeyError) as e:
            msg = f"Missing field {e}." if type(e) is KeyError else str(e)
            cat.problems.append(Problem("sku", msg, (i, sku)))
            continue
        found = check(asm)
        cat.problems += [Problem("sku", p.message, (i, asm.part_number)) for p in found]
        if found:
            continue
        if asm.part_number not in seen:
            seen.add(asm.part_number)
            cat.assemblies.append(asm)
        if vendor:  # a repeated row may add purchasing fields to a SKU already listed
            cat.vendors[asm.part_number] = vendor
    for kind, make, into in (("transceiver", _transceiver, cat.transceivers),
                             ("passive", _passive, cat.passives)):  # fmt: skip
        have = {x.part_number for x in into}
        for i, r in enumerate(tables[kind], 1):
            try:
                item = make(r)
                vendor = _vendor(r)
            except ValueError as e:  # library errors are ValueErrors too
                ref = r.get("slug") or r.get("part_number") or f"{kind} {i}"
                cat.problems.append(Problem(kind, str(e), (i, ref)))
                continue
            if item.part_number not in have:
                have.add(item.part_number)
                into.append(item)  # type: ignore[arg-type]
            if vendor:
                cat.vendors[item.part_number] = vendor
    for i, r in enumerate(tables["kit"], 1):
        try:
            kit = _kit(r, cat)
        except (ValueError, KeyError) as e:
            msg = f"Missing field {e}." if type(e) is KeyError else str(e)
            cat.problems.append(Problem("kit", msg, (i, r.get("part_number", f"kit {i}"))))
            continue
        wrong = kit.channel.problems()
        cat.problems += [Problem("kit", p.message, (i, kit.part_number)) for p in wrong]
        if not wrong:
            cat.kits.append(kit)
    return cat


@keywords("catalog")
def channel(items: Iterable[str], name: str = "", *, catalog: Catalog | None = None) -> Channel:
    """A channel from its items in order, each a part number (from ``catalog`` first, else
    parsed and checked), a generic assembly slug or a join slug (``lc-adapter``). A hybrid
    cable goes in by its own part number; ``unit fiber, PART NUMBER`` is deprecated and
    reads as the part number.

    Parameters
    ----------
    items
        The items, in order.
    name
        The channel's name.
    catalog
        The catalog to look part numbers up in first.

    Returns
    -------
    Channel
        The channel.
    """
    known = {a.part_number: a for a in catalog.assemblies} if catalog else {}
    out: list = []
    for ref in items:
        if ref.lower().startswith("unit "):
            from .chain import _unit_ref  # warns that unit is deprecated

            ref = _unit_ref(ref)
        if ref in known:
            out.append(known[ref])
        elif ref in assemblies():
            out.append(assemblies()[ref])
        elif ref in joins():
            out.append(Part(ref))
        else:
            asm = from_part_number(ref)  # raises ValueError when it is none of these
            found = check(asm)
            if found:
                raise CatalogError(f"{ref}: {found[0].message}")
            out.append(asm)
    return Channel(tuple(out), name=name)


def _kit(r: dict, cat: Catalog) -> Kit:
    if not r.get("part_number"):
        raise CatalogError("A kit needs a part number.")
    waves = tuple(int(w) for w in r.get("wavelengths_nm", ()))
    if r.get("text"):
        from .chain import parse as parse_channel  # chain reads assemblies through here

        ch = replace(parse_channel(r["text"]), name=r["name"])
        return Kit(r["name"], r["part_number"], ch, waves)
    return Kit(r["name"], r["part_number"], channel(r["items"], r["name"], catalog=cat), waves)


# --- performance -------------------------------------------------------------------------------


def _family(cable_type: str) -> str:
    return "smf" if cable_type.startswith("smf") else "mmf"


@keywords("rl_grade")
def performance(asm: Assembly, grade: str = "", *, rl_grade: str = "") -> list[tuple[str, str]]:
    """Performance and identification rows for a spec sheet: insertion and return loss by
    connector grade (IEC 61753-1; by default C for single-mode, Cm for multimode, and return
    loss grade 1 for single-mode APC, 2 for single-mode PC and UPC, 2m for multimode),
    the cabled fiber attenuation it is budgeted with (TIA-568.3), the TIA-598 jacket and
    TIA-568 housing colors, and the cable's diameter and bend radius when ``cable`` names one.

    Parameters
    ----------
    asm
        The assembly.
    grade
        The insertion loss grade; by the fiber by default.
    rl_grade
        The return loss grade; by the fiber and polish by default.

    Returns
    -------
    list[tuple[str, str]]
        The rows.
    """
    out = []
    if asm.type.startswith(("smf", "mmf")):
        sm = asm.type.startswith("smf")
        g = components.grade(grade or ("C" if sm else "Cm"))
        out.append(
            (
                "Insertion loss, per mated pair",
                f"≤ {fmt(g.max_db, 'max_db')}, mean ≤ {fmt(g.mean_db, 'mean_db')} (grade "
                f"{g.grade})",
            )
        )
        for side, end in (("A", asm.a), *(("B", e) for e in dict.fromkeys(asm.ends("B")))):
            rg = rl_grade or ("2m" if not sm else "1" if end.polish == "apc" else "2")
            out.append(
                (
                    f"Return loss, end {side}",
                    f"≥ {components.return_loss_grade(rg).min_db:g} dB (grade {rg})",
                )
            )
        waves = (1310, 1550) if sm else (850, 1300)
        att = [media.cabling_attenuation_db_per_km(_family(asm.type), w) for w in waves]
        if att[0] == att[1]:
            text = f"{att[0]:g} dB/km at {waves[0]} and {waves[1]} nm"
        else:
            text = f"{att[0]:g} / {att[1]:g} dB/km at {waves[0]} / {waves[1]} nm"
        out.append(("Cable attenuation", text))
        j = jacket(asm.type)
        if j:
            out.append(("Jacket color", j[0]))
        tones = {tone_for(asm.type, e.polish) for e in (asm.a, *asm.ends("B"))}
        out.append(("Connector housing", " / ".join(HOUSING_COLORS[t] for t in sorted(tones))))
    if asm.cable in CABLE_TYPES:
        c = CABLE_TYPES[asm.cable]
        out.append(("Cable diameter", f"{c.od_mm:g} mm"))
        if c.min_bend_radius_mm:
            out.append(("Bend radius, under load", f"{c.min_bend_radius_mm:g} mm"))
    return out


# --- sheets ------------------------------------------------------------------------------------

PAGES = {"Letter": (279.4, 215.9), "A4": (297.0, 210.0)}  # landscape, mm
MARGIN = 10.0
TABLE_W = 92.0
BLOCK_H = 44.0
ROW = 5.6

_SHEET_STYLES = {
    "sheet-frame": Style(stroke=INK, width=0.5),
    "sheet-rule": Style(stroke=MUTED, width=0.2),
    "sheet-head": Style(fill="#eceae4", stroke=MUTED, width=0.2),
    "sheet-title": Style(color=INK),
    "sheet-text": Style(color=INK),
    "sheet-quiet": Style(color=MUTED),
}


def _page(title: str, page: str) -> tuple[Drawing, float, float]:
    w, h = PAGES[page]
    d = Drawing(view=(0, 0, w, h), units="mm", stroke=0.35, font=3.0, title=title,
                styles=dict(_SHEET_STYLES))  # fmt: skip
    d.add(Rect(MARGIN, MARGIN, w - 2 * MARGIN, h - 2 * MARGIN, style="sheet-frame"))
    return d, w, h


def _place(page: Drawing, d: Drawing, x: float, y: float, w: float, h: float) -> float:
    """Draw ``d`` fitted in the box, centered; returns its scale."""
    vx, vy, vw, vh = d.view
    k = min(w / vw, h / vh)
    ox, oy = x + (w - vw * k) / 2, y + (h - vh * k) / 2
    page.styles = {**d.styles, **page.styles}
    page.font = d.font  # dimension text is drawn inside the scaled group
    page.add(Group(tuple(d.items), translate(ox - vx * k, oy - vy * k) @ scale(k),
                   title=d.title))  # fmt: skip
    return k


def _table(page: Drawing, x: float, y: float, w: float, title: str,
           rows: list[tuple[str, str]]) -> float:  # fmt: skip
    """A two-column table under a heading; returns the y under it. A label too long for its
    column is drawn smaller, not cut; a table with no rows is not drawn."""
    if not rows:
        return y
    page.add(Rect(x, y, w, ROW + 1, style="sheet-head"))
    # Text is placed by its middle, so the middle of the box centers it.
    page.add(Text(x + 2, y + (ROW + 1) / 2, title, 3.0, anchor="start", style="sheet-title"))
    y += ROW + 1
    key_w = w * 0.42
    for k, v in rows:
        y += ROW
        size = min(2.5, 2.5 * (key_w - 3) / max(text_width(k, 2.5), 1.0))
        page.add(Text(x + 2, y - ROW / 2, k, size, anchor="start", style="sheet-quiet"))
        page.add(Text(x + key_w, y - ROW / 2, truncate(v, 2.5, w - key_w - 2), 2.5, anchor="start",
                      style="sheet-text"))  # fmt: skip
        page.add(Line(x, y, x + w, y, style="sheet-rule"))
    return y + 4


def _title_block(page: Drawing, w: float, h: float, cat: Catalog, title: str, pn: str,
                 sheet: str) -> None:  # fmt: skip
    """The title block, bottom right: company, title (two lines at most), part number, then
    revision, date and sheet."""
    bw = TABLE_W
    x, y = w - MARGIN - bw, h - MARGIN - BLOCK_H
    page.add(Rect(x, y, bw, BLOCK_H, style="sheet-frame"))
    page.add(Text(x + 2, y + 5, truncate(cat.company or cat.title, 2.8, bw - 4), 2.8,
                  anchor="start", style="sheet-quiet"))  # fmt: skip
    lines = wrap(title, 3.4, bw - 4)
    if len(lines) > 2:
        lines = [lines[0], truncate(" ".join(lines[1:]), 3.4, bw - 4)]
    for i, line in enumerate(lines):
        page.add(Text(x + 2, y + 10.5 + i * 4.4, line, 3.4, anchor="start", style="sheet-title"))
    page.add(Line(x, y + 19, x + bw, y + 19, style="sheet-rule"))
    page.add(Text(x + 2, y + 22.2, "Part number", 2.2, anchor="start", style="sheet-quiet"))
    page.add(Text(x + 2, y + 27, truncate(pn, 3.6, bw - 4), 3.6, anchor="start",
                  style="sheet-title"))  # fmt: skip
    page.add(Line(x, y + 31, x + bw, y + 31, style="sheet-rule"))
    cw = bw / 3
    for i, (k, v) in enumerate((("Revision", cat.revision), ("Date", cat.date or "—"),
                                ("Sheet", sheet))):  # fmt: skip
        cx = x + i * cw
        if i:
            page.add(Line(cx, y + 31, cx, y + BLOCK_H, style="sheet-rule"))
        page.add(Text(cx + 2, y + 34.2, k, 2.2, anchor="start", style="sheet-quiet"))
        page.add(Text(cx + 2, y + 39.6, truncate(v, 3.0, cw - 4), 3.0, anchor="start",
                      style="sheet-text"))  # fmt: skip
    foot = " ".join(filter(None, ["Not to scale. Generated with ictdesign.dev.", cat.notice]))
    page.add(Text(MARGIN + 2, h - MARGIN - 2, foot, 2.2, anchor="start", style="sheet-quiet"))


@keywords("sheet", "page", "grade", "rl_grade")
def spec_sheet(asm: Assembly, catalog: Catalog | None = None, *, sheet: str = "1 of 1",
               page: str = "Letter", grade: str = "", rl_grade: str = "") -> Drawing:  # fmt: skip
    """One landscape page for an assembly: its drawing on the left, its specification and
    performance (``spec``, ``performance``) on the right, and the title block. A hybrid
    cable (an assembly with ``power``) gets ``hybrid_rows``, a row per set of power
    conductors, and its fiber's performance.

    Parameters
    ----------
    asm
        The assembly.
    catalog
        The catalog, for the title block.
    sheet
        The sheet number, such as ``3 of 12``.
    page
        The paper size.
    grade
        The insertion loss grade, as ``performance`` takes it.
    rl_grade
        The return loss grade, as ``performance`` takes it.

    Returns
    -------
    Drawing
        The sheet.
    """
    cat = catalog or Catalog()
    if not isinstance(asm, Assembly):  # a cabling.hybrids.Hybrid, deprecated
        from ._hybrid import as_assembly

        asm = as_assembly(asm)
    if asm.power:
        return _hybrid_sheet(asm, cat, sheet, page, grade, rl_grade)
    d, w, h = _page(asm.part_number or asm.name, page)
    tx = w - MARGIN - TABLE_W
    _place(d, assembly_drawing(asm), MARGIN + 6, MARGIN + 6, tx - MARGIN - 12,
           h - 2 * MARGIN - 12)  # fmt: skip
    rows = [r for r in spec(asm) if r[0] not in ("Name", "Part number")]  # in the title block
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Specification", rows)
    y = _table(d, tx, y, TABLE_W, "Performance", performance(asm, grade, rl_grade=rl_grade))
    _purchasing(d, tx, y, cat, asm.part_number)
    _title_block(d, w, h, cat, asm.name, asm.part_number, sheet)
    return d


def _purchasing(page: Drawing, x: float, y: float, cat: Catalog, pn: str) -> float:
    """The purchasing table, when the catalog has your vendor fields for ``pn``."""
    v = cat.vendors.get(pn)
    return _table(page, x, y, TABLE_W, "Purchasing", v.rows()) if v and v.rows() else y


@keywords("sheet", "page")
def transceiver_sheet(t: Transceiver, catalog: Catalog | None = None, *, sheet: str = "1 of 1",
                      page: str = "Letter") -> Drawing:  # fmt: skip
    """One landscape page for a transceiver: its top, side and optical face views to scale
    (``optical.transceivers.transceiver_drawing``), its specification, your purchasing
    fields when the catalog has them, and the title block.

    Parameters
    ----------
    t
        The transceiver.
    catalog
        The catalog, for the title block and purchasing fields.
    sheet
        The sheet number, such as ``3 of 12``.
    page
        The paper size.

    Returns
    -------
    Drawing
        The sheet.
    """
    cat = catalog or Catalog()
    d, w, h = _page(t.part_number, page)
    tx = w - MARGIN - TABLE_W
    _place(d, cast(Drawing, transceiver_drawing(t)), MARGIN + 6, MARGIN + 6, tx - MARGIN - 12,
           h - 2 * MARGIN - 12)  # fmt: skip
    rows = [r for r in t.spec() if r[0] != "Part number"]
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Specification", rows)
    _purchasing(d, tx, y, cat, t.part_number)
    _title_block(d, w, h, cat, t.describe(), t.part_number, sheet)
    return d


def _face_name(conn: str, ports: int, positions: int, polish: str) -> str:
    if conn == "lc" and ports % 2 == 0:
        return f"{ports // 2} × LC duplex{polish}"
    return (
        f"{ports} × {CODES.get(conn, conn.upper())}{f'-{positions}' if positions else ''}{polish}"
    )


def _open_drawing(j: Join) -> Drawing:
    """A cassette or splitter with its cover off, and the faces at both of its ends."""
    from .polarity import Transition

    lc = j.b == "lc"
    fibers: tuple[int, ...] = ()
    if j.kind == "cassette" and j.transition:
        fibers = tuple(k + 1 for k in Transition(j.transition).lanes(j.b_ports))
        if j.a_positions == 8:  # an MPO-8 uses the outer four of twelve positions a side
            fibers = tuple(fiber_positions(8)[k - 1] for k in fibers)
    ys, y = [], 0.0
    for k in range(j.b_ports):
        ys.append(round(y, 3))
        y += 7.0 if lc and k % 2 == 0 else 11.0 if lc else 12.5
    a_ys = tuple((ys[0] + ys[-1]) / 2 + (k - (j.a_ports - 1) / 2) * 12.5 for k in range(j.a_ports))
    d = Drawing(view=(0, 0, 1, 1), units="mm", font=2.5, title=j.name,
                styles=dict(JOIN_STYLES))  # fmt: skip
    plate = join_face(j.slug, "b").items[0]
    top, bottom = ys[0] - j.height_mm / 2 - 3, ys[-1] + j.height_mm / 2 + 3
    # A part of many ports is tall drawn a row to each: smaller, with its faces beside it.
    beside = bottom - top > 1.6 * j.length_mm
    small = min(1.0, 260.0 / (bottom - top)) if beside else 1.0
    top, bottom, wide = top * small, bottom * small, j.length_mm * small
    d.add(Group((Use(join_open(j.slug, a_ys, tuple(ys), fibers=fibers)),), scale(small)))
    for n, at in enumerate(ys):
        words = f"{n + 1}" + (f" · fiber {fibers[n]}" if fibers else "")
        d.add(Text(wide + 4, at * small, words, 3.0, anchor="start", style="port-number"))
    polish = f"/{j.polish.upper()}" if j.polish else ""
    rear, front = ("Rear", "Front") if j.kind == "cassette" else ("Input", "Outputs")
    names = {"a": f"{rear}, {_face_name(j.a, j.a_ports, j.a_positions, polish)}",
             "b": f"{front}, {_face_name(j.b, j.b_ports, 0, polish)}"}  # fmt: skip
    d.add(Text(0, top - 5, "Cover off, a row to each port", 3.4, anchor="start",
               style="port-number"))  # fmt: skip
    x, y = (wide + 22.0, (top + bottom) / 2 - plate.h - 9.0) if beside else (0.0, bottom + 14.0)
    for side in ("b", "a"):
        d.add(Text(x, y - 4, names[side], 3.4, anchor="start", style="port-number"))
        d.add(Use(join_face(j.slug, side), translate(x + plate.w / 2, y + plate.h / 2)))
        y += plate.h + 14.0
    note = "Port places are assumed" + ("" if j.polish else "; adapters take their fiber's color")
    d.add(Text(x, y - 9, note, 2.8, anchor="start", style="port-number"))
    return d.fit(4)


def passive_drawing(j: Join) -> Drawing:
    """A passive part to scale. A cassette or splitter is drawn from the side with its cover
    off, one row per port, and then each end face on, with the opening of every port: LC in
    duplex pairs, SC, or MPO. Any other part is drawn from the side, its A face on the left.

    Parameters
    ----------
    j
        The part, from ``parts.joins``.

    Returns
    -------
    Drawing
        The drawing.
    """
    if j.kind in ("cassette", "splitter"):
        return _open_drawing(j)
    pitch = j.height_mm * 1.25

    def ys(n: int, of: int) -> tuple[float, ...]:
        top = (of - n) * pitch / 2
        return tuple(top + i * pitch for i in range(n))

    n = max(j.a_ports, j.b_ports)
    comp = join_side(j.slug, ys(j.a_ports, n), ys(j.b_ports, n))
    pad = j.height_mm / 2 + 6
    d = Drawing(view=(-pad, -pad, j.length_mm + 2 * pad, (n - 1) * pitch + 2 * pad), units="mm",
                font=2.5, title=j.name, styles=dict(JOIN_STYLES))  # fmt: skip
    d.add(Use(comp))
    return d


@keywords("sheet", "page")
def passive_sheet(p: Passive, catalog: Catalog | None = None, *, sheet: str = "1 of 1",
                  page: str = "Letter") -> Drawing:  # fmt: skip
    """One landscape page for a passive part: its side view, its specification and source,
    your purchasing fields when the catalog has them, and the title block.

    Parameters
    ----------
    p
        The passive part.
    catalog
        The catalog, for the title block and purchasing fields.
    sheet
        The sheet number, such as ``3 of 12``.
    page
        The paper size.

    Returns
    -------
    Drawing
        The sheet.
    """
    cat = catalog or Catalog()
    d, w, h = _page(p.part_number, page)
    tx = w - MARGIN - TABLE_W
    _place(d, passive_drawing(p.join), MARGIN + 6, MARGIN + 6, tx - MARGIN - 12,
           h - 2 * MARGIN - 12)  # fmt: skip
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Specification", p.spec())
    _purchasing(d, tx, y, cat, p.part_number)
    _title_block(d, w, h, cat, p.name, p.part_number, sheet)
    return d


def hybrid_rows(h: Assembly) -> list[tuple[str, str]]:
    """A hybrid cable's specification as a sheet lists it, short enough for its table: the cable
    type and length, the fiber's ends then its profile and polarity, each set of power
    conductors then its resistance per kilometer and, for an even count, out and back over
    the cable (``power.conductors``), and the label and color. The name and part number are
    in the title block, the whole line across the top of the drawing.

    Parameters
    ----------
    h
        The hybrid cable.

    Returns
    -------
    list[tuple[str, str]]
        The rows.

    Examples
    --------
    >>> from ictdesign.cabling.build import parse
    >>> h = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m")
    >>> for row in hybrid_rows(h):
    ...     print(*row, sep=": ")
    Cable types: smf-os2
    Length: 50 m
    Fiber: 2 × LC/UPC → 2 × LC/UPC
    Profile, polarity: trunk-2c1p, type B
    Power conductors: 2 × 16 AWG Cu
    Resistance: 13.17 Ω/km at 20 °C
    Out and back: 1.32 Ω over 50 m
    """
    from ..power.conductors import ConductorError, loop_ohm

    if not isinstance(h, Assembly):  # a cabling.hybrids.Hybrid, deprecated
        from ._hybrid import as_assembly

        h = as_assembly(h)
    out = [("Cable types", h.type), ("Length", f"{_num(h.length)} {h.length_unit}"),
           ("Fiber", f"{h.end_label('A')} → {h.end_label('B')}"),
           ("Profile, polarity", f"{h.profile.slug}, type {h.polarity}")]  # fmt: skip
    for c in h.power:
        out.append(("Power conductors", c.text))
        try:
            ohm = c.spec.ohm_per_km_20c
        except ConductorError:
            out.append(("Resistance", "not published for this size"))
            continue
        out.append(("Resistance", f"{ohm:.4g} Ω/km at 20 °C"))
        if c.count % 2 == 0:
            loop = loop_ohm(c.spec, h.length_m, sets=c.count // 2)
            out.append(("Out and back", f"{loop:.3g} Ω over {_num(h.length)} {h.length_unit}"))
    out += breakout_rows(h.breakouts)
    out += [(k, v) for k, v in (("Label", h.label), ("Color", h.color)) if v]
    return out


def _hybrid_sheet(h: Assembly, cat: Catalog, sheet: str, page: str, grade: str,
                  rl_grade: str) -> Drawing:  # fmt: skip
    d, w, h_mm = _page(h.part_number or h.name, page)
    tx = w - MARGIN - TABLE_W
    _place(d, assembly_drawing(h), MARGIN + 6, MARGIN + 6, tx - MARGIN - 12,
           h_mm - 2 * MARGIN - 12)  # fmt: skip
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Specification", hybrid_rows(h))
    fiber = replace(h.fiber, cable=h.cable)
    _table(d, tx, y, TABLE_W, "Performance, fiber", performance(fiber, grade, rl_grade=rl_grade))
    _title_block(d, w, h_mm, cat, h.name, h.part_number, sheet)
    return d


def kit_bom(kit: Kit) -> list[tuple[str, str]]:
    """The kit's parts and counts, as (part, quantity) rows.

    Parameters
    ----------
    kit
        The kit.

    Returns
    -------
    list[tuple[str, str]]
        The rows.
    """
    counts: Counter = Counter()
    for it in kit.channel.items:
        if isinstance(it, Assembly):
            counts[it.part_number or it.name] += 1
        elif isinstance(it, Part):
            counts[it.join.name] += 1
    return [(k, f"× {n}") for k, n in counts.items()]


@keywords("sheet", "page")
def kit_sheet(kit: Kit, catalog: Catalog | None = None, *, sheet: str = "1 of 1",
              page: str = "Letter") -> Drawing:  # fmt: skip
    """One landscape page for a channel kit: the channel drawing, its parts, its length and
    its loss budget at each wavelength (TIA-568.3 maxima), and the title block.

    Parameters
    ----------
    kit
        The kit.
    catalog
        The catalog, for the title block and part numbers.
    sheet
        The sheet number, such as ``3 of 12``.
    page
        The paper size.

    Returns
    -------
    Drawing
        The sheet.
    """
    cat = catalog or Catalog()
    ch = kit.channel
    d, w, h = _page(kit.part_number, page)
    tx = w - MARGIN - TABLE_W
    # Cords drawn short and long runs coiled early, so the channel fills the width.
    drawing = channel_drawing(ch, coil_over_m=1.0, title=kit.name)
    _place(d, drawing, MARGIN + 6, MARGIN + 6, tx - MARGIN - 12, h - 2 * MARGIN - 12)
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Parts", kit_bom(kit))
    y = _table(d, tx, y, TABLE_W, "Channel", [("Length", f"{ch.length_m:g} m")])
    for nm in kit.wavelengths_nm:
        rows = [(r.what, fmt(r.db, "loss_db")) for r in ch.loss(nm)]
        rows.append(("Total, at most", fmt(ch.total_loss(nm), "loss_db")))
        y = _table(d, tx, y, TABLE_W, f"Loss at {nm} nm (TIA-568.3 maxima)", rows)
    _title_block(d, w, h, cat, kit.name, kit.part_number, sheet)
    return d


def sheets(cat: Catalog, page: str = "Letter", *, before: int = 0) -> list[Drawing]:
    """A sheet for every assembly (hybrid, DAC and AOC cables among them), then every
    transceiver, every passive part and every kit, numbered through the catalog.

    Parameters
    ----------
    cat
        The catalog.
    page
        The paper size.
    before
        How many sheets of a larger set come before these: the numbers count them.

    Returns
    -------
    list[Drawing]
        The sheets, in order.
    """
    jobs: list = [(spec_sheet, a) for a in cat.assemblies]
    jobs += [(transceiver_sheet, t) for t in cat.transceivers]
    jobs += [(passive_sheet, p) for p in cat.passives]
    jobs += [(kit_sheet, k) for k in cat.kits]
    n = before + len(jobs)
    return [
        make(x, cat, sheet=f"{i} of {n}", page=page) for i, (make, x) in enumerate(jobs, before + 1)
    ]


INDEX_HEADER = ("Part number", "Description", "Cable type", "Profile", "End A", "End B",
                "Length", "Polarity")  # fmt: skip
VENDOR_HEADER = ("Vendor", "Vendor part number", "Unit price", "Lead time")


def header(cat: Catalog) -> tuple[str, ...]:
    """The index's header: ``INDEX_HEADER``, then ``VENDOR_HEADER`` when the catalog has
    purchasing fields.

    Parameters
    ----------
    cat
        The catalog.

    Returns
    -------
    tuple[str, ...]
        The column names.
    """
    return INDEX_HEADER + VENDOR_HEADER if cat.vendors else INDEX_HEADER


def index(cat: Catalog) -> list[tuple]:
    """A row per assembly, transceiver, passive part and kit (see ``header``). A hybrid
    cable's power conductors follow its cable type, joined by `` + ``. A transceiver gives
    ``transceiver`` as its cable type, its form factor as its profile, its optical connector
    as end A and its longest reach as its length; a passive part gives ``passive``, its kind
    and its two sides. Your purchasing fields follow when the catalog has any.

    Parameters
    ----------
    cat
        The catalog.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out: list[tuple] = [(a.part_number, a.name,
                         " + ".join([a.type, *(c.text for c in a.power)]), a.profile.slug,
                         a.end_label("A"), a.end_label("B"), f"{_num(a.length)} {a.length_unit}",
                         "" if a.modules else a.polarity)
                        for a in cat.assemblies]  # fmt: skip
    for t in cat.transceivers:
        conn = f"{t.connectors} × {t.connector.upper()}"
        conn += f"-{t.fibers_per_connector}" if t.connector == "mpo" else ""
        reach = max(t.reaches_m.values(), default=0)
        far = f"{reach / 1000:g} km" if reach >= 1000 else f"{reach:g} m"
        out.append((t.part_number, t.describe(), "transceiver", t.form_factor,
                    f"{conn}/{t.polish.upper()}", "", far, ""))  # fmt: skip
    for p in cat.passives:
        sides = dict(p.spec())
        out.append((p.part_number, p.name, "passive", p.join.kind, sides["Side A"],
                    sides["Side B"], f"{p.join.length_mm:g} mm", p.join.keying))  # fmt: skip
    out += [(k.part_number, k.name, "kit", "", "", "", f"{k.channel.length_m:g} m", "")
            for k in cat.kits]  # fmt: skip
    if cat.vendors:
        out = [(*r, *(cat.vendors[r[0]].columns() if r[0] in cat.vendors else ("",) * 4))
               for r in out]  # fmt: skip
    return out


def index_csv(cat: Catalog) -> str:
    """The catalog's index as CSV text: a header row (``header``), then a row for each SKU
    (``index``).

    Parameters
    ----------
    cat
        The catalog.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header(cat))
    w.writerows(index(cat))
    return buf.getvalue()


def index_html(cat: Catalog, sheet_path: str = "sheets/{}.svg") -> str:
    """A self-contained HTML page listing the catalog, each part number linking to its
    sheet.

    Parameters
    ----------
    cat
        The catalog.
    sheet_path
        Each sheet's path, ``{}`` the part number.

    Returns
    -------
    str
        The HTML text.
    """
    e = html.escape
    head = "".join(f"<th>{e(h)}</th>" for h in header(cat))
    body = "\n".join(
        "<tr>" + f'<td><a href="{e(sheet_path.format(r[0]))}">{e(r[0])}</a></td>'
        + "".join(f"<td>{e(str(v))}</td>" for v in r[1:]) + "</tr>"
        for r in index(cat)
    )  # fmt: skip
    meta = " · ".join(e(v) for v in (cat.company, f"Revision {cat.revision}", cat.date) if v)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{e(cat.title)}</title>
<style>body{{font:14px/1.4 system-ui,sans-serif;margin:2rem;color:#1d1c1a}}
table{{border-collapse:collapse}}th,td{{padding:.3rem .7rem;border-bottom:1px solid #d6d5cf;
text-align:left}}th{{background:#eceae4}}</style></head>
<body><h1>{e(cat.title)}</h1><p>{meta}</p>
<table><thead><tr>{head}</tr></thead><tbody>
{body}
</tbody></table></body></html>
"""


@keywords("page", "pdf")
def write(cat: Catalog, folder: str | Path, *, page: str = "Letter",
          pdf: bool | None = None) -> list[Path]:  # fmt: skip
    """Write the catalog to ``folder``: ``index.csv``, ``index.html``, ``sheets/<part
    number>.svg`` and ``catalog.pdf`` (with reportlab; ``pdf=None`` writes it when reportlab
    is installed). Returns the files written.

    Parameters
    ----------
    cat
        The catalog.
    folder
        The folder to write to.
    page
        The paper size.
    pdf
        Whether to write the PDF; None to write it when reportlab is installed.

    Returns
    -------
    list[Path]
        The files written.
    """
    folder = Path(folder)
    (folder / "sheets").mkdir(parents=True, exist_ok=True)
    out = []
    for path, text in (("index.csv", index_csv(cat)), ("index.html", index_html(cat))):
        (folder / path).write_text(text, encoding="utf-8")
        out.append(folder / path)
    pages = sheets(cat, page)
    for d in pages:
        p = folder / "sheets" / f"{d.title}.svg"
        p.write_bytes(svg_file(d))
        out.append(p)
    if pdf is None:
        try:
            import reportlab  # noqa: F401

            pdf = True
        except ImportError:  # pragma: no cover - depends on the environment
            pdf = False
    if pdf:
        from ..draw.pdf import pdf_pages

        p = folder / "catalog.pdf"
        p.write_bytes(pdf_pages(pages, title=cat.title, subject=cat.notice))
        out.append(p)
    return out


STANDARD_CABLES = (
    "QSFP28 → 4 × SFP28, dac-passive, 3 m, legs 0.5 m",
    "QSFP28 → QSFP28, dac-passive, 2 m",
    "QSFP-DD → QSFP-DD, aoc, 10 m",
    "OSFP → 2 × QSFP112, dac-active, 2 m, legs 0.3 m",
    "SFPP → SFPP, dac-passive, 1 m",
)  # the DAC and AOC lines standards_catalog adds


@keywords("title")
def standards_catalog(*, title: str = "Sample parts catalog") -> Catalog:
    """A sample catalog built only from the library's standards data, with no vendor fields:
    every transceiver in ``data/transceivers.toml``, the DAC and AOC cables of
    ``STANDARD_CABLES``, and every fiber adapter, cassette and splitter in ``data/joins.toml``.
    Read your own rows into it (``read(text, catalog=standards_catalog())``) to add SKUs and
    purchasing fields.

    Parameters
    ----------
    title
        The catalog's title.

    Returns
    -------
    Catalog
        The catalog.
    """
    from .build import parse  # build reads part numbers from here

    cat = Catalog(title=title)
    cat.assemblies = [parse(line) for line in STANDARD_CABLES]
    cat.transceivers = list(transceivers().values())
    fiber = ("adapter", "cassette", "splitter")
    cat.passives = [Passive(j, j.slug.upper(), j.name) for j in joins().values()
                    if j.kind in fiber and j.a != "8p8c"]  # fmt: skip
    return cat


__all__ = ["CatalogError",
    "CODES", "HOUSING_COLORS", "INDEX_HEADER", "PAGES", "STANDARD_CABLES", "VENDOR_FIELDS",
    "VENDOR_HEADER", "Catalog", "Kit", "Passive", "Problem", "Vendor", "header", "passive_drawing",
    "passive_sheet", "standards_catalog", "transceiver_sheet",
    "breakout_code", "channel", "check", "from_part_number", "hybrid_rows", "index",
    "index_csv", "index_html", "kit_bom", "kit_sheet", "media_code", "part_number",
    "performance", "read", "sheets", "spec_sheet", "write",
]  # fmt: skip
