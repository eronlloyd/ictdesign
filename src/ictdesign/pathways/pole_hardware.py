"""Pole attachment hardware: the bolts, washers, nuts, clamps, eyes, hooks and grips that
hold strand, guys and drops on a pole, as parts and as the assemblies a crew builds (#670).

Each piece is a ``HardwarePart`` from ``data/pole_hardware.toml``: through bolts (machine
bolts, thimble eye bolts and J-bolts) in their stock lengths, square curved and round washers,
square nuts and locknuts, the 3-bolt strand clamp, guy grips for each strand size, the drive
hook and the drop wire clamp. ``part_drawing`` draws each one from the side, to scale, and
``parts_drawing`` lays them all out as a catalog page.

A ``PoleAssembly`` is one attachment as it goes on the pole: the bolt or hook (``head``), the
parts between its head and the pole (``behind``), the parts run onto its threads on the far
side (``front``) and what hangs from its eye, hook or clamp (``hung``). The named assemblies
build the usual ones for a pole of a given diameter and pick the shortest stock bolt that
leaves the nut and locknut full thread:

>>> a = strand_suspension(pole_diameter_mm=305)
>>> print(*describe(a).split(" + "), sep="\\n+ ")
5/8 in × 16 in machine bolt
+ square curved washer
+ pole
+ 3-bolt strand clamp
+ square nut
+ locknut, pole 305 mm, strand 6M
>>> check(a)
[]

The same assembly reads from that line of text, parts joined by ``+`` in the order they go on,
``pole`` where the bolt passes through it, then options: ``pole`` (its diameter at the
attachment, ``305 mm`` or ``12 in``) and ``strand`` (the strand a clamp or grip holds). A
named assembly's slug works as well (``guy-attachment, strand 16M, pole 12 in``). ``check``
says what is wrong: a bolt too short for the pole, a nut bearing on the wood with no washer, a
washer or nut for another thread, a clamp or grip for another strand, an eye weaker than the
strand it holds:

>>> b = parse("5/8 in × 12 in machine bolt + pole + 3-bolt strand clamp + square nut, pole 305 mm")
>>> [(p.severity, p.kind) for p in check(b)]
[('error', 'length'), ('error', 'washer'), ('warning', 'nut')]
>>> print(check(b)[0].message)
5/8 in × 12 in machine bolt is too short for a 305 mm pole, which needs 370 mm: use 16 in.

``assembly_drawing`` draws an assembly in plan, cut through the pole at the bolt, each part
numbered with its parts list beside it. ``attachments(site)`` gives each pole of a site the
hardware its spans and guys need: a strand clamp where the strand passes the pole, a dead-end
where a span ends there, a guy attachment for each guy. Its parts are counted in the site's
bill of materials (``spaces.site_bom``). Sizes and ratings are generic, typical of makers'
catalogs: check them against the products and the owner's standards a project uses.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import data
from .._frozen import read_only
from ..draw import INK, MUTED, Arc, Circle, Dim, Drawing, Line, Polygon, Polyline, Rect, Text
from ..errors import ICTDesignError
from ..lines import LineError, fields, suggest
from ..precision import EPS, at_least
from ..problems import Problem as BaseProblem
from ..units import UnitError, length_mm, read_length

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..parts.assembly import AssemblyType, Level
    from ..spaces.site import Site


__all__ = [
    "IN_MM",
    "BOLT_KINDS",
    "HardwareError",
    "HardwarePart",
    "parts",
    "part",
    "bolt",
    "bolt_lengths_in",
    "PoleAssembly",
    "Problem",
    "check",
    "strand_suspension",
    "strand_dead_end",
    "guy_attachment",
    "j_bolt_support",
    "drop_hook",
    "guy_hook_attachment",
    "extension_arm",
    "standoff",
    "ASSEMBLIES",
    "named",
    "parse",
    "diagnose",
    "describe",
    "bom",
    "part_drawing",
    "parts_drawing",
    "assembly_drawing",
    "PoleHardware",
    "attachments",
    "DEFAULT_POLE_DIAMETER_MM",
]

IN_MM = 25.4
BOLT_KINDS = (
    "machine-bolt",
    "thimble-eye-bolt",
    "angle-thimble-eye-bolt",
    "double-arming-bolt",
    "j-bolt",
)
_EYE_KINDS = ("thimble-eye-bolt", "angle-thimble-eye-bolt")
_NUT_KINDS = ("nut", "eye-nut")
_ARM_KINDS = ("standoff-bracket", "extension-arm")
DEFAULT_POLE_DIAMETER_MM = 305.0  # about 12 in: typical of a class 4 or 5 wood pole up high
_PROJECTION_MM = 12.7  # thread left past the locknut, at least
_LONG_PROJECTION_MM = 76.2  # more than this past the locknut is a bolt longer than it needs be
_HUNG_KINDS = ("guy-grip", "drop-clamp", "lag-screw", "lashing-wire-clamp")
_SEPARATOR = "pole"


class HardwareError(ICTDesignError):
    """A part, assembly or line of hardware the library can't use."""


def _inches(v_in: float) -> str:
    """``0.625`` as ``5/8``, ``14.0`` as ``14``, ``2.25`` as ``2-1/4``."""
    f = Fraction(v_in).limit_denominator(16)
    whole, rest = divmod(f, 1)
    if not rest:
        return f"{whole}"
    return f"{rest.numerator}/{rest.denominator}" if not whole else f"{whole}-{rest}"


def _slug_in(v_in: float) -> str:
    return _inches(v_in).replace("/", "-")


@dataclass(frozen=True, slots=True)
class HardwarePart:
    """One piece of pole line hardware: its ``slug``, ``label`` and ``kind``, its ``level``
    in a bill of materials (``hardware`` is counted only; an ``accessory`` is drawn in detail),
    the thread it is or fits (``diameter_mm``; None for a grip), its size as drawn (across,
    thick and long, mm), its rated strength (``rated_n``; None: not rated here), the strand
    sizes it takes (a clamp or grip) and its ``source``. A bolt also has the length of its
    thread and the size of its head or eye."""

    slug: str
    label: str
    kind: str
    level: Level
    diameter_mm: float | None
    width_mm: float
    thickness_mm: float
    length_mm: float | None = None
    rated_n: float | None = None
    strands: tuple[str, ...] = ()
    thread_mm: float = 0.0
    source: str = ""

    @property
    def is_bolt(self) -> bool:
        """Whether it goes through the pole."""
        return self.kind in BOLT_KINDS

    @property
    def name(self) -> str:
        """The name a line of text and a parts list use: ``5/8 in × 14 in machine bolt``."""
        if self.is_bolt and self.diameter_mm and self.length_mm:
            return (
                f"{_inches(self.diameter_mm / IN_MM)} in × {_inches(self.length_mm / IN_MM)} "
                f"in {self.label}"
            )
        return self.label

    @property
    def described(self) -> str:
        """The name with the thread it fits, for a parts list: ``square nut, 5/8 in``."""
        if not self.is_bolt and self.diameter_mm:
            return f"{self.label}, {_inches(self.diameter_mm / IN_MM)} in"
        return self.name


def _n(lbf: float | None) -> float | None:
    return None if lbf is None else round(lbf * 4.4482216152605, 1)


@cache
@read_only
def parts() -> dict[str, HardwarePart]:
    """Every part of ``data/pole_hardware.toml``, by slug: each bolt in each stock length,
    then the other parts.

    >>> p = parts()["machine-bolt-5-8in-x-14in"]
    >>> p.name, p.length_mm, p.rated_n
    ('5/8 in × 14 in machine bolt', 355.6, 55157.9)
    """
    out: dict[str, HardwarePart] = {}
    for r in data.rows("pole_hardware", "bolt"):
        d = r["diameter_in"]
        for length in r["lengths_in"]:
            slug = f"{r['kind']}-{_slug_in(d)}in-x-{_slug_in(length)}in"
            out[slug] = HardwarePart(
                slug,
                r["label"],
                r["kind"],
                "hardware",
                round(d * IN_MM, 3),
                round(r["head_in"] * IN_MM, 3),
                round(r["head_thickness_in"] * IN_MM, 3),
                round(length * IN_MM, 3),
                _n(r["rated_lbf"]),
                (),
                round(r["thread_in"] * IN_MM, 3),
                r["source"],
            )
    for r in data.rows("pole_hardware", "part"):
        fits = r.get("fits_in")
        length = r.get("length_in")
        out[r["slug"]] = HardwarePart(
            r["slug"],
            r["label"],
            r["kind"],
            r["level"],
            None if fits is None else round(fits * IN_MM, 3),
            round(r["width_in"] * IN_MM, 3),
            round(r["thickness_in"] * IN_MM, 3),
            None if length is None else round(length * IN_MM, 3),
            _n(r.get("rated_lbf")),
            tuple(r.get("strands", ())),
            0.0,
            r["source"],
        )
    return out


def part(slug: str) -> HardwarePart:
    """The part of a slug.

    Parameters
    ----------
    slug
        A key of ``parts()``.

    Returns
    -------
    HardwarePart
        The part.

    Raises
    ------
    HardwareError
        No part has that slug.
    """
    try:
        return parts()[slug]
    except KeyError:
        raise HardwareError(f"No pole hardware part {slug!r}.{_hint(slug, parts())}") from None


def _hint(word: str, choices) -> str:
    s = suggest(word, choices)
    return f" {s}" if s else ""


def bolt_lengths_in(kind: str, diameter_in: float) -> tuple[float, ...]:
    """The stock lengths a bolt comes in, in inches.

    >>> bolt_lengths_in("thimble-eye-bolt", 0.75)
    (10.0, 12.0, 14.0, 16.0, 18.0, 20.0)
    """
    d = round(diameter_in * IN_MM, 3)
    out = sorted(
        p.length_mm / IN_MM
        for p in parts().values()
        if p.kind == kind and p.diameter_mm == d and p.length_mm
    )
    if not out:
        raise HardwareError(f"No {kind} {_inches(diameter_in)} in in data/pole_hardware.toml.")
    return tuple(round(v, 3) for v in out)


def bolt(kind: str, diameter_in: float, length_in: float) -> HardwarePart:
    """A bolt by its kind, thread and length.

    >>> bolt("machine-bolt", 0.625, 14).slug
    'machine-bolt-5-8in-x-14in'
    """
    if kind not in BOLT_KINDS:
        raise HardwareError(f"A bolt is one of {', '.join(BOLT_KINDS)}, not {kind!r}.")
    slug = f"{kind}-{_slug_in(diameter_in)}in-x-{_slug_in(length_in)}in"
    if slug not in parts():
        lengths = ", ".join(f"{v:g}" for v in bolt_lengths_in(kind, diameter_in))
        raise HardwareError(
            f"A {_inches(diameter_in)} in {kind.replace('-', ' ')} comes {lengths} "
            f"in long, not {length_in:g} in."
        )
    return parts()[slug]


def _fitting(kind: str, diameter_mm: float | None, label: str = "") -> HardwarePart:
    for p in parts().values():
        if p.kind == kind and p.diameter_mm == diameter_mm and (not label or p.label == label):
            return p
    size = "" if diameter_mm is None else f" for {_inches(diameter_mm / IN_MM)} in"
    raise HardwareError(f"No {label or kind}{size} in data/pole_hardware.toml.")


def _grip(strand: str) -> HardwarePart:
    for p in parts().values():
        if p.kind == "guy-grip" and strand in p.strands:
            return p
    raise HardwareError(f"No guy grip for strand {strand!r} in data/pole_hardware.toml.")


@dataclass(frozen=True, slots=True)
class PoleAssembly:
    """One attachment as it goes on a pole: its ``head`` (a through bolt, or a hook screwed into
    the pole), the parts between its head and the pole (``behind``, in order from the head),
    the parts run onto its threads past the pole (``front``, in order outward), what hangs from
    its eye, hook or clamp (``hung``), the pole's diameter where it goes through
    (``pole_diameter_mm``), the strand a clamp or grip holds (``strand``; empty: none) and a
    ``name``."""

    head: HardwarePart
    behind: tuple[HardwarePart, ...] = ()
    front: tuple[HardwarePart, ...] = ()
    hung: tuple[HardwarePart, ...] = ()
    pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
    strand: str = ""
    name: str = ""

    def __post_init__(self):
        if self.pole_diameter_mm <= 0:
            raise HardwareError("A pole's diameter must be more than 0 mm.")
        if not self.head.is_bolt and (self.behind or self.front):
            raise HardwareError(
                f"A {self.head.label} screws into the pole: nothing goes on its threads."
            )

    @property
    def stack(self) -> tuple[HardwarePart, ...]:
        """Every part on the bolt, from its head out: ``behind``, then ``front``."""
        return self.behind + self.front

    @property
    def grip_mm(self) -> float:
        """What the bolt passes through: the pole and every washer and clamp on it, mm."""
        return round(
            self.pole_diameter_mm
            + sum(
                p.thickness_mm
                for p in self.stack
                if p.kind in ("washer", "strand-clamp", "guy-hook", *_ARM_KINDS)
            ),
            3,
        )

    @property
    def needs_mm(self) -> float:
        """The shortest bolt that goes through and leaves its nuts full thread: the grip, the
        nuts and locknuts, and half an inch past them, mm."""
        nuts = sum(p.thickness_mm for p in self.stack if p.kind in (*_NUT_KINDS, "locknut"))
        return round(self.grip_mm + nuts + _PROJECTION_MM, 3)

    def items(self) -> list[tuple[int, HardwarePart]]:
        """Each part with how many, in the order they go on: head, stack, then what hangs."""
        out: list[tuple[int, HardwarePart]] = []
        for p in (self.head, *self.stack, *self.hung):
            if out and out[-1][1] == p:
                out[-1] = (out[-1][0] + 1, p)
            elif any(q == p for _, q in out):
                k = next(i for i, (_, q) in enumerate(out) if q == p)
                out[k] = (out[k][0] + 1, p)
            else:
                out.append((1, p))
        return out

    def assembly_type(self) -> AssemblyType:
        """The assembly as a ``parts.assembly.AssemblyType``, for a bill of materials."""
        from ..parts.assembly import AssemblyType, PartType
        from ..parts.assembly import Line as PartLine

        lines = tuple(
            PartLine(
                PartType(
                    f"generic:{p.slug}",
                    p.described,
                    p.kind,
                    p.level,
                    source=p.source,
                ),
                n,
            )
            for n, p in self.items()
        )
        slug = re.sub(r"[^a-z0-9]+", "-", (self.name or self.head.slug).lower()).strip("-")
        return AssemblyType(
            f"generic:pole-hardware-{slug}",
            self.name or self.head.name,
            "pole-hardware",
            lines,
            level="accessory",
        )


class Problem(BaseProblem):
    """Something wrong with a pole attachment: its ``kind`` (``length``, ``washer``,
    ``thread``, ``nut``, ``strand``, ``strength``), a ``message`` and what it concerns."""


def _bearing(a: PoleAssembly) -> list[tuple[HardwarePart, str]]:
    """The parts that bear on the wood: the last behind (or the head), the first in front."""
    out = [(a.behind[-1] if a.behind else a.head, "behind")]
    if a.front:
        out.append((a.front[0], "front"))
    return out


def _strand_breaking_n(slug: str) -> float:
    from .aerial import strand

    return strand(slug).breaking_n


def check(a: PoleAssembly) -> list[Problem]:
    """What is wrong with an attachment: a through bolt too short for the pole (or much longer
    than it needs), a bolt head or nut bearing on the wood with no washer, a washer or nut for
    another thread, no nut on a through bolt or no locknut over it, a clamp or grip for another
    strand, and an eye or hook rated below the breaking strength of the strand it holds.

    Parameters
    ----------
    a
        The attachment.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    h = a.head
    h_in = (h.diameter_mm or 0.0) / IN_MM
    if h.is_bolt:
        if h.length_mm is not None and not at_least(h.length_mm, a.needs_mm):
            fits = [v for v in bolt_lengths_in(h.kind, h_in) if v * IN_MM >= a.needs_mm]
            use = f"use {fits[0]:g} in" if fits else "no stock length is long enough"
            out.append(
                Problem(
                    "length",
                    f"{h.name} is too short for a {a.pole_diameter_mm:g} mm pole, which "
                    f"needs {a.needs_mm:.0f} mm: {use}.",
                    (h.slug,),
                    source=h.source,
                )
            )
        elif h.length_mm is not None and h.length_mm - a.needs_mm > _LONG_PROJECTION_MM:
            out.append(
                Problem(
                    "length",
                    f"{h.name} runs {h.length_mm - a.needs_mm + _PROJECTION_MM:.0f}"
                    " mm past its locknut. Use a shorter bolt or cut it.",
                    (h.slug,),
                    severity="warning",
                )
            )
        for p, _side in _bearing(a):
            if p.kind in (*_NUT_KINDS, "locknut") or (p is h and h.kind == "machine-bolt"):
                what = "head" if p is h else p.label
                out.append(
                    Problem(
                        "washer",
                        f"The {h.label}'s {what} bears on the pole with no "
                        "washer under it. Add a square curved washer."
                        if p is h
                        else f"The {p.label} bears on the pole with no washer under it. "
                        "Add a square curved washer.",
                        (p.slug,),
                    )
                )
        for p in a.stack:
            if p.diameter_mm is not None and p.diameter_mm != h.diameter_mm:
                out.append(
                    Problem(
                        "thread",
                        f"The {p.described} does not fit a {_inches(h_in)} in bolt.",
                        (p.slug,),
                    )
                )
        nuts = [p for p in a.stack if p.kind in _NUT_KINDS]
        if h.kind == "double-arming-bolt" and not any(p.kind in _NUT_KINDS for p in a.behind):
            out.append(
                Problem(
                    "nut",
                    "A double-arming bolt takes a nut at each end. Add a square "
                    "nut and a locknut behind the pole too.",
                    (h.slug,),
                )
            )
        if not nuts:
            out.append(
                Problem(
                    "nut", f"The {h.label} has no nut. Add a square nut and a locknut.", (h.slug,)
                )
            )
        elif not any(p.kind == "locknut" for p in a.stack) and nuts[-1].kind == "nut":
            out.append(
                Problem(
                    "nut",
                    f"The {nuts[-1].label} has no locknut over it. Add a locknut.",
                    (nuts[-1].slug,),
                    severity="warning",
                )
            )
    held = [p for p in (*a.stack, *a.hung) if p.strands]
    for p in held:
        if a.strand and a.strand not in p.strands:
            out.append(
                Problem(
                    "strand",
                    f"The {p.label} takes {', '.join(s.upper() for s in p.strands)} "
                    f"strand, not {a.strand.upper()}.",
                    (p.slug,),
                    source=p.source,
                )
            )
    grip = next((p for p in a.hung if p.kind == "guy-grip"), None)
    holder = next((p for p in a.stack if p.kind in ("guy-hook", "eye-nut")), None) or h
    if grip is not None and holder.rated_n is not None:
        st = a.strand or grip.strands[0]
        need = _strand_breaking_n(st)
        if not at_least(holder.rated_n, need):
            out.append(
                Problem(
                    "strength",
                    f"The {holder.name} is rated {holder.rated_n / 1000:.1f} kN, "
                    f"less than {st.upper()} strand's {need / 1000:.1f} kN breaking "
                    "strength. Use a 3/4 in eye bolt, or two.",
                    (holder.slug,),
                    source=holder.source,
                )
            )
    return out


def _shortest(kind: str, diameter_in: float, a: PoleAssembly) -> HardwarePart:
    for length in bolt_lengths_in(kind, diameter_in):
        if at_least(length * IN_MM, a.needs_mm):
            return bolt(kind, diameter_in, length)
    return bolt(kind, diameter_in, bolt_lengths_in(kind, diameter_in)[-1])


def _sized(
    kind: str,
    diameter_in: float,
    name: str,
    pole_diameter_mm: float,
    behind: tuple,
    front: tuple,
    hung: tuple = (),
    strand: str = "",
) -> PoleAssembly:
    first = bolt(kind, diameter_in, bolt_lengths_in(kind, diameter_in)[0])
    a = PoleAssembly(first, behind, front, hung, pole_diameter_mm, strand, name)
    return PoleAssembly(
        _shortest(kind, diameter_in, a), behind, front, hung, pole_diameter_mm, strand, name
    )


def _nuts(d_mm: float) -> tuple[HardwarePart, HardwarePart]:
    return _fitting("nut", d_mm), _fitting("locknut", d_mm)


def strand_suspension(
    *, pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM, strand: str = "6m"
) -> PoleAssembly:
    """Strand passing a pole in a 3-bolt strand clamp on a 5/8 in machine bolt, with a square
    curved washer under the head, the square nut and its locknut.

    Parameters
    ----------
    pole_diameter_mm
        The pole's diameter at the attachment.
    strand
        The strand the clamp holds.

    Returns
    -------
    PoleAssembly
        The attachment, on the shortest stock bolt that fits.
    """
    d = 0.625 * IN_MM
    return _sized(
        "machine-bolt",
        0.625,
        "Strand suspension",
        pole_diameter_mm,
        (_fitting("washer", d, "square curved washer"),),
        (part("strand-clamp-3-bolt"), *_nuts(d)),
        strand=strand,
    )


def _eye(name: str, strand: str, pole_diameter_mm: float) -> PoleAssembly:
    d_in = 0.625
    eye = bolt("thimble-eye-bolt", 0.625, bolt_lengths_in("thimble-eye-bolt", 0.625)[0])
    if (eye.rated_n or 0.0) < _strand_breaking_n(strand):
        d_in = 0.75
    d = round(d_in * IN_MM, 3)
    return _sized(
        "thimble-eye-bolt",
        d_in,
        name,
        pole_diameter_mm,
        (),
        (_fitting("washer", d, "square curved washer"), *_nuts(d)),
        (_grip(strand),),
        strand,
    )


def strand_dead_end(
    *, strand: str = "6m", pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
) -> PoleAssembly:
    """Strand ending at a pole: a guy grip round the thimble of a thimble eye bolt through the
    pole (3/4 in when 5/8 in is rated below the strand), with a square curved washer, square
    nut and locknut on the far side.

    Parameters
    ----------
    strand
        The strand that ends here (``data/strand.toml``).
    pole_diameter_mm
        The pole's diameter at the attachment.

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    return _eye("Strand dead-end", strand, pole_diameter_mm)


def guy_attachment(
    *, strand: str = "6m", pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
) -> PoleAssembly:
    """A down guy at the pole: its guy grip round a thimble eye bolt, as ``strand_dead_end``
    builds it, for the guy's strand.

    Parameters
    ----------
    strand
        The guy's strand.
    pole_diameter_mm
        The pole's diameter at the guy.

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    return _eye("Guy attachment", strand, pole_diameter_mm)


def j_bolt_support(*, pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM) -> PoleAssembly:
    """Strand resting in a 5/8 in J-bolt through the pole (light, short spans), with a square
    curved washer, square nut and locknut on the far side.

    Parameters
    ----------
    pole_diameter_mm
        The pole's diameter at the attachment.

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    d = 0.625 * IN_MM
    return _sized(
        "j-bolt",
        0.625,
        "J-bolt support",
        pole_diameter_mm,
        (),
        (_fitting("washer", d, "square curved washer"), *_nuts(d)),
    )


def drop_hook(*, pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM) -> PoleAssembly:
    """A drop wire on a J-hook (drive hook) screwed into the pole, in a drop wire clamp.

    Parameters
    ----------
    pole_diameter_mm
        The pole's diameter (kept for the drawing).

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    return PoleAssembly(
        part("drive-hook"),
        hung=(part("drop-clamp"),),
        pole_diameter_mm=pole_diameter_mm,
        name="Drop hook",
    )


def guy_hook_attachment(
    *, strand: str = "6m", pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
) -> PoleAssembly:
    """A down guy on a guy hook under the head of a 5/8 in machine bolt, with a square curved
    washer, square nut and locknut on the far side of the pole.

    Parameters
    ----------
    strand
        The guy's strand.
    pole_diameter_mm
        The pole's diameter at the guy.

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    d = 0.625 * IN_MM
    return _sized(
        "machine-bolt",
        0.625,
        "Guy hook",
        pole_diameter_mm,
        (part("guy-hook-5-8in"),),
        (_fitting("washer", d, "square curved washer"), *_nuts(d)),
        (_grip(strand),),
        strand,
    )


def extension_arm(
    *, strand: str = "6m", pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
) -> PoleAssembly:
    """Strand held 24 in off the pole on a cable extension arm, in a 3-bolt strand clamp at its
    end: the arm on a 5/8 in machine bolt with a square curved washer under the head, the nut
    and locknut over the arm, and a lag screw for its brace.

    Parameters
    ----------
    strand
        The strand the clamp holds.
    pole_diameter_mm
        The pole's diameter at the attachment.

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    d = 0.625 * IN_MM
    return _sized(
        "machine-bolt",
        0.625,
        "Extension arm",
        pole_diameter_mm,
        (_fitting("washer", d, "square curved washer"),),
        (part("cable-extension-arm"), *_nuts(d)),
        (part("strand-clamp-3-bolt"), part("lag-screw-1-2in-x-4in")),
        strand,
    )


def standoff(
    *, strand: str = "6m", pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
) -> PoleAssembly:
    """Strand held 6 in off the pole on a standoff bracket, in a 3-bolt strand clamp at its
    end, on a 5/8 in machine bolt with a square curved washer under the head.

    Parameters
    ----------
    strand
        The strand the clamp holds.
    pole_diameter_mm
        The pole's diameter at the attachment.

    Returns
    -------
    PoleAssembly
        The attachment.
    """
    d = 0.625 * IN_MM
    return _sized(
        "machine-bolt",
        0.625,
        "Standoff",
        pole_diameter_mm,
        (_fitting("washer", d, "square curved washer"),),
        (part("standoff-bracket"), *_nuts(d)),
        (part("strand-clamp-3-bolt"),),
        strand,
    )


ASSEMBLIES = {
    "strand-suspension": strand_suspension,
    "strand-dead-end": strand_dead_end,
    "guy-attachment": guy_attachment,
    "j-bolt-support": j_bolt_support,
    "drop-hook": drop_hook,
    "guy-hook": guy_hook_attachment,
    "extension-arm": extension_arm,
    "standoff": standoff,
}


def named(
    slug: str, *, strand: str = "6m", pole_diameter_mm: float = DEFAULT_POLE_DIAMETER_MM
) -> PoleAssembly:
    """A named assembly of ``ASSEMBLIES``, for a strand and a pole.

    >>> named("guy-attachment", strand="16m").head.name
    '3/4 in × 14 in thimble eye bolt'
    """
    if slug not in ASSEMBLIES:
        raise HardwareError(f"No assembly {slug!r}; one of {', '.join(ASSEMBLIES)}.")
    make = ASSEMBLIES[slug]
    kw: dict = {"pole_diameter_mm": pole_diameter_mm}
    if "strand" in make.__code__.co_varnames:
        kw["strand"] = strand
    return make(**kw)


# The words of a line: each part's names, longest first, then the kind each one is.
_NAMES = {
    "thimble eye bolt": "thimble-eye-bolt",
    "eye bolt": "thimble-eye-bolt",
    "machine bolt": "machine-bolt",
    "through bolt": "machine-bolt",
    "j-bolt": "j-bolt",
    "j bolt": "j-bolt",
    "square curved washer": "square curved washer",
    "curved washer": "square curved washer",
    "round washer": "round washer",
    "square nut": "square nut",
    "nut": "square nut",
    "locknut": "locknut",
    "lock nut": "locknut",
    "3-bolt strand clamp": "strand-clamp-3-bolt",
    "strand clamp": "strand-clamp-3-bolt",
    "suspension clamp": "strand-clamp-3-bolt",
    "guy grip": "guy-grip",
    "j-hook": "drive-hook",
    "drive hook": "drive-hook",
    "drop wire clamp": "drop-clamp",
    "drop clamp": "drop-clamp",
    "angle thimble eye bolt": "angle-thimble-eye-bolt",
    "angle eye bolt": "angle-thimble-eye-bolt",
    "double-arming bolt": "double-arming-bolt",
    "double arming bolt": "double-arming-bolt",
    "guy hook": "guy-hook-5-8in",
    "eye nut": "eye-nut-5-8in",
    "oval eye nut": "eye-nut-5-8in",
    "standoff bracket": "standoff-bracket",
    "cable extension arm": "cable-extension-arm",
    "extension arm": "cable-extension-arm",
    "lag screw": "lag-screw-1-2in-x-4in",
    "lashing wire clamp": "lashing-wire-clamp",
}
_SIZE = re.compile(
    r"^(?:(\d+)\s*[×xX*]\s*)?(?:(\d+(?:[-\s]\d+/\d+|/\d+|\.\d+)?)\s*in\s*[×xX*]\s*"
    r"(\d+(?:\.\d+)?)\s*in\s+)?(.+?)(?:,?\s+(\d+m))?$",
    re.IGNORECASE,
)


def _fraction(text: str) -> float:
    text = text.strip()
    if re.fullmatch(r"\d+[-\s]\d+/\d+", text):
        whole, frac = re.split(r"[-\s]", text)
        return float(whole) + float(Fraction(frac))
    return float(Fraction(text))


def _read(text: str) -> tuple[PoleAssembly | None, list[LineError]]:
    errors: list[LineError] = []
    parts_text, *rest = text.split(",", 1)
    options = fields(rest[0]) if rest else []
    pole_mm, strand = DEFAULT_POLE_DIAMETER_MM, ""
    offset = len(parts_text) + 1
    for w in options:
        key, _, value = w.text.strip().partition(" ")
        span = (offset + w.start, offset + w.end)
        if key.lower() == "pole":
            try:
                if read_length(value)[1] not in ("mm", "cm", "in"):  # feet are a pole's length
                    raise UnitError(value)
                pole_mm = round(length_mm(value), 3)
            except UnitError:
                errors.append(
                    LineError(
                        "A pole's diameter is a length.",
                        text,
                        span,
                        "Write it as pole 305 mm or pole 12 in.",
                    )
                )
        elif key.lower() == "strand":
            strand = value.strip().lower()
            from .aerial import strands

            if strand not in {s.slug for s in strands()}:
                errors.append(
                    LineError(
                        f"“{value.strip()}” is not a strand size.",
                        text,
                        span,
                        "Use 6M, 10M, 16M or 25M.",
                    )
                )
        else:
            errors.append(
                LineError(f"“{key}” is not an option.", text, span, "Use pole or strand.")
            )
    first = parts_text.strip().lower()
    if first in ASSEMBLIES:
        if errors:
            return None, errors
        return named(first, strand=strand or "6m", pole_diameter_mm=pole_mm), []
    head: HardwarePart | None = None
    behind: list[HardwarePart] = []
    front: list[HardwarePart] = []
    hung: list[HardwarePart] = []
    seen_pole = False
    at = 0
    for raw in parts_text.split("+"):
        start = at + len(raw) - len(raw.lstrip())
        at += len(raw) + 1
        piece = raw.strip()
        span = (start, start + len(piece))
        if piece.lower() == _SEPARATOR:
            seen_pole = True
            continue
        m = _SIZE.match(piece)
        count = int(m.group(1)) if m and m.group(1) else 1
        word = (m.group(4) if m else piece).strip().lower()
        if word not in _NAMES:
            errors.append(
                LineError(
                    f"“{piece}” is not a part.",
                    text,
                    span,
                    suggest(word, _NAMES)
                    or "Use a part such as machine bolt, square nut or strand clamp.",
                )
            )
            continue
        what = _NAMES[word]
        try:
            if what in BOLT_KINDS:
                if not (m and m.group(2) and m.group(3)):
                    raise HardwareError(f"Give the {word}'s size, as 5/8 in × 14 in {word}.")
                p = bolt(what, _fraction(m.group(2)), float(m.group(3)))
            elif what == "guy-grip":
                p = _grip((m.group(5) if m and m.group(5) else strand or "6m").lower())
            elif what in parts():
                p = part(what)
            else:
                d = head.diameter_mm if head is not None and head.diameter_mm else 0.625 * IN_MM
                label = what
                kind = "washer" if "washer" in what else what.split()[-1]
                p = _fitting(kind, round(d, 3), label)
        except HardwareError as e:
            errors.append(LineError(str(e), text, span))
            continue
        if p.is_bolt or p.kind == "j-hook":
            if head is not None:
                errors.append(
                    LineError(
                        "An attachment has one bolt or hook.",
                        text,
                        span,
                        "Make a second line for the second one.",
                    )
                )
                continue
            head = p
            continue
        if head is None:
            errors.append(
                LineError(
                    f"The {p.label} comes after its bolt or hook.",
                    text,
                    span,
                    "Start the line with the bolt, as 5/8 in × 14 in machine bolt.",
                )
            )
            continue
        on_arm = p.kind == "strand-clamp" and any(q.kind in _ARM_KINDS for q in front)
        target = hung if p.kind in _HUNG_KINDS or on_arm else (front if seen_pole else behind)
        target.extend([p] * count)
    if head is None and not errors:
        errors.append(
            LineError(
                "An attachment starts with its bolt or hook.",
                text,
                None,
                "Start with 5/8 in × 14 in machine bolt, or a named assembly "
                "such as strand-suspension.",
            )
        )
    if head is not None and head.is_bolt and not seen_pole and not errors:
        errors.append(
            LineError(
                "Say where the bolt goes through the pole.",
                text,
                None,
                "Put + pole + between the parts behind it and those in front.",
            )
        )
    if errors or head is None:
        return None, errors
    try:
        return PoleAssembly(head, tuple(behind), tuple(front), tuple(hung), pole_mm, strand), []
    except HardwareError as e:
        return None, [LineError(str(e), text)]


def parse(text: str) -> PoleAssembly:
    """An attachment from a line of text (see the module's description).

    Parameters
    ----------
    text
        The line.

    Returns
    -------
    PoleAssembly
        The attachment.

    Raises
    ------
    LineError
        The line can't be read; it points at the words and says how to fix them.
    """
    a, errors = _read(text)
    if errors or a is None:
        raise errors[0]
    return a


def diagnose(text: str) -> list[LineError]:
    """Every problem reading a line, instead of raising the first.

    >>> print(diagnose("5/8 in × 13 in machine bolt + pole + square nut")[0])
    A 5/8 in machine bolt comes 8, 10, 12, 14, 16, 18, 20, 22, 24 in long, not 13 in.
      5/8 in × 13 in machine bolt + pole + square nut
      ^^^^^^^^^^^^^^^^^^^^^^^^^^^
    """
    return _read(text)[1]


def describe(a: PoleAssembly) -> str:
    """The attachment as a line of text, which ``parse`` reads back to the same attachment."""

    def word(p: HardwarePart) -> str:
        if p.kind == "guy-grip":
            return f"guy grip {p.strands[0].upper()}"
        if p.kind == "lag-screw":
            return "lag screw"
        return p.label

    head = (
        a.head.name if a.head.is_bolt else ("J-hook" if a.head.kind == "j-hook" else a.head.label)
    )
    words = [head, *map(word, a.behind)]
    if a.head.is_bolt:
        words.append(_SEPARATOR)
    words += [*map(word, a.front), *map(word, a.hung)]
    line = " + ".join(words) + f", pole {a.pole_diameter_mm:g} mm"
    if a.strand:
        line += f", strand {a.strand.upper()}"
    return line


def bom(assemblies: list[PoleAssembly]) -> list[tuple]:
    """The parts of a list of attachments, counted by part: ``(count, slug, name)``, bolts
    first, then in the order first met.

    >>> for row in bom([strand_suspension(), strand_suspension(), guy_attachment()]):
    ...     print(row)
    (2, 'machine-bolt-5-8in-x-16in', '5/8 in × 16 in machine bolt')
    (1, 'thimble-eye-bolt-5-8in-x-14in', '5/8 in × 14 in thimble eye bolt')
    (3, 'square-curved-washer-5-8in', 'square curved washer, 5/8 in')
    (2, 'strand-clamp-3-bolt', '3-bolt strand clamp, 5/8 in')
    (3, 'square-nut-5-8in', 'square nut, 5/8 in')
    (3, 'locknut-5-8in', 'locknut, 5/8 in')
    (1, 'guy-grip-6m', 'guy grip, 6M')
    """
    counts: dict[str, int] = {}
    seen: dict[str, HardwarePart] = {}
    for a in assemblies:
        for n, p in a.items():
            counts[p.slug] = counts.get(p.slug, 0) + n
            seen.setdefault(p.slug, p)
    order = sorted(
        seen, key=lambda s: (not seen[s].is_bolt and seen[s].kind != "j-hook", list(seen).index(s))
    )
    return [(counts[s], s, seen[s].described) for s in order]


# Drawing ---------------------------------------------------------------------------------
STEEL = "#c9ccd1"
WOOD = "#d8c3a0"
_GRAIN = "#b39a72"
_STRAND = "#ff8200"
FONT_MM = 9.0


def _thread(d: Drawing, x0: float, x1: float, r: float, y: float = 0.0) -> None:
    pitch = 3.0
    x = x0
    while x < x1 - EPS:
        d.add(Line(x, y - r, min(x + pitch / 2, x1), y + r, stroke=INK, width=0.25))
        x += pitch


def _shaft(d: Drawing, x0: float, x1: float, p: HardwarePart, y: float = 0.0) -> None:
    r = (p.diameter_mm or 12.0) / 2
    d.add(Rect(x0, y - r, x1 - x0, 2 * r, fill=STEEL, stroke=INK, width=0.4))
    if p.thread_mm:
        _thread(d, max(x0, x1 - p.thread_mm), x1, r, y)


def _head(d: Drawing, x: float, p: HardwarePart, y: float = 0.0, facing: int = -1) -> None:
    """The head of a bolt at ``x``, its bearing face; the head lies toward ``facing``."""
    r = (p.diameter_mm or 12.0) / 2
    t, w = p.thickness_mm, p.width_mm
    if p.kind == "machine-bolt":
        x0 = x if facing > 0 else x - t
        d.add(Rect(x0, y - w / 2, t, w, fill=STEEL, stroke=INK, width=0.4))
    elif p.kind in _EYE_KINDS:
        ro = w / 2
        cx = x + facing * ro
        cy = y - (ro * 0.7 if p.kind == "angle-thimble-eye-bolt" else 0.0)
        if cy != y:
            d.add(Line(x, y, cx, cy, stroke=STEEL, width=r * 2))
        y = cy
        d.add(Circle(cx, y, ro, fill="none", stroke=INK, width=r * 1.2))
        d.add(Circle(cx, y, ro, fill="none", stroke=STEEL, width=r * 0.9))
        th = ro - r * 0.6  # the thimble seated in the eye
        d.add(Circle(cx, y, max(th, 1.0), fill="none", stroke=INK, width=1.2))
    elif p.kind == "j-bolt":
        ro = w / 2
        cx = x + facing * ro
        d.add(
            Arc(
                cx,
                y - ro,
                ro,
                0 if facing > 0 else 180,
                180 if facing > 0 else 360,
                stroke=STEEL,
                width=r * 2,
            )
        )
        d.add(
            Arc(
                cx,
                y - ro,
                ro,
                0 if facing > 0 else 180,
                180 if facing > 0 else 360,
                stroke=INK,
                width=0.4,
            )
        )


def _plate(
    d: Drawing, x: float, p: HardwarePart, y: float = 0.0, curved: bool = False, facing: int = 1
) -> float:
    """A washer, nut or clamp from the side, starting at ``x`` and going toward ``facing``;
    gives where it ends."""
    t, w = p.thickness_mm, p.width_mm
    if p.kind == "strand-clamp" and p.length_mm:
        w = p.length_mm
    x0 = x if facing > 0 else x - t
    if curved and p.kind == "washer":
        bow = min(t * 1.5, w * 0.08) * (-facing)
        pts = [(x0, y - w / 2), (x0 + t, y - w / 2)]
        for k in range(9):
            yy = y - w / 2 + w * k / 8
            pts.append((x0 + t + bow * (1 - ((k - 4) / 4) ** 2), yy))
        pts += [(x0 + t, y + w / 2), (x0, y + w / 2)]
        for k in range(8, -1, -1):
            yy = y - w / 2 + w * k / 8
            pts.append((x0 + bow * (1 - ((k - 4) / 4) ** 2), yy))
        d.add(Polygon(tuple(pts), fill=STEEL, stroke=INK, width=0.4))
    else:
        d.add(Rect(x0, y - w / 2, t, w, fill=STEEL, stroke=INK, width=0.4))
        if p.kind in ("nut", "locknut"):
            d.add(Line(x0 + t * 0.15, y - w / 2, x0 + t * 0.15, y + w / 2, stroke=INK, width=0.25))
            d.add(Line(x0 + t * 0.85, y - w / 2, x0 + t * 0.85, y + w / 2, stroke=INK, width=0.25))
        if p.kind == "locknut":
            d.add(
                Rect(
                    x0 + t * 0.3,
                    y - w / 2 - 0.5,
                    t * 0.4,
                    2.5,
                    fill="#ffffff",
                    stroke=INK,
                    width=0.25,
                )
            )
        if p.kind == "strand-clamp":
            d.add(Line(x0 + t / 2, y - w / 2, x0 + t / 2, y + w / 2, stroke=INK, width=0.3))
            for k in (-1, 1):
                cy = y + k * w * 0.33
                d.add(Rect(x0 - 3, cy - 5, t + 6, 10, fill=STEEL, stroke=INK, width=0.3))
    return x0 + t if facing > 0 else x0


def _grip_drawing(
    d: Drawing, x: float, y: float, p: HardwarePart, length: float, direction: int = 1
) -> None:
    """A guy grip off an eye at (x, y), its two legs helical round the strand, along y."""
    w = p.width_mm
    pts_a, pts_b = [], []
    n = 40
    for k in range(n + 1):
        t = k / n
        yy = y + direction * t * length
        amp = w * (0.9 - 0.5 * t)
        pts_a.append((x + amp * math.sin(t * 28), yy))
        pts_b.append((x - amp * math.sin(t * 28), yy))
    d.add(Line(x, y, x, y + direction * (length + 60), stroke=_STRAND, width=2.0))
    d.add(Polyline(tuple(pts_a), stroke=INK, width=1.1))
    d.add(Polyline(tuple(pts_b), stroke=MUTED, width=1.1))


def part_drawing(p: HardwarePart, *, label: bool = True) -> Drawing:
    """One part drawn from the side, to scale in mm, with its name and size under it.

    Parameters
    ----------
    p
        The part.
    label
        Whether to write its name and size.

    Returns
    -------
    Drawing
        The part.

    >>> part_drawing(part("square-nut-5-8in")).title
    'square nut, 5/8 in'
    """
    d = Drawing(view=(0, 0, 1, 1), units="mm", stroke=0.35, font=FONT_MM, title=p.described)
    if p.is_bolt:
        length = p.length_mm or 300.0
        x = p.width_mm + 10 if p.kind != "machine-bolt" else p.thickness_mm + 10
        _shaft(d, x, x + length, p)
        _head(d, x, p, facing=-1)
        w, top, bottom = (
            x + length + 10,
            -max(p.width_mm, 20) / 2 - 10,
            max(p.width_mm, 20) / 2 + 10,
        )
        if p.kind == "j-bolt":
            top = -p.width_mm - 20
    elif p.kind == "guy-grip":
        length = min((p.length_mm or 600.0) * 0.4, 240.0)
        d.add(Circle(40, 30, 22, fill="none", stroke=STEEL, width=8))
        _grip_drawing(d, 40, 52, p, length)
        w, top, bottom = 90, 0, 52 + length + 70
    elif p.kind == "j-hook":
        L = p.length_mm or 110.0
        r = (p.thickness_mm or 12.7) / 2
        d.add(Rect(10, -r, L * 0.6, 2 * r, fill=STEEL, stroke=INK, width=0.4))
        _thread(d, 10, 10 + L * 0.6, r)
        hook = p.width_mm / 2 + r
        d.add(Arc(10 + L * 0.6, -hook + r, hook, 270, 450, stroke=STEEL, width=2 * r))
        d.add(Arc(10 + L * 0.6, -hook + r, hook, 270, 450, stroke=INK, width=0.4))
        w, top, bottom = 10 + L * 0.6 + hook + 15, -2 * hook - 10, r + 20
    elif p.kind == "drop-clamp":
        L = p.length_mm or 150.0
        t = p.thickness_mm
        d.add(
            Polygon(
                ((10, -t), (10 + L, -t / 2), (10 + L, t / 2), (10, t)),
                fill=STEEL,
                stroke=INK,
                width=0.4,
            )
        )
        d.add(Arc(10, 0, 25, 90, 270, stroke=INK, width=1.5))
        d.add(Line(10 + L, 0, 10 + L + 40, 0, stroke=MUTED, width=3))
        w, top, bottom = L + 60, -35, 35
    elif p.kind == "eye-nut":
        x = _plate(d, 10, replace(p, kind="nut", width_mm=p.width_mm * 0.55))
        d.add(Circle(x + p.width_mm / 2, 0, p.width_mm / 2, fill="none", stroke=STEEL, width=7))
        d.add(Circle(x + p.width_mm / 2, 0, p.width_mm / 2, fill="none", stroke=INK, width=0.4))
        w, top, bottom = x + p.width_mm + 15, -p.width_mm / 2 - 10, p.width_mm / 2 + 10
    elif p.kind == "guy-hook":
        L = p.length_mm or 100.0
        d.add(Rect(10, -L / 2, p.thickness_mm, L, fill=STEEL, stroke=INK, width=0.4))
        d.add(
            Arc(
                10 + p.thickness_mm + p.width_mm / 2,
                L / 2 - p.width_mm / 2,
                p.width_mm / 2,
                0,
                180,
                stroke=STEEL,
                width=8,
            )
        )
        w, top, bottom = 10 + p.thickness_mm + p.width_mm + 15, -L / 2 - 10, L / 2 + 10
    elif p.kind in _ARM_KINDS:
        L = p.length_mm or 150.0
        d.add(
            Rect(10, -p.width_mm / 2, p.thickness_mm, p.width_mm, fill=STEEL, stroke=INK, width=0.4)
        )
        d.add(Rect(10, p.width_mm / 2 - 8, L, 8, fill=STEEL, stroke=INK, width=0.4))
        if p.kind == "extension-arm":
            d.add(
                Line(
                    10, -p.width_mm / 2 - 60, 10 + L * 0.6, p.width_mm / 2 - 8, stroke=INK, width=3
                )
            )
        w, top, bottom = 10 + L + 15, -p.width_mm / 2 - 70, p.width_mm / 2 + 10
    elif p.kind == "lag-screw":
        L = p.length_mm or 100.0
        r = p.thickness_mm / 2
        d.add(Rect(10, -p.width_mm / 2, 8, p.width_mm, fill=STEEL, stroke=INK, width=0.4))
        d.add(
            Polygon(
                ((18, -r), (18 + L - 10, -r), (18 + L, 0), (18 + L - 10, r), (18, r)),
                fill=STEEL,
                stroke=INK,
                width=0.4,
            )
        )
        _thread(d, 18 + L * 0.3, 18 + L - 10, r)
        w, top, bottom = 18 + L + 15, -p.width_mm / 2 - 10, p.width_mm / 2 + 10
    else:
        x = _plate(d, 10, p, curved=p.label.startswith("square curved"))
        span = p.length_mm if p.kind == "strand-clamp" and p.length_mm else p.width_mm
        w, top, bottom = x + 10, -span / 2 - 10, span / 2 + 10
        if p.kind == "strand-clamp":
            d.add(Circle(10 + p.thickness_mm / 2, 0, 4.0, fill=_STRAND, stroke=INK, width=0.3))
    if label:
        from ..draw import text_width

        w = max(w, text_width(p.described, FONT_MM) + 10)
        d.add(Text(w / 2, bottom + FONT_MM * 1.6, p.described, FONT_MM, color=INK))
        bottom += FONT_MM * 2.4
    left = min(0.0, -5.0)
    d.view = (left, top, w - left, bottom - top)
    return d


def parts_drawing(*, diameter_in: float = 0.625) -> Drawing:
    """Every kind of part, one of each, drawn from the side to scale and named, as a catalog
    page: a 12 in bolt of each kind, then the washers, nuts, clamp, grips, hook and drop clamp
    for ``diameter_in`` bolts.

    >>> d = parts_drawing()
    >>> d.title
    'Pole attachment hardware'
    """
    from ..draw import Group, translate

    d_mm = round(diameter_in * IN_MM, 3)
    picks = [
        bolt(k, diameter_in, next(v for v in bolt_lengths_in(k, diameter_in) if v >= 12))
        for k in BOLT_KINDS
    ]
    picks += [
        p
        for p in parts().values()
        if not p.is_bolt
        and (p.diameter_mm in (None, d_mm))
        and not (p.kind == "guy-grip" and p.strands[0] not in ("6m", "16m"))
    ]
    out = Drawing(
        view=(0, 0, 1, 1), units="mm", stroke=0.35, font=FONT_MM, title="Pole attachment hardware"
    )
    x, y, row_h, width = 0.0, 0.0, 0.0, 1100.0
    gap = 40.0
    right = 0.0
    for p in picks:
        pd = part_drawing(p)
        vx, vy, vw, vh = pd.view
        if x and x + vw > width:
            x, y, row_h = 0.0, y + row_h + gap, 0.0
        out.add(Group(tuple(pd.items), transform=translate(x - vx, y - vy)))
        x += vw + gap
        right = max(right, x)
        row_h = max(row_h, vh)
    out.view = (-gap / 2, -gap / 2, right, y + row_h + gap)
    return out


def _span(p: HardwarePart) -> float:
    """How far a part reaches across the bolt, as drawn in plan."""
    if p.kind == "strand-clamp" and p.length_mm:
        return p.length_mm
    return p.width_mm


_DIM_ROW_MM = 34.0  # the space between rows of dimensions under an attachment


def _dimension(d: Drawing, x1: float, x2: float, y: float, label: str) -> None:
    """A dimension from x1 to x2 along the bolt's axis, its line at y below the axis."""
    d.add(Dim(x1, 0.0, x2, 0.0, label, offset=-y, size=FONT_MM * 0.9))


def assembly_drawing(a: PoleAssembly, *, title: str | None = None) -> Drawing:
    """The attachment in plan, cut through the pole at the bolt: the pole, the bolt through it
    with its head (or eye) on the left and each washer, clamp and nut on it, the strand in its
    clamp or the grip round its eye or hook, each part numbered, and the parts list and bolt
    length beside it, to scale in mm.

    Parameters
    ----------
    a
        The attachment.
    title
        A title over it (None: its name, or its head's).

    Returns
    -------
    Drawing
        The drawing.

    >>> d = assembly_drawing(strand_suspension())
    >>> d.title
    'Strand suspension'
    """
    from ..draw import text_width

    title = title if title is not None else (a.name or a.head.name)
    d = Drawing(view=(0, 0, 1, 1), units="mm", stroke=0.35, font=FONT_MM, title=title)
    R = a.pole_diameter_mm / 2
    h = a.head
    callouts: list[tuple[float, float, HardwarePart]] = []
    reach = 0.0  # how far the strand or grip runs below the bolt
    if h.is_bolt:
        # positions first: behind from the pole's left face outward, front from its right face
        x, behind = -R, []
        for p in a.behind:
            behind.append((x, p))
            x -= p.thickness_mm
        head_x = x
        x, front, arm_end = R, [], None
        for p in a.front:
            front.append((x, p))
            if p.kind in _ARM_KINDS:
                arm_end = x + (p.length_mm or 150.0)
            x += p.thickness_mm
        L = h.length_mm or (x - head_x + 20)
        tip = head_x + L
        _shaft(d, head_x, tip, h)
    d.add(Circle(0, 0, R, fill=WOOD, stroke=INK, width=0.6))
    for k in (0.35, 0.6, 0.82):
        d.add(Circle(0, 0, R * k, fill="none", stroke=_GRAIN, width=0.4))
    d.add(Text(0, -FONT_MM * 0.2, "Pole", FONT_MM, color=MUTED))
    d.add(Text(0, FONT_MM * 1.2, f"{a.pole_diameter_mm:g} mm", FONT_MM * 0.85, color=MUTED))
    if h.is_bolt:
        d.add(
            Rect(
                -R,
                -(h.diameter_mm or 16) / 2,
                2 * R,
                h.diameter_mm or 16,
                fill="none",
                stroke=INK,
                width=0.3,
                dash=True,
            )
        )
        for x0, p in behind:
            _plate(d, x0, p, curved=p.label.startswith("square curved"), facing=-1)
            callouts.append((x0 - p.thickness_mm / 2, -_span(p) / 2, p))
        for x0, p in front:
            if p.kind in _ARM_KINDS:
                arm = p.length_mm or 150.0
                d.add(
                    Rect(
                        x0,
                        -p.width_mm / 2,
                        p.thickness_mm,
                        p.width_mm,
                        fill=STEEL,
                        stroke=INK,
                        width=0.4,
                    )
                )
                d.add(Rect(x0, p.width_mm / 2 - 8, arm, 8, fill=STEEL, stroke=INK, width=0.4))
                callouts.append((x0 + arm / 2, p.width_mm / 2 - 8, p))
            else:
                _plate(d, x0, p, curved=p.label.startswith("square curved"), facing=1)
                callouts.append((x0 + p.thickness_mm / 2, -_span(p) / 2, p))
        _head(d, head_x, h, facing=-1)
        hx = head_x - (h.thickness_mm / 2 if h.kind == "machine-bolt" else h.width_mm / 2)
        if h.kind != "double-arming-bolt":
            callouts.insert(0, (hx, -max(h.width_mm, 20) / 2, h))
        else:
            callouts.insert(0, (tip - 10, -(h.diameter_mm or 16) / 2, h))
        clamps = [(x0 + p.thickness_mm / 2, p) for x0, p in front if p.kind == "strand-clamp"]
        hung_clamp = next((p for p in a.hung if p.kind == "strand-clamp"), None)
        if hung_clamp is not None and arm_end is not None:
            _plate(d, arm_end, hung_clamp, facing=1)
            clamps.append((arm_end + hung_clamp.thickness_mm / 2, hung_clamp))
            callouts.append(
                (arm_end + hung_clamp.thickness_mm / 2, -_span(hung_clamp) / 2, hung_clamp)
            )
        for cx, p in clamps:
            half = (p.length_mm or 150.0) / 2 + 70
            d.add(Line(cx, -half, cx, half, stroke=_STRAND, width=6.35))
            reach = max(reach, half)
            d.add(
                Text(
                    cx + 8,
                    half - 4,
                    f"Strand {a.strand.upper()}".strip(),
                    FONT_MM * 0.9,
                    anchor="start",
                    color=_STRAND,
                )
            )
        if h.kind == "j-bolt":
            cx = head_x - h.width_mm / 2
            d.add(Line(cx, -h.width_mm - 70, cx, 70, stroke=_STRAND, width=6.35))
            d.add(
                Text(
                    cx - 8,
                    66,
                    f"Strand {a.strand.upper()}".strip(),
                    FONT_MM * 0.9,
                    anchor="end",
                    color=_STRAND,
                )
            )
            reach = max(reach, 70)
        holder_x = None
        if h.kind in _EYE_KINDS:
            holder_x = head_x - h.width_mm
        for x0, p in behind:
            if p.kind == "guy-hook":
                holder_x = x0 - p.thickness_mm - p.width_mm * 0.6
                d.add(
                    Arc(
                        holder_x + p.width_mm * 0.3,
                        p.width_mm * 0.3,
                        p.width_mm * 0.3,
                        90,
                        270,
                        stroke=INK,
                        width=3,
                    )
                )
        for x0, p in front:
            if p.kind == "eye-nut":
                holder_x = x0 + p.thickness_mm + p.width_mm / 2
                d.add(Circle(holder_x, 0, p.width_mm / 2, fill="none", stroke=STEEL, width=7))
                d.add(Circle(holder_x, 0, p.width_mm / 2, fill="none", stroke=INK, width=0.4))
        for p in a.hung:
            if p.kind == "guy-grip" and holder_x is not None:
                length = min((p.length_mm or 600) * 0.4, 260)
                _grip_drawing(d, holder_x, p.width_mm / 2 + 6, p, length)
                callouts.append((holder_x + p.width_mm, p.width_mm / 2 + 6 + length * 0.4, p))
                reach = max(reach, length + 70)
        lo = min(
            head_x - (h.width_mm if h.kind in _EYE_KINDS else h.thickness_mm) - 20,
            (holder_x or 0) - 40,
            -R,
        )
        hi = max(tip, (arm_end or 0) + 40, R)
        rows = [(-R, R, f"pole {a.pole_diameter_mm:g} mm")]
        for cx, _ in clamps:
            if cx - R > 60:
                rows.append((R, cx, f"strand {cx - R:.0f} mm off the pole"))
        rows.append(
            (
                head_x,
                tip,
                f"{_inches(L / IN_MM)} in ({L:.0f} mm) bolt · needs {a.needs_mm:.0f} mm",
            )
        )
        dim_y = max(R, reach) + 40
        for i, (x1, x2, label) in enumerate(rows):
            _dimension(d, x1, x2, dim_y + i * _DIM_ROW_MM, label)
        bottom = dim_y + (len(rows) - 1) * _DIM_ROW_MM + FONT_MM * 2.5
        left, right = lo - 30, hi + 30
    else:
        r = h.thickness_mm / 2
        L = h.length_mm or 110
        d.add(Rect(R - L * 0.45, -r, L * 0.6, 2 * r, fill=STEEL, stroke=INK, width=0.4))
        hook = h.width_mm / 2 + r
        hx = R + L * 0.15
        d.add(Arc(hx, -hook + r, hook, 270, 450, stroke=STEEL, width=2 * r))
        d.add(Arc(hx, -hook + r, hook, 270, 450, stroke=INK, width=0.4))
        callouts.append((hx, -2 * hook, h))
        end = hx + hook
        for p in a.hung:
            if p.kind != "drop-clamp":
                continue
            ln = (p.length_mm or 150) * 0.8
            d.add(Line(end, -hook, end + 40, -hook, stroke=INK, width=1.2))
            d.add(
                Polygon(
                    (
                        (end + 40, -hook - 6),
                        (end + 40 + ln, -hook - 3),
                        (end + 40 + ln, -hook + 3),
                        (end + 40, -hook + 6),
                    ),
                    fill=STEEL,
                    stroke=INK,
                    width=0.4,
                )
            )
            d.add(Line(end + 40 + ln, -hook, end + 40 + ln + 200, -hook, stroke=MUTED, width=4))
            d.add(
                Text(end + 40 + ln + 100, -hook + FONT_MM * 1.6, "Drop", FONT_MM * 0.9, color=MUTED)
            )
            callouts.append((end + 40 + ln / 2, -hook - 6, p))
            end = end + 40 + ln + 200
        _dimension(d, -R, R, R + 40, f"pole {a.pole_diameter_mm:g} mm")
        left, right, bottom = -R - 30, end + 30, R + 40 + FONT_MM * 2.5
    top = (
        -max([R, *((_span(p) / 2 + 70) for p in (*a.stack, *a.hung) if p.kind == "strand-clamp")])
        - 110
    )
    numbers: dict[str, int] = {}
    for _, p in a.items():
        numbers.setdefault(p.slug, len(numbers) + 1)
    seen: set[str] = set()
    balloons: list[tuple[float, float, HardwarePart]] = []
    for c in sorted(callouts, key=lambda c: c[0]):
        if c[2].slug in seen:
            continue
        seen.add(c[2].slug)
        balloons.append(c)
    placed: list[float] = []
    by = top + 20
    for cx, cy, p in balloons:
        bx = cx if not placed else max(cx, placed[-1] + 34)
        placed.append(bx)
        d.add(Line(bx, by + 12, cx, cy, stroke=INK, width=0.3))
        d.add(Circle(bx, by, 12, fill="#ffffff", stroke=INK, width=0.5))
        d.add(Text(bx, by + FONT_MM * 0.35, str(numbers[p.slug]), FONT_MM, color=INK))
    if placed:
        right = max(right, placed[-1] + 30)
    lx = right + 30
    d.add(Text(lx, by, title, FONT_MM * 1.2, anchor="start", color=INK))
    yy = by + FONT_MM * 2.2
    for n, p in a.items():
        d.add(Text(lx, yy, f"{numbers[p.slug]}", FONT_MM, anchor="start", color=INK))
        d.add(Text(lx + 22, yy, f"{n} ×", FONT_MM, anchor="start", color=MUTED))
        d.add(Text(lx + 52, yy, p.described, FONT_MM, anchor="start", color=INK))
        yy += FONT_MM * 1.6
    list_w = max(
        [text_width(p.described, FONT_MM) + 52 for _, p in a.items()]
        + [text_width(title, FONT_MM * 1.2)]
    )
    bottom = max(bottom, yy + 10)
    d.view = (left, top - 10, lx + list_w + 30 - left, bottom - top + 20)
    return d


# The site --------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class PoleHardware:
    """One attachment on a pole of a site: the ``pole``'s tag, what it is for (``role``:
    ``strand``, ``dead-end`` or ``guy``), the span or guy it serves (``serves``), its height
    above the pole's grade (``height_m``; None: not placed) and the ``assembly``."""

    pole: str
    role: str
    serves: str
    height_m: float | None
    assembly: PoleAssembly = field(compare=False)


def _span_ends(site) -> dict[str, list[tuple[Any, int]]]:
    from .aerial import Span

    out: dict[str, list[tuple[Any, int]]] = {}
    for w in site.pathways:
        if isinstance(w, Span):
            for end, tag in enumerate((w.a, w.b)):
                if tag:
                    out.setdefault(tag, []).append((w, end))
    return out


def attachments(
    site: Site, *, pole_diameter_mm: float | dict[str, float] = DEFAULT_POLE_DIAMETER_MM
) -> list[PoleHardware]:
    """The hardware each pole of a site needs for its spans and guys: where two spans of a pole
    line meet, the strand passes in a strand clamp (``strand_suspension``); where a span ends,
    or more than two meet, each span's strand dead-ends (``strand_dead_end``); each guy has its
    ``guy_attachment``. Heights come from each span's ``heights_m`` and each guy's own.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pole_diameter_mm
        The poles' diameter at their attachments: one for all, or by pole tag (a pole not
        listed takes ``DEFAULT_POLE_DIAMETER_MM``). Measure the poles; a wood pole tapers.

    Returns
    -------
    list[PoleHardware]
        By pole, in site order: strand, then dead-ends, then guys.
    """
    ends = _span_ends(site)
    out: list[PoleHardware] = []
    for pole in site.poles:
        dia = (
            pole_diameter_mm.get(pole.tag, DEFAULT_POLE_DIAMETER_MM)
            if isinstance(pole_diameter_mm, dict)
            else pole_diameter_mm
        )
        here = ends.get(pole.tag, [])

        def height(span, end) -> float | None:
            hs = getattr(span, "heights_m", ())
            return hs[end] if len(hs) > end else None

        if len(here) == 2:
            span, end = here[0]
            names = " and ".join(s.name for s, _ in here)
            out.append(
                PoleHardware(
                    pole.tag,
                    "strand",
                    names,
                    height(span, end),
                    strand_suspension(pole_diameter_mm=dia, strand=span.strand),
                )
            )
        else:
            for span, end in here:
                out.append(
                    PoleHardware(
                        pole.tag,
                        "dead-end",
                        span.name,
                        height(span, end),
                        strand_dead_end(
                            strand=span.strand,
                            pole_diameter_mm=dia,
                        ),
                    )
                )
        for k, g in enumerate(pole.guys, 1):
            out.append(
                PoleHardware(
                    pole.tag,
                    "guy",
                    g.label or f"guy {k}",
                    g.height_m,
                    guy_attachment(strand=g.strand, pole_diameter_mm=dia),
                )
            )
    return out
