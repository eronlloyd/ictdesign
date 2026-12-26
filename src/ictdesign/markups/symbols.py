"""What a count on a design counts: its symbol, its numbered labels and a legend with the totals.

A count (``design.DesignMarkup``) of the symbol ``access-point`` whose first label is ``AP-01`` is
AP-01, AP-02 and so on, one for each point. ``legend`` totals every symbol, as the legend of a floor
plan does. The symbols are simple ones of our own and not of any standard.

>>> from ictdesign.markups.design import DesignMarkup
>>> aps = DesignMarkup(1, "count", ((0, 0), (9000, 0), (18000, 0)), symbol="access-point",
...                    label="AP-09")
>>> aps.labels
('AP-09', 'AP-10', 'AP-11')
>>> [(r.name, r.count, r.labels) for r in legend([aps])]
[('Access point', 3, 'AP-09 to AP-11')]

This module is provisional: names may change before it is released.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..draw import Circle, Polygon, Rect, Text
from .design import SYMBOLS, DesignMarkup, DesignMarkupError, numbered

__all__ = ["SYMBOLS", "LegendRow", "draw_symbol", "legend", "next_label"]

_LETTERS = {"access-point": "AP", "camera": "C", "card-reader": "CR", "speaker": "S",
            "display": "TV", "floor-box": "FB"}  # fmt: skip
_ROUND = ("access-point", "speaker")


def draw_symbol(symbol: str, x: float, y: float, size: float, color: str = "#14202b") -> list:
    """A symbol as shapes, centered on a point.

    Parameters
    ----------
    symbol
        One of ``SYMBOLS``.
    x
        The point's x, in the drawing's units.
    y
        The point's y.
    size
        How wide and high the symbol is.
    color
        The color of its lines and letters.

    Returns
    -------
    list
        The shapes.

    Raises
    ------
    DesignMarkupError
        If it isn't one of ``SYMBOLS``.
    """
    if symbol not in SYMBOLS:
        raise DesignMarkupError(f"“{symbol}” is not a symbol: use {', '.join(SYMBOLS)}.")
    r = size / 2
    line: dict[str, Any] = {"fill": "#ffffff", "stroke": color, "width": size / 11}
    if symbol == "outlet":  # a triangle on its point, as the floor plans draw a work area's
        return [Polygon(((x - r, y - r * 0.8), (x + r, y - r * 0.8), (x, y + r * 0.9)), **line)]
    shape: Circle | Polygon | Rect
    if symbol in _ROUND:
        shape = Circle(x, y, r, **line)
    elif symbol == "camera":  # with its lens at the right
        shape = Polygon(((x - r, y - r * 0.7), (x + r * 0.5, y - r * 0.7), (x + r, y - r),
                         (x + r, y + r), (x + r * 0.5, y + r * 0.7), (x - r, y + r * 0.7)),
                        **line)  # fmt: skip
    else:
        shape = Rect(x - r, y - r, size, size, **line)
    return [shape, Text(x, y, _LETTERS[symbol], size * 0.45, color=color)]


@dataclass(frozen=True, slots=True)
class LegendRow:
    """One line of a legend: the ``symbol``, or ``""`` for a count without one, its ``name``,
    how many there are and their ``labels``, as ``AP-01 to AP-12``."""

    symbol: str
    name: str
    count: int
    labels: str = ""


def legend(markups: Iterable[DesignMarkup]) -> list[LegendRow]:
    """How many of each thing the open counts among some markups come to. Counts of the same
    symbol are added up; those without one are told apart by their words.

    Parameters
    ----------
    markups
        The markups, such as those on one floor.

    Returns
    -------
    list[LegendRow]
        A row for each thing, the symbols first, in the order of ``SYMBOLS``.
    """
    found: dict[tuple[str, str], list[DesignMarkup]] = {}
    for m in markups:
        if m.kind == "count" and m.open:
            name = SYMBOLS[m.symbol] if m.symbol else m.comment.strip() or "Counted"
            found.setdefault((m.symbol, name), []).append(m)
    order = list(SYMBOLS)
    rows = []
    for (symbol, name), counts in found.items():
        runs: list[list[str]] = []
        for m in counts:
            if m.labels and runs and numbered(runs[-1][-1], 2)[1] == m.labels[0]:
                runs[-1].extend(m.labels)  # it goes on from the count before it
            elif m.labels:
                runs.append(list(m.labels))
        n = sum(len(m.points_mm) for m in counts)
        rows.append(LegendRow(symbol, name, n, ", ".join(
            r[0] if len(r) == 1 else f"{r[0]} to {r[-1]}" for r in runs)))  # fmt: skip
    return sorted(rows, key=lambda r: order.index(r.symbol) if r.symbol else len(order))


def next_label(markups: Iterable[DesignMarkup], label: str, others: Iterable[str] = ()) -> str:
    """The label a sequence goes on with: one after the highest already used on some markups that
    goes with ``label``, or ``label`` itself when none does.

    Parameters
    ----------
    markups
        The markups with the labels used so far.
    label
        A label of the sequence, such as its first.
    others
        More labels in use, such as the tags of the outlets there are.

    Returns
    -------
    str
        The next label.

    Examples
    --------
    >>> next_label([DesignMarkup(1, "count", ((0, 0), (1, 0)), label="AP-01")], "AP-01")
    'AP-03'
    """
    start = label.rstrip("0123456789")
    every = [*(one for m in markups for one in m.labels), *others]
    used = [one for one in every if one.rstrip("0123456789") == start and one != start]
    if not used:
        return label
    return numbered(max(used, key=lambda one: int(one[len(start) :])), 2)[1]
