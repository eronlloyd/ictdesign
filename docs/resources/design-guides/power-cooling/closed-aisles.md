# Closing the aisles

This page settles whether the cold or the hot aisle gets doors and a roof, and what that does to a row plan. The mechanical
engineer chooses which. You draw the rows that make it work or not, and your trays go through or over its roof.

## Why close an aisle

Air takes the easy way. Without a barrier, some of the cold air goes over the racks without cooling anything, and some of the hot
air comes back round to the front. **Containment** closes one kind of aisle so that the two can't meet.

| | Cold aisle closed | Hot aisle closed |
| --- | --- | --- |
| The rest of the room is | Hot | Cool |
| People and other equipment stand in | Warm air | Cool air |
| Works best with | Cold air from a raised floor | A ceiling plenum or coolers in the row |
| Your cables at the back of the rack are in | The open room | A closed space that may pass 45 °C |

With the hot aisle closed, check the rated temperature of every cord and transceiver at the back of the rack. With the cold aisle
closed, it is your telecom racks elsewhere in the room that stand in the warm air.

!!! mep "MEP for ICT: what the roof does to the sprinklers"

    Sprinklers and smoke detectors were placed for a room without a second roof in it. A closed aisle puts a lid between
    them and the racks. There are three usual answers: panels that fall away or shrink in heat, heads and detectors inside
    the aisle, or a roof that opens when an alarm sounds. The last needs a signal, and it is a life safety signal, so it
    doesn't run on your network. The fire protection engineer and the local authority decide.

## Close one, with a column in the way

Two rows of ten with a column in the north one:

```pycon
>>> from ictdesign.spaces.containment import check_containment, close_aisles, closures
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> # A row of cabinets at the numbered places
>>> def row(n, y_mm, facing, places):
...     group = RackGroup(f"row-{n}", f"Row {n}")
...     return [PlacedRack(cabinet, 1800 + 600 * i, y_mm, facing, group) for i in places]
>>> # A column stands where the fourth cabinet would be
>>> column = Keepout("C1", rect(3650, 1350, 300, 300), "column")
>>> room = Layout(
...     Floor("Part of the hall", rect(0, 0, 9600, 6000), [column], ceiling_mm=4000),
...     racks=row(1, 1000, "south", [0, 1, 2, 4, 5, 6, 7, 8, 9]) + row(2, 3900, "north", range(10)),
... )
>>> # Close the cold aisle, with doors that swing
>>> closed = close_aisles(room, "cold", swing=True)
>>> # Blank panels fill the gaps in each row
>>> for aisle in closures(closed):
...     print(aisle.label, aisle.rows, [(blank.row, blank.width_mm) for blank in aisle.blanks])
Cold aisle 1 ('Row 1', 'Row 2') [('Row 1', 600.0)]
>>> one_aisle = floor_plan(closed, clearances=False)
```

<!-- output: one_aisle as one-closed-aisle.svg -->
![Plan of two rows of cabinets with the cold aisle between them closed by doors at both ends; a column stands in the north row, where a blank panel closes the gap](images/one-closed-aisle.svg)

The position with the column is empty, and a panel closes it. An open position is a hole in the wall of the aisle, whatever the
reason for it.

## The rows have to match

An aisle needs a row on both sides for its whole length. Now the example hall, before and after its pods keep positions for
cooling units:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> # Count the racks that no closed aisle reaches
>>> def outside(network):
...     pods = replace(hall.pods, network=network)
...     layout = search(**replace(hall, pods=pods).request()).best.layout
...     aisles = closures(close_aisles(layout, "cold"))
...     return len({rack for aisle in aisles for rack in aisle.outside}), len(layout.racks)
>>> outside({"SPINE": 4})
(50, 368)
>>> outside({"SPINE": 4, "SERVICE": 10})
(116, 340)
```

In the full hall, 50 of 368 cabinets stand outside the closed aisles, because the row across the aisle is shorter than theirs. Once
positions are kept for cooling, it is 116 of 340. The search knew nothing about the aisles: it looked for pods. So this is work for
you, by hand or with another search: bring rows that face each other to the same length, and put what needs no cold air, such as
the cooling units, at the ragged ends.

## Trays and the roof

- A tray **over** the roof needs its drops to go through it, one hole for each rack. Agree on where the holes are, and close
  each with a brush.
- A tray **inside** the aisle, under the roof, takes height from people and air.
- Doors swing. A ladder rack that comes down at the end of a row can stop one from opening.
- The roof has to stay clear of sprinklers, lights and your access points. Wi-Fi inside a closed aisle of metal and polycarbonate
  is worth a measurement.

## What goes wrong

**A tray is hung at the height of the roof.** The check compares heights, and it knows the room:

```pycon
>>> # A containment taller than the ceiling is caught
>>> for problem in close_aisles(room, "cold", height_mm=4100).check():
...     print(problem.message)
Cold aisle 1 is 4100 mm tall, over the 4000 mm clear height.
```

Containment comes late, from a separate supplier, to the height of the racks they were told about. Give them your tray's
underside, and the tallest rack in the row.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Cold or hot | Cold, as an example | Mechanical engineer |
| Sprinklers and detectors | Not placed here | Fire protection engineer |
| The roof's height and what it is made of | Not chosen here | The containment's maker |

## Sources

The aisles are closed with [`spaces.containment`](../../../reference/spaces/containment.md). [The recipe for it](../../../howto/close-the-aisles.md)
covers columns inside an aisle, sprinklers over it and the way out through its doors.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
