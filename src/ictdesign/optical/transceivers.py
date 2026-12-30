"""Pluggable optical transceivers from ``data/transceivers.toml``: generic modules defined by
standards, each a form factor (``parts.formfactors``) carrying an optical interface (a PMD of
``optical.ethernet``, or an InfiniBand port given in the row).

A ``Transceiver`` knows its form factor, its ports (two on a twin-port OSFP), its rate, its
fiber, wavelength and reach on each fiber category, its connector, polish and the fibers it
lights, and what its lanes break out into. Like ``cabling.assemblies.Assembly`` it gives
``spec()`` rows, a ``describe()`` line, a ``part_number`` that ``from_part_number`` reads back
and ``bom`` lines, and ``check()`` refuses what can't work: an LR4 on multimode fiber, a link
longer than the reach, a QSFP28 in an SFP28 cage, an APC cord on a UPC port.

The library holds no vendor data. A real product's vendor, part number and price go on a
user's own catalog row (``cabling.catalog``); the generic part numbers here never name a
vendor or a brand.

>>> t = transceiver("qsfp28-100gbase-lr4")
>>> t.form_factor, t.gbps, t.media, t.nm, t.reach_on("smf")
('qsfp28', 100, 'smf', 1310, 10000)
>>> t.part_number
'XCVR-QSFP28-100GBASE-LR4'
>>> from_part_number("XCVR-QSFP28-100GBASE-LR4") == t
True
>>> [p.kind for p in t.check(fiber="om4")]
['fiber']
>>> [p.kind for p in t.check(cage="sfp28")]
['cage']
>>> [p.kind for p in transceiver("qsfp28-100gbase-sr4").check(cage="qsfp-dd")]
[]
>>> transceiver("osfp-2x400gbase-dr4").breakout_into()
(4, '100GBASE-DR')
"""

from dataclasses import dataclass
from functools import cache
from types import MappingProxyType
from typing import TYPE_CHECKING

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError
from ..problems import Problem
from .ethernet import CATEGORIES, pmd

if TYPE_CHECKING:
    from ..draw import Component, Transform

MEDIA = ("mmf", "smf")
POLISHES = ("upc", "apc")
_CONNECTORS = ("lc", "sn", "cs", "mdc", "mpo", "mmc")

__all__ = ["MEDIA", "POLISHES", "Transceiver", "TransceiverError", "bom", "cage_drawing",
           "fits_cage", "from_part_number", "port_connector", "transceiver",
           "transceiver_assembly_drawing",
           "transceiver_drawing", "transceivers"]  # fmt: skip


class TransceiverError(ICTDesignError, ValueError):
    """An unknown transceiver or part number, or a row of ``data/transceivers.toml`` that
    can't be."""


@dataclass(frozen=True, slots=True)
class Transceiver:
    """A pluggable optical module: its form factor and ports, and for each port its rate,
    fiber (``media``), lanes, wavelength, reach on each fiber category, connector, polish and
    the fibers it lights; what one port breaks out into; the PMD it carries (``pmd``, "" for
    an InfiniBand port); and its per-port row for ``network.topology`` (``optic``)."""

    slug: str
    name: str
    form_factor: str
    gbps: int
    media: str
    optical_lanes: int
    nm: int
    connector: str
    polish: str
    fibers_per_connector: int
    lit_fibers: int
    reaches_m: MappingProxyType
    source: str
    ports: int = 1
    connectors: int = 1
    pmd: str = ""
    breakout: str = ""
    optic: str = ""
    port_name: str = ""
    port_source: str = ""

    @property
    def total_gbps(self) -> int:
        """The module's rate over all its ports."""
        return self.gbps * self.ports

    @property
    def interface(self) -> str:
        """The PMD's IEEE or MSA name, such as ``100GBASE-LR4``; the port name for a port no
        PMD covers."""
        return pmd(self.pmd).name if self.pmd else (self.port_name or self.name)

    @property
    def part_number(self) -> str:
        """A generic part number, ``XCVR-<form factor>-<interface>``, with ``2X`` before the
        interface of a twin-port module: ``XCVR-OSFP-2X400GBASE-DR4``."""
        from ..parts.formfactors import form_factor

        ff = form_factor(self.form_factor).name.upper().replace(" ", "")
        if self.pmd:
            what = pmd(self.pmd).name.upper().replace(".", "-")
        else:
            what = self.slug.upper().removeprefix(f"{self.form_factor.upper()}-")
            return f"XCVR-{ff}-{what}"
        return f"XCVR-{ff}-{'2X' if self.ports == 2 else ''}{what}"

    @property
    def tab_color(self) -> str:
        """The color the standards set for its pull tab or bail (``parts.formfactors``)."""
        from ..parts.formfactors import tab_color

        longest = max(self.reaches_m.values(), default=0)
        return tab_color(self.form_factor, self.nm, longest, self.media)

    def reach_on(self, category: str) -> int | None:
        """The longest channel on a fiber category (``om3``, ``om4``, ``om5`` or ``smf``;
        ``os2`` reads as ``smf``), or None when the module isn't specified for it."""
        key = category.lower().replace("os2", "smf").replace("os1", "smf")
        if key not in CATEGORIES:
            raise TransceiverError(f"No fiber category {category!r}; use OM3, OM4, OM5 or smf.")
        return self.reaches_m.get(key)

    def breakout_into(self) -> tuple[int, str] | None:
        """What one port splits into: the count and the PMD name, such as
        ``(4, '100GBASE-DR')``; None when it doesn't break out."""
        if not self.breakout:
            return None
        n, _, what = self.breakout.partition("x")
        return int(n), pmd(what).name

    def describe(self) -> str:
        """One line: ``100GBASE-LR4 QSFP28, 100G, single-mode 1310 nm, LC/UPC duplex, 10 km``."""
        mode = "multimode" if self.media == "mmf" else "single-mode"
        reach = max(self.reaches_m.values(), default=0)
        far = f"{reach / 1000:g} km" if reach >= 1000 else f"{reach:g} m"
        rate = f"{self.ports} × {self.gbps}G" if self.ports > 1 else f"{self.gbps}G"
        conn = self.connector.upper()
        conn += f"-{self.fibers_per_connector}" if self.connector == "mpo" else ""
        conn += f"/{self.polish.upper()}" + ("" if self.connector == "mpo" else " duplex")
        return f"{self.name}, {rate}, {mode} {self.nm} nm, {conn}, {far}"

    def spec(self) -> list[tuple[str, str]]:
        """The rows of a spec sheet: label and value."""
        from ..parts.formfactors import form_factor

        ff = form_factor(self.form_factor)
        out = [("Form factor", ff.name), ("Interface", self.interface),
               ("Ports", str(self.ports)), ("Rate per port", f"{self.gbps} Gb/s"),
               ("Fiber", "Multimode" if self.media == "mmf" else "Single-mode"),
               ("Wavelength", f"{self.nm} nm"), ("Optical lanes per port", str(self.optical_lanes)),
               ("Connector", f"{self.connectors} × {self.connector.upper()}"
                + (f"-{self.fibers_per_connector}" if self.connector == "mpo" else
                   " duplex" if self.fibers_per_connector == 2 else "")
                + (" each" if self.ports > 1 else "")),
               ("Polish", self.polish.upper()),
               ("Fibers lit per port", f"{self.lit_fibers} of "
                f"{self.fibers_per_connector * self.connectors}")]  # fmt: skip
        if self.tab_color:
            out.append(("Pull tab or bail", self.tab_color.capitalize()))
        for cat in CATEGORIES:
            if cat in self.reaches_m:
                out.append((f"Reach on {cat.upper()}", f"{self.reaches_m[cat]:g} m"))
        if self.breakout:
            n, what = self.breakout_into()  # type: ignore[misc]
            out.append(("Breakout", f"{n} × {what}"))
        out += [("Management", ff.management), ("Part number", self.part_number)]
        return out

    def check(self, *, fiber: str | None = None, length_m: float | None = None,
              cage: str | None = None, connector: str | None = None,
              polish: str | None = None) -> list[Problem]:  # fmt: skip
        """What can't work: the module on ``fiber`` (a category, such as ``om4`` or
        ``os2``) or over ``length_m``, in a ``cage`` (a form factor slug), or mated with a
        cord's ``connector`` and ``polish``. Each a ``Problem``: kind ``fiber``, ``reach``,
        ``cage``, ``connector`` or ``polish``.

        Parameters
        ----------
        fiber
            The fiber category of the link.
        length_m
            The link's length.
        cage
            The host cage's form factor.
        connector
            The cord's connector.
        polish
            The cord's polish.

        Returns
        -------
        list[Problem]
            The problems found.
        """
        out: list[Problem] = []
        if fiber is not None:
            reach = self.reach_on(fiber)
            if reach is None:
                takes = "multimode" if self.media == "mmf" else "single-mode"
                out.append(Problem("fiber", f"{self.name} is not specified for {fiber.upper()} "
                                   f"fiber; it takes {takes}.",
                                   (self.slug,), source=self._src()))  # fmt: skip
            elif length_m is not None and length_m > reach:
                out.append(Problem("reach", f"{self.name} reaches {reach:g} m on "
                                   f"{fiber.upper()}; the link is {length_m:g} m.", (self.slug,),
                                   source=self._src()))  # fmt: skip
        if cage is not None and not fits_cage(self.form_factor, cage):
            from ..parts.formfactors import form_factor

            out.append(Problem("cage", f"A {form_factor(self.form_factor).name} module doesn't "
                               f"fit a {form_factor(cage).name} cage.", (self.slug, cage),
                               source=form_factor(cage).source))  # fmt: skip
        if connector is not None and connector != self.connector:
            out.append(Problem("connector", f"{self.name} takes {self.connector.upper()}, not "
                               f"{connector.upper()}.", (self.slug,)))  # fmt: skip
        if polish is not None and polish != self.polish:
            out.append(Problem("polish", f"An {polish.upper()} cord can't mate the "
                               f"{self.polish.upper()} port of {self.name}: angled and flat end "
                               "faces don't meet.", (self.slug,)))  # fmt: skip
        return out

    def _src(self) -> str:
        return pmd(self.pmd).source if self.pmd else self.port_source

    def as_optic(self) -> dict:
        """The per-port row ``network.topology.optic`` reads: slug, name, gbps, connector,
        polish, connectors, fibers_per_connector, lit_fibers, fiber, reach_m and source."""
        return {"slug": self.optic, "name": self.port_name, "gbps": self.gbps,
                "connector": self.connector, "polish": self.polish,
                "connectors": self.connectors,
                "fibers_per_connector": self.fibers_per_connector,
                "lit_fibers": self.lit_fibers, "fiber": self.media,
                "reach_m": max(self.reaches_m.values()),
                "source": self.port_source or self.source}  # fmt: skip


def fits_cage(module: str, cage: str) -> bool:
    """A module goes in a cage of its own form factor, or of a later one of its family (or its
    double-density family, which the SFP-DD and QSFP-DD MSAs keep backward compatible) of the
    same width and height with as many lanes at as high a rate: an SFP+ in an SFP28 cage, a
    QSFP28 in a QSFP-DD cage, never a QSFP28 in an SFP28 or an OSFP cage.

    Parameters
    ----------
    module
        The module's form factor.
    cage
        The cage's form factor.

    Returns
    -------
    bool
        Whether it fits.
    """
    from ..parts.formfactors import form_factor

    if module == cage:
        return True
    m, c = form_factor(module), form_factor(cage)
    return (c.family in (m.family, f"{m.family}-dd") and c.lanes >= m.lanes
            and max(c.lane_gbps) >= max(m.lane_gbps)
            and abs(c.width_mm - m.width_mm) < 0.5
            and abs(c.height_mm - m.height_mm) < 0.5)  # fmt: skip


def _row(r: dict) -> Transceiver:
    from ..parts.formfactors import form_factor

    slug = r["slug"]
    ff = form_factor(r["form_factor"])  # raises on an unknown form factor
    if "pmd" in r:
        p = pmd(r["pmd"])
        reaches = dict(p.reaches_m)
        nm = r.get("nm", p.nm)
        mode = "mmf" if p.mode == "multi" else "smf"
        if mode != r["media"]:
            raise TransceiverError(f"transceivers.toml: {slug} is {r['media']}, its PMD {mode}.")
        if p.fibers != r["lit_fibers"]:
            raise TransceiverError(f"transceivers.toml: {slug} lights {r['lit_fibers']} fibers, "
                                   f"its PMD {p.fibers}.")  # fmt: skip
        if r.get("reach_m") and max(reaches.values()) != r["reach_m"]:
            raise TransceiverError(f"transceivers.toml: {slug} reach differs from its PMD's.")
    else:
        reaches = {"om4" if r["media"] == "mmf" else "smf": r["reach_m"]}
        nm = r["nm"]
    if r["media"] not in MEDIA or r["polish"] not in POLISHES or r["connector"] not in _CONNECTORS:
        raise TransceiverError(f"transceivers.toml: {slug} has an unknown media, polish or "
                               "connector.")  # fmt: skip
    connectors = r.get("connectors", 1)
    if r["lit_fibers"] > r["fibers_per_connector"] * connectors:
        raise TransceiverError(f"transceivers.toml: {slug} lights {r['lit_fibers']} fibers on "
                               f"{connectors} connector of "
                               f"{r['fibers_per_connector']}.")  # fmt: skip
    ports = r.get("ports", 1)
    if r.get("breakout"):
        n, _, what = r["breakout"].partition("x")
        if not n.isdigit() or pmd(what).gbps * int(n) != r["gbps"]:
            raise TransceiverError(
                f"transceivers.toml: {slug} breaks out into "
                f"{r['breakout']}, which doesn't add up to {r['gbps']}G."
            )
    if r["gbps"] * ports > max(ff.gbps):
        raise TransceiverError(f"transceivers.toml: {slug} carries {r['gbps'] * ports}G, more "
                               f"than a {ff.name} module's {max(ff.gbps)}G.")  # fmt: skip
    return Transceiver(slug, r["name"], r["form_factor"], r["gbps"], r["media"],
                       r["optical_lanes"], nm, r["connector"], r["polish"],
                       r["fibers_per_connector"], r["lit_fibers"], MappingProxyType(reaches),
                       r["source"], ports, connectors, r.get("pmd", ""), r.get("breakout", ""),
                       r.get("optic", ""), r.get("port_name", ""),
                       r.get("port_source", ""))  # fmt: skip


@cache
@read_only
def transceivers() -> dict[str, Transceiver]:
    """Every transceiver in ``data/transceivers.toml``, by slug.

    Returns
    -------
    dict[str, Transceiver]
        The transceivers.
    """
    return {r["slug"]: _row(r) for r in rows("transceivers", "transceiver")}


def transceiver(slug: str) -> Transceiver:
    """A transceiver by slug, such as ``qsfp28-100gbase-lr4``.

    Parameters
    ----------
    slug
        The transceiver's slug.

    Returns
    -------
    Transceiver
        The transceiver.

    Raises
    ------
    TransceiverError
        No transceiver has that slug.
    """
    found = transceivers().get(slug)
    if found is None:
        raise TransceiverError(f"No transceiver {slug!r}; use one of "
                               f"{', '.join(transceivers())}.")  # fmt: skip
    return found


def from_part_number(part_number: str) -> Transceiver:
    """The transceiver a generic part number names, as ``Transceiver.part_number`` writes it.

    Parameters
    ----------
    part_number
        The part number, such as ``XCVR-QSFP28-100GBASE-LR4``.

    Returns
    -------
    Transceiver
        The transceiver.

    Raises
    ------
    TransceiverError
        No transceiver has that part number.
    """
    want = part_number.strip().upper()
    for t in transceivers().values():
        if t.part_number == want:
            return t
    raise TransceiverError(f"No transceiver has part number {part_number!r}.")


def bom(items: list[Transceiver]) -> list[tuple[int, str, str]]:
    """Bill of materials lines for a list of modules: quantity, part number and description,
    one line per part number in the order they first appear.

    Parameters
    ----------
    items
        The modules, one entry per module.

    Returns
    -------
    list[tuple[int, str, str]]
        Quantity, part number and description.

    >>> t = transceiver("qsfp28-100gbase-sr4")
    >>> n, part, line = bom([t, t, transceiver("sfp28-25gbase-sr")])[0]
    >>> n, part
    (2, 'XCVR-QSFP28-100GBASE-SR4')
    >>> line
    '100GBASE-SR4 QSFP28, 100G, multimode 850 nm, MPO-12/UPC, 100 m'
    """
    counts: dict[str, list] = {}
    for t in items:
        counts.setdefault(t.part_number, [0, t])[0] += 1
    return [(n, pn, t.describe()) for pn, (n, t) in counts.items()]


# --- drawings (#364, step 3) -------------------------------------------------------------

_DIM_MM = 2.2  # dimension text
LABEL_MM = 3.0


def port_connector(t: Transceiver) -> str:
    """The connector an anchor on the module's optical port names, with its polish
    (``lc-upc``, ``mpo-apc``), as ``draw.anchors.check_connection`` reads it."""
    return f"{t.connector}-{t.polish}"


def _port_ys(t: Transceiver, width_mm: float) -> list[float]:
    return [0.0] if t.ports == 1 else [-width_mm / 4, width_mm / 4]


_TWIN_PITCH_MM = {"lc": 7.4, "mpo": 10.0}
"""Between the fibers of two ports turned back to back on one module (OSFP Module Specification
Rev 5.2, sections 14.4.3 and 14.4.14)."""


def _openings(t: Transceiver, width_mm: float,
              height_mm: float) -> "list[tuple[Component, Transform]]":  # fmt: skip
    """The empty ports on the module's face, centered on (0, 0), and where each goes. Two ports
    stand on end, back to back with their keys or latches outwards, as an OSFP module has them."""
    from ..draw import rotate, translate
    from ..parts.joins import module_opening

    n = t.connectors * t.ports
    turned = n == 2 and t.connector in _TWIN_PITCH_MM
    edge = 1.0
    room = ((height_mm - edge, 2 * (_TWIN_PITCH_MM[t.connector] - 0.6)) if turned
            else (width_mm / n - edge, height_mm - edge))  # fmt: skip
    face = module_opening(t.connector,
                          positions=t.fibers_per_connector if t.connector == "mpo" else 0,
                          duplex=t.connector != "mpo" and t.fibers_per_connector == 2,
                          room_mm=room)  # fmt: skip
    if turned:
        half = _TWIN_PITCH_MM[t.connector] / 2
        return [(face, rotate(90).then(translate(-half, 0))),
                (face, rotate(-90).then(translate(half, 0)))]  # fmt: skip
    pitch = width_mm / n
    return [(face, translate((k - (n - 1) / 2) * pitch, 0.0)) for k in range(n)]


def transceiver_drawing(t: Transceiver | str) -> object:
    """A module to scale: its top view (front to the left) with an ``Anchor`` on each optical
    port (connector and polish, gender female), its side view under it and its optical face
    looking in, with its empty ports at the same scale (``parts.joins.module_opening``) and its
    pull tab or bail in the color the standards set (``parts.formfactors.tab_color``), the
    length, width and height dimensioned, and the module placed with ``Meta.kind`` set to its
    form factor, so ``check_fit`` and ``check_connection`` work on it.

    Parameters
    ----------
    t
        The transceiver or its slug.

    Returns
    -------
    Drawing
        The drawing, in mm.

    >>> d = transceiver_drawing("qsfp28-100gbase-sr4")
    >>> from ictdesign.draw.anchors import anchors
    >>> [(a.anchor.connector, a.anchor.gender) for a in anchors(d)]
    [('mpo-upc', 'female')]
    """
    from ..draw import Anchor, Component, Dim, Drawing, Meta, Text, Use, translate
    from ..parts.formfactors import MODULE_STYLES, form_factor, module_end, module_side, module_top
    from ..parts.joins import JOIN_STYLES
    from ..parts.plugs import PART_STYLES

    t = transceiver(t) if isinstance(t, str) else t
    f = form_factor(t.form_factor)
    w, h, front, body = f.width_mm, f.height_mm, f.front_mm, f.in_cage_mm
    nose = front * (0.45 if f.family == "sfp" else 0.4)
    d = Drawing(units="mm", stroke=0.2, font=LABEL_MM,
                styles={**PART_STYLES, **MODULE_STYLES, **JOIN_STYLES},
                title=f"{t.name}: top, side and optical face")  # fmt: skip
    ports = tuple(Anchor(f"port {k + 1}" if t.ports > 1 else "port", -nose, y, direction=180.0,
                         connector=port_connector(t), gender="female",
                         title=f"{t.name} optical port")
                  for k, y in enumerate(_port_ys(t, w)))  # fmt: skip
    top = Component(f"xcvr-top-{t.slug}", (Use(module_top(f.slug, port=False, tab=t.tab_color)),
                                                 *ports),
                    title=f"{t.name}, top view")  # fmt: skip
    x0, y0 = front + 4, 16 + max(w, f.front_w_mm) / 2
    meta = Meta(id=t.slug, kind=f.slug, data=(("part-number", t.part_number),
                                               ("gbps", str(t.total_gbps))))  # fmt: skip
    d.add(Text(0, 4, f"{t.name} · {t.part_number}", LABEL_MM + 0.6, anchor="start",
               style="part-label"))  # fmt: skip
    d.add(Use(top, translate(x0, y0), title=t.describe(), meta=meta))
    d.add(Dim(x0 - front, y0 - w / 2 - 1, x0 + body, y0 - w / 2 - 1, f"{f.length_mm:g}", 2.5,
              size=_DIM_MM))  # fmt: skip
    d.add(Dim(x0 + body + 6, y0 - w / 2, x0 + body + 6, y0 + w / 2, f"{w:g}", 2.5,
              vertical=True, size=_DIM_MM))  # fmt: skip
    ys = y0 + max(w, f.front_w_mm) / 2 + 8 + h / 2
    d.add(Use(module_side(f.slug, tab=t.tab_color), translate(x0, ys)))
    d.add(Dim(x0 + body + 6, ys - h / 2, x0 + body + 6, ys + h / 2, f"{h:g}", 2.5,
              vertical=True, size=_DIM_MM))  # fmt: skip
    xe = x0 + body + 22 + max(w, f.front_w_mm) / 2
    d.add(Use(module_end(f.slug, port=False), translate(xe, y0)))
    for face, at in _openings(t, w, h):
        d.add(Use(face, at.then(translate(xe, y0))))
    d.add(Text(xe, y0 + max(w, f.front_w_mm) / 2 + 4, "Optical face", _DIM_MM,
               style="part-label"))  # fmt: skip
    d.add(Text(x0 + body / 2, y0 + max(w, f.front_w_mm) / 2 + 4, "Top", _DIM_MM,
               style="part-label"))  # fmt: skip
    d.add(Text(x0 + body / 2, ys + h / 2 + 5, "Side", _DIM_MM, style="part-label"))
    d.view = (-2, -2, xe + max(w, f.front_w_mm) / 2 + 20, ys + h / 2 + 10)
    return d


def cage_drawing(form_factor_slug: str, ports: int = 1, *, pitch_mm: float | None = None) -> object:
    """A host's row of cages seen from the front: ``ports`` openings of a form factor side by
    side, each a ``Slot`` accepting the form factor and every module that fits it (a QSFP28 in
    a QSFP-DD cage), so ``check_fit`` refuses the rest.

    Parameters
    ----------
    form_factor_slug
        The cage's form factor.
    ports
        How many cages in the row.
    pitch_mm
        Center to center; the cage's width plus 2 mm by default.

    Returns
    -------
    Drawing
        The drawing, in mm.

    >>> from ictdesign.draw.anchors import check_fit, slots
    >>> [s] = slots(cage_drawing("qsfp-dd"))
    >>> check_fit(s, "qsfp28"), [p.kind for p in check_fit(s, "osfp")]
    ([], ['fit'])
    """
    from ..draw import Drawing, Rect, Slot, Text
    from ..parts.formfactors import MODULE_STYLES, form_factor, form_factors

    f = form_factor(form_factor_slug)
    cw, ch = f.front_w_mm + 1.0, f.height_mm + 1.0
    pitch = pitch_mm or cw + 2.0
    takes = tuple(s for s in form_factors() if fits_cage(s, f.slug))
    d = Drawing(units="mm", stroke=0.2, font=LABEL_MM, styles=MODULE_STYLES,
                title=f"{ports} × {f.name} cage")  # fmt: skip
    for k in range(ports):
        x = k * pitch
        d.add(Rect(x - 1.2, -1.2, cw + 2.4, ch + 2.4, rx=0.6, style="module-front"))
        d.add(Rect(x, 0, cw, ch, rx=0.4, style="module-port"))
        d.add(Slot(f"cage {k + 1}", x, 0, cw, ch, accepts=takes))
        d.add(Text(x + cw / 2, ch + 4, str(k + 1), _DIM_MM, style="part-label"))
    d.view = (-3, -4, (ports - 1) * pitch + cw + 6, ch + 10)
    return d


def transceiver_assembly_drawing(t: Transceiver | str, cord_mm: float = 60.0) -> object:
    """The module from above with its cord plugged in, the picture a catalog page shows: the
    plug of the module's connector seated in each port and the cord leaving it, to scale, the
    cord's end anchored (connector and polish, gender male) for ``check_connection``.

    Parameters
    ----------
    t
        The transceiver or its slug.
    cord_mm
        How much cord to draw.

    Returns
    -------
    Drawing
        The drawing, in mm.
    """
    from ..draw import Anchor, Drawing, Line, Style, Text, Transform, Use, translate
    from ..parts.formfactors import MODULE_STYLES, form_factor, module_top
    from ..parts.plugs import PART_STYLES, plug, plug_side, tone_for

    t = transceiver(t) if isinstance(t, str) else t
    f = form_factor(t.form_factor)
    p = plug(t.connector)
    nose = f.front_mm * (0.45 if f.family == "sfp" else 0.4)
    reach = p.body_mm + p.boot_mm
    x0 = reach + cord_mm + nose + 2
    y0 = 8 + f.width_mm / 2
    tone = tone_for("mmf-om4" if t.media == "mmf" else "smf-os2", t.polish)
    cord = Style(stroke="#00b5ad" if t.media == "mmf" else "#e3b505", width=min(3.0, p.cable_mm))
    d = Drawing(units="mm", stroke=0.2, font=LABEL_MM,
                styles={**PART_STYLES, **MODULE_STYLES, "xcvr-cord": cord},
                title=f"{t.name} with its cord")  # fmt: skip
    d.add(Text(0, 4, f"{t.name} with {t.connector.upper()}/{t.polish.upper()} cord",
               LABEL_MM, anchor="start", style="part-label"))  # fmt: skip
    d.add(Use(module_top(f.slug, port=False, tab=t.tab_color), translate(x0, y0)))
    for y in _port_ys(t, f.width_mm):
        px = x0 - nose  # the plug's face meets the port
        # plug_side points its face to -x; mirror it so the face points into the module (+x)
        d.add(Use(plug_side(t.connector, tone), Transform(-1, 0, 0, 1, px, y0 + y)))
        end = px - reach
        d.add(Line(end - cord_mm, y0 + y, end, y0 + y, style="xcvr-cord"))
        d.add(Anchor("cord end", end - cord_mm, y0 + y, direction=180.0,
                     connector=port_connector(t), gender="male"))  # fmt: skip
    d.view = (-2, -2, x0 + f.in_cage_mm + 8, y0 + f.width_mm / 2 + 6)
    return d
