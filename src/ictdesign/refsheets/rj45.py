"""Reference sheet: RJ45 pinouts, T568A and T568B, and the pins each application uses."""

from ..copper.pinouts import pinout, pinout_drawing, sources
from .data import DataTable, Field
from .layout import ReferenceSheet

_WIRING = ("T568A", "T568B")
SIGNALS = ("100base-tx", "1000base-t")
POE = ("alternative-a", "alternative-b", "4-pair")
_POE_NAMES = {"alternative-a": "PoE Alternative A", "alternative-b": "PoE Alternative B",
             "4-pair": "4-pair PoE"}  # fmt: skip


def _pins(pins) -> str:
    return ", ".join(str(p.pin) for p in pins)


def pin_table() -> DataTable:
    """A row for each pin: its wire and pair in T568A and T568B, the signal each Ethernet
    application puts on it, and its DC polarity under each PoE alternative.

    >>> t = pin_table()
    >>> [t.text(t.rows[0], f) for f in t.fields[:5]]
    ['Pin 1', 'White/green', '3', 'White/orange', '2']
    """
    wiring = {w: pinout(w) for w in _WIRING}
    signals = {s: pinout("T568B", signal=s) for s in SIGNALS}
    powered = {a: pinout("T568B", poe=a) for a in POE}
    source = "; ".join(sources(_WIRING, SIGNALS, poe=POE))
    fields = [Field("name", "Pin")]
    for w in _WIRING:
        fields += [Field(f"{w.lower()}_wire", f"{w} wire"), Field(f"{w.lower()}_pair", f"{w} pair")]
    fields += [Field(f"signal_{s.replace('-', '_')}", f"{s.upper()} signal") for s in SIGNALS]
    fields += [Field(f"poe_{a.replace('-', '_')}", f"{_POE_NAMES[a]}, DC polarity") for a in POE]
    rows = []
    for k in range(8):
        row: dict = {"id": f"pin-{k + 1}", "name": f"Pin {k + 1}"}
        for w, pins in wiring.items():
            row[f"{w.lower()}_wire"] = pins[k].label
            row[f"{w.lower()}_pair"] = pins[k].pair
        for s, pins in signals.items():
            row[f"signal_{s.replace('-', '_')}"] = pins[k].signal or None
        for a, pins in powered.items():
            row[f"poe_{a.replace('-', '_')}"] = pins[k].dc or None
        rows.append(row | {"source": source})
    return DataTable("pins", "RJ45 pins", "name", tuple(fields), tuple(rows))


def rj45_pinouts() -> ReferenceSheet:
    """T568A and T568B wire by wire, the pins 10/100BASE-T and 1000BASE-T use, and the pins
    each PoE alternative powers, all from ``copper.pinouts``.

    >>> s = rj45_pinouts()
    >>> s.title
    'RJ45 pinouts: T568A, T568B and the pins each application uses'
    >>> s.alt.split(". ")[2]
    '10BASE-T and 100BASE-TX use pins 1, 2, 3, 6; 1000BASE-T and faster use all eight'
    """
    a, b = (pinout(s) for s in _WIRING)
    fast = [p for p in pinout("T568B", signal="100base-tx") if p.signal]
    swapped = [p.pin for p, q in zip(a, b, strict=True) if p.wire != q.wire]
    powered = {alt: pinout("T568B", poe=alt) for alt in POE}

    def poe_text(alt: str, name: str) -> str:
        pins = powered[alt]
        plus = [p for p in pins if p.dc == "+"]
        minus = [p for p in pins if p.dc == "−"]
        return f"{name} puts DC + on pins {_pins(plus)} and DC − on pins {_pins(minus)}"

    alt = (
        f"RJ45 plug faces and a pin table. T568A wires pins 1 to 8 "
        f"{', '.join(p.label.lower() for p in a)}; T568B wires them "
        f"{', '.join(p.label.lower() for p in b)}. "
        f"10BASE-T and 100BASE-TX use pins {_pins(fast)}; 1000BASE-T and faster use all eight. "
        f"{poe_text('alternative-a', 'PoE Alternative A')}; "
        f"{poe_text('alternative-b', 'Alternative B')}; 4-pair PoE uses both."
    )
    return ReferenceSheet(
        slug="rj45-pinouts",
        title="RJ45 pinouts: T568A, T568B and the pins each application uses",
        lede=(
            f"The two schemes differ only on pins {_pins([p for p in a if p.pin in swapped])}: "
            "the orange and green pairs trade places. Use one scheme at both ends of a link."
        ),
        body=pinout_drawing(_WIRING, signal=SIGNALS, poe=POE),
        alt=alt,
        notes=(
            "Plugs are drawn contacts up, tab down, with the cable towards you: pin 1 is on "
            "the left. Signals and PoE polarity are named at the switch (MDI-X).",
        ),
        sources=sources(_WIRING, SIGNALS, poe=POE),
        verify=("ANSI/TIA-568.2-D (#136)", "IEEE 802.3 clauses 14, 25, 33, 40 and 145 (#82)"),
        formats=("wide", "letter", "a4"),
        data=(pin_table(),),
        category="Copper",
        revision=3,  # r3: IBM Plex and the new logo
    )
