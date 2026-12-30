"""Reference sheet: where the clearances of aerial communication plant are measured, and which
rule each comes from. It cites the rules (``data/aerial_clearances.toml`` gives their values as
public bulletins restate them, for ``pathways.aerial``); it doesn't reproduce the code's
tables."""

from ..draw import INK, MUTED, Drawing, Line, Polyline, Rect, Text
from ..pathways.aerial import clearance_states, separation, surface
from .data import DataTable, Field
from .layout import ReferenceSheet

FONT_MM = 4.2
W_MM, H_MM = 420.0, 190.0  # the diagram
_GRADE_Y = 170.0
_POLE_X = (40.0, 330.0)
_TOP_Y = 18.0
_SUPPLY_Y, _NEUTRAL_Y, _STRAND_Y, _SECOND_Y = 30.0, 48.0, 78.0, 90.0
_SAG_MM = 46.0  # how far the strand hangs at mid-span, as drawn
SUPPLY = "#e4002b"
COMMUNICATION = "#ff8200"


def _rule(source: str) -> str:
    """The rule a row cites: the source up to "as" (``NESC Rule 235C``, ``NESC Table 232-1``)."""
    return source.split(" as ")[0].split(":")[0].strip()


def _arrow(d: Drawing, x: float, y0: float, y1: float) -> None:
    """A dimension between two heights at ``x``, with ticks at its ends."""
    d.add(Line(x, y0, x, y1, stroke=INK, width=0.35))
    for y in (y0, y1):
        d.add(Line(x - 2.5, y, x + 2.5, y, stroke=INK, width=0.35))


def _note(d: Drawing, x: float, y: float, title: str, rule: str, anchor: str = "start") -> None:
    """A dimension's note: what it is, one line per ``;``-separated part, then its rule."""
    lines = title.split("; ")
    for k, line in enumerate(lines):
        d.add(Text(x, y + k * FONT_MM * 1.3, line, FONT_MM, anchor=anchor, color=INK))
    d.add(Text(x, y + len(lines) * FONT_MM * 1.3, rule, FONT_MM * 0.9, anchor=anchor,
               color=MUTED))  # fmt: skip


def citations() -> list[tuple[str, str]]:
    """What each dimension on the sheet is and the rule it comes from, in the order drawn.

    >>> citations()[0]
    ('Below supply conductors, at the pole', 'NESC Rule 235C')
    """
    states = "; ".join(s.label for s in clearance_states())
    return [
        ("Below supply conductors, at the pole", _rule(separation("supply").source)),
        ("Below a grounded neutral, at the pole", _rule(separation("neutral").source)),
        ("From another communication attachment", "the pole owner's specification"),
        ("Over a road, at the lowest point of the sag", _rule(surface("road").source)),
        (f"At the sag of the worse of:; {states}", _rule(clearance_states()[0].source)),
    ]  # fmt: skip


IDS = ("below-supply", "below-neutral", "between-communication", "over-road", "sag-state")


def citation_table() -> DataTable:
    """A row for each clearance on the sheet, with the rule it comes from and no value.

    >>> row = citation_table().rows[3]
    >>> row["id"], row["rule"]
    ('over-road', 'NESC Table 232-1')
    """
    rows = tuple({"id": i, "clearance": what.replace(":; ", " ").replace("; ", " or "),
                  "rule": rule, "source": rule}
                 for i, (what, rule) in zip(IDS, citations(), strict=True))  # fmt: skip
    return DataTable("clearances", "Aerial clearances", "clearance",
                     (Field("clearance", "Clearance"), Field("rule", "Rule")), rows)  # fmt: skip


def clearances_drawing() -> Drawing:
    """Two joint use poles with supply above and communication below, the strand sagging
    between them over a road, and each clearance marked with the rule it comes from."""
    d = Drawing(view=(0, 0, W_MM, H_MM), units="mm", stroke=0.3, font=FONT_MM,
                title="Aerial communication clearances")  # fmt: skip
    d.add(Line(0, _GRADE_Y, W_MM - 80, _GRADE_Y, stroke=INK, width=0.5))
    d.add(Rect(110, _GRADE_Y - 1.5, 150, 3, fill="#bdbab2", stroke="none"))
    d.add(Text(185, _GRADE_Y + 7, "Road", FONT_MM, color=MUTED))
    for x in _POLE_X:
        d.add(Rect(x - 2.5, _TOP_Y, 5, _GRADE_Y - _TOP_Y, fill="#8a6d4b", stroke=INK, width=0.3))
        d.add(Line(x - 14, _SUPPLY_Y, x + 14, _SUPPLY_Y, stroke=SUPPLY, width=0.6))
        d.add(Line(x - 9, _NEUTRAL_Y, x + 9, _NEUTRAL_Y, stroke=SUPPLY, width=0.6))
        d.add(Line(x - 6, _SECOND_Y, x + 6, _SECOND_Y, stroke=COMMUNICATION, width=0.6))
    mid = (_POLE_X[0] + _POLE_X[1]) / 2
    n = 24
    pts = []
    for k in range(n + 1):  # a parabola between the attachments
        t = k / n
        x = _POLE_X[0] + t * (_POLE_X[1] - _POLE_X[0])
        pts.append((x, _STRAND_Y + 4 * _SAG_MM * t * (1 - t)))
    d.add(Polyline(tuple(pts), stroke=COMMUNICATION, width=0.8))
    span = _POLE_X[1] - _POLE_X[0]
    supply = [(_POLE_X[0] + k / n * span, _SUPPLY_Y + 0.6 * 4 * _SAG_MM * (k / n) * (1 - k / n))
              for k in range(n + 1)]  # fmt: skip
    d.add(Polyline(tuple(supply), stroke=SUPPLY, width=0.6))
    d.add(Text(_POLE_X[0] - 16, _SUPPLY_Y, "Supply", FONT_MM * 0.9, anchor="end", color=SUPPLY))
    d.add(Text(_POLE_X[0] - 11, _NEUTRAL_Y, "Neutral", FONT_MM * 0.9, anchor="end", color=SUPPLY))
    d.add(Text(_POLE_X[0] - 8, _SECOND_Y, "Communication", FONT_MM * 0.9, anchor="end",
               color=COMMUNICATION))  # fmt: skip
    d.add(Text(_POLE_X[0] - 8, _STRAND_Y, "Strand", FONT_MM * 0.9, anchor="end",
               color=COMMUNICATION))  # fmt: skip
    rows = citations()
    x = _POLE_X[1] + 10
    _arrow(d, x, _SUPPLY_Y, _STRAND_Y)
    _note(d, x + 9, _SUPPLY_Y + 5, *rows[0])
    _arrow(d, x + 4, _NEUTRAL_Y, _STRAND_Y)
    _note(d, x + 9, _NEUTRAL_Y + 9, *rows[1])
    _arrow(d, x, _STRAND_Y, _SECOND_Y)
    _note(d, x + 9, _SECOND_Y + 2, *rows[2])
    low = _STRAND_Y + _SAG_MM
    _arrow(d, mid, low, _GRADE_Y)
    _note(d, mid + 6, low + 12, *rows[3])
    _note(d, mid - 6, low + 12, *rows[4], anchor="end")
    return d


def aerial_clearances() -> ReferenceSheet:
    """Where aerial communication clearances are measured, each with the rule it comes from,
    from ``data/aerial_clearances.toml``.

    >>> s = aerial_clearances()
    >>> s.title
    'Aerial clearances: where they are measured and which rule sets them'
    """
    rows = citations()
    alt = (
        "Two joint use poles with supply conductors and a neutral at the top and a "
        "communication strand and a second communication attachment below, the strand sagging "
        "between the poles over a road. Dimensions mark: "
        + "; ".join(
            f"{what.replace(':; ', ' ').replace('; ', ' or ')}, {rule}" for what, rule in rows
        )
        + "."
    )
    return ReferenceSheet(
        slug="aerial-clearances",
        revision=3,  # r3: IBM Plex and the new logo
        title="Aerial clearances: where they are measured and which rule sets them",
        lede=(
            "Communication plant rides in the communication space, below supply on a joint "
            "use pole. Its separations are measured at the pole; its clearance over the ground "
            "at the lowest point of the sag, in the worse of the hot and iced states."
        ),
        body=clearances_drawing(),
        alt=alt,
        notes=(
            "This sheet cites the rules and does not give their values: read them in the "
            "edition of the NESC (ANSI C2) the project is under, and in the pole owner's "
            "joint use specification, which often asks more. pathways.aerial checks a design "
            "against the values in data/aerial_clearances.toml.",
        ),
        sources=tuple(dict.fromkeys(rule for _, rule in rows)),
        verify=(
            "the NESC edition the project is under, and the licensing check (#670)",
            "the pole owner's joint use specification",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(citation_table(),),
        category="Outside plant",
    )
