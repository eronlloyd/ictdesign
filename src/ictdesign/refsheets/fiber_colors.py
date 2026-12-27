"""Reference sheet: the fiber color code, TIA-598's twelve colors for fibers and buffer tubes,
the tracer stripes that number positions 13 to 48, how a fiber is found in a cable by its tube
and color, and the premises jacket colors, all from ``cabling.splices`` and
``data/fiber_colors.toml``."""

import math

from ..cabling.splices import FiberCable, color_of, color_sources, colors, hex_of, strand
from ..data import rows as data_rows
from ..draw import INK, MUTED, Circle, Drawing, Line, Rect, Text
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

OUTLINE = "#8f8e84"  # round every swatch, so white shows on the paper
EXAMPLE = (144, 37)  # fibers in the cable, the fiber found
ROW_MM = 13.0
FONT_MM = 4.2
GROUPS = (2, 3, 4)  # the striped groups: positions 13-24, 25-36 and 37-48


def stripe_heading(group: int) -> str:
    """What a striped group is called, from the data: its positions and its stripe.

    Parameters
    ----------
    group
        The group, from 1.

    Returns
    -------
    str
        The heading.

    Examples
    --------
    >>> stripe_heading(2)
    '13–24: black stripe'
    """
    lo = (group - 1) * 12 + 1
    _, stripe = color_of(lo)  # the stripe on blue, the group's first color
    return f"{lo}–{lo + 11}: {stripe.lower()} stripe"


def _tube_words(s) -> str:
    """A strand's tube color in words: ``blue`` or ``blue with a black stripe``."""
    stripe = f" with a {s.tube_stripe.lower()} stripe" if s.tube_stripe else ""
    return f"{s.tube_color.lower()}{stripe}"


def _fiber(x: float, y: float, w: float, h: float, color: str, stripe: str) -> list:
    """A fiber seen from the side: its color, and its tracer stripe along it, if any."""
    out: list = [Rect(x, y, w, h, rx=h / 2, fill=hex_of(color), stroke=OUTLINE, width=0.25)]
    if stripe:  # edged in ink where it is the fiber's own color, so it still shows
        edge = INK if stripe == color else hex_of(stripe)
        out.append(Rect(x + h / 2, y + h * 0.38, w - h, h * 0.24, fill=hex_of(stripe),
                        stroke=edge, width=0.12 if stripe == color else 0.05))  # fmt: skip
    return out


def chart_drawing() -> Drawing:
    """Twelve rows, one per color: its swatch, number, name and abbreviation, then the same
    color striped as positions 12, 24 and 36 further on."""
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="Fiber color code")
    bar_w, bar_x0, step = 34.0, 92.0, 44.0
    d.add(Text(0, 0, "Fibers and tubes 1–12", FONT_MM * 1.3, color=INK, anchor="start",
               valign="top"))  # fmt: skip
    for j, g in enumerate(GROUPS):
        d.add(Text(bar_x0 + j * step, 0, stripe_heading(g), FONT_MM * 0.95, color=MUTED,
                   anchor="start", valign="top"))  # fmt: skip
    top = 12.0
    for k, (name, abbr, hx) in enumerate(colors()):
        y = top + k * ROW_MM
        d.add(Circle(6, y + 4, 4.5, fill=hx, stroke=OUTLINE, width=0.3))
        d.add(Text(15, y + 4, f"{k + 1}", FONT_MM * 1.2, color=INK, anchor="start",
                   valign="middle"))  # fmt: skip
        d.add(Text(27, y + 4, name, FONT_MM * 1.2, color=INK, anchor="start", valign="middle"))
        d.add(Text(62, y + 4, abbr, FONT_MM, color=MUTED, anchor="start", valign="middle"))
        for j, g in enumerate(GROUPS):
            pos = (g - 1) * 12 + k + 1
            color, stripe = color_of(pos)
            x = bar_x0 + j * step
            d.add(*_fiber(x + 9, y + 1.5, bar_w - 9, 5.0, color, stripe))
            d.add(Text(x, y + 4, f"{pos}", FONT_MM, color=MUTED, anchor="start",
                       valign="middle"))  # fmt: skip
    return d.fit(1)


def example_drawing(fibers: int = EXAMPLE[0], fiber: int = EXAMPLE[1]) -> Drawing:
    """How fiber ``fiber`` of a cable of ``fibers`` (12 a tube) is found: the tubes in a ring
    with its tube marked, then that tube's fibers with it marked, and the working in words.

    Parameters
    ----------
    fibers
        The cable's fiber count.
    fiber
        The fiber to find.

    Returns
    -------
    Drawing
        The worked example.
    """
    cable = FiberCable("Example", fibers)
    s = strand(cable, fiber)
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="Finding a fiber")
    d.add(Text(0, 0, f"Finding fiber {fiber} of a {fibers}-fiber cable", FONT_MM * 1.3,
               color=INK, anchor="start", valign="top"))  # fmt: skip
    cx, cy, ring = 30.0, 48.0, 22.0
    for t in range(1, cable.tubes + 1):
        a = 2 * math.pi * (t - 1) / cable.tubes - math.pi / 2
        tx, ty = cx + ring * math.cos(a), cy + ring * math.sin(a)
        mine = t == s.tube
        color, _ = color_of(t)
        d.add(Circle(tx, ty, 5.2 if mine else 4.2, fill=hex_of(color), stroke=INK if mine
                     else OUTLINE, width=0.8 if mine else 0.3))  # fmt: skip
        d.add(Text(cx + (ring + 9.5) * math.cos(a), cy + (ring + 9.5) * math.sin(a), f"{t}",
                   FONT_MM * 0.9, color=INK if mine else MUTED, valign="middle"))  # fmt: skip
    d.add(Circle(cx, cy, 8, fill="#c9c8c2", stroke=OUTLINE, width=0.3))
    # The tube opened up: its fibers side by side, the one found marked.
    x0, y0 = 70.0, 24.0
    d.add(Text(x0, y0 - 6, f"Tube {s.tube} ({s.tube_label.lower()}) opened", FONT_MM,
               color=MUTED, anchor="start", valign="top"))  # fmt: skip
    per = cable.fibers_per_tube
    for k in range(1, per + 1):
        color, stripe = color_of(k)
        y = y0 + (k - 1) * 4.6
        mine = (s.tube - 1) * per + k == fiber
        d.add(*_fiber(x0 + 7, y, 34, 3.4, color, stripe))
        d.add(Text(x0, y + 1.7, f"{(s.tube - 1) * per + k}", FONT_MM * 0.85,
                   color=INK if mine else MUTED, anchor="start", valign="middle"))  # fmt: skip
        if mine:
            d.add(Rect(x0 - 1.5, y - 1.0, 44, 5.4, rx=1.2, fill="none", stroke=INK, width=0.6))
    lines = (
        f"Tube: fiber {fiber} lies in tube {s.tube} of {cable.tubes}, as each tube holds "
        f"{per}: {_tube_words(s)}, the color of position {s.tube}.",
        f"Fiber: it is fiber {fiber - (s.tube - 1) * per} in that tube: "
        f"{s.color.lower()}{' with a ' + s.stripe.lower() + ' stripe' if s.stripe else ''}.",
    )
    y = 84.0
    for line in lines:
        d.add(Text(0, y, line, FONT_MM * 0.95, color=INK, anchor="start", valign="top"))
        y += 6.5
    return d.fit(1)


def _jacket_groups() -> list[tuple[str, str, list[str]]]:
    """(color name, hex, fiber types) for each premises jacket color, in data order."""
    found: dict[str, tuple[str, list[str]]] = {}
    for r in data_rows("fiber_colors", "jacket"):
        if "-" not in r["slug"]:
            continue  # the bare smf and mmf rows repeat a grade's color
        found.setdefault(r["name"], (r["hex"], []))[1].append(r["slug"].split("-")[1].upper())
    return [(name, hx, kinds) for name, (hx, kinds) in found.items()]


def jackets_drawing() -> Drawing:
    """A swatch for each premises jacket color, with the fiber types it marks."""
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="Jacket colors")
    d.add(Text(0, 0, "Premises jacket colors", FONT_MM * 1.3, color=INK, anchor="start",
               valign="top"))  # fmt: skip
    for k, (name, hx, kinds) in enumerate(_jacket_groups()):
        x = k * 38.0
        d.add(Rect(x, 10, 30, 8, rx=4, fill=hx, stroke=OUTLINE, width=0.3))
        d.add(Text(x, 23, name, FONT_MM, color=INK, anchor="start", valign="top"))
        d.add(Text(x, 29, ", ".join(kinds), FONT_MM * 0.9, color=MUTED, anchor="start",
                   valign="top"))  # fmt: skip
    return d.fit(1)


def fiber_colors_drawing() -> Drawing:
    """The color chart on the left; the worked example and the jacket colors on the right."""
    from ..draw import Group, translate

    chart, example, jackets = chart_drawing(), example_drawing(), jackets_drawing()
    cw, ch = chart.view[2], chart.view[3]
    ew, eh = example.view[2], example.view[3]
    jw, jh = jackets.view[2], jackets.view[3]
    gap = 16.0
    right = max(ew, jw)
    h = max(ch, eh + gap + jh)
    d = Drawing(view=(0, 0, cw + gap + right, h), units="mm", stroke=0.25, font=FONT_MM,
                title="Fiber color code")  # fmt: skip
    for sub, x, y in ((chart, 0.0, 0.0), (example, cw + gap, 0.0),
                      (jackets, cw + gap, eh + gap)):  # fmt: skip
        vx, vy = sub.view[0], sub.view[1]
        d.add(Group(tuple(sub.items), translate(x - vx, y - vy)))
    d.add(Line(cw + gap / 2, 0, cw + gap / 2, h, stroke="#d6d5cf", width=0.3))
    return d


# --- data ------------------------------------------------------------------------------------


def position_table() -> DataTable:
    """A row for each position of the code, 1 to 48: its color, stripe, abbreviation and the
    color shown for it.

    >>> t = position_table()
    >>> t.rows[13]["color"], t.rows[13]["stripe"], t.rows[19]["stripe"]
    ('Orange', 'Black', 'Yellow')
    """
    abbrs = {name: abbr for name, abbr, _ in colors()}
    found = {r["name"]: r["source"] for r in data_rows("fiber_colors", "color")}
    stripes = {r["group"]: r["source"] for r in data_rows("fiber_colors", "stripe")}
    rows: list[Row] = []
    for pos in range(1, 49):
        color, stripe = color_of(pos)
        group = (pos - 1) // 12 + 1
        source = found[color] if group == 1 else f"{found[color]}; stripe: {stripes[group]}"
        rows.append({"id": f"position-{pos}", "name": f"Position {pos}", "position": pos,
                     "color": color, "stripe": stripe or None, "abbr": abbrs[color],
                     "hex": hex_of(color), "source": source})  # fmt: skip
    return DataTable("positions", "Fiber and tube colors", "name",
                     (Field("name", "Position"), Field("position", "Number"),
                      Field("color", "Color"), Field("stripe", "Tracer stripe"),
                      Field("abbr", "Abbreviation"),
                      Field("hex", "Color shown (not part of the standard)")),
                     tuple(rows))  # fmt: skip


def jacket_table() -> DataTable:
    """A row for each fiber type with a premises jacket color.

    >>> jacket_table().rows[2]["color"]
    'Yellow'
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"jacket-{r['slug']}", "name": r["slug"].upper().replace("-", " "),
         "fiber_type": r["slug"], "color": r["name"], "hex": r["hex"], "source": r["source"]}
        for r in data_rows("fiber_colors", "jacket"))  # fmt: skip
    return DataTable("jackets", "Premises jacket colors", "name",
                     (Field("name", "Fiber type"), Field("fiber_type", "NetBox cable type"),
                      Field("color", "Jacket color"),
                      Field("hex", "Color shown (not part of the standard)")), rows)  # fmt: skip


def fiber_color_code() -> ReferenceSheet:
    """TIA-598's twelve colors, the stripes for 13 to 48, finding a fiber by tube and color,
    and the jacket colors, from ``cabling.splices``.

    >>> s = fiber_color_code()
    >>> s.title
    'Fiber color code: 12 colors, tracer stripes and finding a fiber'
    """
    fibers, fiber = EXAMPLE
    s = strand(FiberCable("Example", fibers), fiber)
    names = [c[0].lower() for c in colors()]
    alt = (
        "The TIA-598 fiber and tube colors in order: "
        + ", ".join(f"{k + 1} {n}" for k, n in enumerate(names))
        + ". Positions 13 to 48 repeat them with a stripe: "
        + "; ".join(stripe_heading(g) for g in GROUPS)
        + f" (black fibers take a {color_of(20)[1].lower()} stripe instead). "
        + f"Worked example: fiber {fiber} of a {fibers}-fiber cable with 12 fibers a tube is "
        f"in tube {s.tube}, {_tube_words(s)}, and is the {s.color.lower()} fiber in it. "
        + "Premises jacket colors: "
        + "; ".join(f"{n.lower()} for {', '.join(k)}" for n, _, k in _jacket_groups())
        + "."
    )
    return ReferenceSheet(
        slug="fiber-color-code",
        title="Fiber color code: 12 colors, tracer stripes and finding a fiber",
        lede=(
            "The same twelve colors number the fibers in a tube and the tubes in a cable, so "
            "any fiber is named by two colors: its tube's and its own."
        ),
        body=fiber_colors_drawing(),
        alt=alt,
        notes=(
            "Colors on screen and paper are a display choice; match fibers against a color "
            "card. A cable with more than 12 tubes also groups them under colored binders, "
            "which this sheet doesn't show.",
        ),
        sources=(
            *color_sources(),
            *dict.fromkeys(r["source"] for r in data_rows("fiber_colors", "jacket")),
        ),
        verify=("TIA-598-D (#81)",),
        formats=("wide", "letter", "a4"),
        data=(position_table(), jacket_table()),
        category="Fiber and optical",
        revision=2,  # the ictdesign.dev logo in the footer
    )
