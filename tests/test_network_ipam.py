import doctest
import ipaddress

import pytest

import ictdesign.network.ipam as ipam_pkg
from ictdesign.errors import ICTDesignError
from ictdesign.network import subnet
from ictdesign.network.ipam import (
    IpamError,
    Need,
    Subnet,
    allocate,
    check,
    checks,
    errors,
    plan,
    prefix_for,
    usable_hosts,
    warnings,
)


def test_module_doctests():
    for module in (ipam_pkg, plan, checks):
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
