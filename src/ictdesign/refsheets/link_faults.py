"""Reference sheet: a fast link that is down or making errors, from ``network.linkhealth``:
what to check first, what each reading points to, the error correction codes and how long a
clean test must run."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..draw.sheets import Column, Table
from ..network import linkhealth as lh
from .blocks import GAP_MM, column, compose, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_SPEEDS_GBPS = (100, 200, 400, 800)
_RATES = (("InfiniBand limit", "infiniband"), ("Factory test", "factory"))
_WIDE_MM, SIDE_MM = 150.0, 126.0


def cause_rows(state: str) -> list[tuple[str, str, str]]:
    """The causes of a link that is ``"down"`` or making ``"errors"``, in the order to check.

    >>> cause_rows("down")[0]
    ('1', 'The port is turned off', "Turn both ends' ports on.")
    """
    found = [c for c in lh.causes().values() if c.state == state]
    return [(str(n), c.title, c.action) for n, c in enumerate(found, 1)]


def reading_rows() -> list[tuple[str, str]]:
    """What a module's readings point to, worked by ``linkhealth.diagnose``.

    >>> reading_rows()[0]
    ('Transmit 0.0001 mW', 'This end sends no light')
    """
    cases = (
        ("Transmit 0.0001 mW", lh.Reading(up=False, tx_mw=0.0001)),
        ("Receive 0.0001 mW", lh.Reading(up=False, rx_mw=0.0001)),
        ("Receive under 0.05 mW", lh.Reading(up=True, rx_mw=0.04)),
        ("Case over 70 °C", lh.Reading(up=True, case_c=71)),
    )
    titles = {c.slug: c.title for c in lh.causes().values()}
    return [(text, titles[lh.diagnose(r)[0].kind]) for text, r in cases]


def fec_rows() -> list[tuple[str, ...]]:
    """Each error correction code.

    >>> fec_rows()[1][:2]
    ('RS-FEC (544,514)', '15 of 544')
    """
    return [(f.name, f"{f.corrects} of {f.n}", f"{f.overhead_pct:g} %", f.used_for)
            for f in lh.fecs().values()]  # fmt: skip


def duration(seconds: float) -> str:
    """A time as a person would say it.

    >>> duration(7.49), duration(1800), duration(7489)
    ('7.5 s', '30 min', '2.1 h')
    """
    if seconds < 60:
        return f"{seconds:.1f} s"
    return f"{seconds / 60:.0f} min" if seconds < 5400 else f"{seconds / 3600:.1f} h"


def proof_rows() -> list[tuple[str, ...]]:
    """How long a link must run with no error to show it meets each rate, by speed.

    >>> proof_rows()[0][2:]
    ('30.0 s', '15.0 s', '7.5 s', '3.7 s')
    """
    return [(name, f"{lh.max_ber(slug):.0e}",
             *(duration(lh.clean_seconds(lh.max_ber(slug), g)) for g in _SPEEDS_GBPS))
            for name, slug in _RATES]  # fmt: skip


def causes_table() -> DataTable:
    """The causes as data.

    >>> causes_table().ids()[:2]
    ['admin-down', 'no-module']
    """
    rows: tuple[Row, ...] = tuple(
        {"id": c.slug, "title": c.title, "state": c.state, "action": c.action,
         "source": c.source} for c in lh.causes().values())  # fmt: skip
    return DataTable("causes", "Link faults, cheapest check first", "title",
                     (Field("title", "Cause"), Field("state", "Link state"),
                      Field("action", "What to do")), rows)  # fmt: skip


def _faults_drawing() -> Drawing:
    """The two cause lists beside the readings, the codes and the test times."""

    def causes(title: str, state: str) -> Table:
        return Table(title, [Column("", 8, "end"), Column("Check", 62), Column("Do", 80)],
                     cause_rows(state), size=FONT_MM)  # fmt: skip

    readings = Table("What the module says", [Column("Reading", 52), Column("Points to", 74)],
                     reading_rows(), size=FONT_MM)  # fmt: skip
    codes = Table("Error correction", [Column("Code", 40), Column("Fixes", 22, "end"),
                                       Column("Extra", 18, "end"), Column("Used for", 46)],
                  fec_rows(), size=FONT_MM)  # fmt: skip
    proof = Table("Clean time that proves the rate, 95 % sure",
                  [Column("Rate", 34), Column("BER", 18, "end"),
                   *(Column(f"{g}G", 18.5, "end") for g in _SPEEDS_GBPS)], proof_rows(),
                  size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Work down the list: the first checks cost nothing. Change one thing at a time, and "
        "clean before you swap. Both ends must agree on speed and on error correction. A link "
        "with correction makes errors all day and fixes them: count the ones it couldn't fix.",
        _WIDE_MM, FONT_MM, heading="How to use it")  # fmt: skip
    return compose([[column([table(causes("The link is down", "down")),
                             table(causes("The link is up with errors", "errors")), how], GAP_MM),
                     column([table(readings), table(codes), table(proof)], GAP_MM)]],
                   "Link faults")  # fmt: skip


def link_fault_guide() -> ReferenceSheet:
    """A fast link that is down or making errors: what to check, in order.

    >>> s = link_fault_guide()
    >>> s.slug, s.category
    ('link-fault-guide', 'Testing and OTDR')
    """
    alt = ("Two numbered lists. The link is down: "
           + "; ".join(f"{n} {t}: {a}" for n, t, a in cause_rows("down"))
           + " The link is up with errors: "
           + "; ".join(f"{n} {t}: {a}" for n, t, a in cause_rows("errors"))
           + " Table of readings: " + "; ".join(f"{a}: {b}" for a, b in reading_rows())
           + ". Table of error correction codes: "
           + "; ".join(f"{r[0]} fixes {r[1]} symbols, {r[3]}" for r in fec_rows())
           + ". Table of the clean test time that proves each rate: "
           + "; ".join(f"{r[0]} {r[1]}, {', '.join(r[2:])}" for r in proof_rows())
           + ".")  # fmt: skip
    return ReferenceSheet(
        slug="link-fault-guide",
        title="Link down or high error rate: what to check, in order",
        lede=(
            "Most bad links are a port turned off, a setting that differs between the ends, or "
            "a dirty plug. Check those before you swap a cable."
        ),
        body=_faults_drawing(),
        alt=alt,
        notes=(
            "The readings are for short-range modules; a long-range one's limits are on its "
            "data sheet. Never look into a fiber or a port: use a scope or a power meter.",
        ),
        sources=(
            "NVIDIA Cumulus Linux, Troubleshoot Layer 1",
            "NVIDIA DGX SuperPOD Cabling Data Centers Design Guide (DU-10438)",
            "Thresholds and codes: data/linkhealth.toml",
        ),  # fmt: skip
        verify=("IEEE 802.3 Clauses 91, 108 and 119 (RS-FEC)",),
        formats=("wide", "letter", "a4"),
        data=(causes_table(),),
        category="Testing and OTDR",
        revision=3,  # r3: IBM Plex and the new logo
    )
