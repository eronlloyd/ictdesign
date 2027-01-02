import pytest

from ictdesign.network import pon
from ictdesign.network.pon import PonError, path_class, path_classes
from ictdesign.optical.budget import POWER_PRESETS, OpticalError, PowerInput, calculate_power


@pytest.mark.parametrize("c", path_classes(), ids=lambda c: c.slug)
def test_every_class_is_balanced_and_sourced(c):
    # Each Recommendation sets launch, sensitivity and penalty so that both directions close
    # over exactly the class's maximum loss.
    assert c.balanced, c.slug
    assert c.min_loss_db < c.max_loss_db
    assert c.downstream.min_loss_db <= c.min_loss_db + 1e-9  # no overload at the class minimum
    assert c.upstream.min_loss_db <= c.min_loss_db + 1e-9
    assert c.source.startswith("Recommendation ITU-T")
    assert c.downstream_nm[0] < c.downstream_nm[1] and c.upstream_nm[0] < c.upstream_nm[1]


def test_xgs_pon_n1_by_hand():
    # G.9807.1 Tables B.9.3 and B.9.4: downstream +2 dBm less -28 dBm less 1 dB penalty = 29 dB;
    # upstream +4 dBm less -26 dBm less 1 dB = 29 dB; overload -9 and -5 dBm set 14 dB.
    c = path_class("xgs-pon-n1")
    assert c.range_db == (14, 29)
    assert c.downstream.max_loss_db == pytest.approx(29) and c.upstream.max_loss_db == 29
    assert c.downstream.min_loss_db == 14 and c.upstream.min_loss_db == 14
    assert c.upstream.receiver_power_dbm(29) == (-25, -20)
    assert c.system.upstream_gbit_s == pytest.approx(9.95328)


def test_classes_by_system():
    assert [c.name for c in path_classes("gpon")] == ["B+", "C+"]
    assert [c.name for c in path_classes("xgs-pon")] == ["N1", "N2", "E1", "E2"]
    assert path_class("gpon-c-plus").upstream_nm == (1290, 1330)  # G.984.5 reduced band
    assert path_class("gpon-b-plus").upstream_nm == (1260, 1360)


def test_differential_distance():
    dd = pon.differential_distances("xgs-pon")
    assert [(d.slug, d.max_km, d.downstream_penalty_db) for d in dd] == [
        ("dd20", 20, 1), ("dd40", 40, 2)
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: path_class("gpon-d"), "not a PON class"),
        (lambda: pon.system("epon"), "not a PON system"),
        (lambda: path_classes("epon"), "not a PON system"),
        (lambda: path_class("gpon-b-plus").link("sideways"), "not a direction"),
    ],
)
def test_errors(call, message):
    with pytest.raises(PonError, match=message):
        call()


def test_power_presets_follow_the_data():
    for c in path_classes():
        down, up = POWER_PRESETS[c.slug], POWER_PRESETS[f"{c.slug}-up"]
        assert down.rx_sensitivity_dbm == c.downstream.sensitivity_dbm
        assert up.rx_sensitivity_dbm == c.upstream.sensitivity_dbm
        assert down.attenuation_range_db == up.attenuation_range_db == c.range_db
        r = calculate_power(PowerInput.from_preset(c.slug))
        assert r.max_attenuation_db == pytest.approx(c.max_loss_db)
    assert POWER_PRESETS["xgs-pon-e2"].wavelength_nm == 1577
    assert POWER_PRESETS["xgs-pon-e2-up"].wavelength_nm == 1270
    assert POWER_PRESETS["gpon-b-plus-up"].wavelength_nm == 1310


def test_ont_losses_take_the_class_wavelength():
    plan = pon.gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
    down = pon.ont_losses(plan, pon_class="xgs-pon-n1", write=False)["ont-1"]
    up = pon.ont_losses(plan, pon_class="xgs-pon-n1-up", write=False)["ont-1"]
    # 2.46 km of fiber: 0.30 dB/km at 1577 nm, 0.47 dB/km at 1270 nm (G.652.D extended).
    assert up.loss.nominal_db - down.loss.nominal_db == pytest.approx(2.46 * (0.47 - 0.30))
    assert down.range_db == (14, 29)


def test_splitter_loss_follows_g671_by_wavelength_and_reach():
    plan = pon.gpon([32], feeder_m=0, drop_m=0)
    kw = {"end_connectors": 0, "connectors_per_splitter": 0, "splices_per_run": 0,
          "margin_db": 0, "write": False}  # fmt: skip
    assert pon.ont_losses(plan, **kw)["ont-1"].loss.nominal_db == pytest.approx(17.5)
    # 1625 nm is still WR1 (WR2's wider limits start above it, for a maintenance wavelength).
    at_1625 = pon.ont_losses(plan, wavelength_nm=1625, **kw)["ont-1"].loss.nominal_db
    assert at_1625 == pytest.approx(17.5)
    plan.nodes["s1-1"]["reach"] = "extended"
    assert pon.ont_losses(plan, **kw)["ont-1"].loss.nominal_db == pytest.approx(17.1)
    plan.nodes["s1-1"]["split"] = "2:32"
    plan.nodes["s1-1"].pop("reach")
    assert pon.ont_losses(plan, **kw)["ont-1"].loss.nominal_db == pytest.approx(18.2)


def test_a_tap_needs_its_data_sheet_loss():
    from ictdesign.optical.budget import OpticalError

    plan = pon.gpon([2], feeder_m=100, drop_m=0)
    plan.nodes["s1-1"]["split"] = "90/10"
    with pytest.raises(OpticalError, match="not a ratio such as 1:32; set insertion_loss_db"):
        pon.ont_losses(plan)
    plan.nodes["s1-1"]["insertion_loss_db"] = 10.8
    assert pon.ont_losses(plan, write=False)["ont-1"].loss.inp.other_loss_db == 10.8


def _plan():
    return pon.gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)


def test_budget_by_hand_both_directions():
    # GPON B+, 1:32 in two stages, 2.46 km. Downstream at 1490 nm: 2.46 km x 0.30 + 6 connectors
    # + 6 splices + 1:8 (10.6) + 1:4 (7.4); the ONU sees launch 1.5 dBm less that.
    g = _plan()
    b = pon.ont_budgets(g)["ont-1"]
    down = pon.ont_losses(_plan(), write=False)["ont-1"].loss.nominal_db
    assert b.downstream.max_loss_db == pytest.approx(down)
    assert b.downstream.rx_min_dbm == pytest.approx(1.5 - down)
    assert b.downstream.sensitivity_margin_db == pytest.approx(1.5 - down + 27 - 0.5)
    assert b.upstream.wavelength_nm == 1310
    up = pon.ont_losses(_plan(), pon_class="gpon-b-plus-up", write=False)["ont-1"].loss.nominal_db
    assert b.upstream.max_loss_db == pytest.approx(up)
    assert b.upstream.rx_min_dbm == pytest.approx(0.5 - up)
    # The 3 dB margin is kept, not lost, so it changes no loss and no verdict.
    wide = pon.ont_budgets(_plan(), margin_db=10, write=False)["ont-1"]
    assert wide.max_loss_db == b.max_loss_db and wide.passes == b.passes
    assert b.keeps_margin and not wide.keeps_margin
    # Least loss: G.671 minimum of each splitter, no fiber, connectors, splices or margin.
    from ictdesign.optical.components import pon_splitter

    least = pon_splitter(8).il_db(1490)[0] + pon_splitter(4).il_db(1490)[0]
    assert b.downstream.min_loss_db == pytest.approx(least)
    assert b.downstream.rx_max_dbm == pytest.approx(5 - least)
    assert b.downstream.overload_headroom_db == pytest.approx(-8 - (5 - least))
    assert b.path == ("olt", "s1-1", "s2-1", "ont-1") and b.length_m == 2460
    assert g.nodes["ont-1"]["rx_downstream_dbm"] == round(b.downstream.rx_min_dbm, 2)
    assert g.nodes["ont-1"]["budget_passes"] is b.passes


def test_budget_flags_short_long_and_overload():
    far = pon.ont_budgets(pon.gpon([64], feeder_m=20000), pon_class="gpon-b-plus")["ont-1"]
    assert not far.passes
    assert any("over the class maximum" in p for p in far.problems)
    assert any("short of its sensitivity" in p for p in far.problems)
    near = pon.ont_budgets(pon.gpon([2], feeder_m=100), pon_class="gpon-b-plus")["ont-1"]
    assert any("attenuator" in p for p in near.problems)
    assert any("over its overload" in p for p in near.problems)
    assert near.link("upstream") is near.upstream
    with pytest.raises(PonError):
        near.link("sideways")


def test_budget_least_loss_uses_fiber_and_splitter_overrides():
    g = _plan()
    for a in g.nodes.values():
        if a.get("split") == "1:8":
            a["min_insertion_loss_db"] = 9.0
    b = pon.ont_budgets(g, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.2, write=False)
    from ictdesign.optical.components import pon_splitter

    expect = 9.0 + pon_splitter(4).il_db(1270)[0] + 2.46 * 0.2
    assert b["ont-1"].upstream.min_loss_db == pytest.approx(expect)
    assert "rx_upstream_dbm" not in g.nodes["ont-1"]
    with pytest.raises(PonError):
        pon.ont_budgets(g, pon_class="nope")


def test_return_loss_by_hand():
    # A 1:2 at 1 km, 50 m drops, grade 2 (45 dB) connectors, no backscatter. From the OLT at
    # 1490 nm: its own connector, the splitter's near connector and its -55 dB reflectance
    # behind 0.3 dB of fiber, each output's connector behind the splitter's G.671 minimum too, and
    # each ONT's connector past its drop, all seen through their loss twice.
    import math

    from ictdesign.optical.components import pon_splitter

    g = pon.gpon([2], feeder_m=1000, drop_m=50)
    r = pon.odn_return_loss(g, rl_grade="2", backscatter_db=None)
    il = pon_splitter(2).il_db(1490)[0]
    mated, refl = 10**-4.5, 10**-5.5

    def seen(x, loss):
        return x * 10 ** (-2 * loss / 10)

    total = (
        mated
        + seen(mated + refl, 0.3)
        + 2 * seen(mated, 0.3 + il)
        + 2 * seen(mated, 0.3 + il + 0.015)
    )
    assert r.from_olt_db == pytest.approx(-10 * math.log10(total))
    # From an ONU at 1310 nm: its connector, the far connector past its drop, then the splitter
    # and its near connector, and the OLT's connector, each also behind the splitter's loss.
    il_up = pon_splitter(2).il_db(1310)[0]
    drop = 0.40 * 0.05
    up = mated + seen(mated, drop) + seen(refl + mated, drop + il_up)
    up += seen(mated, drop + il_up + 0.40)
    assert r.from_onu_db["ont-1"] == pytest.approx(-10 * math.log10(up))
    assert (r.downstream_nm, r.upstream_nm, r.min_orl_db) == (1490, 1310, 32)
    assert g.nodes["olt"]["orl_db"] == round(r.from_olt_db, 1)
    assert g.nodes["ont-2"]["orl_db"] == round(r.from_onu_db["ont-2"], 1)


def test_return_loss_open_ports_backscatter_and_errors():
    g = pon.gpon([8], feeder_m=5000, drop_m=50)
    base = pon.odn_return_loss(g, write=False)
    assert base.passes and base.worst_onu is not None
    g.nodes["s1-1"]["open_ports"] = 4  # four unused outputs, angled plugs left open (55 dB)
    opened = pon.odn_return_loss(g, write=False)
    assert opened.from_olt_db < base.from_olt_db
    assert opened.from_onu_db == base.from_onu_db  # the splitter keeps them from the ONUs
    bare = pon.odn_return_loss(g, rl_grade="2", write=False)
    assert bare.from_olt_db < opened.from_olt_db  # a flat end reflects at Fresnel
    none = pon.odn_return_loss(pon.gpon([8], feeder_m=5000), backscatter_db=None, write=False)
    assert none.from_olt_db > base.from_olt_db
    with pytest.raises(OpticalError):
        pon.odn_return_loss(g, rl_grade="9")
    with pytest.raises(OpticalError):
        pon.odn_return_loss(g, backscatter_db=-5)
    with pytest.raises(PonError):
        pon.odn_return_loss(g, pon_class="nope")


def _stretch(g, ont, extra_m):
    """Lengthen one ONT's drop."""
    for e in g.edges:
        if ont in (e.u, e.v):
            e.attrs["length_m"] += extra_m


def test_reach_by_hand():
    # GPON B+ 1:32 at 2.46 km: the upstream at 1310 nm has the least budget left, 28 dB less
    # its most loss, at 0.40 dB/km of more fiber.
    g = _plan()
    b = pon.ont_budgets(_plan(), write=False)["ont-1"]
    r = pon.port_reach(g)
    o = r.onts["ont-1"]
    assert o.room_km["fiber distance"] == pytest.approx(20 - 2.46)
    assert o.room_km["logical reach"] == pytest.approx(60 - 2.46)
    assert o.room_km["power budget"] == pytest.approx((28 - b.upstream.max_loss_db) / 0.40)
    assert o.limit == "power budget" and o.passes
    assert g.nodes["ont-1"]["reach_limit"] == "power budget"
    assert g.nodes["ont-1"]["fiber_km"] == 2.46
    # XGS-PON sets no logical reach apart from fiber distance.
    x = pon.port_reach(_plan(), pon_class="xgs-pon-n1", write=False)
    assert "logical reach" not in x.onts["ont-1"].room_km
    assert x.category.slug == "dd20"


def test_differential_distance_picks_and_checks_a_category():
    g = pon.gpon([4], feeder_m=1000, drop_m=50)
    _stretch(g, "ont-4", 25000)  # 25 km farther than the others
    r = pon.port_reach(g, pon_class="xgs-pon-e2", write=False)
    assert r.differential_km == pytest.approx(25)
    assert r.category.slug == "dd40"
    # DD40's 2 dB downstream penalty (1 dB more than the class's) costs the far ONT budget.
    far = r.onts["ont-4"]
    b = pon.ont_budgets(g, pon_class="xgs-pon-e2", write=False)["ont-4"]
    down = (min(b.downstream.sensitivity_margin_db, 35 - b.downstream.max_loss_db) - 1) / 0.30
    up = min(b.upstream.sensitivity_margin_db, 35 - b.upstream.max_loss_db) / 0.47
    assert far.room_km["power budget"] == pytest.approx(min(down, up))
    pinned = pon.port_reach(g, pon_class="xgs-pon-e2", differential="dd20", write=False)
    assert any("more than DD20 allows" in p for p in pinned.problems)
    gp = pon.port_reach(g, pon_class="gpon-c-plus", write=False)
    assert gp.category is None
    assert any("largest differential distance of 20 km" in p for p in gp.problems)
    with pytest.raises(PonError):
        pon.port_reach(g, pon_class="xgs-pon-e2", differential="dd99")


def test_reach_past_the_fiber_limit():
    r = pon.port_reach(pon.gpon([2], feeder_m=21000), pon_class="gpon-b-plus", write=False)
    o = r.onts["ont-1"]
    assert o.limit == "fiber distance" and not o.passes and not r.passes
    assert r.problems[0].startswith("ont-1 at 21.05 km is 1.05 km past its fiber distance")


@pytest.mark.parametrize(
    "call",
    [
        lambda: pon.gpon([3], feeder_m=100),
        lambda: pon.gpon([64, 4], feeder_m=100),
        lambda: pon.ont_losses(pon.gpon([4], feeder_m=100), pon_class="nope"),
        lambda: pon.ont_budgets(pon.gpon([4], feeder_m=100), min_fiber_db_per_km=9),
        lambda: pon.ont_budgets(pon.gpon([4], feeder_m=600_000)),
        lambda: pon.odn_return_loss(pon.gpon([4], feeder_m=100), backscatter_db=-5),
        lambda: pon.port_reach(pon.gpon([4], feeder_m=100), differential="dd40"),
    ],
)
def test_pon_raises_its_own_error(call):
    # PonError is an OpticalError, so code that caught that still works.
    assert issubclass(PonError, OpticalError)
    with pytest.raises(PonError):
        call()
