# Speeds and addresses

The glass is only half of the network. This page works out what each home can expect from it, and
gives every device an address in IPv4 and IPv6.

## What each home gets

The homes on a splitter share 10 Gb/s in each direction. Suppose the operator sells 1 Gb/s:

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.spaces.towns import town
>>> # The seed makes the same 500 homes every time
>>> net = design(town(500, seed=0), pon_class="xgs-pon-n1")
>>> # Homes on the fullest splitter, each one's Mb/s, and how far 1 Gb/s is oversold
>>> homes = max(len(s.onts) for s in net.splitters)
>>> homes, round(10_000 / homes), homes * 1000 / 10_000
(27, 370, 2.7)
```

If all 27 homes of the fullest splitter download at the same moment, each gets about 370 Mb/s. The
operator has sold 2.7 times what the port can carry. That is a modest figure, because homes are
rarely busy together: most of the evening's traffic is video, at a few megabits per second for each
screen. On G-PON, with 2.5 Gb/s, the same offer would be sold nearly eleven times over.

These are line rates. Error correction and other overhead take a part of them.

## Three kinds of address

- **The equipment**: the OLTs and the switch in the central office, on a network of their own.
- **The ONTs**: one management address each, on a separate network for each OLT. Only the operator
  can reach them.
- **The homes**: one address for each home's router. In IPv6 it also gets a whole block, so that
  every device in the home has a public address.

[`network.ipam`](../../../reference/network/ipam/plan.md) counts the hosts and carves the subnets
from one block:

```pycon
>>> # One subnet for each service
>>> for subnet in net.ip.subnets:
...     print(f"{subnet.name:22} {subnet.network!s:16} VLAN {subnet.vlan or '-':<4} {subnet.hosts}")
OLT-1 ONT management   10.64.0.0/23     VLAN 100  416
OLT-1 subscribers      10.64.2.0/23     VLAN 200  416
OLT-2 ONT management   10.64.4.0/24     VLAN 101  224
OLT-2 subscribers      10.64.5.0/24     VLAN 201  224
CO management          10.64.6.0/29     VLAN 10   3
OLT-1 uplink           10.64.6.8/31     VLAN -    2
OLT-2 uplink           10.64.6.10/31    VLAN -    2
```

The first OLT has 13 splitters in use, and 13 × 32 is 416. The plan holds an address for **every output, not
every customer**. A home that connects next year needs no change to the plan.

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> d = address_plan(net.ip, title="IPv4: every host of the network")
```

<!-- output: d as ipv4-plan.svg -->
![The IPv4 plan: ONT management and subscriber subnets for each OLT, the central office and the uplinks, inside 10.64.0.0/16](images/ipv4-plan.svg)

The IPv4 addresses here are private, so the operator translates them to a few public ones at the
edge of its network. IPv6 needs no translation:

```pycon
>>> d = address_plan(net.ip6, title="IPv6: every host of the network")
```

<!-- output: d as ipv6-plan.svg -->
![The IPv6 plan: a pool of /56 prefixes for each OLT's homes, then a /64 for each management and subscriber subnet](images/ipv6-plan.svg)

## One home, from end to end

```pycon
>>> from ictdesign.network.pon.ftth import ADDRESS_HEADER, address_schedule
>>> # The first home's row, field by field
>>> for name, value in zip(ADDRESS_HEADER, address_schedule(net)[0], strict=True):
...     print(f"{name:18} {value}")
ONT                ONT-P-0001
OLT port/output    OLT-1/2/16
Mgmt VLAN          100
Mgmt IPv4          10.64.0.49
Mgmt IPv6          2001:db8:6403:1::31
Subscriber VLAN    200
WAN IPv4           10.64.2.49
WAN IPv6           2001:db8:6403:2::31
Delegated prefix   2001:db8:6400:2f00::/56
```

The home's /56 prefix has room for 256 networks of its own. All the addresses follow from the OLT
port and the splitter output, so a technician can find a home's address from its place on the
splitter, and the reverse.

## The sheet a technician carries

One page for each splitter lists all of this together with the terminal port and the expected loss:

```pycon
>>> from ictdesign.network.pon.ftth_views import splitter_sheet
>>> d = splitter_sheet(net, "FDH-4/S5")
```

<!-- output: d as splitter-sheet.svg -->
![The sheet of splitter FDH-4/S5: its 32 outputs with the street address, terminal port, length, loss, margin and addresses of each, and 9 spares](images/splitter-sheet.svg)

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
