"""Reference sheet: MPO polarity methods A, B and C, each channel traced lane by lane through
its parts, from ``cabling.polarity``."""

from ..cabling.polarity import METHODS, Channel, method, polarity_drawing
from ..cabling.splices import color_sources, colors
from ..draw import INK, MUTED, Drawing, Group, Text, translate, wrap
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

SHOWN = ("A", "B", "C")
GAP_MM = 12.0
FONT_MM = 4.0
PART_MM = 30.0  # narrower than the default, so the portrait page can draw it larger


def summary(ch: Channel) -> str:
    """One line on what a channel does: which far port each near port reaches, and its
    problems, if any.

    Parameters
    ----------
    ch
        The channel.

    Returns
    -------
    str
        The line.

    Examples
    --------
    >>> summary(method("A"))
    'Port 1 reaches port 1, and so on for every port; no polarity problems.'
    >>> summary(method("B"))[:30]
    'Ports reach 1 → 6, 2 → 5, 3 → '
    """
    pairs = ch.pairs()
    same = all(a == b for a, b in pairs)
    reach = (
        "Port 1 reaches port 1, and so on for every port"
        if same
        else "Ports reach " + ", ".join(f"{a} → {b}" for a, b in pairs)
    )
    problems = ch.problems()
    tail = "no polarity problems" if not problems else "; ".join(p.message for p in problems)
    return f"{reach}; {tail}."


def heading(name: str) -> str:
    """A method's parts in words (its transitions are Type-A, as the sheet's lede says).

    Parameters
    ----------
    name
        The method.

    Returns
    -------
    str
        The heading.

    Examples
    --------
    >>> heading("A")
    'Method A: Type-A trunk, KU-KD adapters, A-to-B and A-to-A cords'
    """
    m = METHODS[name]
    cords = (
        "A-to-B cords"
        if m.cords[0] == m.cords[1] == "A-to-B"
        else f"{m.cords[0]} and {m.cords[1]} cords"
    )
    return f"Method {name}: Type-{m.trunk} trunk, {m.keying} adapters, {cords}"


SOURCE = (
    "ictdesign cabling.polarity: methods built from the parts ANSI/TIA-568.3-E names for "
    "each, each traced end to end"
)


def method_table(names: tuple[str, ...] = SHOWN) -> DataTable:
    """A row for each method: its parts, and which far port each near port reaches.

    Parameters
    ----------
    names
        The methods.

    Returns
    -------
    DataTable
        The table.

    Examples
    --------
    >>> method_table().rows[1]["ports"]
    '1 → 6, 2 → 5, 3 → 4, 4 → 3, 5 → 2, 6 → 1'
    """
    rows: list[Row] = []
    for n in names:
        m, ch = METHODS[n], method(n)
        problems = ch.problems()
        rows.append({"id": f"method-{n.lower()}", "name": f"Method {n}",
                     "trunk": f"Type-{m.trunk}", "adapters": m.keying,
                     "transitions": f"Type-{m.transition}", "near_cord": m.cords[0],
                     "far_cord": m.cords[1],
                     "ports": ", ".join(f"{a} → {b}" for a, b in ch.pairs()),
                     "problems": "; ".join(p.message for p in problems) or "None",
                     "source": SOURCE})  # fmt: skip
    return DataTable("methods", "MPO polarity methods", "name",
                     (Field("name", "Method"), Field("trunk", "Trunk"),
                      Field("adapters", "Adapters"), Field("transitions", "Transitions"),
                      Field("near_cord", "Near-end cord"), Field("far_cord", "Far-end cord"),
                      Field("ports", "Near port → far port"),
                      Field("problems", "Polarity problems")), tuple(rows))  # fmt: skip


def methods_drawing(names: tuple[str, ...] = SHOWN) -> Drawing:
    """Each method's channel, one above the other, under its heading and over its summary.

    Parameters
    ----------
    names
        The methods.

    Returns
    -------
    Drawing
        The channels.
    """
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="MPO polarity methods")
    y = 0.0
    for name in names:
        ch = method(name)
        sub = polarity_drawing(ch, font_mm=FONT_MM, part_mm=PART_MM)
        vx, vy, vw, vh = sub.view
        d.add(Text(0, y, heading(name), FONT_MM * 1.35, anchor="start", valign="top",
                   color=INK))  # fmt: skip
        y += FONT_MM * 2.4
        d.add(Group(tuple(sub.items), translate(-vx, y - vy)))
        y += vh + 1.5
        for line in wrap(summary(ch), FONT_MM * 0.95, vw):
            d.add(Text(0, y, line, FONT_MM * 0.95, anchor="start", valign="top", color=MUTED))
            y += FONT_MM * 1.3
        y += GAP_MM
    return d.fit(1)


def mpo_polarity() -> ReferenceSheet:
    """Methods A, B and C of ANSI/TIA-568.3-E, each channel traced from ``cabling.polarity``.

    >>> s = mpo_polarity()
    >>> s.title
    'MPO polarity: methods A, B and C, fiber by fiber'
    """
    channels = {n: method(n) for n in SHOWN}
    first = colors()[0][0].lower()
    alt = (
        "Three duplex channels over a 12-fiber MPO trunk, each lane drawn in its fiber color "
        "through cord, transition, adapter, trunk, adapter, transition and cord. "
        + " ".join(f"{heading(n)}. {summary(ch)}" for n, ch in channels.items())
    )
    return ReferenceSheet(
        slug="mpo-polarity",
        title="MPO polarity: methods A, B and C, fiber by fiber",
        lede=(
            "Each method gets every transmit fiber to a receive port, with Type-A transitions "
            "(MPO to LC): they differ in where the pair is crossed, in the trunk, the adapters "
            "or a patch cord."
        ),
        body=methods_drawing(),
        alt=alt,
        notes=(
            f"Lines are fibers in their TIA-598 colors; fiber 1 ({first}) is drawn heavier. "
            "A check mark is a near-end transmit fiber landing on a receive lane. Trunks are "
            "pinned and transitions unpinned, one polish throughout.",
        ),
        sources=(
            SOURCE,
            *(f"Fiber colors: {c}" for c in color_sources()),
        ),
        verify=("ANSI/TIA-568.3-E polarity methods (#77)", "TIA-598-D colors (#81)"),
        formats=("portrait", "letter", "a4"),
        data=(method_table(),),
        category="Fiber and optical",
        revision=2,  # the ictdesign.dev logo in the footer
    )
