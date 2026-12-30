---
index: 399
group: "A/V"
summary: "PoE from the A/V switch, addresses for the IP planner and the system as NetBox objects."
---

# Put an A/V system on the network

An A/V system's microphones, cameras, panels and AV over IP endpoints are network devices.
[`av.network`](../reference/av/network.md) takes them from an
[`av.signal`](../reference/av/signal.md) graph, checks the PoE their switch must supply,
counts the addresses they need for the [IP planner](ip-address-plan.md), and writes the system
as NetBox objects. The PoE classes are typical rows of
[`av_equipment.toml`](../reference/data/av_equipment.md), and every value is pending validation
(#411). Use the maker's class for a real design.

## PoE from the A/V switch

A conference room's ceiling microphone, PTZ camera and touch panel take PoE from the A/V
network switch in the telecommunications room. The DSP has its own supply:

```pycon
>>> from ictdesign.av.network import poe_budget, poe_ports
>>> from ictdesign.av.signal import Device, Link, Port, SignalGraph
>>> from ictdesign.copper.poe import Switch
>>> # Every device that needs an address has a LAN port
>>> lan = Port("LAN", "ethernet")
>>> g = SignalGraph(
...     (
...         Device(
...             "NET-1",
...             "network-switch",
...             tuple(Port(str(i), "ethernet") for i in range(1, 5)),
...             room="TR 2",
...         ),
...         Device("MIC-1", "microphone", (lan,), room="Conference 2.104"),
...         Device("CAM-1", "camera", (lan,), room="Conference 2.104"),
...         Device("TP-1", "touch-panel", (lan,), room="Conference 2.104"),
...         Device("DSP-1", "dsp", (lan,), room="TR 2"),
...     ),
...     (
...         Link("MIC-1", "LAN", "NET-1", "1", "ethernet-copper", 45),
...         Link("CAM-1", "LAN", "NET-1", "2", "ethernet-copper", 48),
...         Link("TP-1", "LAN", "NET-1", "3", "ethernet-copper", 40),
...         Link("DSP-1", "LAN", "NET-1", "4", "ethernet-copper", 1),
...     ),
... )
>>> # Which switch ports power a device, at what class and length
>>> [(p.name, p.pd_class, p.length_m) for p in poe_ports(g, "NET-1")]
[('MIC-1', 3, 45.0), ('CAM-1', 4, 48.0), ('TP-1', 3, 40.0)]
>>> # A switch with 40 W to give is not enough
>>> small = poe_budget(g, Switch("NET-1", budget_w=40, pse="Type 2"))
>>> small.failures
('PoE demand is 58 W against a 40 W budget; the switch would deny TP-1, CAM-1.',)

```

A switch with a 40 W budget would turn the camera and the panel down. One with 120 W covers
them with room to grow, and [`power.poe`](../reference/power/poe.md) sizes its supply:

```pycon
>>> # 120 W is, with some to spare
>>> b = poe_budget(g, Switch("NET-1", budget_w=120, pse="Type 2", base_w=30))
>>> b.passes, b.demand_w, b.headroom_w
(True, 58.0, 62.0)

```

## Addresses for the IP planner

`ip_needs` counts the hosts, one subnet for the system or one per room, for
[`network.ipam.allocate`](../reference/network/ipam.md):

```pycon
>>> from ictdesign.av.network import ip_needs
>>> from ictdesign.network.ipam import allocate
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # One group of addresses for each room
>>> needs = ip_needs(g, vlan=40, site="HQ", by_room=True)
>>> [(n.name, n.hosts, n.vlan) for n in needs]
[('A/V TR 2', 2, 40), ('A/V Conference 2.104', 3, 41)]
>>> # Fit the groups into one block
>>> plan = allocate("10.40.0.0/26", needs)
>>> [(s.name, s.network) for s in plan.subnets]
[('A/V TR 2', '10.40.0.0/29'), ('A/V Conference 2.104', '10.40.0.8/29')]
>>> d = address_plan(plan, title="A/V addresses")

```

<!-- output: d as av-address-plan.svg -->
![The A/V address plan: a 10.40.0.0/26 block with two /29 subnets at its start, A/V TR 2 on VLAN 40 and A/V Conference 2.104 on VLAN 41, the rest free, and the table of subnets with their gateways and hosts](images/av-address-plan.svg)

## NetBox

`to_netbox` gives the devices, every port as an interface and the links as planned cables,
in the order a NetBox bulk import creates them:

```pycon
>>> from ictdesign.av.network import to_netbox
>>> # The same system as NetBox records
>>> nb = to_netbox(g, site="HQ")
>>> [(k, len(v)) for k, v in nb.items()]
[('manufacturers', 1), ('device_roles', 5), ('device_types', 5), ('sites', 1), ('devices', 5), ('interfaces', 8), ('cables', 4)]
>>> nb["devices"][1]
{'name': 'MIC-1', 'device_type': 'av-microphone', 'role': 'av-microphone', 'site': 'hq', 'description': 'Conference 2.104'}

```

## Learn more

- [`av.network`](../reference/av/network.md) in the API reference.
- [Plan a building's IP addresses](ip-address-plan.md) for the rest of the IP planner.
- [Check an A/V system's signal flow and label its cables](av-signal-flow.md) for the graph.
