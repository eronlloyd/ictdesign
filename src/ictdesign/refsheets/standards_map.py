"""Reference sheet: which standard covers what, from ``data/standards.toml``: the documents a
design cites, by topic, for the United States and internationally. Citations only: documents
are named by number and part, never quoted, and the edition is left to the project.
"""

from functools import cache
from typing import TYPE_CHECKING

from .._frozen import read_only
from ..data import rows
from ..draw.sheets import Column, Table
from .blocks import GAP_MM, column, compose, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.4


@cache
@read_only
def topics() -> tuple[dict, ...]:
    """Every topic row, in the order the data file gives them.

    >>> len(topics()), topics()[0]["topic"]
    (24, 'Generic cabling')
    """
    return tuple(rows("standards", "topic"))


def map_rows() -> list[tuple[str, str, str]]:
    """Each topic with its US and international documents.

    >>> dict((a, b) for a, b, _ in map_rows())["Bonding and grounding"]
    'ANSI/TIA-607; NEC Article 250, 770.100, 800.100'
    """
    return [(t["topic"], t["us"], t["international"]) for t in topics()]


def _map_drawing() -> "Drawing":
    """The topic table and how to read it."""
    t = Table("Which standard covers what",
              [Column("Topic", 62), Column("United States", 84),
               Column("International", 84)], map_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Each row names the documents by number; the edition in force is the one the project, "
        "the owner or the AHJ adopts. A US project designs to TIA and installs to the NEC as "
        "adopted; an international one designs to ISO/IEC 11801 and its national adoption "
        "(EN 50173 in Europe). Codes (NEC, IFC, NFPA) are law where adopted; standards apply "
        "when a contract or a code calls them up.",
        t.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[column([table(t), how], GAP_MM)]], "Which standard covers what")


def _topic_table() -> DataTable:
    """The topics as data."""
    out: tuple[DataRow, ...] = tuple(
        {"id": t["slug"], "topic": t["topic"], "us": t["us"],
         "international": t["international"], "source": t["source"]}
        for t in topics())  # fmt: skip
    return DataTable("topics", "Standards by topic", "topic",
                     (Field("topic", "Topic"), Field("us", "United States"),
                      Field("international", "International")), out)  # fmt: skip


def which_standard() -> ReferenceSheet:
    """Which standard covers what.

    >>> s = which_standard()
    >>> s.slug, s.category
    ('which-standard', 'Standards and units')
    """
    alt = "Table of standards by topic: " + "; ".join(
        f"{a}: US {b}, international {c}"
        for a, b, c in map_rows()) + "."  # fmt: skip
    return ReferenceSheet(
        slug="which-standard",
        title="Which standard covers what: cabling, pathways, testing, wireless and codes",
        lede=(
            "The documents an ICT design cites, by topic: the US standards and codes in one "
            "column, the international ones in the other. Citations only; read the documents "
            "themselves for what they require."
        ),
        body=_map_drawing(),
        alt=alt,
        notes=(
            "Names and numbers only; no requirement is reproduced. Parts and editions change: "
            "check each publisher's catalog for the current one.",
        ),
        sources=(topics()[0]["source"],),
        verify=("the publishers' current catalogs, citation by citation",),
        formats=("letter-portrait", "a4-portrait"),
        data=(_topic_table(),),
        category="Standards and units",
        revision=3,  # r3: IBM Plex and the new logo
    )
