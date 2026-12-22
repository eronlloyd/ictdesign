"""ANSI/TIA-606 identifiers drawn: a port's identifier taken apart, each part colored and named
under it (``anatomy``), and a cable label as it is printed on a tag (``cable_label``), from
``ictdesign.identifiers``.

>>> from ictdesign.identifiers import Panel, Port, Rack, Space
>>> port = Port(Panel(Rack("AD", "02", Space("2TR")), "35"), "01")
>>> [text for text, name, _ in parts(port) if name]
['2', 'TR', 'AD02', '35', '01']
>>> "".join(text for text, _, _ in parts(port)) == str(port)
True
"""

import re

from .draw import Drawing, Line, Rect, Text
from .draw.drawing import INK, MUTED
from .draw.text import text_width
from .identifiers import Port

__all__ = ["LABEL_FILL", "ROLE_COLORS", "anatomy", "anatomy_items", "cable_label", "parts"]

#: Each part's color, by its role.
ROLE_COLORS = {"campus": "#5b5b5b", "building": "#8c6d1f", "floor": "#257de0",
               "space": "#6cbf3c", "rack": "#d2691e", "panel": "#9b4fc4",
               "port": "#14b1b8"}  # fmt: skip
#: A printed label's fill.
LABEL_FILL = "#fff7cc"


def parts(port: Port) -> list[tuple[str, str, str]]:
    """The port's identifier as (text, name, role) pieces in reading order; separators have no
    name or role. A space code that starts with digits gives them as the floor.

    Parameters
    ----------
    port
        The port.

    Returns
    -------
    list[tuple[str, str, str]]
        The pieces; joined, they read as ``str(port)``.
    """
    out: list[tuple[str, str, str]] = []
    rack = port.panel.rack
    space = rack.space
    if space is not None:
        for value, role in ((space.campus, "campus"), (space.building, "building")):
            if value:
                out += [(value, role, role), ("-", "", "")]
        m = re.fullmatch(r"([0-9]+)(.+)", space.code)
        if m:
            out += [(m[1], "floor", "floor"), (m[2], "space", "space")]
        else:
            out.append((space.code, "space", "space"))
        out.append((".", "", ""))
    out.append((rack.tile, "rack: grid column, row", "rack"))
    out.append(("-", "", ""))
    panel = port.panel.unit + (f"_{port.panel.sub}" if port.panel.sub else "")
    out.append((panel, "panel: top unit", "panel"))
    out.append((":", "", ""))
    out.append((port.port + (f"-{port.last}" if port.last else ""), "port", "port"))
    return out


def anatomy_items(port: Port, *, text_mm: float = 11.0, note_mm: float = 3.24) -> list:
    """The shapes of ``anatomy``, its first baseline at y = ``text_mm``, for placing in another
    drawing. Every other name sits a line lower so neighbors don't touch."""
    out: list = []
    x = 0.0
    named = 0
    for text, name, role in parts(port):
        color = ROLE_COLORS.get(role, "")
        w = text_width(text, text_mm)
        out.append(Text(x, text_mm, text, text_mm, color=color or MUTED, anchor="start",
                        valign="baseline"))  # fmt: skip
        if name:
            y = text_mm + 7.5 + (note_mm * 1.6 if named % 2 else 0)
            out.append(Line(x + 0.4, text_mm + 5.5, x + w - 0.4, text_mm + 5.5, stroke=color,
                            width=0.6))  # fmt: skip
            out.append(Line(x + w / 2, text_mm + 5.5, x + w / 2, y + note_mm * 0.2,
                            stroke=color, width=0.25))  # fmt: skip
            out.append(Text(x + w / 2, y + note_mm * 1.1, name, note_mm, color=INK,
                            valign="baseline"))  # fmt: skip
            named += 1
        x += w
    return out


def anatomy(port: Port, *, text_mm: float = 11.0, note_mm: float = 3.24) -> Drawing:
    """A port's identifier, large, each part colored and named under it.

    Parameters
    ----------
    port
        The port.
    text_mm
        The identifier's text size.
    note_mm
        The names' text size.

    Returns
    -------
    Drawing
        In mm.
    """
    d = Drawing(view=(0, 0, 1, 1), units="mm", stroke=0.25, font=note_mm,
                title=f"Identifier {port}")  # fmt: skip
    d.add(*anatomy_items(port, text_mm=text_mm, note_mm=note_mm))
    return d.fit(1)


def cable_label(text: str, x_mm: float = 0.0, y_mm: float = 0.0, *, text_mm: float = 3.24) -> list:
    """A cable label as printed on its tag: the text on a pale tag, its top-left corner at
    (``x_mm``, ``y_mm``).

    Parameters
    ----------
    text
        The label, such as a cable's identifier.
    x_mm, y_mm
        The tag's top-left corner.
    text_mm
        The text size; the tag is that plus 2.8 mm high.

    Returns
    -------
    list
        The tag and its text.
    """
    w = text_width(text, text_mm) + 4
    h = text_mm + 2.76
    return [Rect(x_mm, y_mm, w, h, fill=LABEL_FILL, stroke=INK, width=0.2),
            Text(x_mm + w / 2, y_mm + h / 2, text, text_mm, color=INK)]  # fmt: skip
