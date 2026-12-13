import pytest

from ictdesign.copper.pinouts import (
    PinoutError,
    crossover,
    pinout,
    pinout_drawing,
    schemes,
    sources,
)
from ictdesign.draw import Text, to_svg


def test_schemes_put_every_pair_on_its_pins():
    assert schemes() == ("T568A", "T568B")
    for s in schemes():
        pins = pinout(s)
        assert sorted(p.wire for p in pins) == sorted({p.wire for p in pins})  # 8 wires
        for a, b in ((1, 2), (3, 6), (4, 5), (7, 8)):
            assert pins[a - 1].pair == pins[b - 1].pair
            assert pins[a - 1].striped != pins[b - 1].striped
    a, b = pinout("T568A"), pinout("t568b")
    assert (a[0].label, b[0].label) == ("White/green", "White/orange")
    assert [p.pair for p in a] == [3, 3, 2, 1, 1, 2, 4, 4]
    assert [p.pair for p in b] == [2, 2, 3, 1, 1, 3, 4, 4]


def test_signals_and_poe():
    pins = pinout("T568B", signal="100base-tx", poe="alternative-a")
    assert [p.signal for p in pins] == ["Rx+", "Rx−", "Tx+", "", "", "Tx−", "", ""]
    assert [p.dc for p in pins] == ["+", "+", "−", "", "", "−", "", ""]
    four = pinout("T568B", poe="4-pair")
    assert all(p.dc for p in four)
    assert [p.dc for p in pinout(poe="alternative-b")][3:] == ["+", "+", "", "−", "−"]


def test_crossover():
    assert crossover("T568B", "T568B") == tuple(range(1, 9))
    assert crossover("T568B", "T568A") == (3, 6, 1, 4, 5, 2, 7, 8)


def test_unknown_names():
    with pytest.raises(PinoutError, match="not a wiring scheme"):
        pinout("USOC")
    with pytest.raises(PinoutError, match="not a signal"):
        pinout(signal="token-ring")
    with pytest.raises(PinoutError, match="not a PoE alternative"):
        pinout(poe="mode-c")
    with pytest.raises(PinoutError, match="at least one"):
        pinout_drawing(())


def test_drawing():
    d = pinout_drawing(signal="1000base-t", poe="4-pair")
    texts = [t.text for t in d.items if isinstance(t, Text)]
    assert {"T568A", "T568B", "PoE, 4-pair (4PPoE)", "White/green, pair 3"} <= set(texts)
    assert "DC +" in texts
    one = pinout_drawing(("T568B",), signal="")
    assert "T568A" not in [t.text for t in one.items if isinstance(t, Text)]
    assert "<svg" in to_svg(one)


def test_drawing_with_a_column_for_each_signal_and_poe_alternative():
    d = pinout_drawing(signal=("100base-tx", "1000base-t"), poe=("alternative-a", "alternative-b"))
    texts = [t.text for t in d.items if isinstance(t, Text)]
    heads = ["10BASE-T and 100BASE-TX", "1000BASE-T and faster", "PoE, Alternative A (mode A)",
             "PoE, Alternative B (mode B)"]  # fmt: skip
    assert all(h in texts for h in heads)
    xs = {t.text: t.x for t in d.items if isinstance(t, Text) and t.text in heads}
    assert sorted(xs, key=xs.get) == heads  # in the order given, left to right
    assert texts.count("Rx+") == 1 and texts.count("A+") == 1


def test_sources_name_each_row_drawn_once():
    found = sources(("T568A", "T568B"), ("1000base-t",), poe=("4-pair",))
    assert len(found) == len(set(found)) == 5  # the four pair rows share one source
    assert "4-pair" in found[-1]
    with pytest.raises(PinoutError):
        sources(("T568C",))
