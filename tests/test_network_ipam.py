import doctest
import ipaddress

import pytest

import ictdesign.network.ipam as ipam_pkg
from ictdesign.errors import ICTDesignError
from ictdesign.network import subnet
from ictdesign.network.ipam import (
    IpamError,
    Need,
    Plan,
    Subnet,
    allocate,
    allocate_sites,
    assign,
    check,
    check_topology,
    checks,
    errors,
    needs,
    plan,
    prefix_for,
    site_needs,
    site_size,
    sites,
    topology,
    usable_hosts,
    warnings,
)
from ictdesign.network.topology import Device, Topology, Vlan


def test_module_doctests():
    from ictdesign.network.ipam import drawing, netbox

    for module in (ipam_pkg, plan, checks, sites, topology, drawing, netbox):
        assert doctest.testmod(module).failed == 0


# --- sizing --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("addresses", "prefixlen"),
    [(1, 32), (2, 31), (3, 29), (6, 29), (7, 28), (14, 28), (126, 25), (254, 24), (255, 23)],
)
def test_prefix_for_ipv4(addresses, prefixlen):
    assert prefix_for(addresses) == prefixlen
    # The prefix holds the addresses, and the next longer one does not.
    assert usable_hosts(f"10.0.0.0/{prefixlen}") >= addresses
    if prefixlen < 32:
        assert usable_hosts(f"10.0.0.0/{prefixlen + 1}") < addresses


def test_prefix_for_ipv6_and_errors():
    assert prefix_for(2, 6) == 127
    assert prefix_for(2**64, 6) == 64
    with pytest.raises(IpamError):
        prefix_for(0)
    with pytest.raises(IpamError):
        prefix_for(2**33)


def test_usable_hosts_agrees_with_the_calculator():
    for prefix in ("10.0.0.0/24", "10.0.0.0/30", "10.0.0.0/31", "10.0.0.1/32", "2001:db8::/64"):
        assert usable_hosts(prefix) == subnet.calculate(prefix).usable_hosts


def test_need_addresses_by_hand():
    # 180 hosts with 25 % growth = 225, plus a gateway = 226 -> a /24 (254 usable).
    need = Need("Staff", hosts=180)
    assert need.addresses(25) == 226
    assert Need("Staff", hosts=180, growth_pct=0, reserved=3).addresses(25) == 183
    # 100 hosts at 10 % is exactly 110, not 111 from float error.
    assert Need("x", hosts=100).addresses(10) == 111


# --- allocate ------------------------------------------------------------------------------


def _assert_valid(p):
    root = ipaddress.ip_network(p.parent)
    nets = [ipaddress.ip_network(s.network) for s in p.subnets]
    free = [ipaddress.ip_network(f) for f in p.free]
    for n in nets + free:
        assert n.subnet_of(root)
    every = nets + free
    for i, a in enumerate(every):
        for b in every[i + 1 :]:
            assert not a.overlaps(b)
    assert sum(n.num_addresses for n in every) == root.num_addresses
    assert errors(check(p)) == []


def test_allocate_largest_first_and_in_address_order():
    p = allocate("10.20.0.0/22", [
        Need("Cameras", hosts=40, vlan=30),
        Need("Staff", hosts=180, vlan=10),
        Need("Voice", hosts=90, vlan=20),
    ])  # fmt: skip
    assert [(s.name, s.network) for s in p.subnets] == [
        ("Staff", "10.20.0.0/24"),
        ("Voice", "10.20.1.0/25"),
        ("Cameras", "10.20.1.128/26"),
    ]
    assert p.subnet("Staff").gateway == "10.20.0.1"
    assert p.subnet("Staff").capacity == 253
    assert p.free == ("10.20.1.192/26", "10.20.2.0/23")
    assert p.used_addresses == 448
    assert p.utilization_pct == 43.8
    _assert_valid(p)


def test_allocate_gateway_last_and_reserved_pair():
    p = allocate("10.0.0.0/24", [Need("Servers", hosts=20, reserved=3)], gateway="last")
    s = p.subnets[0]
    assert s.network == "10.0.0.0/27"  # 25 + 3 = 28 addresses
    assert s.gateway == "10.0.0.30"
    assert s.capacity == 27


def test_allocate_links_and_loopbacks():
    p = allocate("10.255.0.0/24", [
        Need("Loopback", hosts=1, reserved=0, growth_pct=0),
        Need("Link-1", hosts=2, reserved=0, growth_pct=0),
        Need("Link-2", hosts=2, reserved=0, growth_pct=0),
    ])  # fmt: skip
    assert [s.network for s in p.subnets] == ["10.255.0.0/31", "10.255.0.2/31", "10.255.0.4/32"]
    assert all(s.gateway == "" for s in p.subnets)
    _assert_valid(p)


def test_allocate_keeps_existing_networks():
    p = allocate("10.0.0.0/23", [
        Need("Legacy", hosts=50, network="10.0.0.0/25"),
        Need("Staff", hosts=180),
        Need("Voice", hosts=40),
    ])  # fmt: skip
    assert p.subnet("Legacy").network == "10.0.0.0/25"
    assert p.subnet("Staff").network == "10.0.1.0/24"
    assert p.subnet("Voice").network == "10.0.0.128/26"
    _assert_valid(p)


def test_allocate_ipv6():
    p = allocate("2001:db8:20::/48", [
        Need("Staff", hosts=400, vlan=10),
        Need("Voice", hosts=90, vlan=20),
        Need("Core", hosts=2, reserved=0, prefixlen=127),
    ])  # fmt: skip
    assert [s.network for s in p.subnets] == [
        "2001:db8:20::/64", "2001:db8:20:1::/64", "2001:db8:20:2::/127",
    ]  # fmt: skip
    assert p.subnet("Voice").gateway == "2001:db8:20:1::1"
    _assert_valid(p)


def test_allocate_errors():
    with pytest.raises(IpamError, match="no room left for Voice"):
        allocate("10.0.0.0/24", [Need("Staff", hosts=200), Need("Voice", hosts=100)])
    with pytest.raises(IpamError, match="outside"):
        allocate("10.0.0.0/24", [Need("Old", network="10.0.1.0/25")])
    with pytest.raises(IpamError, match="overlaps"):
        allocate("10.0.0.0/24", [Need("A", network="10.0.0.0/25"),
                                 Need("B", network="10.0.0.64/26")])  # fmt: skip
    with pytest.raises(IpamError, match="Two needs"):
        allocate("10.0.0.0/24", [Need("A", hosts=2), Need("A", hosts=2)])
    with pytest.raises(IpamError, match="not a network"):
        allocate("10.0.0.5/24", [])
    with pytest.raises(IpamError, match="can't fit"):
        allocate("10.0.0.0/24", [Need("A", prefixlen=16)])
    with pytest.raises(IpamError, match="gateway"):
        allocate("10.0.0.0/24", [], gateway="middle")  # type: ignore[arg-type]
    assert issubclass(IpamError, ICTDesignError)


def test_allocate_fills_a_block_exactly():
    p = allocate("10.0.0.0/24", [Need(f"S{i}", hosts=50, growth_pct=0) for i in range(4)])
    assert [s.network for s in p.subnets] == [f"10.0.0.{i * 64}/26" for i in range(4)]
    assert p.free == ()


# --- check ---------------------------------------------------------------------------------


def _kinds(problems):
    return [(p.kind, p.refs, p.severity) for p in problems]


def test_check_network_and_outside():
    found = check([
        Subnet("Bad", "10.0.0.5/24"),
        Subnet("Junk", "ten"),
        Subnet("Away", "10.9.0.0/24"),
        Subnet("V6", "2001:db8::/64", gateway=""),
    ], parent="10.0.0.0/16")  # fmt: skip
    assert _kinds(found) == [
        ("network", ("Bad",), "error"),
        ("network", ("Junk",), "error"),
        ("outside", ("Away",), "error"),
        ("outside", ("V6",), "error"),
    ]
    assert "10.0.0.0/24" in found[0].message


def test_check_gateways():
    found = check([
        Subnet("Out", "10.0.0.0/24", gateway="10.0.1.1"),
        Subnet("Net", "10.0.1.0/24", gateway="10.0.1.0"),
        Subnet("Bcast", "10.0.2.0/24", gateway="10.0.2.255"),
        Subnet("Text", "10.0.3.0/24", gateway="router"),
        Subnet("Link", "10.0.4.0/31", gateway="10.0.4.0"),
        Subnet("Fam", "10.0.5.0/24", gateway="2001:db8::1"),
    ])  # fmt: skip
    assert _kinds(found) == [
        ("gateway", ("Out",), "error"),
        ("gateway", ("Net",), "error"),
        ("gateway", ("Bcast",), "error"),
        ("gateway", ("Text",), "error"),
        ("gateway", ("Fam",), "error"),
    ]
    assert "broadcast" in found[2].message


def test_check_size_and_full():
    found = check([
        Subnet("Tight", "10.0.0.0/26", hosts=62),
        Subnet("Full", "10.0.1.0/26", hosts=55),
        Subnet("Fine", "10.0.2.0/26", hosts=40),
    ])  # fmt: skip
    assert _kinds(found) == [("size", ("Tight",), "error"), ("full", ("Full",), "warning")]
    assert "/25" in found[0].message
    assert check([Subnet("Full", "10.0.1.0/26", hosts=55)], full_pct=95) == []


def test_check_overlap_vlan_and_ipv6_prefix():
    found = check([
        Subnet("A", "10.0.0.0/24", vlan=10, site="HQ"),
        Subnet("B", "10.0.0.128/25", vlan=20, site="HQ"),
        Subnet("C", "10.0.1.0/24", vlan=10, site="HQ"),
        Subnet("D", "10.0.2.0/24", vlan=10, site="Annex"),
        Subnet("E", "2001:db8::/64", vlan=10, site="HQ"),
        Subnet("F", "2001:db8:1::/56", hosts=40),
        Subnet("G", "2001:db8:2::/127", hosts=2, reserved=0),
    ])  # fmt: skip
    assert _kinds(found) == [
        ("overlap", ("A", "B"), "error"),
        ("vlan", ("A", "C"), "warning"),
        ("ipv6-prefix", ("F",), "warning"),
    ]
    assert len(errors(found)) == 1 and len(warnings(found)) == 2


def test_check_bad_parent():
    assert _kinds(check([], parent="nope")) == [("network", (), "error")]


# --- sites ---------------------------------------------------------------------------------


def test_site_size_by_hand():
    # 400 hosts -> 501 addresses -> /23 (512); 200 -> 251 -> /24 (256); 768 -> a /22.
    assert site_size([Need("Staff", hosts=400), Need("Voice", hosts=200)]) == 22
    assert site_size([Need("A", hosts=10, prefixlen=64), Need("B", hosts=10)], version=6) == 63
    with pytest.raises(TypeError):
        site_size([Need("A", hosts=10)], 6)  # type: ignore[misc]
    with pytest.raises(IpamError):
        site_size([])


def test_allocate_sites_nested_and_summarized():
    sp = allocate_sites("10.20.0.0/16", {
        "HQ": [Need("Staff", hosts=400, vlan=10), Need("Voice", hosts=200, vlan=20)],
        "Annex": [Need("Staff", hosts=60, vlan=10), Need("Voice", hosts=20, vlan=20)],
    })  # fmt: skip
    assert [(b.name, b.network) for b in sp.blocks.subnets] == [
        ("HQ", "10.20.0.0/22"), ("Annex", "10.20.4.0/24"),
    ]  # fmt: skip
    for site, site_plan in sp.plans.items():
        block = ipaddress.ip_network(sp.blocks.subnet(site).network)
        for s in site_plan.subnets:
            assert s.site == site
            assert ipaddress.ip_network(s.network).subnet_of(block)
    assert len(sp.subnets) == 4
    assert errors(check(list(sp.subnets), parent="10.20.0.0/16")) == []
    # The same name at two sites is two subnets, and messages say which site.
    clash = [Subnet("Staff", "10.0.0.0/24", site="HQ"), Subnet("Staff", "10.0.0.0/25", site="B")]
    assert "HQ Staff's" in check(clash)[0].message
    assert sp.site("Annex").subnet("Voice").network == "10.20.4.128/27"
    with pytest.raises(KeyError):
        sp.site("Nowhere")


def test_allocate_sites_fixed_size():
    sp = allocate_sites("10.0.0.0/16", {
        "A": [Need("Staff", hosts=10)], "B": [Need("Staff", hosts=10)],
    }, site_prefixlen=20)  # fmt: skip
    assert [b.network for b in sp.blocks.subnets] == ["10.0.0.0/20", "10.0.16.0/20"]
    with pytest.raises(IpamError, match="larger site_prefixlen"):
        allocate_sites("10.0.0.0/16", {"A": [Need("Big", hosts=300)]}, site_prefixlen=24)


# --- topology ------------------------------------------------------------------------------


def _campus():
    t = Topology("Campus", vlans=[Vlan(10, "Staff"), Vlan(20, "Voice"), Vlan(99, "Mgmt")])
    t.devices += [
        Device("CORE-1", "core", location="HQ"),
        Device("ACC-1", "access", access_ports=48, vlans=(10, 20), location="HQ"),
        Device("ACC-2", "access", access_ports=24, vlans=(10,), location="HQ", quantity=2),
        Device("ACC-3", "access", access_ports=24, vlans=(10, 20), location="Annex"),
    ]
    return t


def test_needs_count_ports_per_vlan():
    found = needs(_campus())
    # Staff: 48 + 2 x 24 + 24 = 120 ports; Voice: 48 + 24 = 72.
    assert [(n.name, n.vlan, n.hosts) for n in found] == [("Staff", 10, 120), ("Voice", 20, 72)]
    found = needs(_campus(), hosts={20: 30, 99: 10})
    assert [(n.name, n.hosts) for n in found] == [("Staff", 120), ("Voice", 30), ("Mgmt", 10)]
    assert needs(Topology("Empty")) == []


def test_site_needs_and_unnamed_vlans():
    by_site = site_needs(_campus(), lambda d: d.location)
    assert {s: [(n.name, n.hosts) for n in ns] for s, ns in by_site.items()} == {
        "Annex": [("Staff", 24), ("Voice", 24)],
        "HQ": [("Staff", 96), ("Voice", 48)],
    }
    t = Topology("T", devices=[Device("A", "access", access_ports=8, vlans=(42,))])
    assert needs(t)[0].name == "VLAN 42"


def test_assign_writes_subnets_and_keeps_the_original():
    t = _campus()
    plan = allocate("10.20.0.0/22", needs(t))
    out = assign(t, plan)
    assert [(v.id, v.subnet) for v in out.vlans] == [
        (10, "10.20.0.0/24"), (20, "10.20.1.0/25"), (99, ""),
    ]  # fmt: skip
    assert all(v.subnet == "" for v in t.vlans)
    assert check_topology(out) == []
    # A planned VLAN the topology doesn't name is added.
    extra = allocate("10.30.0.0/24", [Need("Cams", hosts=10, vlan=30)])
    assert assign(Topology("T"), extra).vlans == [Vlan(30, "", "10.30.0.0/28")]


def test_assign_refuses_two_subnets_for_one_vlan():
    sp = allocate_sites("10.20.0.0/16", site_needs(_campus(), lambda d: d.location))
    with pytest.raises(IpamError, match="two subnets"):
        assign(_campus(), Plan(sp.parent, sp.subnets, ()))
    assert assign(_campus(), sp.site("HQ")).vlans[0].subnet == "10.20.0.0/25"


def test_check_topology_against_ports():
    t = Topology("T", vlans=[Vlan(10, "Staff", "10.0.0.0/25"), Vlan(20, "Voice", "10.0.1.0/24"),
                             Vlan(30, "Cams"), Vlan(40, "Spare")],
                 devices=[Device("A", "access", access_ports=120, vlans=(10, 20, 30))])  # fmt: skip
    found = check_topology(t, parent="10.0.0.0/22")
    assert [(p.kind, p.refs, p.severity) for p in found] == [
        ("full", ("Staff",), "warning"),
        ("missing", ("Cams",), "error"),
    ]
    found = check_topology(t, hosts={10: 200})
    assert ("size", ("Staff",)) in [(p.kind, p.refs) for p in found]


# --- NetBox --------------------------------------------------------------------------------


def test_to_netbox_plan_without_sites():
    from ictdesign.network.ipam.netbox import counts, to_netbox

    p = allocate("10.0.0.0/24", [Need("Staff", hosts=100, vlan=10),
                                 Need("Link", hosts=2, reserved=0, growth_pct=0)])  # fmt: skip
    data = to_netbox(p, status="reserved")
    assert data["sites"] == []
    assert data["vlan_groups"] == [{"name": "10.0.0.0/24 VLANs", "slug": "10-0-0-0-24-vlans"}]
    assert data["prefixes"][0] == {"prefix": "10.0.0.0/24", "status": "container",
                                   "description": "Address plan"}  # fmt: skip
    staff, link = data["prefixes"][1:]
    assert staff["vlan"] == {"group": "10-0-0-0-24-vlans", "vid": 10}
    assert staff["status"] == "reserved" and "scope" not in staff
    assert "vlan" not in link
    assert data["ip_addresses"] == [{"address": "10.0.0.1/25", "status": "reserved",
                                     "description": "Staff gateway"}]  # fmt: skip
    assert counts(data)["vlans"] == [("10-0-0-0-24-vlans", 10, "Staff")]


def test_to_netbox_sites_and_shared_vlan_ids():
    from ictdesign.network.ipam.netbox import counts, to_netbox

    sp = allocate_sites("10.250.0.0/16", {
        "HQ": [Need("Staff", hosts=400, vlan=10)], "Annex": [Need("Staff", hosts=60, vlan=10)],
    })  # fmt: skip
    data = to_netbox(sp)
    assert [s["slug"] for s in data["sites"]] == ["hq", "annex"]
    assert [(g["slug"], g["scope"]) for g in data["vlan_groups"]] == [
        ("hq-vlans", "hq"), ("annex-vlans", "annex"),
    ]  # fmt: skip
    assert [(v["group"], v["vid"]) for v in data["vlans"]] == [
        ("hq-vlans", 10),
        ("annex-vlans", 10),
    ]
    assert [p["status"] for p in data["prefixes"]] == ["container"] * 3 + ["active"] * 2
    assert len(counts(data)["prefixes"]) == 5


def test_to_netbox_site_for_unsited_subnets_and_errors():
    from ictdesign.network.ipam.netbox import to_netbox

    p = allocate("10.0.0.0/24", [Need("Staff", hosts=10, vlan=10)])
    data = to_netbox(p, site="Main office")
    assert data["sites"] == [{"name": "Main office", "slug": "main-office"}]
    assert data["prefixes"][1]["scope"] == "main-office"
    with pytest.raises(IpamError, match="status"):
        to_netbox(p, status="planned")  # type: ignore[arg-type]
    clash = Plan("10.0.0.0/24", (Subnet("A", "10.0.0.0/25", vlan=10),
                                 Subnet("B", "10.0.0.128/25", vlan=10)), ())  # fmt: skip
    with pytest.raises(IpamError, match="one name"):
        to_netbox(clash)
    same = Plan("10.0.0.0/24", (Subnet("A", "10.0.0.0/25", vlan=10),
                                Subnet("A", "10.0.0.128/25", vlan=10)), ())  # fmt: skip
    assert len(to_netbox(same)["vlans"]) == 1


# --- drawings ------------------------------------------------------------------------------


def _shapes(items, kind):
    return [it for it in items if isinstance(it, kind)]


def test_block_bar_to_scale():
    from ictdesign.draw.shapes import Rect, Text
    from ictdesign.network.ipam.drawing import FREE, block_bar

    p = allocate("10.0.0.0/24", [Need("A", hosts=100, growth_pct=0), Need("B", hosts=20)])
    items = block_bar(p, width_mm=100)
    free = [r for r in _shapes(items, Rect) if r.fill == FREE]
    # A is a /25: half the bar; B a /27 (20 + 25 % + 1 = 26): an eighth after it.
    boxes = [r for r in _shapes(items, Rect) if r.fill and r.fill != FREE and r.title]
    assert next((r.x, r.w) for r in boxes if r.title.startswith("A")) == (0.0, 50.0)
    assert next((r.x, r.w) for r in boxes if r.title.startswith("B")) == (50.0, 12.5)
    assert sum(r.w for r in free) == pytest.approx(37.5)
    assert {t.text for t in _shapes(items, Text)} >= {"A", "B", "10.0.0.0", "10.0.0.255"}


def test_address_table_rows():
    from ictdesign.network.ipam.drawing import address_table

    p = allocate(
        "10.0.0.0/24", [Need("Staff", hosts=100, vlan=10), Need("Link", hosts=2, reserved=0)]
    )
    t = address_table(p)
    assert [c.heading for c in t.columns][:3] == ["Subnet", "VLAN", "Network"]
    assert t.rows[0] == ("Staff", "10", "10.0.0.0/25", "10.0.0.1", "100", "125", "80 %")
    assert t.rows[1][3] == "-"
    sp = allocate_sites("10.0.0.0/16", {"HQ": [Need("Staff", hosts=10)]})
    assert [c.heading for c in address_table(sp).columns][2] == "Site"


def test_address_plan_drawing_and_svg():
    from ictdesign.draw.svg import to_svg
    from ictdesign.network.ipam.drawing import address_plan

    sp = allocate_sites("10.30.0.0/20", {
        "HQ": [Need("Staff", hosts=400, vlan=10)], "Annex": [Need("Staff", hosts=60, vlan=10)],
    })  # fmt: skip
    d = address_plan(sp)
    assert d.title == "Address plan 10.30.0.0/20"
    svg = to_svg(d)
    assert "HQ 10.30.0.0/23" in svg and "Subnet at Annex" in svg
    v6 = address_plan(allocate("2001:db8::/48", [Need("Staff", hosts=400)]))
    assert "2001:db8::/64" in to_svg(v6)


def test_address_plan_too_many_sites():
    from ictdesign.network.ipam.drawing import address_plan

    sp = allocate_sites("10.0.0.0/16", {f"S{i}": [Need("x", hosts=2)] for i in range(9)})
    with pytest.raises(IpamError, match="hues"):
        address_plan(sp)
