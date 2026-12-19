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

from ..data import rows
from ..errors import ICTDesignError
from ..problems import Problem
from .ethernet import CATEGORIES, pmd

MEDIA = ("mmf", "smf")
POLISHES = ("upc", "apc")
CONNECTORS = ("lc", "sn", "cs", "mdc", "mpo", "mmc")

__all__ = ["MEDIA", "POLISHES", "Transceiver", "TransceiverError", "bom", "from_part_number",
           "transceiver", "transceivers"]  # fmt: skip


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
        conn += f"-{self.fibers_per_connector}" if self.connector == "mpo" else " duplex"
        return f"{self.name}, {rate}, {mode} {self.nm} nm, {conn}/{self.polish.upper()}, {far}"

    def spec(self) -> list[tuple[str, str]]:
        """The rows of a spec sheet: label and value."""
        from ..parts.formfactors import form_factor

        ff = form_factor(self.form_factor)
        out = [("Form factor", ff.name), ("Interface", self.interface),
               ("Ports", str(self.ports)), ("Rate per port", f"{self.gbps} Gb/s"),
               ("Fiber", "Multimode" if self.media == "mmf" else "Single-mode"),
               ("Wavelength", f"{self.nm} nm"), ("Optical lanes per port", str(self.optical_lanes)),
               ("Connector", f"{self.connectors} × {self.connector.upper()}"
                + (f"-{self.fibers_per_connector}" if self.connector == "mpo" else "")),
               ("Polish", self.polish.upper()),
               ("Fibers lit per port", f"{self.lit_fibers} of "
                f"{self.fibers_per_connector * self.connectors}")]  # fmt: skip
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
        if cage is not None and not _fits(self.form_factor, cage):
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


def _fits(module: str, cage: str) -> bool:
    """A module goes in a cage of its own form factor, or of a later one of its family (or its
    double-density family, which the SFP-DD and QSFP-DD MSAs keep backward compatible) of the
    same width and height with as many lanes at as high a rate: an SFP+ in an SFP28 cage, a
    QSFP28 in a QSFP-DD cage, never a QSFP28 in an SFP28 or an OSFP cage."""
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
    if r["media"] not in MEDIA or r["polish"] not in POLISHES or r["connector"] not in CONNECTORS:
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
