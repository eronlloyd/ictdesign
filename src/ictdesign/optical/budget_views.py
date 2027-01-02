"""The optical budgets drawn: a link's losses stacked along a dB scale against its budget, and the
power at the transmitter and the receiver along a dBm scale against the receiver's range. From the
results of ``budget.calculate_loss`` and ``budget.calculate_power``.

>>> from ictdesign.optical import budget
>>> link = budget.calculate_loss(budget.LossInput(1310, 10, budget_db=6.5))
>>> loss_bar(link).title
'Loss budget of the optical path'
"""

from __future__ import annotations

import math
from collections.abc import Iterator

from ..draw import Drawing, Line, Rect, Style, Text, standard_layers
from ..draw.graph import PALETTE
from ..precision import EPS, fmt
from .budget import LossResult, PowerResult

__all__ = ["LOSS_COLORS", "loss_bar", "power_levels"]

#: The color of each part of a loss budget, by the key of its ``LossItem``, and of the cable margin.
LOSS_COLORS = {"fiber": PALETTE[0], "connectors": PALETTE[1], "splices": PALETTE[2],
               "splitter": PALETTE[3], "other": PALETTE[4], "margin": "#b9b8b2"}  # fmt: skip
_INK, _MUTED = "#0b0b0b", "#52514e"
_PASS, _FAIL = "#1a7f4b", "#b42318"
_WIDTH = 155.0  # mm, either drawing; each scale is inset from its ends
_X1, _X2 = 6.0, _WIDTH - 6.0
_TEXT, _SMALL = 3.25, 3.0  # mm
_STEPS = (0.5, 1, 2, 5, 10, 20, 50, 100)


def _step(span: float, most: int) -> float:
    """The round step that divides ``span`` into no more than ``most``."""
    return next((s for s in _STEPS if span / s <= most), _STEPS[-1])


def _drawing(height: float, title: str, desc: str, styles: dict[str, Style]) -> Drawing:
    return Drawing(
        view=(0, 0, _WIDTH, height), title=title, desc=desc, units="mm", stroke=0.25, font=_SMALL,
        layers=standard_layers("equipment", "labels", "dimensions"),
        styles={
            "axis": Style(stroke=_MUTED), "tick": Style(color=_MUTED),
            "axis-title": Style(color=_MUTED), "ink": Style(stroke=_INK, width=0.5),
            "ink-text": Style(color=_INK),
            "pass": Style(stroke=_PASS, width=0.5, dash=True),
            "fail": Style(stroke=_FAIL, width=0.5, dash=True), **styles,
        },
    )  # fmt: skip


def _axis(ticks: list[tuple[float, float]], y: float) -> Iterator[Line | Text]:
    yield Line(_X1, y, _X2, y, layer="dimensions", style="axis")
    for x, value in ticks:
        yield Line(x, y, x, y + 1.25, layer="dimensions", style="axis")
        yield Text(x, y + 3.75, f"{value:g}", _SMALL, layer="labels", style="tick")


def loss_bar(result: LossResult) -> Drawing:
    """A link's losses end to end on a dB scale, from S to R: a part for each kind of loss, then the
    cable margin, with the link's own loss and its budget marked.

    Parameters
    ----------
    result
        The link, from ``budget.calculate_loss``.

    Returns
    -------
    Drawing
        The bar, 155 mm wide. The parts are in the colors of ``LOSS_COLORS``, in styles named
        ``seg-`` and the part's key.
    """
    peak = max(result.total_db, result.budget_db or 0.0)
    step = _step(peak * 1.05, 6)
    most = max(step, math.ceil(peak * 1.02 / step) * step)
    scale = (_X2 - _X1) / most
    parts: list[tuple[str, str, float]] = [
        (i.key, i.label, i.loss_db) for i in result.items if i.loss_db > 0
    ]
    if result.margin_db > 0:
        parts.append(("margin", "Cable margin", result.margin_db))

    desc = f"Loss {fmt(result.nominal_db, 'loss_db')}"
    if result.budget_db is not None:
        desc += f" against a budget of {fmt(result.budget_db, 'budget_db')}"
    desc += ", made up of " + ", ".join(
        f"{label.lower()} {fmt(loss, 'loss_db')}" for _, label, loss in parts
    )
    styles = {f"seg-{key}": Style(fill=color) for key, color in LOSS_COLORS.items()}
    styles |= {"track": Style(fill="#f4f3ef"), "seg-text": Style(color="#ffffff"),
               "seg-text-dark": Style(color=_INK)}  # fmt: skip
    d = _drawing(42.5, "Loss budget of the optical path", f"{desc}.", styles)
    y, high = 15.5, 9.5
    d.add(Text(_X1, 5.5, "Attenuation of the optical path from S to R (dB)", _SMALL,
               anchor="start", layer="labels", style="axis-title"),
          Rect(_X1, y, _X2 - _X1, high, layer="equipment", style="track"))  # fmt: skip
    x = _X1
    for key, label, loss in parts:
        wide = loss * scale
        d.add(Rect(x, y, wide, high, layer="equipment", style=f"seg-{key}",
                   title=f"{label}: {fmt(loss, 'loss_db')}"))  # fmt: skip
        if wide >= 10:
            dark = key in ("splitter", "margin")
            d.add(Text(x + wide / 2, y + high / 2, f"{loss:.1f}", _TEXT, layer="labels",
                       style="seg-text-dark" if dark else "seg-text"))  # fmt: skip
        x += wide

    axis = y + high + 2
    d.add(*_axis([(_X1 + i * step * scale, i * step) for i in range(round(most / step) + 1)], axis))
    lost = _X1 + result.nominal_db * scale  # the margin after it is kept, not lost
    d.add(Line(lost, y - 2, lost, y + high + 1, layer="dimensions", style="ink"),
          Text(lost, y - 4, fmt(result.nominal_db, "loss_db"), _TEXT, layer="labels",
               anchor="end" if lost > _WIDTH - 17 else "middle", style="ink-text"))  # fmt: skip
    if result.budget_db is not None:
        at = _X1 + result.budget_db * scale
        d.add(Line(at, y - 2, at, axis + 6, layer="dimensions",
                   style="pass" if result.passes else "fail"),
              Text(at, axis + 8.5, f"Budget {fmt(result.budget_db, 'budget_db')}", _SMALL,
                   anchor="end" if at > _WIDTH - 22 else "middle", layer="labels",
                   style="ink-text"))  # fmt: skip
    return d


def _dbm(level_dbm: float, unit: bool = True) -> str:
    return fmt(level_dbm, "level_dbm", unit, places=2)


def _between(low_dbm: float, high_dbm: float) -> str:
    if math.isclose(low_dbm, high_dbm, abs_tol=EPS):
        return _dbm(low_dbm)
    return f"{_dbm(low_dbm, False)} to {_dbm(high_dbm)}"


def power_levels(result: PowerResult) -> Drawing:
    """The power launched at S and, when the path's attenuation is known, the power received at R,
    on one dBm scale with the range the receiver works in between its sensitivity and overload.

    Parameters
    ----------
    result
        The equipment and its path, from ``budget.calculate_power``.

    Returns
    -------
    Drawing
        The levels, 155 mm wide.
    """
    i = result.inp
    ends = [i.launch_power_min_dbm, i.launch_power_max_dbm, i.rx_sensitivity_dbm, i.rx_overload_dbm]
    received = None
    if result.rx_power_min_dbm is not None and result.rx_power_max_dbm is not None:
        received = (result.rx_power_min_dbm, result.rx_power_max_dbm)
        ends += received
    low, high = min(ends), max(ends)
    pad = max(2.0, (high - low) * 0.08)
    step = _step(high - low + 2 * pad, 8)
    low, high = math.floor((low - pad) / step) * step, math.ceil((high + pad) / step) * step

    def at(level_dbm: float) -> float:
        return _X1 + (level_dbm - low) / (high - low) * (_X2 - _X1)

    desc = (f"Launched power {_between(i.launch_power_min_dbm, i.launch_power_max_dbm)}; receiver "
            f"sensitivity {_dbm(i.rx_sensitivity_dbm)} and overload "
            f"{_dbm(i.rx_overload_dbm)}. The budget allows "
            f"{fmt(result.min_attenuation_db, 'loss_db', False)} to "
            f"{fmt(result.max_attenuation_db, 'loss_db')} of attenuation.")  # fmt: skip
    if received:
        desc += f" Received power is {_between(*received)}."
    d = _drawing(64, "Power levels from the transmitter to the receiver", desc, {
        "zone-window": Style(fill=PALETTE[2], opacity=0.22),
        "zone-weak": Style(fill=_FAIL, opacity=0.12),
        "zone-overload": Style(fill=_FAIL, opacity=0.12),
        "limit": Style(stroke=_FAIL, width=0.35, dash=True),
        "floor": Style(stroke=PALETTE[3], width=0.35, dash=True),
        "link": Style(stroke=_MUTED, dash=True),
        "tx-bar": Style(fill=PALETTE[0]), "rx-pass": Style(fill=_PASS),
        "rx-fail": Style(fill=_FAIL),
    })  # fmt: skip
    sent, bar, zone, tall = 7.5, 5.5, 24.5, 18.5  # the launched bar's top, the zones' top, heights
    got, axis = zone + 3.5, zone + tall + 10

    sensitivity, overload = at(i.rx_sensitivity_dbm), at(i.rx_overload_dbm)
    for a, b, name, label in ((_X1, sensitivity, "weak", "too weak"),
                              (sensitivity, overload, "window", "receiver range"),
                              (overload, _X2, "overload", "overload")):  # fmt: skip
        d.add(Rect(a, zone, max(b - a, 0), tall, layer="equipment", style=f"zone-{name}"))
        if b - a > 20:
            d.add(Text(b - 2, zone + tall - 2.5, label, 2.75, anchor="end", layer="labels",
                       style="axis-title"))  # fmt: skip
    # Each is named on its own side of the receiver's range, or over it near the drawing's edge.
    before = "end" if sensitivity > 28 else "start"
    after = "start" if overload < _WIDTH - 22 else "end"
    marks = [
        (sensitivity, f"Sensitivity {_dbm(i.rx_sensitivity_dbm, False)}", before, "limit", 3.0),
        (overload, f"Overload {_dbm(i.rx_overload_dbm, False)}", after, "limit", 3.0),
    ]
    floor = i.rx_sensitivity_dbm + i.path_penalty_db + i.margin_db
    if floor > i.rx_sensitivity_dbm:
        marks.append((at(floor), f"+ penalty & margin {_dbm(floor, False)}", "start",
                      "floor", 6.5))  # fmt: skip
    for x, label, anchor, style, under in marks:
        d.add(Line(x, zone, x, zone + tall + 1, layer="dimensions", style=style),
              Text(x, zone + tall + under, label, _SMALL, anchor=anchor, layer="labels",
                   style="axis-title"))  # fmt: skip

    def level(a: float, b: float, y: float, text: str, style: str, text_y: float) -> None:
        """A bar for a range of power, named from whichever end has room for the text."""
        left, wide = at(a), max(at(b) - at(a), 0.75)
        start = at(b) < _WIDTH * 0.55
        d.add(Rect(left, y, wide, bar, layer="equipment", style=style),
              Text(left if start else left + wide, text_y, f"{text}: {_between(a, b)}", _SMALL,
                   anchor="start" if start else "end", layer="labels",
                   style="ink-text"))  # fmt: skip

    if received:
        for a, b in ((i.launch_power_max_dbm, received[1]), (i.launch_power_min_dbm, received[0])):
            d.add(Line(at(a), sent + bar, at(b), got, layer="dimensions", style="link"))
        level(*received, got, "Received at R", "rx-pass" if result.passes else "rx-fail",
              got + bar + 3)  # fmt: skip
        most, least = i.attenuation_max_db or 0.0, i.attenuation_min_db
        loss = fmt(most, "loss_db")
        if least is not None and not math.isclose(least, most, abs_tol=EPS):
            loss = f"{fmt(least, 'loss_db', False)} to −{loss}"
        middle = (at(i.launch_power_min_dbm) + at(received[0])) / 2
        d.add(Text(middle - 3, (sent + bar + got) / 2 - 2.5,
                   f"−{loss}", _SMALL, anchor="end", layer="labels", style="ink-text"))  # fmt: skip
    level(i.launch_power_min_dbm, i.launch_power_max_dbm, sent, "Launched at S", "tx-bar",
          sent - 2.5)  # fmt: skip
    n = round((high - low) / step)
    d.add(*_axis([(at(low + j * step), low + j * step) for j in range(n + 1)], axis),
          Text(_X2, axis + 7.5, "Mean power (dBm)", _SMALL, anchor="end", layer="labels",
               style="axis-title"))  # fmt: skip
    return d
