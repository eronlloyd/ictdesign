"""Reference sheet: RJ45 pinouts, T568A and T568B, and the pins each application uses."""

from ..copper.pinouts import pinout, pinout_drawing, sources
from .layout import ReferenceSheet

WIRING = ("T568A", "T568B")
SIGNALS = ("100base-tx", "1000base-t")
POE = ("alternative-a", "alternative-b", "4-pair")


def _pins(pins) -> str:
    return ", ".join(str(p.pin) for p in pins)


def rj45_pinouts() -> ReferenceSheet:
    """T568A and T568B wire by wire, the pins 10/100BASE-T and 1000BASE-T use, and the pins
    each PoE alternative powers, all from ``copper.pinouts``.

    >>> s = rj45_pinouts()
    >>> s.title
    'RJ45 pinouts: T568A, T568B and the pins each application uses'
    >>> s.alt.split(". ")[2]
    '10BASE-T and 100BASE-TX use pins 1, 2, 3, 6; 1000BASE-T and faster use all eight'
    """
    a, b = (pinout(s) for s in WIRING)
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
        body=pinout_drawing(WIRING, signal=SIGNALS, poe=POE),
        alt=alt,
        notes=(
            "Plugs are drawn contacts up, tab down, with the cable towards you: pin 1 is on "
            "the left. Signals and PoE polarity are named at the switch (MDI-X).",
        ),
        sources=sources(WIRING, SIGNALS, POE),
        verify=("ANSI/TIA-568.2-D (#136)", "IEEE 802.3 clauses 14, 25, 33, 40 and 145 (#82)"),
        formats=("wide", "letter", "a4"),
    )
