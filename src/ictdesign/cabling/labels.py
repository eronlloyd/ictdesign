"""Labels for everything on a floor plan's physical channel (#571, step 12): outlets and their
jacks, horizontal cables, consolidation points, pathways, sleeves and drops, firestop
penetrations, busbars and bonding conductors, entrance conduits, protectors and demarcation
points, enclosures and devices, checked and exported for a label printer.

Each element is labeled with its identifier: a jack and its cable with the panel port the cable
lands on (``Jack.link``, the ANSI/TIA-606 port identifier of ``ictdesign.identifiers``), every
other element with its tag, after a ``prefix`` (a floor code such as ``2``) when one is given,
as ``2-C-1``. A bonding conductor is labeled with the busbar and what it bonds
(``SBB-2 / A01``) and a firestop penetration with its UL system category. ``copies`` is how
many labels an element takes: two for a cable or conductor (one at each end), a pathway or
entrance conduit (each end) and a penetration (each side of the barrier).

``check`` finds the same label on two elements, a cabled element with no label and text a
label printer or DCIM import may not take. ``label_csv`` writes the labels for a printer.

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("Level 2", rect(0, 0, 20000, 10000)))
>>> lay.outlets.append(Outlet("2-101", 5000, 100, jacks=(Jack(link="2TR.A01-40:01"), Jack())))
>>> lay.pathways.append(Pathway("C-1", ((1000, 5000), (9000, 5000)), 27, carrier="conduit"))
>>> for lb in labels(lay):
...     print(lb.kind, lb.text, lb.copies)
outlet 2-101 1
jack 2TR.A01-40:01 1
cable 2TR.A01-40:01 2
pathway C-1 2
>>> [p.message for p in check(lay)]
['Outlet 2-101 jack 2 has no cable, so no label.']
"""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..problems import Problem as BaseProblem
from ..schedules import csv_text

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from ..spaces.floor import Layout


__all__ = ["KINDS", "Label", "labels", "Problem", "check", "LABEL_HEADER", "label_rows",
           "label_csv", "label_table"]  # fmt: skip

KINDS = ("outlet", "jack", "cable", "consolidation-point", "pathway", "pathway-item", "firestop",
         "busbar", "bond", "entrance", "protector", "demarc", "enclosure", "device")  # fmt: skip
TEXT = re.compile(r"^[A-Za-z0-9 .:_/\\-]+$")  # ASCII, the TIA-606 delimiters and spaces
MAX_CHARS = 32  # the most a label printer's line takes, by default


@dataclass(frozen=True, slots=True)
class Label:
    """One label: its ``kind`` (one of ``KINDS``), the element it marks (``element``, as the
    model names it), its ``text``, how many to print (``copies``) and where on the plan the
    element is."""

    kind: str
    element: str
    text: str
    copies: int
    x_mm: float
    y_mm: float
    id: str = ""  # the element's id (``spaces.keys``), as on the plan


def _p(prefix: str, tag: str) -> str:
    return f"{prefix}-{tag}" if prefix else tag


def labels(layout: "Layout", prefix: str = "") -> list[Label]:
    """Every label the layout's physical channel takes, in the order the model holds them.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    prefix
        Put before every tag (a floor code such as ``2``); a jack's link is already whole.

    Returns
    -------
    list[Label]
        The labels.
    """
    from ..pathways.drops import SurfaceRaceway
    from ..spaces.entrance import EntranceCable, EntranceConduit
    from ..spaces.keys import (
        item_key,
        link_key,
        outlet_key,
        part_key,
        pathway_key,
        served_device_key,
    )

    out: list[Label] = []
    for o in layout.outlets:
        out.append(Label("outlet", o.tag, _p(prefix, o.tag), 1, o.x_mm, o.y_mm, outlet_key(o)))
        for n, j in enumerate(o.jacks, 1):
            if j.link:
                out.append(
                    Label(
                        "jack",
                        f"{o.tag} jack {n}",
                        j.link,
                        1,
                        o.x_mm,
                        o.y_mm,
                        part_key(outlet_key(o), "jack", n),
                    )
                )
                out.append(
                    Label("cable", f"{o.tag} jack {n}", j.link, 2, o.x_mm, o.y_mm, link_key(j.link))
                )
    for c in layout.consolidation_points:
        out.append(
            Label("consolidation-point", c.tag, _p(prefix, c.tag), 1, c.x_mm, c.y_mm, item_key(c))
        )
    for w in layout.pathways:
        x, y = w.points[0]
        out.append(Label("pathway", w.name, _p(prefix, w.name), 2, x, y, pathway_key(w)))
    for it in layout.pathway_items:
        x, y = it.points[0] if isinstance(it, SurfaceRaceway) else (it.x_mm, it.y_mm)
        two = 2 if type(it).__name__ == "Sleeve" else 1  # each side of the wall or floor
        out.append(Label("pathway-item", it.tag, _p(prefix, it.tag), two, x, y, item_key(it)))
    if layout.barriers:
        from ..pathways.firestop import penetrations

        for p in penetrations(layout):
            out.append(Label("firestop", p.tag, f"{_p(prefix, p.tag)} {p.category}", 2, p.x_mm,
                             p.y_mm, item_key(p)))  # fmt: skip
    if layout.bonding:
        from ..spaces.bonding import Busbar, bond_path

        for b in layout.bonding:
            if isinstance(b, Busbar):
                out.append(
                    Label("busbar", b.tag, _p(prefix, b.tag), 1, b.x_mm, b.y_mm, item_key(b))
                )
            else:
                x, y = (bond_path(layout, b) or ((0.0, 0.0),))[0]
                out.append(
                    Label("bond", b.tag, f"{_p(prefix, b.busbar)} / {b.to}", 2, x, y, item_key(b))
                )
    for e in layout.entrance:
        if isinstance(e, EntranceCable):
            continue  # a cable is labeled by its provider
        if isinstance(e, EntranceConduit):
            kind, (x, y) = "entrance", e.points[0]
        else:
            kind, x, y = type(e).__name__.lower(), e.x_mm, e.y_mm
        out.append(
            Label(kind, e.tag, _p(prefix, e.tag), 2 if kind == "entrance" else 1, x, y, item_key(e))
        )
    for box in layout.enclosures:
        out.append(
            Label("enclosure", box.tag, _p(prefix, box.tag), 1, box.x_mm, box.y_mm, item_key(box))
        )
    for d in layout.devices:
        out.append(
            Label("device", d.tag, _p(prefix, d.tag), 1, d.x_mm, d.y_mm, served_device_key(d))
        )
    return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the labels: its ``kind`` (``duplicate``, ``unlabeled``, ``text``),
    a ``message`` and the elements it concerns (``refs``)."""


def check(layout: "Layout", prefix: str = "", *, max_chars: int = MAX_CHARS) -> list[Problem]:
    """What is wrong with the layout's labels: two elements of a kind with the same label (two
    jacks on one panel port, two pathways named alike), a jack with no cable and so no label (a
    warning), and a label with characters a printer or DCIM import may not take or longer than
    ``max_chars``.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    prefix
        As for ``labels``.
    max_chars
        The most characters a label may have.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    found = labels(layout, prefix)
    seen: dict[tuple[str, str], str] = {}
    for lb in found:
        key = (lb.kind, lb.text)
        if key in seen and lb.kind != "cable":
            out.append(Problem("duplicate", f"{lb.element} and {seen[key]} are both labeled "
                               f"{lb.text}.", (seen[key], lb.element)))  # fmt: skip
        seen.setdefault(key, lb.element)
        if not TEXT.match(lb.text) or len(lb.text) > max_chars:
            out.append(Problem("text", f"Label {lb.text!r} of {lb.element} has characters a "
                               f"printer may not take, or is over {max_chars}.",
                               (lb.element,)))  # fmt: skip
    for o in layout.outlets:
        for n, j in enumerate(o.jacks, 1):
            if not j.link:
                out.append(Problem("unlabeled", f"Outlet {o.tag} jack {n} has no cable, so no "
                                   "label.", (o.tag,), "warning"))  # fmt: skip
    return out


LABEL_HEADER = ("Label", "Kind", "Element", "Copies", "X (mm)", "Y (mm)")


def label_rows(layout: "Layout", prefix: str = "") -> list[tuple]:
    """The labels as rows with the columns of ``LABEL_HEADER``.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    prefix
        As for ``labels``.

    Returns
    -------
    list[tuple]
        The rows.
    """
    return [(lb.text, lb.kind, lb.element, lb.copies, f"{lb.x_mm:g}", f"{lb.y_mm:g}")
            for lb in labels(layout, prefix)]  # fmt: skip


def label_csv(layout: "Layout", prefix: str = "") -> str:
    """The labels as CSV text for a label printer: a header row, then a row per label with its
    copies.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    prefix
        As for ``labels``.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    return csv_text(
        LABEL_HEADER, label_rows(layout, prefix), [lb.id for lb in labels(layout, prefix)]
    )


def label_table(
    layout: "Layout", prefix: str = "", *, text_mm: float = 2.0, title: str = "Labels"
) -> "Table":
    """The labels as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        A ``spaces.floor.Layout``.
    prefix
        As for ``labels``.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    draw.sheets.Table
        The labels.
    """
    from ..draw.sheets import Column, Table

    cols = [Column("Label", 50), Column("Kind", 34), Column("Element", 30),
            Column("Copies", 14, "end")]  # fmt: skip
    rows_: list[tuple[str, ...]] = [(str(r[0]), r[1].replace("-", " "), str(r[2]), str(r[3]))
                                    for r in label_rows(layout, prefix)]  # fmt: skip
    note = ("Identifiers after ANSI/TIA-606: a jack and its cable carry the panel port; a cable "
            "or conductor is labeled at both ends (needs validation).")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[note])
