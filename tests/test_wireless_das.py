import doctest
import math

import pytest

from ictdesign.network.wireless import das as mod
from ictdesign.network.wireless.antennas import antenna
from ictdesign.network.wireless.das import (
    Amp,
    Ant,
    Cable,
    DASError,
    Loss,
    Pad,
    Source,
    Split,
    Tap,
    Tree,
    balance,
    check,
    downlink,
    intermod,
    parse,
    tolerance_spread_db,
    uplink,
)
from ictdesign.network.wireless.passives import coax, coupler, pim_dbm, splitter
from ictdesign.network.wireless.rf import Stage, cascade, noise_floor_dbm, power_sum_dbm

TEXT = (
    "BDA 33dBm/4 > coax:7/8:30 > tap:10(coax:1/2:15 > ant:ceiling-omni:A1 | "
    "coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A2 | "
    "coax:1/2:12 > ant:ceiling-omni:A3))"
)


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_text_round_trips():
    t = parse(TEXT)
    assert str(t) == TEXT
    assert parse(str(t)) == t
    other = (
        "HE 30dBm/2 > loss:0.5 > pad:6:50 > amp:20:6:40 > split:3:ps(ant:dipole:X | "
        "coax:3/8:5 > ant:dipole:Y | tap:20:ps(ant:dipole:Z | ant:dipole:W))"
    )
    assert str(parse(other)) == other


def test_built_tree_matches_parsed():
    built = Tree(
        Source("BDA", 33, 4),
        Cable(
            "7/8",
            30,
            Tap(
                10,
                Cable("1/2", 15, Ant("ceiling-omni", "A1")),
                Cable(
                    "1/2",
                    20,
                    Split(
                        (
                            Cable("1/2", 10, Ant("ceiling-omni", "A2")),
                            Cable("1/2", 12, Ant("ceiling-omni", "A3")),
                        )
                    ),
                ),
            ),
        ),
    )
    assert built == parse(TEXT)
    assert [a.name for a in built.antennas()] == ["A1", "A2", "A3"]


@pytest.mark.parametrize(
    "text",
    [
        "BDA",
        "BDA 33dBm > ant:dipole:A",
        "BDA 33dBm/2 ant:dipole:A",
        "BDA 33dBm/2 > coax:7/8 > ant:dipole:A",
        "BDA 33dBm/2 > coax:7/8:x > ant:dipole:A",
        "BDA 33dBm/2 > split:3(ant:dipole:A | ant:dipole:B)",
        "BDA 33dBm/2 > tap:10(ant:dipole:A)",
        "BDA 33dBm/2 > tap:11(ant:dipole:A | ant:dipole:B)",
        "BDA 33dBm/2 > widget:1 > ant:dipole:A",
        "BDA 33dBm/2 > ant:no-such-antenna:A",
        "BDA 33dBm/2 > coax:9/9:10 > ant:dipole:A",
        "BDA 33dBm/2 > ant:dipole:A ant:dipole:B",
        "BDA 33dBm/2 > split:2(ant:dipole:A | ant:dipole:A)",
        "BDA 33dBm/2 > ant:dipole",
    ],
)
def test_bad_text_is_refused(text):
    with pytest.raises(DASError):
        parse(text)


def test_bad_elements_are_refused():
    with pytest.raises(DASError):
        Source("two words", 30)
    with pytest.raises(DASError):
        Source("BDA", 30, 0)
    with pytest.raises(DASError):
        Loss(-1, Ant("dipole", "A"))
    with pytest.raises(DASError):
        Cable("1/2", -1, Ant("dipole", "A"))
    with pytest.raises(DASError):
        Ant("dipole", "a b")


def test_downlink_matches_a_hand_calculation():
    d = downlink(parse(TEXT), mhz=860)
    level = (
        33
        - coax("7/8").insertion_loss_db(860, 30)
        - coupler(10, "das").loss_db("through")
        - coax("1/2").insertion_loss_db(860, 20)
        - splitter(2, "das").loss_db()
        - coax("1/2").insertion_loss_db(860, 10)
    )
    a2 = d.antenna("A2")
    assert a2.composite_dbm == pytest.approx(level, abs=0.01)
    assert a2.per_channel_dbm == pytest.approx(level - 6.02, abs=0.01)
    gain = antenna("ceiling-omni").peak_gain_dbi(860)
    assert a2.eirp_per_channel_dbm == pytest.approx(a2.per_channel_dbm + gain, abs=0.01)
    assert d.inputs_dbm["1"] == 33.0
    with pytest.raises(DASError):
        d.antenna("A9")


def test_coax_loses_more_at_higher_frequency():
    t = parse(TEXT)
    assert (
        downlink(t, mhz=2600).antenna("A1").composite_dbm
        < downlink(t, mhz=700).antenna("A1").composite_dbm
    )


def test_amp_is_a_two_port_in_both_directions():
    t = parse("HE 0dBm/1 > coax:1/2:50 > amp:30:4 > coax:1/2:20 > ant:dipole:A")
    loss1 = coax("1/2").insertion_loss_db(800, 50)
    loss2 = coax("1/2").insertion_loss_db(800, 20)
    assert downlink(t, mhz=800).antenna("A").composite_dbm == pytest.approx(
        -loss1 + 30 - loss2, abs=0.01
    )
    u = uplink(t, mhz=800, bda_noise_figure_db=6).antenna("A")
    c = cascade(
        [
            Stage.loss("c2", loss2),
            Stage("amp", 30, 4),
            Stage.loss("c1", loss1),
            Stage("HE", 0, 6),
        ]
    )
    assert u.path_gain_db == pytest.approx(c.gain_db, abs=0.01)
    assert u.noise_figure_db == pytest.approx(c.noise_figure_db, abs=0.01)
    assert u.iip3_dbm is None


def test_rfof_link_node_carries_ip3():
    for text in (
        "HE 0dBm/1 > coax:1/2:10 > amp:0:30:-:25 > ant:dipole:A",
        "HE 0dBm/1 > amp:0:30:20:25 > ant:dipole:A",
        "HE 0dBm/1 > amp:0:30:20 > ant:dipole:A",
    ):
        assert str(parse(text)) == text
    t = parse("HE 0dBm/1 > coax:1/2:10 > amp:0:30:-:25 > ant:dipole:A")
    amp = t.root.next
    assert isinstance(amp, Amp) and amp.max_output_dbm is None and amp.iip3_dbm == 25
    loss = coax("1/2").insertion_loss_db(800, 10)
    c = cascade([Stage("rfof", 0, 30, 25), Stage.loss("c", loss), Stage("HE", 0, 6)])
    u = uplink(t, mhz=800, bda_noise_figure_db=6).antenna("A")
    assert u.iip3_dbm == c.iip3_dbm == 25
    assert u.noise_figure_db == pytest.approx(c.noise_figure_db, abs=0.01)
    with pytest.raises(DASError):
        parse("HE 0dBm/1 > amp:0:30:-:25:1 > ant:dipole:A")
    with pytest.raises(DASError):
        uplink(t, mhz=800, bda_noise_figure_db=6).antenna("B")


def test_passive_uplink_noise_figure_adds_the_loss():
    u = uplink(parse(TEXT), mhz=815, bda_noise_figure_db=5.0)
    for a in u.antennas:
        assert a.noise_figure_db == pytest.approx(5.0 - a.path_gain_db, abs=0.02)


def test_balance_lowers_the_spread_and_keeps_the_rest():
    t = parse(TEXT)
    b = balance(t, mhz=860)
    assert b.spread_db < downlink(t, mhz=860).spread_db
    assert b.changed == {"2": 6}
    assert str(b.tree) == TEXT.replace("tap:10(", "tap:6(")
    assert balance(b.tree, mhz=860).changed == {}


def test_check_clean_tree_finds_nothing():
    assert check(parse(TEXT), downlink_mhz=860, uplink_mhz=815) == []


def test_check_finds_power():
    t = parse("BDA 56dBm/1 > split:2(ant:dipole:A | ant:dipole:B)")
    kinds = [p.kind for p in check(t, downlink_mhz=860)]
    assert "power" in kinds
    p = next(p for p in check(t, downlink_mhz=860) if p.kind == "power")
    assert p.refs[0] == "1"


def test_check_finds_frequency_of_parts_and_antennas():
    t = parse("BDA 30dBm/1 > split:2(ant:ceiling-omni:A | ant:ceiling-omni-ps:B)")
    found = check(t, downlink_mhz=155, uplink_mhz=160)
    assert any(p.kind == "frequency" and p.refs[0] == "1" for p in found)
    assert any(p.kind == "frequency" and p.refs == ("A",) for p in found)
    assert not any(p.refs == ("B",) for p in found)


def test_check_flags_coax_past_cutoff_without_raising():
    t = parse("BDA 30dBm/1 > coax:1-5/8:10 > ant:wall-panel:A")
    found = check(t, downlink_mhz=3700)
    assert [p.kind for p in found] == ["frequency"]
    assert found[0].refs == ("1",)


def test_check_finds_pim():
    found = check(parse(TEXT), downlink_mhz=860, pim_required_dbc=-160)
    assert {p.kind for p in found} == {"pim"}


def test_check_finds_overdrive():
    t = parse("HE 10dBm/1 > amp:30:5:37 > ant:dipole:A")
    found = check(t, downlink_mhz=860)
    assert [p.kind for p in found] == ["overdrive"]
    assert check(parse("HE 5dBm/1 > amp:30:5:37 > ant:dipole:A"), downlink_mhz=860) == []


def test_check_finds_low_level_and_spread():
    t = parse(TEXT)
    found = check(t, downlink_mhz=860, max_spread_db=3, min_eirp_dbm=20)
    assert [(p.kind, p.refs) for p in found] == [("level", ("A1",)), ("spread", ("A2", "A1"))]
    assert found[-1].severity == "warning"


def test_pad_is_checked_for_power():
    t = parse("BDA 50dBm/1 > pad:10:10 > ant:dipole:A")
    found = check(t, downlink_mhz=860)
    assert any(p.kind == "power" for p in found)
    assert isinstance(t.root, Pad)


def test_amplified_branches_funnel_noise_into_the_bda():
    one = parse("HE 0dBm/1 > split:2(amp:30:5 > ant:dipole:A | ant:dipole:B)")
    two = parse("HE 0dBm/1 > split:2(amp:30:5 > ant:dipole:A | amp:30:5 > ant:dipole:B)")
    u1 = uplink(one, mhz=800, bda_noise_figure_db=5)
    u2 = uplink(two, mhz=800, bda_noise_figure_db=5)
    # with one amplified branch, A is near the amplifier's own NF plus a little
    assert 5 < u1.antenna("A").noise_figure_db < 6
    # the second branch's amplified noise adds: about 3 dB more
    rise = u2.antenna("A").noise_figure_db - u1.antenna("A").noise_figure_db
    assert rise == pytest.approx(3.0, abs=0.1)
    assert u2.funneling_db == pytest.approx(u1.funneling_db + 3.0, abs=0.1)
    # B, unamplified in the first tree, is buried under A's branch noise
    assert u1.antenna("B").noise_figure_db > 30
    assert uplink(parse(TEXT), mhz=815, bda_noise_figure_db=5).funneling_db == 0


def test_uplink_noise_floor_at_the_antenna_port():
    a = uplink(parse(TEXT), mhz=815, bda_noise_figure_db=5).antenna("A1")
    assert a.noise_floor_dbm(12_500) == pytest.approx(-132.99 + a.noise_figure_db, abs=0.02)


def test_antenna_offsets_round_trip_and_shift_the_balance():
    text = TEXT.replace("ant:ceiling-omni:A1", "ant:ceiling-omni:A1:-6")
    t = parse(text)
    assert str(t) == text and t.antennas()[0].offset_db == -6
    d = downlink(t, mhz=860)
    a1 = d.antenna("A1")
    assert a1.offset_db == -6 and a1.balanced_dbm == round(a1.eirp_per_channel_dbm + 6, 2)
    e = [a.balanced_dbm for a in d.antennas]
    assert d.spread_db == round(max(e) - min(e), 2)
    # A1 is meant to sit 6 dB down, so the 10 dB tap already balances it better than 6 dB
    assert balance(t, mhz=860).spread_db <= d.spread_db
    low = check(t, downlink_mhz=860, max_spread_db=10, min_eirp_dbm=20)
    assert [p.refs for p in low if p.kind == "level"] == []  # A1 needs only 14 dBm
    with pytest.raises(DASError):
        parse("BDA 30dBm/1 > ant:dipole:A:x")


def test_tolerance_spread_by_hand():
    one = parse("BDA 30dBm/1 > tap:10(ant:dipole:A | ant:dipole:B)")
    tol = coupler(10, "das").tolerance_db
    d = downlink(one, mhz=860)
    a, b = d.antenna("A").balanced_dbm, d.antenna("B").balanced_dbm

    def through(c):
        return -10 * math.log10(1 - 10 ** (-c / 10))

    highs = [a + tol, b + through(10) - through(10 + tol)]
    lows = [a - tol, b - (through(10 - tol) - through(10))]
    assert tolerance_spread_db(one, mhz=860) == pytest.approx(max(highs) - min(lows), abs=0.02)
    flat = parse("BDA 30dBm/1 > split:2(ant:dipole:A | ant:dipole:B)")
    assert tolerance_spread_db(flat, mhz=860) == 0
    b = balance(parse(TEXT), mhz=860)
    assert b.worst_spread_db >= b.rss_spread_db > b.spread_db  # one coupler on each path


def test_rss_tolerance_spread_by_hand():
    two = parse("BDA 30dBm/1 > tap:10(ant:dipole:A | tap:10(ant:dipole:B | ant:dipole:C))")
    part = coupler(10, "das")
    tol, ex = part.tolerance_db, part.excess_db

    def through(c):
        return -10 * math.log10(1 - 10 ** (-c / 10)) + ex

    up = through(10) - through(10 + tol)
    down = through(10 - tol) - through(10)
    d = downlink(two, mhz=860)
    lvl = {n: d.antenna(n).balanced_dbm for n in "ABC"}
    highs = [lvl["A"] + tol, lvl["B"] + math.hypot(up, tol), lvl["C"] + math.hypot(up, up)]
    lows = [lvl["A"] - tol, lvl["B"] - math.hypot(down, tol), lvl["C"] - math.hypot(down, down)]
    rss = tolerance_spread_db(two, mhz=860, rss=True)
    assert rss == pytest.approx(max(highs) - min(lows), abs=0.02)
    assert rss < tolerance_spread_db(two, mhz=860)


def test_check_warns_on_tolerance_spread():
    b = balance(parse(TEXT), mhz=860)
    target = (b.spread_db + b.worst_spread_db) / 2
    found = check(b.tree, downlink_mhz=860, max_spread_db=target)
    assert [(p.kind, p.severity) for p in found] == [("tolerance", "warning")]


def test_intermod_into_a_carried_uplink_band():
    t = parse("BDA 50dBm/2 > coax:1/2:5 > split:2(ant:dipole:A | ant:dipole:B)")
    # 2 × 851 − 896 = 806 MHz, the bottom of the 800 MHz uplink
    kw = {"uplink_mhz": [(806, 824)], "bandwidth_hz": 12_500, "bda_noise_figure_db": 5}
    found = intermod(t, carriers_mhz=[851, 896], **kw)
    assert [p.kind for p in found] == ["im3"] and found[0].refs == ("2", "806 MHz")
    split = splitter(2, "das")
    p1 = downlink(t, mhz=851).inputs_dbm["2"] - 3.01
    p2 = downlink(t, mhz=896).inputs_dbm["2"] - 3.01
    back = coax("1/2").insertion_loss_db(806, 5)
    expect = pim_dbm(split.pim_dbc, (2 * p1 + p2) / 3) - back  # each tone at its own level
    assert f"sums to {expect:.1f} dBm" in found[0].message
    assert "margin of 6 dB" in found[0].message
    assert intermod(t, carriers_mhz=[851, 853], **kw) == []  # products at 849 and 855
    assert intermod(t, carriers_mhz=[851], **kw) == []
    quiet = intermod(parse("BDA 0dBm/2 > split:2(ant:dipole:A | ant:dipole:B)"),
                     carriers_mhz=[851, 896], **kw)  # fmt: skip
    assert quiet == []


def _sum_dbm(problem):
    return float(problem.message.split("sums to ")[1].split()[0])


KW = {"uplink_mhz": [(806, 824)], "bandwidth_hz": 12_500, "bda_noise_figure_db": 5}


def test_intermod_margin_defaults_to_six_db():
    t = parse("BDA 50dBm/2 > coax:1/2:5 > split:2(ant:dipole:A | ant:dipole:B)")
    level = _sum_dbm(intermod(t, carriers_mhz=[851, 896], **KW)[0])
    floor = noise_floor_dbm(bandwidth_hz=12_500, noise_figure_db=5)
    # a product a little under the floor still fails at the default margin, not at 0 dB
    pad = level - floor + 3
    quiet = parse(f"BDA {50 - pad / 3:g}dBm/2 > coax:1/2:5 > split:2(ant:dipole:A | ant:dipole:B)")
    assert intermod(quiet, carriers_mhz=[851, 896], **KW, margin_db=0) == []
    assert intermod(quiet, carriers_mhz=[851, 896], **KW) != []


def test_intermod_sums_sources_at_one_frequency():
    one = parse("BDA 50dBm/2 > split:2(ant:dipole:A | ant:dipole:B)")
    two = parse("BDA 50dBm/2 > split:2(split:2(ant:dipole:A | ant:dipole:B) | ant:dipole:C)")
    a = intermod(one, carriers_mhz=[851, 896], **KW)[0]
    b = intermod(two, carriers_mhz=[851, 896], **KW)[0]
    first = _sum_dbm(a)
    total = _sum_dbm(b)
    assert total > first and b.refs[:2] == ("1", "1.1.1")
    split = splitter(2, "das")
    tones = downlink(two, mhz=851).inputs_dbm
    second = pim_dbm(split.pim_dbc, tones["1.1.1"] - 3.01) + tones["1.1.1"] - 50
    assert total == pytest.approx(power_sum_dbm([first, second]), abs=0.15)


def test_intermod_counts_carrier_bandwidth():
    t = parse("BDA 50dBm/2 > split:2(ant:dipole:A | ant:dipole:B)")
    # 2 × 853 − 896 = 810 MHz; a 4 MHz uplink band at 812 to 816 misses the center
    kw = {**KW, "uplink_mhz": [(812, 816)]}
    assert intermod(t, carriers_mhz=[853, 896], **kw) == []
    wide = intermod(t, carriers_mhz=[(853, 5), (896, 10)], **kw)  # spans 2·5 + 10 = 20 MHz
    assert [p.refs[-1] for p in wide] == ["810 MHz"]
    with pytest.raises(DASError):
        intermod(t, carriers_mhz=[(853, -1), 896], **kw)


def test_intermod_counts_antennas_and_connectors():
    bare = parse("BDA 46dBm/2 > coax:1/2:5 > ant:dipole:A")
    assert intermod(bare, carriers_mhz=[851, 896], **KW) == []
    rated = parse("BDA 46dBm/2 > coax:1/2:5 > ant:dipole:A:0:-150")
    assert str(rated).endswith("ant:dipole:A:0:-150") and parse(str(rated)) == rated
    found = intermod(rated, carriers_mhz=[851, 896], **KW)
    assert found and found[0].refs == ("A", "806 MHz") and "antenna A" in found[0].message
    jumpers = intermod(bare, carriers_mhz=[851, 896], **KW, connector_pim_dbc=-155)
    assert jumpers and jumpers[0].refs == ("1", "806 MHz") and "connector" in jumpers[0].message
    with pytest.raises(DASError):
        parse("BDA 46dBm/2 > ant:dipole:A:0:5")
