"""Reference sheet: a DAS link budget, worked. One passive public safety tree at 800 MHz, from
``network.wireless.das`` (levels), ``schematic.rf`` (the block diagram),
``network.wireless.propagation`` (the path) and ``network.wireless.erces`` (what the fire code
asks), followed step by step from the BDA to a radio at the edge of the weakest antenna's
area, and back.

The path indoors is log-distance, with the exponent ITU-R P.1238 lists for offices near
900 MHz; a real design calibrates it with the losses measured on site.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..draw.sheets import Column, Table
from ..network.wireless.bands import band
from ..network.wireless.das import Amp, Ant, Cable, Element, Loss, Pad, Split, Tap, Tree, parse
from ..network.wireless.das import downlink as das_downlink
from ..network.wireless.das import uplink as das_uplink
from ..network.wireless.erces import profile
from ..network.wireless.propagation import log_distance_db
from ..schematic.rf import block_diagram
from .blocks import compose, drawing, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
TREE = ("BDA 27dBm/4 > coax:7/8:40 > tap:7(coax:1/2:15 > ant:ceiling-omni:A1 | "
        "coax:7/8:30 > split:2(coax:1/2:20 > ant:ceiling-omni:A2 | "
        "coax:1/2:30 > ant:ceiling-omni:A3))")  # fmt: skip
BAND = "ps-800"
_DISTANCE_M = 40.0
#: Path loss exponent indoors: ITU-R P.1238 lists N = 33 (n = 3.3) for offices at 900 MHz.
_EXPONENT = 3.3
BDA_NF_DB = 5.0
_CHANNEL_HZ = 12_500.0


def tree() -> Tree:
    """The worked tree."""
    return parse(TREE)


def mhz() -> tuple[float, float]:
    """The downlink and uplink frequencies worked: the top of each, where coax loses most.

    >>> mhz()
    (869.0, 824.0)
    """
    b = band(BAND)
    assert b.downlink_mhz and b.uplink_mhz
    return b.downlink_mhz[1], b.uplink_mhz[1]


def weakest() -> str:
    """The antenna that radiates least on the downlink: the one the budget follows.

    >>> weakest()
    'A1'
    """
    d = das_downlink(tree(), mhz=mhz()[0])
    return min(d.antennas, key=lambda a: a.eirp_per_channel_dbm).name


def _children(e: Element) -> list[tuple[Element, str]]:
    if isinstance(e, Split):
        return [(b, f"splitter 1:{len(e.branches)}") for b in e.branches]
    if isinstance(e, Tap):
        return [(e.tap, f"{e.coupling_db:g} dB coupler, tap"),
                (e.through, f"{e.coupling_db:g} dB coupler, through")]  # fmt: skip
    if isinstance(e, Ant):
        return []
    assert isinstance(e, Cable | Loss | Pad | Amp)
    return [(e.next, "")]


def _gain(e: Element, port: str, f_mhz: float) -> float:
    if isinstance(e, Cable):
        return -e.loss_db(f_mhz)
    if isinstance(e, Loss | Pad):
        return -e.loss_db
    if isinstance(e, Amp):
        return e.gain_db
    if isinstance(e, Split):
        return -e.part.loss_db()
    if isinstance(e, Tap):
        return -e.part.loss_db("tap" if port.endswith("tap") else "through")
    return 0.0


def _label(e: Element, port: str) -> str:
    if isinstance(e, Cable):
        return f"{e.length_m:g} m of {e.coax} in coax"
    if isinstance(e, Loss):
        return "fixed loss"
    if isinstance(e, Pad):
        return f"{e.loss_db:g} dB pad"
    if isinstance(e, Amp):
        return "amplifier"
    return port


def path(name: str, f_mhz: float) -> list[tuple[str, float]]:
    """Each element from the source to antenna ``name`` and its gain at ``f_mhz`` (negative
    for a loss).

    >>> [(s, round(g, 2)) for s, g in path("A1", 869)]
    [('40 m of 7/8 in coax', -1.49), ('7 dB coupler, tap', -7.1), ('15 m of 1/2 in coax', -0.99)]
    """

    def walk(e: Element, trail: list) -> list | None:
        if isinstance(e, Ant):
            return trail if e.name == name else None
        for kid, port in _children(e):
            step = (_label(e, port), _gain(e, port, f_mhz))
            found = walk(kid, [*trail, step])
            if found is not None:
                return found
        return None

    found = walk(tree().root, [])
    assert found is not None
    return found


def _db(v: float) -> str:
    return f"{v:+.1f} dB".replace("-", "−")


def _dbm(v: float) -> str:
    return f"{v:.1f} dBm".replace("-", "−")


def downlink_rows() -> list[tuple[str, str, str]]:
    """The downlink, step by step: each step's gain and the level after it, per channel.

    >>> rows = downlink_rows()
    >>> rows[0], rows[-1]
    (('BDA composite output', '', '27.0 dBm'), ('Margin over the IFC level', '', '+22.3 dB'))
    """
    down, _ = mhz()
    t = tree()
    ifc = profile("ifc-2021")
    a = t.antennas()[[x.name for x in t.antennas()].index(weakest())]
    level = t.source.composite_dbm
    out = [("BDA composite output", "", _dbm(level))]
    share = t.source.per_channel_dbm - level
    level += share
    out.append((f"Shared by {t.source.carriers} channels", _db(share), _dbm(level)))
    for label, g in path(a.name, down):
        level += g
        out.append((label, _db(g), _dbm(level)))
    gain = a.antenna.peak_gain_dbi(down)
    level += gain
    out.append((f"Antenna gain ({a.antenna.name.split(' (')[0]})", _db(gain),
                _dbm(level) + " EIRP"))  # fmt: skip
    pl = log_distance_db(_DISTANCE_M, down, exponent=_EXPONENT)
    level -= pl
    out.append((f"Office path, {_DISTANCE_M:g} m (n = {_EXPONENT:g})", _db(-pl), _dbm(level)))
    level -= ifc.body_loss_db
    out.append(("Body loss at the radio", _db(-ifc.body_loss_db), _dbm(level)))
    assert ifc.downlink_dbm is not None
    out.append(("IFC 2021 least downlink", "", _dbm(ifc.downlink_dbm)))
    out.append(("Margin over the IFC level", "", _db(level - ifc.downlink_dbm)))
    return out


def downlink_at_radio_dbm() -> float:
    """What reaches the radio, per channel, worked from the library's antenna level.

    >>> downlink_at_radio_dbm()
    -72.7
    """
    down, _ = mhz()
    a = das_downlink(tree(), mhz=down).antenna(weakest())
    left = (a.eirp_per_channel_dbm - log_distance_db(_DISTANCE_M, down, exponent=_EXPONENT)
            - profile("ifc-2021").body_loss_db)  # fmt: skip
    return round(left, 1)


def uplink_rows() -> list[tuple[str, str, str]]:
    """The uplink, the same path backward: a portable's power to the antenna port, then the
    noise floor there and the carrier-to-noise ratio it leaves.

    >>> rows = uplink_rows()
    >>> rows[-1]
    ('C/N at the antenna port', '', '+64.9 dB')
    """
    _, up = mhz()
    t = tree()
    ifc = profile("ifc-2021")
    a = t.antennas()[[x.name for x in t.antennas()].index(weakest())]
    u = das_uplink(t, mhz=up, bda_noise_figure_db=BDA_NF_DB).antenna(a.name)
    level = ifc.portable_dbm
    out = [("Portable radio output", "", _dbm(level))]
    level -= ifc.body_loss_db
    out.append(("Body loss", _db(-ifc.body_loss_db), _dbm(level)))
    pl = log_distance_db(_DISTANCE_M, up, exponent=_EXPONENT)
    level -= pl
    out.append((f"Office path, {_DISTANCE_M:g} m (n = {_EXPONENT:g})", _db(-pl), _dbm(level)))
    gain = a.antenna.peak_gain_dbi(up)
    level += gain
    out.append(("Antenna gain, at its port", _db(gain), _dbm(level)))
    out.append(("Path to the BDA input", _db(u.path_gain_db), _dbm(level + u.path_gain_db)))
    noise = u.noise_floor_dbm(_CHANNEL_HZ)
    out.append((f"Noise, {_CHANNEL_HZ / 1000:g} kHz, NF {u.noise_figure_db:.1f} dB", "",
                _dbm(noise)))  # fmt: skip
    out.append(("C/N at the antenna port", "", _db(level - noise)))
    return out


def ledger(title: str, rows: Sequence[tuple[str, ...]]) -> Table:
    """A step, gain and level table."""
    return Table(title, [Column("Step", 78), Column("Gain", 22, "end"),
                         Column("Level", 40, "end")], list(rows), size=FONT_MM)  # fmt: skip


def budget_drawing() -> "Drawing":
    """The block diagram on top, the two ledgers under it and how to read them."""
    down, up = mhz()
    d = block_diagram(tree(), mhz=down, uplink_mhz=up).drawing()
    how = paragraph(
        f"Follow the weakest antenna, {weakest()}. On the downlink the BDA's composite power "
        "is shared by its channels; each coax run, the coupler's tap and the antenna's gain "
        "add or subtract in dB, and the air between the antenna and a radio at the edge of "
        "its area takes the rest: the office path, walls and furniture included in its "
        "exponent, and the body holding the radio. What is left is graded against the "
        "code's least level. On the uplink a "
        "portable's power runs the same path backward; what counts there is how far it "
        "stands above the noise floor at the antenna port, which a passive tree raises by its "
        "loss. The radio system's owner sets the C/N its delivered audio quality needs.",
        150.0, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[drawing(d, 1.3), how],
                    [table(ledger(f"Downlink at {down:g} MHz, per channel",
                                  downlink_rows())),
                     table(ledger(f"Uplink at {up:g} MHz", uplink_rows()))]],
                   "DAS link budget, worked")  # fmt: skip


def _step_table() -> DataTable:
    """The downlink steps as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": f"down-{i}", "step": s, "gain": g, "level": lv,
         "source": "network.wireless.das, propagation and erces"}
        for i, (s, g, lv) in enumerate(downlink_rows(), 1))  # fmt: skip
    return DataTable("downlink", "Downlink steps", "step",
                     (Field("step", "Step"), Field("gain", "Gain"), Field("level", "Level")),
                     rows)  # fmt: skip


def das_link_budget() -> ReferenceSheet:
    """A worked DAS link budget.

    >>> s = das_link_budget()
    >>> s.slug, s.category
    ('das-link-budget', 'Wireless and DAS')
    """
    down, up = mhz()
    alt = (f"Block diagram of a passive DAS: {TREE}. Downlink at {down:g} MHz to the weakest "
           "antenna and a radio at the edge of its area, step by step: "
           + "; ".join(" ".join(x for x in r if x) for r in downlink_rows())
           + f". Uplink at {up:g} MHz: "
           + "; ".join(" ".join(x for x in r if x) for r in uplink_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="das-link-budget",
        revision=4,  # r2: each part names itself on hover in the SVG; r4: IBM Plex and the new logo
        title="DAS link budget, worked: from the BDA to a radio and back",
        lede=(
            "One passive public safety tree at 800 MHz, followed in dB from the BDA through "
            "its coax, coupler and antenna to a radio at the edge of the weakest antenna's "
            "area, graded against the fire code's least level, then back up as a portable's "
            "talk-back against the noise floor."
        ),
        body=budget_drawing(),
        alt=alt,
        notes=(
            f"The path is log-distance: free space to 1 m, then n = {_EXPONENT:g} to the radio "
            f"{_DISTANCE_M:g} m from the antenna, a median; calibrate it with readings taken on "
            f"site. BDA noise figure {BDA_NF_DB:g} dB.",
        ),
        sources=(
            band(BAND).source.split(" (")[0],
            profile("ifc-2021").source,
            "ITU-R P.525 (free space); ITU-R P.1238 (indoor path loss exponents)",
        ),
        verify=(
            "IFC 2021 section 510 values (#373)",
            "the P.1238 office exponent at 900 MHz",
            "the AHJ's amendments",
        ),
        formats=("wide", "letter", "a4"),
        data=(_step_table(),),
        category="Wireless and DAS",
    )
