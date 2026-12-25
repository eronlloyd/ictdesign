"""Reference sheet: reading an OTDR trace, from ``optical.otdr`` and ``optical.testing``.

The trace is a synthetic shot (``otdr.synthetic``) of a designed campus link: a launch cord,
a patch panel, two lengths of OS2 spliced midway, a bend planted between the splice and the far
panel, the far panel and a receive cord. The whole trace is drawn on top, with the designed
events marked above it; under it a panel zooms in on each kind of event, so its signature
shows: a connection's spike and step, a splice's step, a bend that loses more at 1550 nm than
at 1310 nm, and the end of the fiber. Every value on the sheet is read from the traces.
"""

from ..cabling.catalog import channel
from ..cabling.channels import Channel
from ..draw import Drawing, Text, wrap
from ..draw.drawing import MUTED
from ..optical import otdr, testing
from ..optical.otdr import SyntheticEvent, Trace
from ..optical.otdr.draw import trace_drawing
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

PARTS = (
    "2LCU-2LCU-OS2-150M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B", "fusion-splice-40",
    "2LCU-2LCU-OS2-1.2KM-B", "lc-adapter", "2LCU-2LCU-OS2-150M-B",
)  # fmt: skip
BEND_M = 1950.0
# A macrobend planted in the trace, losing more at the longer wavelength, as a bend does: an
# illustration, not a measured or standard value.
BEND_DB = {1310: 0.1, 1550: 0.6}
PULSE_NS = 30
WHOLE_W_MM, WHOLE_H_MM = 165.0, 58.0  # the whole trace's chart
PANEL_W_MM, PANEL_H_MM = 52.0, 30.0  # each zoomed panel's chart
PANEL_COLS = 2
CAPTION_MM = 2.6
GAP_MM = 6.0
SOURCE = (
    "A synthetic trace (optical.otdr.synthetic) of the designed channel, each event losing half "
    "its ANSI/TIA-568.3-E planning maximum (optical.testing.otdr_events)"
)


def link() -> Channel:
    """The designed campus link the trace shoots."""
    return channel(list(PARTS), "Building 1 to building 2")


def traces() -> dict[int, Trace]:
    """The link shot at 1310 and 1550 nm, with the bend planted, each from its own seed."""
    ch = link()
    return {nm: otdr.synthetic(ch, nm, PULSE_NS, seed=i,
                               extra=[SyntheticEvent(BEND_M, BEND_DB[nm], None, "bend")])
            for i, nm in enumerate(sorted(BEND_DB), 1)}  # fmt: skip


def _at(e) -> float:
    """An event's distance from the A end; every event of a synthetic trace has one."""
    return e.position_m or 0.0


def pulse_m(t: Trace) -> float:
    """How much fiber the trace's pulse spans, one way (``Trace.pulse_length_m``).

    Parameters
    ----------
    t
        The trace.

    Returns
    -------
    float
        The length, in meters.
    """
    return t.pulse_length_m or 0.0


def _what(t: Trace, i: int) -> tuple[str, str]:
    """What event ``i`` of the 1310 nm trace is, and what it looks like on the trace."""
    e = t.events[i]
    pos = f"{_at(e):,.0f} m"
    if i == len(t.events) - 1:
        return (f"End of the fiber at {pos}",
                f"A tall spike, the glass-to-air reflection at {e.reflectance_db:g} dB, then "
                "the trace drops into the noise floor.")  # fmt: skip
    if e.is_reflective:
        return (f"Connection at {pos}",
                f"A spike, its reflection at {e.reflectance_db:g} dB, then a step down of "
                f"{e.loss_db:.2f} dB. For about {pulse_m(t):.0f} m after the spike the trace "
                "can't resolve another event: the dead zone.")  # fmt: skip
    if abs(_at(e) - BEND_M) < 1:
        return (f"Bend at {pos}", "")
    return (f"Splice at {pos}",
            f"A step down of {e.loss_db:.2f} dB with no spike: a fusion splice doesn't "
            "reflect.")  # fmt: skip


def _bend_text(ts: dict[int, Trace]) -> str:
    losses = {nm: next(e.loss_db for e in t.events if abs(_at(e) - BEND_M) < 1)
              for nm, t in ts.items()}  # fmt: skip
    a, b = sorted(losses)
    return (f"A step with no spike, like a splice, but {losses[b]:.2f} dB at {b} nm against "
            f"{losses[a]:.2f} dB at {a} nm: a bend loses more at the longer wavelength. Shoot "
            "both to tell them apart.")  # fmt: skip


def _caption(d: Drawing, x: float, y: float, width: float, text: str) -> float:
    """A panel's caption, wrapped, from (``x``, ``y``); the y under it."""
    for line in wrap(text, CAPTION_MM, width):
        d.add(Text(x, y, line, CAPTION_MM, color=MUTED, anchor="start", valign="top"))
        y += CAPTION_MM * 1.3
    return y - CAPTION_MM * 0.3


def picks(t: Trace) -> list[int]:
    """The events the panels zoom in on: the first connection, the splice, the bend, the end.

    Parameters
    ----------
    t
        The trace.

    Returns
    -------
    list[int]
        The events' indexes.
    """
    events = list(t.events)
    bend = next(i for i, e in enumerate(events) if abs(_at(e) - BEND_M) < 1)
    return [0, 1, bend, len(events) - 1]


def callouts(t: Trace) -> dict[int, str]:
    """Each event of the 1310 nm trace named by what the design put there: the callouts on
    the whole trace.

    >>> callouts(traces()[1310])[2]
    'Splice, 0.15 dB'
    """
    out = {}
    for i, e in enumerate(t.events):
        head = _what(t, i)[0].split(" at ")[0]
        if i == len(t.events) - 1:
            out[e.index] = f"{head}, {e.reflectance_db:g} dB reflection"
        else:
            out[e.index] = f"{head}, {e.loss_db:.2f} dB"
    return out


def otdr_drawing() -> Drawing:
    """The whole 1310 nm trace with the design above it and its event table, beside panels
    zoomed in on a connection, the splice, the bend at both wavelengths and the end, each with
    its caption. Everything is placed from its measured extents with a gap between."""
    ts = traces()
    t = ts[1310]
    whole = trace_drawing(t, expected=testing.otdr_events(link(), 1310), width_mm=WHOLE_W_MM,
                          height_mm=WHOLE_H_MM, callouts=callouts(t),
                          title="The whole trace at 1310 nm, and the instrument's event "
                          "table")  # fmt: skip
    wx, wy, ww, _ = whole.view
    d = Drawing(units="mm", stroke=0.3, font=2.4, title="Reading an OTDR trace",
                styles=dict(whole.styles))  # fmt: skip
    d.add(*_moved(whole, -wx, -wy))
    left = ww + GAP_MM * 1.5
    span = max(60.0, pulse_m(t) * 20)
    cells = []
    for k, i in enumerate(picks(t)):
        pos = _at(t.events[i])
        is_bend = abs(pos - BEND_M) < 1
        head, _ = _what(t, i)
        panel = trace_drawing(t, overlay=ts[1550] if is_bend else None,
                              labels=("1310 nm", "1550 nm"), table=False, summary=False,
                              width_mm=PANEL_W_MM, height_mm=PANEL_H_MM,
                              title=f"{k + 1}. {head}",
                              window_m=(max(0.0, pos - span), pos + span))  # fmt: skip
        cells.append((panel, i))
    cell_w = max(p.view[2] for p, _ in cells)
    y = 0.0
    for row in range(0, len(cells), PANEL_COLS):
        bottom = y
        for col, (panel, i) in enumerate(cells[row : row + PANEL_COLS]):
            x = left + col * (cell_w + GAP_MM)
            px, py, _, ph = panel.view
            d.add(*_moved(panel, x - px, y - py))
            _, text = _what(t, i)
            under = _caption(d, x, y + ph + GAP_MM / 3, cell_w, text or _bend_text(ts))
            bottom = max(bottom, under)
        y = bottom + GAP_MM
    return d.fit(0)


def _moved(src: Drawing, dx: float, dy: float) -> list:
    from ..draw import Group, translate

    return [Group(tuple(src.items), transform=translate(dx, dy))]


def event_table() -> DataTable:
    """Each event of both traces: where it is, its kind, and what it loses and reflects as the
    trace's event table gives it.

    >>> [r["id"] for r in event_table().rows][:3]
    ['1310-1', '1310-2', '1310-3']
    """
    rows: list[Row] = []
    for nm, t in traces().items():
        for i, e in enumerate(t.events):
            head, _ = _what(t, i)
            rows.append({"id": f"{nm}-{e.index}", "name": f"{nm} nm event {e.index}",
                         "what": head.split(" at ")[0], "wavelength_nm": nm,
                         "position_m": round(_at(e), 1), "kind": e.kind,
                         "loss_db": e.loss_db, "reflectance_db": e.reflectance_db or None,
                         "source": SOURCE})  # fmt: skip
    return DataTable("events", "Trace events", "name",
                     (Field("name", "Event"), Field("what", "What it is"),
                      Field("wavelength_nm", "Wavelength", "nm"),
                      Field("position_m", "Distance from A", "m"), Field("kind", "Kind"),
                      Field("loss_db", "Loss", "dB"),
                      Field("reflectance_db", "Reflectance", "dB")), tuple(rows))  # fmt: skip


def reading_an_otdr_trace() -> ReferenceSheet:
    """How to read an OTDR trace: the whole trace of a campus link, then each kind of event
    zoomed in, every value read from the traces.

    >>> s = reading_an_otdr_trace()
    >>> s.title
    'Reading an OTDR trace: what each event looks like'
    >>> s.item("1550-3")[1]["loss_db"]
    0.6
    """
    ts = traces()
    t = ts[1310]
    slope = t.events[0].slope_db_per_km
    connection = t.events[0]
    alt = (
        f"An OTDR trace of a {_at(t.events[-1]) / 1000:.2f} km campus link at 1310 nm: "
        "the backscatter falls slowly along the fiber, with markers at each event and the "
        "designed events above. Four panels zoom in: "
        + "; ".join(f"{h}: {x or _bend_text(ts)}"
                    for h, x in (_what(t, i) for i in (0, 1, 2, len(t.events) - 1)))
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="reading-an-otdr-trace",
        title="Reading an OTDR trace: what each event looks like",
        lede=(
            "An OTDR sends pulses into the fiber and plots the light scattered back against "
            "distance. The line slopes down with the fiber's attenuation, "
            f"{slope:g} dB/km here; each event changes it in its own way."
        ),
        body=otdr_drawing(),
        alt=alt,
        notes=(
            f"A {_at(connection):,.0f} m launch cord keeps the first connection out of the "
            "front panel's dead zone, and a receive cord lets the trace see the far one. "
            "Circles above the trace are the designed events; triangles are reflective events "
            "and open circles non-reflective ones.",
            f"The traces are synthetic, made by the library from the designed link, with a "
            f"bend planted at {BEND_M:,.0f} m; read your own with optical.otdr.read().",
        ),
        sources=(SOURCE,),
        verify=(
            "Telcordia SR-4731 event terms and IEC 61746 (#152, #153)",
            "ANSI/TIA-568.3-E loss allowances (#77)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(event_table(),),
        category="Testing and OTDR",
        # r2: the event tables leave an unstated reflectance blank, not 0.0
        revision=3,  # r3: readings without trailing zeros (precision.fmt)
    )
