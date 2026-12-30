"""TRACE detail sheets: which port, position or fiber meets which, where a rack sheet is too
dense to say (rules V-2 and V-3 of `TRACE <https://www.ictdesign.dev/standards/trace/>`_).

Each is a two-column map on the splice diagram's layout (``cabling.splices``), not to scale: a
row for each port or position, the near face on the left and the far face on the right, what
lies beyond each face outside it, and one line across for what joins them, colored by its
plane (K-1) and dashed unless single-mode (K-3). Spare rows are gray.

* ``port_patch(doc, device)``: a dense device's ports (V-2). A panel's front ports meet their
  rear positions through it, with the cords and cables on each face beyond; equipment's ports
  meet the far ends of their cables.
* ``breakout_detail(doc, connection)``: a breakout's positions, each lit (its lane reaches
  equipment both ways) or dark, with the count lit (V-3).
* ``cassette_detail(doc, device)``: a splice-to-patch cassette, a panel whose rear port is a
  ``splice``: each front adapter (a mated pair), the pigtail behind it and its splice to an
  incoming fiber, named by its TIA-598 color as text (K-2), drawn apart so loss is counted
  exactly (V-3).

``needed(doc, sheet)`` lists the detail sheets a rack sheet calls for, which ``rack_set`` puts
on the T-5xx sheets ahead of the path traces.

>>> from ictdesign.cabling import details, trace
>>> doc = trace.loads('''{
...   "trace": "0.1", "racks": [{"id": "AD02", "rack_type": "generic-cabinet-42u-600x1070",
...     "devices": [{"name": "PP-A", "device_type": "fiber-enclosure-1u", "position": 42},
...                 {"name": "PP-B", "device_type": "fiber-enclosure-1u", "position": 41}]}],
...   "connections": [{"a": ["PP-A rear MPO 1"], "b": ["PP-B rear MPO 1"],
...                    "assembly": "mpo12-trunk-om4-15m"}]
... }''')
>>> d = details.port_patch(doc, "PP-A", count=12)
>>> d.title, d.desc
('Port-patch detail: PP-A, ports 1 to 12 of 48 (NTS)', '12 ports, 12 cabled.')
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .._compat import keywords
from ..draw import INK, MUTED, Circle, Drawing, Line, Meta, Rect, Text, standard_layers
from ..draw.text import truncate
from ..errors import ICTDesignError, UnknownNameError
from .connections import Plant, Termination
from .splices import color_of
from .trace import Trace, _is_panel

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .racksheet import RackSheet


PITCH = 6.0  # mm, one row
TEXT = 2.5  # mm, the smallest text that prints (rule S-2)
_COL_W = 40.0  # each face's column
SPAN = 36.0  # between the columns
_FAR_W = 58.0  # what lies beyond each face
SPARE = "#9aa0a6"
_HEAD_FILL = "#f2f4f7"
ROWS = 48  # rows to a port-patch view; a denser device takes several


@dataclass
class _Row:
    left: str
    right: str
    left_far: str = ""
    right_far: str = ""
    color: str = SPARE
    dash: bool = False
    lit: bool = False
    title: str = ""
    marks: tuple[str, ...] = ()  # "adapter" at the left face, "splice" near the right


@dataclass
class _Index:
    """The record's plant, each lane's far end and cable, and each port's cable."""

    doc: Trace
    plant: Plant = field(init=False)
    lanes: dict = field(init=False)
    cable_of: dict = field(init=False)
    rows: list = field(init=False)

    def __post_init__(self):
        self.plant = self.doc.plant()
        self.lanes, self.cable_of = {}, {}
        for i, c in enumerate(self.plant.cables):
            self.lanes.update({k: (v, i) for k, v in self.plant.lanes(i).items()})
            for t in (*c.a_terminations, *c.b_terminations):
                self.cable_of[t] = i
        self.rows = self.doc.schedule()

    def name(self, t: Termination, position: int = 0) -> str:
        ident = self.doc.identifier(t)
        return f"{ident}.{position}" if position and self.plant.positions(t) > 1 else ident

    def look(self, i: int) -> tuple[str, bool]:
        """Connection ``i``'s color and dash."""
        colors = self.doc.plane_colors()
        return colors.get(self.doc.connections[i].plane, INK), self.rows[i]["media"] != (
            "single-mode")  # fmt: skip

    def end(self, t: Termination, position: int) -> tuple[Termination, int]:
        """Where a lane ends, leaving ``t`` by its cable."""
        last = self.plant.trace(t, position)[-1]
        return last.port, last.position

    def equipment(self, t: Termination) -> bool:
        dt = self.plant.devices.get(t.device)
        return dt is not None and not _is_panel(dt)


def _device(doc: Trace, device: str):
    for r in doc.racks:
        for p in r.devices:
            if p.name == device:
                return doc.device_type(p.device_type)
    raise UnknownNameError(f"No device “{device}” in the record.")


def _draw(title: str, heads: tuple[str, str], rows: list[_Row], desc: str,
          notes: list[str], id_prefix: str) -> Drawing:  # fmt: skip
    """Two columns of rows, splice-diagram style, with a title block, column heads, a line
    across for each row and notes below."""
    xl, xr = _FAR_W, _FAR_W + _COL_W + SPAN
    width = 2 * _FAR_W + 2 * _COL_W + SPAN
    top = 2 * PITCH
    items: list = [
        Rect(0, 0, width, PITCH, fill=_HEAD_FILL, stroke=INK, width=0.3, layer="frame"),
        Text(width / 2, PITCH / 2, truncate(title, 3.0, width - 4), 3.0, INK, layer="frame"),
    ]
    for x, head in ((xl, heads[0]), (xr, heads[1])):
        items.append(Rect(x, top - PITCH, _COL_W, PITCH, fill=_HEAD_FILL, stroke=INK, width=0.3,
                          layer="equipment"))  # fmt: skip
        items.append(Text(x + _COL_W / 2, top - PITCH / 2, truncate(head, TEXT, _COL_W - 2), TEXT,
                          INK, layer="equipment/labels"))  # fmt: skip
    for k, row in enumerate(rows):
        y = top + k * PITCH
        mid = y + PITCH / 2
        ink = INK if row.lit else SPARE
        meta = Meta.of(id=f"{id_prefix}row-{k + 1}", kind="detail", left=row.left,
                       right=row.right, lit="yes" if row.lit else "no")  # fmt: skip
        for x, text in ((xl, row.left), (xr, row.right)):
            items.append(Rect(x, y, _COL_W, PITCH, fill="#ffffff", stroke=INK, width=0.25,
                              layer="equipment"))  # fmt: skip
            items.append(Text(x + 1.5, mid, truncate(text, TEXT, _COL_W - 3), TEXT, ink,
                              anchor="start", layer="equipment/labels"))  # fmt: skip
        if row.left_far:
            items.append(Text(xl - 1.5, mid, truncate(row.left_far, TEXT, _FAR_W - 3), TEXT, ink,
                              anchor="end", layer="cabling/labels"))  # fmt: skip
        if row.right_far:
            items.append(Text(xr + _COL_W + 1.5, mid, truncate(row.right_far, TEXT, _FAR_W - 3),
                              TEXT, ink, anchor="start", layer="cabling/labels"))  # fmt: skip
        x0, x1 = xl + _COL_W, xr
        if "adapter" in row.marks:  # the mated pair: two plugs meeting in an adapter
            items.append(Rect(x0, mid - 1.6, 2.4, 3.2, fill="#ffffff", stroke=ink, width=0.3,
                              layer="cabling"))  # fmt: skip
            items.append(Line(x0 + 1.2, mid - 1.6, x0 + 1.2, mid + 1.6, ink, 0.3,
                              layer="cabling"))  # fmt: skip
            x0 += 2.4
        line = Line(x0, mid, x1, mid, row.color if row.lit else SPARE, 0.6 if row.lit else 0.35,
                    dash=row.dash, layer="cabling", meta=meta, title=row.title)  # fmt: skip
        items.append(line)
        if "splice" in row.marks:  # the fusion splice, inside, apart from the adapter
            items.append(Circle(x1 - 6, mid, 1.0, fill=ink, stroke=ink, width=0.3,
                                layer="cabling/splices"))  # fmt: skip
    y = top + len(rows) * PITCH + PITCH
    for k, note in enumerate(notes):
        items.append(Text(0, y + k * PITCH * 0.7, note, TEXT, MUTED, anchor="start",
                          layer="annotation"))  # fmt: skip
    height = y + len(notes) * PITCH * 0.7
    d = Drawing(view=(-4, -4, width + 8, height + 8), units="mm", title=title, desc=desc,
                layers=standard_layers())  # fmt: skip
    d.add(*items)
    return d


# --- port-patch detail (V-2) ----------------------------------------------------------------


def port_patch(doc: Trace, device: str, *, start: int = 1, count: int | None = None) -> Drawing:
    """The port-patch detail of ``device`` (rule V-2), not to scale: one row for each front
    port, from port ``start`` (counted from 1) for ``count`` ports or to the last. A panel's
    row joins a front port to the rear position it passes to, with the far end of the cord on
    the front outside the left column and of the cable on the rear outside the right; the line
    across takes the plane of the connection on the front, else on the rear. Equipment's row
    joins a port to the far end of its cable. A port with nothing on it is spare, in gray.

    Parameters
    ----------
    doc
        The TRACE record.
    device
        The device.
    start
        The first port, counted from 1.
    count
        How many ports; None for the rest.

    Returns
    -------
    Drawing
        The detail.
    """
    ix = _Index(doc)
    dt = _device(doc, device)
    names = [n for tpl in dt.front_ports for n in tpl.names()]
    stop = len(names) if count is None else min(len(names), start - 1 + count)
    panel = _is_panel(dt)
    through = {(m.front_port, m.front_position): (m.rear_port, m.rear_position)
               for m in dt.port_mappings}  # fmt: skip
    rows, cabled = [], 0
    for name in names[start - 1 : stop]:
        front = Termination(device, "front", name)
        i = ix.cable_of.get(front)
        far = ix.lanes.get((front, 1))
        near = ix.name(*far[0]) if far else ""
        if not panel:
            fars = dict.fromkeys(ix.name(*ix.lanes[front, k][0])
                                 for k in range(1, ix.plant.positions(front) + 1)
                                 if (front, k) in ix.lanes)  # fmt: skip
            end = doc.identifier(ix.end(front, 1)[0]) if i is not None else ""
            row = _Row(ix.name(front), ", ".join(fars) or "spare", title=_title(doc, i),
                       right_far="" if end in fars else end)  # fmt: skip
            if i is not None:
                row.color, row.dash = ix.look(i)
                row.lit = True
            rows.append(row)
            cabled += i is not None
            continue
        rear_name, pos = through.get((name, 1), ("", 0))
        rear = Termination(device, "rear", rear_name)
        j = ix.cable_of.get(rear)
        beyond = ""
        if j is not None and (rear, pos) in ix.lanes:
            beyond = ix.name(*ix.lanes[rear, pos][0])
        used = i if i is not None else j
        row = _Row(ix.name(front), ix.name(rear, pos) if rear_name else "", near, beyond,
                   title=_title(doc, used))  # fmt: skip
        if used is not None:
            row.color, row.dash = ix.look(used)
            row.lit = True
        rows.append(row)
        cabled += used is not None
    span = f"ports {start} to {stop} of {len(names)}" if (start, stop) != (1, len(names)) else (
        f"{len(names)} ports")  # fmt: skip
    title = f"Port-patch detail: {device}, {span} (NTS)"
    heads = ("Front", "Rear") if panel else ("Port", "Far end")
    notes = (["Beyond each face: the far end of the cord or cable on it."] if panel else
             ["Beyond the far end: where the channel ends."])  # fmt: skip
    return _draw(title, heads, rows, f"{len(rows)} ports, {cabled} cabled.", notes,
                 f"{device}-")  # fmt: skip


def _title(doc: Trace, i: int | None) -> str:
    return "" if i is None else f"{doc.label(i)}: {doc.schedule()[i]['assembly']}"


# --- breakout detail (V-3) ------------------------------------------------------------------


def breakouts(doc: Trace) -> list[int]:
    """The connections that are breakouts: an assembly whose ends differ, such as
    ``breakout-1c8p-8c1p``.

    Parameters
    ----------
    doc
        The TRACE record.

    Returns
    -------
    list[int]
        The breakout connections' indexes.
    """
    cables = doc.plant().cables
    return [i for i, c in enumerate(cables)
            if c.assembly is not None and c.assembly.profile.kind == "breakout"]  # fmt: skip


def breakout_detail(doc: Trace, connection: int) -> Drawing:
    """The breakout ``connection`` in detail (rule V-3), not to scale: a row for each position
    of its trunk end (the end with one connector) and the leg it fans out to. A position is
    lit when its lane reaches equipment both ways, through every panel on the way, and dark
    otherwise: a leg patched to nothing, or a position no lane uses. Beyond each face is where
    the lane ends.

    Parameters
    ----------
    doc
        The TRACE record.
    connection
        The breakout connection's index.

    Returns
    -------
    Drawing
        The detail.
    """
    ix = _Index(doc)
    c = ix.plant.cables[connection]
    asm = c.assembly
    if asm is None or asm.profile.kind != "breakout":
        raise ICTDesignError(
            f"Connection {connection} ({doc.label(connection)}) is not a breakout."
        )
    p = asm.profile
    trunk_a = p.a_connectors <= p.b_connectors
    trunk = (c.a_terminations if trunk_a else c.b_terminations)[0]
    color, dash = ix.look(connection)
    lanes = ix.plant.lanes(connection)
    rows, lit = [], 0
    for k in range(1, ix.plant.positions(trunk) + 1):
        leg = lanes.get((trunk, k))
        row = _Row(ix.name(trunk, k), ix.name(*leg) if leg else "no lane", color=color, dash=dash)
        if leg:
            ahead = _onward(ix, leg)
            back = _onward(ix, (trunk, k))
            row.left_far = "" if back == (trunk, k) else ix.name(*back)
            row.right_far = "" if ahead == leg else ix.name(*ahead)
            row.lit = ix.equipment(back[0]) and ix.equipment(ahead[0])
        state = "lit" if row.lit else "dark"
        row.right_far = f"{row.right_far} · {state}" if row.right_far else state
        rows.append(row)
        lit += row.lit
    title = f"Breakout detail: {doc.label(connection)} (NTS)"
    count = f"{lit} of {len(rows)} positions lit"
    notes = [
        f"{asm.name} ({p.slug}), polarity {asm.polarity or 'as built'}: {count}.",
        "Lit: the lane reaches equipment both ways. Dark: it stops short, or no lane.",
    ]
    heads = ("Trunk", "Legs")
    return _draw(title, heads, rows, f"{count}.", notes, f"breakout-{connection}-")


def _onward(ix: _Index, here: tuple[Termination, int]) -> tuple[Termination, int]:
    """Where a lane ends going away from the cable at ``here``: through its device and on."""
    t, k = here
    dt = ix.plant.devices.get(t.device)
    if dt is None:
        return here
    for m in dt.port_mappings:
        if t.side == "front" and (m.front_port, m.front_position) == (t.port, k):
            return ix.end(Termination(t.device, "rear", m.rear_port), m.rear_position)
        if t.side == "rear" and (m.rear_port, m.rear_position) == (t.port, k):
            return ix.end(Termination(t.device, "front", m.front_port), m.front_position)
    return here


# --- splice-to-patch cassette (V-3) ---------------------------------------------------------


def cassettes(doc: Trace) -> list[str]:
    """The devices that are splice-to-patch cassettes: a panel whose rear port is a splice.

    Parameters
    ----------
    doc
        The TRACE record.

    Returns
    -------
    list[str]
        The cassettes' names.
    """
    return [p.name for r in doc.racks for p in r.devices
            if _is_cassette(doc.device_type(p.device_type))]  # fmt: skip


def _is_cassette(dt) -> bool:
    return _is_panel(dt) and any(t.type == "splice" for t in dt.rear_ports)


def cassette_detail(doc: Trace, device: str) -> Drawing:
    """A splice-to-patch cassette in detail (rule V-3), not to scale: a row for each front
    adapter, its mated pair drawn at the front face, its pigtail across, and its fusion splice
    inside, apart from it, to the incoming fiber on the rear, named by number and TIA-598
    color as text (K-2). Beyond the front is the cord's far end, beyond the rear the fiber's,
    so a channel through the cassette counts one mated pair and one splice (P-5).

    Parameters
    ----------
    doc
        The TRACE record.
    device
        The cassette.

    Returns
    -------
    Drawing
        The detail.
    """
    ix = _Index(doc)
    dt = _device(doc, device)
    if not _is_cassette(dt):
        raise ICTDesignError(f"{device} is not a splice-to-patch cassette: no rear splice port.")
    rows, spliced = [], 0
    for m in dt.port_mappings:
        front = Termination(device, "front", m.front_port)
        rear = Termination(device, "rear", m.rear_port)
        i, j = ix.cable_of.get(front), ix.cable_of.get(rear)
        cord = ix.name(*ix.lanes[front, 1][0]) if (front, 1) in ix.lanes else ""
        fiber = ix.lanes.get((rear, m.rear_position))
        hue, stripe = color_of(m.rear_position)
        right = f"{m.rear_position:02d} {hue}{'/' + stripe if stripe else ''}"
        row = _Row(ix.name(front), right, cord, ix.name(*fiber[0]) if fiber else "spare",
                   marks=("adapter", "splice"), title=_title(doc, j))  # fmt: skip
        used = j if j is not None else i
        if used is not None:
            row.color, row.dash = ix.look(used)
            row.lit = True
        spliced += fiber is not None
        rows.append(row)
    title = f"Cassette detail: {device} (NTS)"
    notes = [
        "At each front adapter, a mated pair (0.75 dB at most). At each dot, a fusion",
        "splice to the incoming fiber, named by its TIA-598 color (0.3 dB at most).",
    ]
    return _draw(title, ("Front adapter", "Splice, fiber"), rows,
                 f"{len(rows)} adapters, {spliced} spliced.", notes, f"{device}-")  # fmt: skip


# --- what a rack sheet needs ----------------------------------------------------------------


@keywords("devices")
def needed(
    doc: Trace, sheet: "RackSheet", *, devices: set[str] | None = None
) -> list[tuple[str, Drawing]]:
    """The detail drawings a rack sheet (``racksheet.RackSheet``) calls for, each with its view
    title: a port-patch detail for each device in ``sheet.details``, ``ROWS`` ports a view; a
    cassette detail for each cassette among ``devices`` (the devices on the sheet; all of them
    when None); and a breakout detail for each breakout on the sheet.

    Parameters
    ----------
    doc
        The TRACE record.
    sheet
        The rack sheet.
    devices
        The devices on the sheet; all of them when None.

    Returns
    -------
    list[tuple[str, Drawing]]
        (view title, drawing) for each detail.
    """
    shown = {r["id"] for r in sheet.rows}
    out: list[tuple[str, Drawing]] = []
    boxes = set(cassettes(doc))
    for device in sheet.details:
        if device in boxes:
            continue
        n = sum(t.count for t in _device(doc, device).front_ports)
        for start in range(1, n + 1, ROWS):
            out.append((f"Ports of {device}", port_patch(doc, device, start=start, count=ROWS)))
    for device in sorted(boxes):
        if devices is None or device in devices:
            out.append((f"Cassette {device}", cassette_detail(doc, device)))
    for i in breakouts(doc):
        if doc.label(i) in shown or doc.connections[i].label in shown:
            out.append((f"Breakout {doc.label(i)}", breakout_detail(doc, i)))
    return out


__all__ = [
    "breakout_detail", "breakouts", "cassette_detail", "cassettes", "needed", "port_patch",
]  # fmt: skip
