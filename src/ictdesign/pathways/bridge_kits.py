"""Cable bridge kits that makers sell, and which one fits a cross fitting (#994).

Each ``BridgeKit`` comes from ``data/tray_bridges.toml``: a plate made for two tray widths, whose
edges roll down a little way, with posts that guide the cables that turn on top. A maker calls the
posts horns, spools or posts. They stand in holes on a grid over the plate.
``bridges.Bridge.with_kit`` puts one on a bridge.

The sheets give the widths and the spacing of the holes. The other sizes are estimates, and
``BridgeKit.estimated`` says how each was worked out: use a dimensioned drawing where you have one.

>>> [k.part for k in kits_for(610, 457)]
['RHXB600-450KIT']
>>> kits_for(610, 762)
[]
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .. import data

__all__ = ["BridgeKit", "kits", "kits_for"]

_NOMINAL_PCT = 2.0  # a 24 in tray is 610 mm to one maker and 600 mm to another


@dataclass(frozen=True, slots=True)
class BridgeKit:
    """A maker's bridge for trays ``widths_mm`` wide.

    The plate is ``thickness_mm`` thick and reaches ``past_tray_mm`` beyond the sides of the trays
    it covers. Its edges curve round ``edge_radius_mm`` and end ``edge_drop_mm`` below its top.
    Each of its ``posts`` is ``post_height_mm`` tall and ``post_width_mm`` across, under a head of
    ``post_head_mm``, in one of the holes ``hole_pitch_mm`` apart. ``estimated`` says which of
    these aren't on the maker's sheet, and ``note`` anything odd about it."""

    slug: str
    maker: str
    part: str
    widths_mm: tuple[float, float]
    thickness_mm: float
    past_tray_mm: float
    edge_radius_mm: float
    edge_drop_mm: float
    posts: int
    post_height_mm: float
    post_width_mm: float
    post_head_mm: float
    hole_pitch_mm: float
    estimated: str
    source: str
    note: str = ""

    def fits(self, one_mm: float, other_mm: float) -> bool:
        """Whether it is made for a cross of two trays.

        Parameters
        ----------
        one_mm, other_mm
            The trays' widths, either way round.

        Returns
        -------
        bool
            True when both are its nominal widths, within 2 %.
        """
        pairs = zip(sorted((one_mm, other_mm)), sorted(self.widths_mm), strict=True)
        return all(abs(got - own) <= _NOMINAL_PCT / 100 * own for got, own in pairs)

    def last_hole_mm(self, width_mm: float) -> float:
        """How far from the plate's center its last hole is, across a tray.

        Parameters
        ----------
        width_mm
            The tray's width.

        Returns
        -------
        float
            The distance: the holes reach the tray's sides, or as near as their spacing allows.
        """
        side = width_mm / 2 * (1 + _NOMINAL_PCT / 100)
        return self.hole_pitch_mm * math.floor(side / self.hole_pitch_mm)


def kits() -> tuple[BridgeKit, ...]:
    """Every kit of ``data/tray_bridges.toml``."""
    series = data.by_slug("tray_bridges", "series")
    shared = ("maker", "thickness_mm", "past_tray_mm", "edge_radius_mm", "edge_drop_mm", "posts",
              "post_height_mm", "post_width_mm", "post_head_mm", "hole_pitch_mm",
              "estimated")  # fmt: skip
    out = []
    for r in data.rows("tray_bridges", "kit"):
        one, other = r["widths_mm"]
        own = {k: series[r["series"]][k] for k in shared}
        out.append(BridgeKit(slug=r["slug"], part=r["part"], widths_mm=(one, other),
                             source=r["source"], note=r.get("note", ""), **own))  # fmt: skip
    return tuple(out)


def kits_for(one_mm: float, other_mm: float) -> list[BridgeKit]:
    """The kits made for a cross of two trays.

    Parameters
    ----------
    one_mm, other_mm
        The trays' widths, either way round.

    Returns
    -------
    list[BridgeKit]
        Them; empty when no maker in the data lists one, so the plate would be made to order.
    """
    return [k for k in kits() if k.fits(one_mm, other_mm)]
