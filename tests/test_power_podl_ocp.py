import pytest

from ictdesign.power.circuits import Load
from ictdesign.power.conductors import conductor
from ictdesign.power.dc import Plant, feed, plant_check, window
from ictdesign.power.ocp import OcpError, Rack48, bus_window, calculate, shelf
from ictdesign.power.podl import PodlError, podl_class, podl_classes, port, smallest_class
from ictdesign.schematic.models import from_dc_plant

CU18 = conductor("18 AWG Cu")


def test_podl_classes():
    assert [c.number for c in podl_classes()] == list(range(16))
    assert len(podl_classes("IEEE 802.3bu")) == 10 and len(podl_classes("IEEE 802.3cg")) == 6
    for c in podl_classes():
        assert c.pse_min_v < c.pse_max_v and c.pd_w < c.pse_w
        assert c.pse_w == pytest.approx(c.pse_min_v * c.max_a, rel=0.03)
    assert podl_class(podl_class(3)) is podl_class(3)
    with pytest.raises(PodlError):
        podl_class(16)
    with pytest.raises(PodlError):
        podl_classes("IEEE 802.3bt")


def test_podl_port():
    ok = port(15, CU18, 100)
    assert ok.passes and ok.current_a <= 1.579
    assert ok.current_a * ok.pd_v == pytest.approx(52, rel=0.01)
    # at the class's own loop limit the PD gets its power at the class's current
    edge = podl_class(15).max_loop_ohm
    assert edge == pytest.approx((50 * 1.579 - 52) / 1.579**2, abs=0.01)
    assert not port(15, CU18, 300).passes
    assert "more than the class" in port(10, CU18, 10, pd_w=2).problems[0]
    assert port(10, CU18, 1000, pd_w=1).passes
    with pytest.raises(PodlError):
        port(10, CU18, 0)
    with pytest.raises(PodlError):
        port(10, CU18, 10, pd_w=-1)


def test_smallest_class():
    assert smallest_class(1, CU18, 1000).number == 10
    assert smallest_class(40, CU18, 100).number == 15
    assert smallest_class(4, CU18, 50, standard="IEEE 802.3bu").number == 3
    with pytest.raises(PodlError):
        smallest_class(60, CU18, 100)


def test_ocp_rack():
    assert shelf().redundant_w == 15000 and shelf().rectifiers * shelf().rectifier_w == 18000
    assert bus_window("orv3-54v").min_v == 52
    rack = Rack48("A07", shelves=2, busbar_a=500)
    r = calculate(rack, [Load("N1", 4200)] * 6)
    assert r.load_w == 25200 and r.node_a["N1"] == pytest.approx(91.3, abs=0.01)
    assert "rated 500 A" in r.problems[0]
    assert calculate(Rack48("A07", shelves=2), [Load("N1", 4200)] * 6).passes
    low = calculate(Rack48("B1"), [Load("N1", 1000, 48)])
    assert "may fall to 46 V" in low.problems[0]
    assert calculate(Rack48("B1", window="orv3-54v"), [Load("N1", 1000, 48)]).passes
    with pytest.raises(OcpError):
        Rack48("X", shelves=0)
    with pytest.raises(OcpError):
        Rack48("X", window="orv3-12v")
    with pytest.raises(OcpError):
        Rack48("X", shelf="nope")


def test_380v_plant():
    w = window("380 V")
    assert (w.min_v, w.max_v) == (260.0, 400.0)
    hv = Plant("HV-1", rectifiers=4, rectifier_a=30, system="380v")
    assert hv.cells == 168 and Plant("PL-1", 4, 50).cells == 24
    f = feed(hv, "H-3", 60, conductor("4 AWG Cu"), 60, [Load("Rack-3", 12000)])
    assert f.circuit.feed.voltage_v == 380 and f.passes
    far = feed(hv, "H-4", 60, conductor("4 AWG Cu"), 900, [Load("Rack-4", 12000)])
    assert "260 V" in far.problems[0]
    over = Plant("HV-2", rectifiers=4, rectifier_a=30, system="380v", cells=180)
    assert "over the 380 V DC window" in plant_check(over, [f]).problems[0]
    svg = from_dc_plant(hv, [f]).to_svg()
    assert "380 V" in svg and "-48 V" not in svg


def test_plant_problems_named_once():
    hv = Plant("HV-1", rectifiers=4, rectifier_a=30, system="380v")
    f = feed(hv, "H-3", 60, conductor("6 AWG Cu"), 60, [Load("Rack-3", 12000)])
    assert all(not p.startswith("H-3: H-3:") for p in plant_check(hv, [f]).problems)


# --- limit cases (docs/contributing.md#testing): under, at and over each limit -------------------


@pytest.mark.parametrize(("draw_w", "fails"), [(3749.99, False), (3750, False), (3750.01, True)])
def test_a_rack_loaded_exactly_to_its_shelves_passes(draw_w, fails):
    # One 15 kW shelf with a rectifier out gives 15,000 W: four nodes of 3,750 W fill it.
    r = calculate(Rack48("A1"), [Load(f"N{i}", draw_w) for i in range(4)])
    assert any("with one rectifier each out" in p for p in r.problems) is fails


@pytest.mark.parametrize(("draw_w", "fails"), [(4599, False), (4600, False), (4601, True)])
def test_a_node_drawing_exactly_the_connector_rating_passes(draw_w, fails):
    # At the ORv3 51 V window's 46 V floor, 4,600 W is 100 A, the IT gear connector's rating.
    r = calculate(Rack48("A1"), [Load("N1", draw_w)])
    assert any("IT gear connector" in p for p in r.problems) is fails


@pytest.mark.parametrize(("min_v", "fails"), [(45.9, False), (46, False), (46.1, True)])
def test_gear_needing_exactly_the_busbar_floor_passes(min_v, fails):
    r = calculate(Rack48("A1"), [Load("N1", 1000, min_v)])
    assert any("may fall to 46 V" in p for p in r.problems) is fails


def test_mt_diablo_power_rack_frame_and_output():
    from ictdesign.power.ocp import power_rack

    r = power_rack()
    assert (r.height_mm, r.tall_height_mm, r.width_mm, r.depth_mm) == (
        2329, 2410, (600, 711), (1200, 1219))  # fmt: skip
    assert r.target_load_kg == 2721.6  # 6000 lb
    with pytest.raises(OcpError):
        power_rack("diablo-9000")


def test_power_rack_feeds_it_racks_by_whole_cables():
    from ictdesign.power.ocp import feed as feed_it
    from ictdesign.power.ocp import power_rack

    r = power_rack()
    f = feed_it(r, {"A": 100, "B": 101, "C": 0}, cable_kw=50)
    assert f.cables == {"A": 2, "B": 3, "C": 0} and f.passes  # hand: 100/50 = 2, 101/50 -> 3
    assert feed_it(r, {"A": 1100}).passes  # exactly the rating
    assert not feed_it(r, {"A": 1100.5}).passes
    with pytest.raises(OcpError):
        feed_it(r, {"A": 10}, cable_kw=75)
    with pytest.raises(OcpError):
        feed_it(r, {"A": -1})


@pytest.mark.parametrize(("load_kw", "fails"), [(90, False), (90.01, True)])
def test_a_rack_spot_keeps_its_load_with_one_feed_lost(load_kw, fails):
    from ictdesign.power.ocp import spot_check, spot_feed

    s = spot_feed()
    assert (s.feeds, s.spare_feeds, s.outlets_per_feed) == (4, 1, 2)
    result = spot_check(load_kw)
    assert result.per_feed_kw == round(load_kw / 3, 2) and (not result.passes) == fails


def test_sst_source_blocks():
    from ictdesign.power.ocp import mv_source

    assert mv_source().input_kv == 13.8 and mv_source().ratings_mw == (5,)
    assert mv_source("sst-34.5kv").output_v == 800
    with pytest.raises(OcpError):
        mv_source("sst-69kv")


def test_mv_sources_share_the_loads_whole_and_in_order():
    from ictdesign.power.ocp import mv_feed, mv_source

    sst = mv_source("sst-34.5kv")
    f = mv_feed(sst, {"A": 6000, "B": 4000, "C": 1000}, rating_mw=10, spare=2)
    assert [b.loads_kw for b in f.blocks] == [{"A": 6000, "B": 4000}, {"C": 1000}]
    assert (f.count, f.load_kw, f.passes) == (4, 11000, True)  # exactly the rating fits
    # by hand: 10,000 / (1.732 x 34.5 x 0.98 x 0.98) = 174.2 A
    assert f.blocks[0].input_a == 174.2 and f.blocks[0].used_pct == 100
    assert len(f.assumed) == 1 and "half load" in f.assumed[0]  # only C's source is so empty


def test_mv_sources_say_what_was_assumed_and_what_is_over():
    from ictdesign.power.ocp import mv_feed, mv_source

    sst = mv_source("sst-34.5kv")
    assert mv_feed(sst, {"A": 5000}).assumed == ("Sources of 5 MW", "1 spare source")
    assert mv_feed(sst, {"A": 5001}).rating_mw == 10
    assert mv_feed(mv_source(), {"A": 4000}).assumed == ("1 spare source",)  # one rating only
    over = mv_feed(sst, {"A": 12000, "B": 100}, spare=0)
    assert over.failures == ("A draws 12000 kW; one sst-34.5kv source gives up to 10000 kW.",)
    assert len(over.blocks) == 2


@pytest.mark.parametrize("how", [
    {"loads_kw": {}}, {"loads_kw": {"A": 0}}, {"loads_kw": {"A": 1}, "rating_mw": 7},
    {"loads_kw": {"A": 1}, "spare": -1},
])  # fmt: skip
def test_mv_sources_refuse_what_cannot_be(how):
    from ictdesign.power.ocp import mv_feed, mv_source

    with pytest.raises(OcpError):
        mv_feed(mv_source("sst-34.5kv"), **how)
