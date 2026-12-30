"""Reference sheet: a door, wired. One access controlled door in elevation with each device's
conductors (``security.wiring``), the points it takes on its controller (``security.access``)
and how far its lock circuit reaches on each wire size (``security.lock_power``)."""

from typing import TYPE_CHECKING

from ..draw.sheets import Column, Table
from ..precision import fmt
from ..security.access import Door, Points, Reader, link, points
from ..security.doors import Hardware, HardwareSet, Opening
from ..security.lock_power import Circuit, Supply, check, door_loads, rule
from ..security.wiring import Group, groups, wiring_detail
from .blocks import GAP_MM, Block, column, compose, drawing, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
_DETAIL_SCALE = 0.05  # the detail's 60 mm lettering prints at 3 mm
VOLTAGES_V = (24.0, 12.0)
_LOCK_AWG = ("18 AWG Cu", "16 AWG Cu", "14 AWG Cu", "12 AWG Cu")
MAX_RUN_M = 2000
PANEL, SUPPLY = "Access control panel", "Lock power supply"

_DEVICES = {  # what each device on the sheet is for
    "lock-power": "Holds or frees the latch",
    "reader-osdp": "Reads a credential",
    "door-position-switch": "Tells the panel the door is shut",
    "request-to-exit": "Tells the panel someone is leaving",
}


def example_door() -> Door:
    """The sheet's door: a fail secure electrified lock behind a power transfer hinge, a door
    position switch, a request to exit and one OSDP reader.

    >>> example_door().points
    Points(readers=1, inputs=2, outputs=1)
    """
    hardware = HardwareSet("10", (
        Hardware("hinge", quantity=3),
        Hardware("power-transfer"),
        Hardware("electrified-lock", function="electrified", fail="secure", height_mm=1016),
        Hardware("door-position-switch"),
        Hardware("request-to-exit"),
        Hardware("power-supply"),
    ))  # fmt: skip
    opening = Opening("120", width_mm=915, height_mm=2134, hardware_set="10",
                      from_space="Corridor", to_space="Lab 120")  # fmt: skip
    return Door(opening, hardware, readers=(Reader(),))


def runs_to(g: Group) -> str:
    """Where a group of conductors lands: the lock power supply for lock power, the panel for
    the rest."""
    return SUPPLY if g.slug == "lock-power" else PANEL


def group_points(g: Group) -> Points:
    """The points a group's device takes on the controller.

    >>> [group_points(g) for g in groups(example_door())][0]
    Points(readers=0, inputs=0, outputs=1)
    """
    if g.slug.startswith("reader-"):
        return Points(readers=1)
    return points(HardwareSet("device", (Hardware(g.device),)))


def _points_text(p: Points) -> str:
    named = ((p.readers, "reader port"), (p.inputs, "input"), (p.outputs, "output"))
    return ", ".join(f"{n} {what}{'' if n == 1 else 's'}" for n, what in named if n)


def wire_rows() -> list[tuple[str, ...]]:
    """A row for each run at the door: the device, what it does, its conductors, where they
    land and the points it takes.

    >>> wire_rows()[1][2:]
    ('2 pr 22 AWG shielded', 'Access control panel', '1 reader port')
    """
    return [(g.name, _DEVICES[g.slug], g.spec, runs_to(g), _points_text(group_points(g)))
            for g in groups(example_door())]  # fmt: skip


def lock_run_m(size: str, voltage_v: float) -> int:
    """The longest one way run, in whole meters, on which the door's lock circuit keeps its
    voltage, both as the lock moves and on the battery at the end of standby.

    >>> lock_run_m("18 AWG Cu", 24), lock_run_m("18 AWG Cu", 12)
    (57, 14)
    """
    door = example_door()
    lock = tuple(x for x in door_loads(door, voltage_v=voltage_v)
                 if x.category == "electrified-lock")  # fmt: skip
    supply = Supply("LPS", voltage_v=voltage_v, rated_a=10)

    def holds(length_m: int) -> bool:
        return not any(p.kind == "voltage"
                       for p in check(supply, [Circuit(1, size, length_m, lock)]))  # fmt: skip

    lo, hi = 0, MAX_RUN_M
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if holds(mid) else (lo, mid - 1)
    return lo


def reach_rows() -> list[tuple[str, ...]]:
    """The longest lock run for each wire size, at each voltage.

    >>> [r[0] for r in reach_rows()]
    ['18 AWG', '16 AWG', '14 AWG', '12 AWG']
    """
    return [(s.removesuffix(" Cu"), *(f"{lock_run_m(s, v)} m" for v in VOLTAGES_V))
            for s in _LOCK_AWG]  # fmt: skip


def lock_current_a(voltage_v: float) -> tuple[float, float]:
    """The example lock's held and moving current at ``voltage_v``.

    >>> lock_current_a(24)
    (0.25, 1.0)
    """
    x = next(x for x in door_loads(example_door(), voltage_v=voltage_v)
             if x.category == "electrified-lock")  # fmt: skip
    return x.total_a, x.total_inrush_a


def _door_wired_drawing() -> "Drawing":
    """The wiring detail beside the table of runs, the lock's reach and how to read them."""
    door = example_door()
    p = door.points
    runs = Table("What runs to the door",
                 [Column("Device", 36), Column("What it does", 58), Column("Conductors", 42),
                  Column("Runs to", 38), Column("Panel points", 26)],
                 wire_rows(), size=FONT_MM)  # fmt: skip
    reach = Table("Longest lock run, one way",
                  [Column("Wire", 24), *(Column(f"{v:g} V DC", 26, "end") for v in VOLTAGES_V)],
                  reach_rows(), size=FONT_MM)  # fmt: skip
    held, moving = lock_current_a(24)
    why = paragraph(
        f"The lock draws {held:g} A held and {moving:g} A as it moves at 24 V, twice that at "
        f"12 V. A run is long enough only while the lock still gets {rule('lock_min_pct'):g} % "
        "of its voltage, both as it moves and at the end of battery standby. A thicker wire or "
        "a higher voltage reaches farther.",
        runs.width - reach.width - GAP_MM, FONT_MM, heading="Why lock wire is sized")  # fmt: skip
    how = paragraph(
        "The door is seen from the corridor, the side it is locked against. In all it takes "
        f"{_points_text(p)}. Every run meets in a junction box above the door, kept on the "
        "protected side. The lock's pair crosses from the frame to the leaf through the power "
        "transfer at the hinges. The lock's relay is in the panel, not the reader, so opening "
        "the reader can't free the door.",
        runs.width, FONT_MM, heading="How to read it")  # fmt: skip
    side = column([
        table(runs),
        _row(table(reach), why),
        how,
    ], GAP_MM)  # fmt: skip
    return compose([[drawing(wiring_detail(door), _DETAIL_SCALE), side]], "A door, wired")


def _row(left: Block, right: Block) -> Block:
    """Two blocks side by side as one."""
    return Block(left.width + GAP_MM + right.width, max(left.height, right.height),
                 lambda x, y: left.draw(x, y) + right.draw(x + left.width + GAP_MM, y),
                 left.layers | right.layers, left.styles | right.styles)  # fmt: skip


def _wires_table() -> DataTable:
    """The runs at the door, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": g.slug, "device": g.name, "conductors": g.conductors, "awg": g.awg,
         "shielded": g.shielded, "runs_to": runs_to(g), "points": _points_text(group_points(g)),
         "source": g.source}
        for g in groups(example_door())
    )  # fmt: skip
    return DataTable("runs", "Runs at the door", "device",
                     (Field("device", "Device"), Field("conductors", "Conductors"),
                      Field("awg", "Gauge", "AWG"), Field("shielded", "Shielded"),
                      Field("runs_to", "Runs to"), Field("points", "Panel points")),
                     rows)  # fmt: skip


def reach_table() -> DataTable:
    """The longest lock run for each wire size, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": s.split()[0] + "awg", "wire": s,
         **{f"at_{v:g}_v_m": lock_run_m(s, v) for v in VOLTAGES_V},
         "source": "security.lock_power.check, with the generic electrified lock load"}
        for s in _LOCK_AWG
    )  # fmt: skip
    return DataTable("reach", "Longest lock run", "wire",
                     (Field("wire", "Wire"),
                      *(Field(f"at_{v:g}_v_m", f"At {v:g} V", "m") for v in VOLTAGES_V)),
                     rows)  # fmt: skip


def a_door_wired() -> ReferenceSheet:
    """One access controlled door with every device, its conductors and where they land.

    >>> s = a_door_wired()
    >>> s.slug, s.category
    ('a-door-wired', 'Physical security and A/V')
    """
    alt = (
        "A door in elevation, seen from the corridor, with its lock, door position switch, request "
        "to exit, power transfer and reader wired to a junction box above the head. Table of "
        "runs: "
        + "; ".join(f"{r[0]}, {r[2]}, to the {r[3].lower()}, {r[4]}" for r in wire_rows())
        + ". Longest lock run: "
        + "; ".join(f"{r[0]}, {r[1]} at 24 V, {r[2]} at 12 V" for r in reach_rows())
        + "."
    )  # fmt: skip
    osdp = fmt(round(link("osdp").max_length_m), "max_length_m", commas=True)
    return ReferenceSheet(
        slug="a-door-wired",
        title="A door, wired: devices, conductors and lock power",
        lede=(
            "What an access controlled door takes: a cable to each device, a few points on "
            "the panel, and lock wire heavy enough for its run."
        ),
        body=_door_wired_drawing(),
        alt=alt,
        notes=(
            f"An example door with an OSDP reader (to {osdp} from "
            f"its panel; a Wiegand reader to {link('wiegand').max_length_m:g} m). Counts, gauges "
            "and currents are planning values: take the device maker's. One lock per circuit, "
            "copper at 20 °C. A door on the means of egress must also open freely from inside.",
        ),
        sources=tuple(dict.fromkeys(g.source for g in groups(example_door()))),
        verify=("conductor counts, lock loads and voltage limits in security_access (#412)",),
        formats=("wide", "letter", "a4"),
        data=(_wires_table(), reach_table()),
        category="Physical security and A/V",
        revision=4,  # r4: lines end inside their arrowheads
    )
