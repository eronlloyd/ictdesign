# Designing a telecommunications room

This guide designs the small room that connects an office floor: 72 desks, four meeting rooms and eight
Wi-Fi access points, on 168 cables. It starts with the ideas and vocabulary, designs the floor, the room and
the rack, gives everything an address, and ends with the tests, a catalog of the cords to order and the step
from one floor to a building. Every number is worked out by code you can run, and every plan, elevation and
schedule is drawn by it.

![How the cabling is nested: a desk with two jacks, a row of nine desks, a floor of 84 outlets on one room, and a building of four such floors over an equipment room](images/building-levels.svg)

## Who it is for

Cabling, network and building designers who are meeting structured cabling for the first time, and anyone who
has to review a floor designed by others. You don't need another guide first: everything it relies on is
explained here. To run the code, [install ictdesign](../../../intro/install.md); the pages also read well
without it.

## The design at a glance

| What | Level 3 and its room, TR-3 | Where it is worked out |
| --- | --- | --- |
| Floor | 960 m², one room near the middle | [The floor and its outlets](floor.md) |
| Outlets | 84, each with two Category 6A cables | [The floor and its outlets](floor.md) |
| Longest cable | 35 m, of 90 m allowed | [The floor and its outlets](floor.md) |
| Trays | 6 in wide, one to each side, a quarter full | [Pathways and firestop](pathways.md) |
| Room | 4.2 m by 3.6 m, for at least 3.0 m by 3.4 m | [The room](room.md) |
| Rack | 15 of 42 units used, with space for a second and third rack | [The rack and its power](rack.md) |
| Switches | Three, 88 of 144 ports in use | [The floor as a building block](building-block.md) |
| Power | 1.4 kW through a 3 kVA UPS; about 0.5 kW stays as heat | [The rack and its power](rack.md) |
| Addresses | Six VLANs, each with IPv4 and IPv6 | [The switches and the addresses](network.md) |
| Backbone | Two cables of 24 fibers on separate paths | [From one floor to a building](scaling.md) |
| Cords | Four part numbers | [Cables, cords and their catalog](cabling.md) |

## Contents

1. [Telecommunications room fundamentals](fundamentals.md): what the room is for, and why every floor has one.
    - [The key components](components.md): what each part does, from the jack to the equipment room.
    - [The floor as a building block](building-block.md): the unit that a building of any size is made of.
2. [The floor and its outlets](floor.md): outlets, labels, cable lengths and Wi-Fi.
3. [Pathways and firestop](pathways.md): trays, hooks, heat in the bundles, and holes in fire-rated walls.
4. [The room](room.md): its size, layout, door and bonding.
5. [The rack and its power](rack.md): what goes where, Power over Ethernet, the UPS and the cooling.
6. [The switches and the addresses](network.md): uplinks, VLANs, IPv4 and IPv6.
7. [Testing](testing.md): what the testers should read before anyone moves in.
8. [Cables, cords and their catalog](cabling.md): what to order, [as a PDF](files/telecom-room-catalog.pdf).
9. [From one floor to a building](scaling.md): the risers, what repeats, and what to decide on day one.

## What it is based on

- ANSI/TIA-568 for the cabling, TIA-569 for rooms and pathways, TIA-606 for the names and TIA-607 for the
  bonding. They are paid standards. The library holds the values that published specifications give for them,
  and marks them to be checked against the edition your project names.
- The library's planning values for everything else: cable sizes, equipment power, clearances and slack.

The building is made up. Where the guide makes a choice of its own, it says so. Use the owner's standards, the
data sheets of the parts you buy and the rules of the local authority: this is a worked example, not a
construction document.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
