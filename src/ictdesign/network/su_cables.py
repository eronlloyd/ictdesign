"""The cords and optics one scalable unit (SU) of an NVIDIA DGX SuperPOD takes, fabric by
fabric, with how each count and each part number is known.

``su_counts`` gives an architecture's rows from ``data/su_cables.toml``, and ``su_parts`` adds
them up by part. A two-tier compute fabric takes two cords for each node port, one to the
leaf and one from the leaf to the spine, so an SU of DGX B300 with Quantum-X800 InfiniBand, 72
nodes of eight ports, takes 1,152:

>>> compute = [c for c in su_counts("dgx-b300-xdr") if c.fabric == "compute"]
>>> sum(c.quantity for c in compute if c.item.endswith("cord"))
1152

NVIDIA names no cables or optics for its NVL72 architectures, so their parts are inferred
from the ports they must fit, and each row says so in ``part_status``. ``open_questions``
lists what the documents leave open or seem to have wrong, and ``published_totals`` compares
the counts with NVIDIA's own tables:

>>> [(t.name, t.counted, t.published) for t in published_totals("dgx-b300-xdr") if t.difference]
[('compute switch optics', 6912, 6642)]

Not counted: storage arrays, control plane nodes, uplinks that several SUs share, trunks,
patch panels, spares and slack. Confirm part numbers with NVIDIA before ordering.
"""

from dataclasses import dataclass

from ..data import by_slug, rows
from ..errors import ICTDesignError


class SuCablesError(ICTDesignError):
    """An architecture, a part or a cord length the data does not have."""


__all__ = ["SuCablesError", "Architecture", "SuPart", "SuCount", "PublishedTotal",
           "architectures", "su_fabrics", "su_part_types", "su_counts", "su_parts", "cord_lengths",
           "cord_part_number", "published_totals", "open_questions"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Architecture:
    """One reference architecture: the document and the size of its scalable unit."""

    slug: str
    name: str
    superpod: str  # its fabric's row in superpods.toml
    nodes_per_su: int
    node: str  # what a node is: "node" or "compute tray"
    names_parts: bool  # whether the document names cables and optics
    source: str
    document: str = ""  # empty when the document carries no number
    version: str = ""
    published: str = ""
    updated: str = ""


@dataclass(frozen=True, slots=True)
class SuPart:
    """A cord or an optic an SU takes."""

    slug: str
    kind: str  # "cord" or "optic"
    name: str
    media: str  # "mmf", "smf" or "copper"
    connectors: str
    source: str
    ports: int = 0  # an optic's
    reach_m: float | None = None  # an optic's
    part_number: str = ""  # empty for a cord numbered by length, or one any maker sells
    model: str = ""
    assembly: str = ""  # a cord's, for cabling.build.parse


@dataclass(frozen=True, slots=True)
class SuCount:
    """How many of one item one SU takes, and how that is known."""

    architecture: str
    fabric: str
    item: str
    status: str  # "published", "calculated", "inferred", "assumed" or "not given"
    basis: str
    source: str
    quantity: int | None = None  # None when the document gives no way to count it
    part: str = ""  # empty when the document doesn't say what it is
    part_status: str = ""  # "listed", "equivalent" or "inferred"


@dataclass(frozen=True, slots=True)
class PublishedTotal:
    """A figure in NVIDIA's own table beside what the one-SU counts give at that size."""

    architecture: str
    name: str
    sus: int
    counted: int
    published: int
    source: str
    note: str = ""

    @property
    def difference(self) -> int:
        """What the counts give beyond the published figure; 0 when they agree."""
        return self.counted - self.published


def architectures() -> dict[str, Architecture]:
    """The reference architectures with counts, by slug, oldest generation first."""
    return {k: Architecture(**r) for k, r in by_slug("su_cables", "architecture").items()}


def su_part_types() -> dict[str, SuPart]:
    """The cords and optics the counts use, by slug."""
    return {k: SuPart(**r) for k, r in by_slug("su_cables", "part").items()}


def _known(slug: str) -> str:
    """``slug``, if it is an architecture with counts."""
    known = architectures()
    if slug not in known:
        raise SuCablesError(f"No cable counts for {slug!r}; use one of {', '.join(known)}.")
    return slug


def su_fabrics(slug: str) -> dict[str, str]:
    """An architecture's fabrics, each with the network it runs on.

    Parameters
    ----------
    slug
        The architecture, one of ``architectures()``.

    Returns
    -------
    dict[str, str]
        The network and its port speed, by fabric.

    Raises
    ------
    SuCablesError
        The architecture has no counts.

    Examples
    --------
    >>> su_fabrics("dgx-gb300")["front end"]
    'Ethernet, 2 × 400G a tray'
    """
    _known(slug)
    every = rows("su_cables", "fabric")
    return {r["fabric"]: r["network"] for r in every if r["architecture"] == slug}


def su_counts(slug: str) -> list[SuCount]:
    """What one SU of an architecture takes, a row for each item in each fabric.

    A cord is counted once, in the SU that holds its lower end. Spine and core optics are the
    SU's share.

    Parameters
    ----------
    slug
        The architecture, one of ``architectures()``.

    Returns
    -------
    list[SuCount]
        The counts, by fabric.

    Raises
    ------
    SuCablesError
        The architecture has no counts.

    Examples
    --------
    >>> c = su_counts("dgx-gb300")[0]
    >>> c.item, c.quantity, c.status, c.part, c.part_status
    ('node to leaf cord', 576, 'calculated', 'mpo12-smf-cord', 'inferred')
    """
    _known(slug)
    return [SuCount(**r) for r in rows("su_cables", "count") if r["architecture"] == slug]


def su_parts(slug: str) -> dict[str, int]:
    """One SU's total of each part, by the part's slug, over every fabric. Counts with no part
    or no quantity are left out: find them with ``su_counts``.

    Parameters
    ----------
    slug
        The architecture, one of ``architectures()``.

    Returns
    -------
    dict[str, int]
        How many of each part.

    Raises
    ------
    SuCablesError
        The architecture has no counts.

    Examples
    --------
    >>> su_parts("dgx-h200")["mpo12-mmf-cord"]
    576
    """
    total: dict[str, int] = {}
    for c in su_counts(slug):
        if c.part and c.quantity is not None:
            total[c.part] = total.get(c.part, 0) + c.quantity
    return total


def cord_lengths(part: str) -> dict[float, str]:
    """The lengths NVIDIA lists a cord in, in meters, each with its part number.

    Parameters
    ----------
    part
        The cord's slug: ``mpo12-mmf-cord``, ``mpo12-mmf-splitter`` or ``mpo12-smf-cord``.

    Returns
    -------
    dict[float, str]
        Part numbers by length, shortest first.

    Raises
    ------
    SuCablesError
        The part has no list of lengths.

    Examples
    --------
    >>> list(cord_lengths("mpo12-mmf-splitter"))
    [3, 5, 7, 10, 15, 20, 30, 50]
    """
    every = rows("su_cables", "length")
    found = {r["length_m"]: r["part_number"] for r in every if r["part"] == part}
    if not found:
        known = ", ".join(dict.fromkeys(r["part"] for r in every))
        raise SuCablesError(f"{part!r} has no list of lengths; use one of {known}.")
    return dict(sorted(found.items()))


def cord_part_number(part: str, length_m: float) -> tuple[float, str]:
    """The shortest listed cord that covers a length: its own length and its part number.

    Parameters
    ----------
    part
        The cord's slug, as for ``cord_lengths``.
    length_m
        The routed length with its slack.

    Returns
    -------
    tuple[float, str]
        The listed length in meters and NVIDIA's part number.

    Raises
    ------
    SuCablesError
        The length is not positive, or longer than any listed cord.

    Examples
    --------
    >>> cord_part_number("mpo12-smf-cord", 22.5)
    (30, '980-9I58G-00N030')
    """
    lengths = cord_lengths(part)
    if not length_m > 0:
        raise SuCablesError(f"A cord's length must be more than 0 m, not {length_m} m.")
    for listed_m, number in lengths.items():
        if listed_m >= length_m:
            return listed_m, number
    raise SuCablesError(
        f"No listed {part} covers {length_m} m: the longest is {max(lengths)} m. "
        "Use a trunk between patch panels, or another maker's cord."
    )


def published_totals(slug: str) -> list[PublishedTotal]:
    """The counts scaled up to the size NVIDIA's table covers, beside its own figures.

    Parameters
    ----------
    slug
        The architecture, one of ``architectures()``.

    Returns
    -------
    list[PublishedTotal]
        The comparisons; empty when the document has no table to compare with.

    Raises
    ------
    SuCablesError
        The architecture has no counts.
    """
    counts = su_counts(slug)
    out = []
    for r in rows("su_cables", "total"):
        if r["architecture"] != slug:
            continue
        one = sum(
            c.quantity or 0 for c in counts if c.fabric == r["fabric"] and c.item in r["items"]
        )
        out.append(
            PublishedTotal(
                architecture=slug,
                name=r["name"],
                sus=r["sus"],
                counted=r["sus"] * one + r.get("added", 0) - r.get("removed", 0),
                published=r["published"],
                source=r["source"],
                note=r.get("note", ""),
            )
        )
    return out


def open_questions(slug: str) -> list[str]:
    """What an architecture's document leaves open or seems to have wrong. NVIDIA has
    confirmed none of these.

    Parameters
    ----------
    slug
        The architecture, one of ``architectures()``.

    Returns
    -------
    list[str]
        The questions, each a sentence or two.

    Raises
    ------
    SuCablesError
        The architecture has no counts.

    Examples
    --------
    >>> open_questions("dgx-gb300")
    ['The document names no cables or optics, so every part is inferred from its port types']
    """
    _known(slug)
    return [r["text"] for r in rows("su_cables", "question") if slug in r["architectures"]]
