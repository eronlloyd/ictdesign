import pytest

from ictdesign.network.subnet import SubnetError, calculate


class TestCalculate:
    def test_ipv4_slash_24(self):
        r = calculate("192.168.1.10/24")
        assert r.version == 4
        assert r.address == "192.168.1.10"
        assert r.network == "192.168.1.0/24"
        assert r.netmask == "255.255.255.0"
        assert r.hostmask == "0.0.0.255"
        assert r.broadcast == "192.168.1.255"
        assert (r.first_host, r.last_host) == ("192.168.1.1", "192.168.1.254")
        assert r.usable_hosts == 254
        assert r.total_addresses == 256
        assert r.address_type == "Private"
        assert r.reverse_zone == "1.168.192.in-addr.arpa"
        assert r.netmask_binary == "11111111.11111111.11111111.00000000"

    @pytest.mark.parametrize(
        "query",
        ["10.1.2.3 255.255.0.0", "10.1.2.3/255.255.0.0", "10.1.2.3 /16", "  10.1.2.3/16  "],
    )
    def test_accepted_notations(self, query):
        assert calculate(query).network == "10.1.0.0/16"

    def test_slash_31_point_to_point(self):
        r = calculate("10.0.0.0/31")
        assert (r.first_host, r.last_host) == ("10.0.0.0", "10.0.0.1")
        assert r.usable_hosts == 2

    def test_bare_address_is_host_route(self):
        r = calculate("8.8.8.8")
        assert r.network == "8.8.8.8/32"
        assert r.usable_hosts == 1
        assert r.address_type == "Public"
        assert r.reverse_zone == "8.8.8.8.in-addr.arpa"

    def test_reverse_zone_rounds_to_octet(self):
        assert calculate("172.16.5.0/20").reverse_zone == "16.172.in-addr.arpa"
        assert calculate("0.0.0.0/0").reverse_zone == "in-addr.arpa"

    def test_ipv6(self):
        r = calculate("2001:db8:abcd:12::1/64")
        assert r.version == 6
        assert r.network == "2001:db8:abcd:12::/64"
        assert r.broadcast is None
        assert r.total_addresses == 2**64
        assert r.usable_hosts == 2**64
        assert r.exploded == "2001:0db8:abcd:0012:0000:0000:0000:0001"
        assert r.reverse_zone == "2.1.0.0.d.c.b.a.8.b.d.0.1.0.0.2.ip6.arpa"

    @pytest.mark.parametrize("query", ["", "   ", "300.1.1.1/24", "10.0.0.1/33", "hello", "1 2 3"])
    def test_invalid_input(self, query):
        with pytest.raises(SubnetError):
            calculate(query)


def test_calculate_takes_an_interface():
    import ipaddress

    from ictdesign.network.subnet import calculate

    r = calculate(ipaddress.ip_interface("10.0.0.1/24"))
    assert (r.network, r.query) == ("10.0.0.0/24", "10.0.0.1/24")


@pytest.mark.parametrize("version", [4, 6])
def test_special_ranges_are_in_order_and_only_nest(version):
    from itertools import pairwise

    from ictdesign.network.subnet import special_ranges

    nets = [r.network for r in special_ranges(version)]
    assert nets == sorted(nets) and {n.version for n in nets} == {version}
    for a, b in pairwise(nets):
        assert not a.overlaps(b) or b.subnet_of(a)
    assert all(r.source.startswith("RFC ") for r in special_ranges(version))


@pytest.mark.parametrize(
    ("address", "use"),
    [
        ("10.1.2.3", "Private use"),
        ("172.31.255.1", "Private use"),
        ("192.168.0.0/24", "Private use"),
        ("169.254.10.1", "Link-local (automatic addressing)"),
        ("203.0.113.9", "Documentation (TEST-NET-3)"),
        ("255.255.255.255", "Limited broadcast"),
    ],
)
def test_special_range_finds_the_block(address, use):
    from ictdesign.network.subnet import special_range

    found = special_range(address)
    assert found is not None and found.use == use


def test_special_range_leaves_public_addresses():
    from ictdesign.network.subnet import special_range

    assert special_range("172.32.0.1") is None
    assert special_range("10.0.0.0/7") is None  # wider than the block
    assert special_range("::/0") is None  # wider than any block


@pytest.mark.parametrize(
    ("address", "use"),
    [
        ("2001:db8:20::1", "Documentation"),  # inside 2000::/3: the narrowest block wins
        ("2606:4700::1111", "Global unicast"),
        ("fd12:3456:789a::1", "Unique local (private use)"),
        ("fe80::1", "Link-local unicast"),
        ("::1", "Loopback"),
        ("ff02::1", "Multicast"),
    ],
)
def test_special_range_finds_ipv6_blocks(address, use):
    from ictdesign.network.subnet import special_range

    found = special_range(address)
    assert found is not None and found.use == use


def test_special_ranges_take_version_4_or_6():
    from ictdesign.network.subnet import special_ranges

    with pytest.raises(SubnetError):
        special_ranges(5)
