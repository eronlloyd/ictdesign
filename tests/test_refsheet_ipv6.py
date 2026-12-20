"""The IPv6 addressing sheet (#417) and the IPv6 blocks it reads."""

import doctest
import ipaddress

import pytest

from ictdesign.network import subnet
from ictdesign.refsheets import ipv6_sheet, sheet


def test_module_doctests():
    assert doctest.testmod(ipv6_sheet).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_networking():
    s = sheet("ipv6-addressing")
    assert s.category == "Networking"
    assert all(not s.check(f) for f in s.formats)


def test_the_parts_fill_128_bits():
    assert sum(b for _, b, _ in ipv6_sheet.PARTS) == 128


def test_every_short_form_reads_back_to_its_full_form():
    for full, short in ipv6_sheet.shorten_rows():
        assert ipaddress.IPv6Address(short).exploded == full


def test_blocks_are_ipv6_in_address_order():
    nets = [ipaddress.ip_network(r.prefix) for r in subnet.ipv6_ranges()]
    assert all(n.version == 6 for n in nets)
    assert nets == sorted(nets, key=lambda n: (n.network_address, n.prefixlen))


@pytest.mark.parametrize(
    ("address", "use"),
    [
        ("fe80::1", "Link-local unicast"),
        ("ff02::1:ff00:42", "Solicited-node multicast (neighbor discovery)"),
        ("2001:db8::1", "Documentation"),
        ("2600::1", None),
    ],
)
def test_special_range_finds_the_narrowest_ipv6_block(address, use):
    found = subnet.special_range(address)
    assert (found.use if found else None) == use
