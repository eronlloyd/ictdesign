# From one floor to a building

The building has five levels. The equipment room, ER-1, is on Level 1, and Levels 2 to 5 are each like Level 3. This page
stacks them, and ends with what to decide on day one.

## The backbone

Each floor gets two cables of 24 single-mode fibers, one up each riser. An access switch uses four fibers, so three
switches use 12 of the 48. The rest is for what comes next, because pulling a cable later costs far more than its glass:

```pycon
>>> from ictdesign.spaces.backbone import (
...     BackboneCable,
...     BackboneSpace,
...     BuildingBackbone,
...     RiserPathway,
...     backbone_report,
... )
>>> # Two paths up the building, so one can fail
>>> tower = BuildingBackbone("Building 1", diverse=True)
>>> tower.spaces.append(BackboneSpace("ER-1", 1, kind="entrance-room"))
>>> for path in "AB":
...     tower.pathways.append(RiserPathway(f"SLV-{path}", "emt", 103))
>>> # Four floors, each with a cable on both paths
>>> for level in range(2, 6):
...     tower.spaces.append(BackboneSpace(f"TR-{level}", level))
...     for path, detour_m in (("A", 10), ("B", 22)):
...         tower.cables.append(
...             BackboneCable(
...                 f"BB-{level}{path}",
...                 "ER-1",
...                 f"TR-{level}",
...                 "smf-os2",
...                 24,
...                 # Path A or B across the floor, 4 m a level, then 5 m of slack
...                 detour_m + 4 * (level - 1) + 5,
...                 (f"SLV-{path}",),
...                 10.5,
...                 path=path,
...             )
...         )
>>> backbone_report(tower).problems
()
>>> from ictdesign.schematic.models import from_backbone
>>> d = from_backbone(tower)
```

<!-- output: d as backbone-riser.svg -->
![The backbone riser: two 24-fiber cables from equipment room ER-1 to each of the rooms on Levels 2 to 5, one up sleeve A and one up sleeve B, with a schedule of the cables](images/backbone-riser.svg)

## The bonding backbone

One copper conductor joins the busbars of all the rooms to the primary busbar in ER-1. Its size grows with its length:

```pycon
>>> from ictdesign.spaces.bonding import Backbone, BondedRoom, Building
>>> from ictdesign.spaces.bonding import bonding_report
>>> # The same building, bonded from the entrance up
>>> building = Building("Building 1", service="Main switchboard MSB")
>>> building.rooms.append(
...     BondedRoom("ER-1", 1, kind="entrance-room", busbar="PBB", panel=True, steel=True, racks=4)
... )
>>> building.rooms += [BondedRoom(f"TR-{n}", n, panel=True, steel=True, racks=2) for n in range(2, 6)]
>>> building.backbones.append(Backbone("TBB-1", ("ER-1", "TR-2", "TR-3", "TR-4", "TR-5"), length_m=18))
>>> report = bonding_report(building)
>>> # No problems, and the size chosen for the bonding backbone
>>> report.problems, report.tbb_sizes
((), {'TBB-1': '2/0 AWG'})
>>> from ictdesign.schematic.models import from_bonding
>>> riser = from_bonding(building)
```

<!-- output: riser as bonding-riser.svg -->
![The bonding riser: the primary busbar in ER-1 bonded to the electrical service, and one conductor up to the secondary busbar of each room, with the racks, panelboards and building steel bonded to it](images/bonding-riser.svg)

## The addresses of every floor

Each floor takes the next block, so its addresses follow from its number:

```pycon
>>> from ipaddress import ip_network
>>> # Each level gets the next block of addresses
>>> ipv4 = {n: ip_network(f"10.3.{4 * n}.0/22") for n in range(1, 6)}
>>> ipv6 = {n: ip_network(f"2001:db8:0:{n}00::/56") for n in range(1, 6)}
>>> for n in range(1, 6):
...     print(f"Level {n}  {ipv4[n]!s:12}  {ipv6[n]}")
Level 1  10.3.4.0/22   2001:db8:0:100::/56
Level 2  10.3.8.0/22   2001:db8:0:200::/56
Level 3  10.3.12.0/22  2001:db8:0:300::/56
Level 4  10.3.16.0/22  2001:db8:0:400::/56
Level 5  10.3.20.0/22  2001:db8:0:500::/56
```

Inside each block, the subnets are those of [the network page](network.md#the-addresses). The VLAN
numbers follow the floor too: staff is 310 on Level 3 and 410 on Level 4. No VLAN leaves its floor, so a fault on one can't
spread to the rest.

## What changes with size

| | One floor | Four floors |
| --- | --- | --- |
| Outlets | 84 | 336 |
| Cables | 168 | 672 |
| Access switches | 3 | 12 |
| Links into each distribution switch | 3 | 12 |
| Backbone fibers | 48 | 192 |
| Racks in the telecom rooms | 2 | 8 |

Only the equipment room grows. The floors do not change, and that is the point of the design: the plan, the labels, the
spare parts and the technician's habits are the same on each of them.

## What to decide on day one

- **Where the rooms go.** It is the one decision that can't be corrected later. Ask the architect for a stack of rooms near
  the middle of the plan before the core is fixed.
- **Two risers, far apart.** The second one is cheap in a drawing and nearly impossible in a finished building.
- **The number of jacks at each desk.** A second cable costs little while the ceiling is open.
- **The names.** Rooms, racks, ports, VLANs and addresses should follow one pattern on every floor.
- **Who may enter.** Everything on the floor depends on this room.

## Where to go next

- [Place outlets and link them to the telecom room](../../../howto/horizontal-cabling.md), step by step, with consolidation
  points and devices.
- [Plan a building's backbone riser](../../../howto/backbone.md) and [design its bonding](../../../howto/bonding.md).
- [Plan a building's IP addresses](../../../howto/ip-address-plan.md).
- [Designing an NVIDIA H100 cluster](../h100-cluster/index.md), for a room of a very different kind.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
