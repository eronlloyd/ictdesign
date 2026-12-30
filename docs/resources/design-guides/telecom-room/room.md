# The room

This page designs the room itself: its size, what stands where, its door, and the copper that ties everything
to ground.

## How large

The floor is 960 m². The table on the [fundamentals](fundamentals.md) page asks for at least 3.0 m by 3.4 m:

```pycon
>>> from ictdesign.spaces.sizing import tr_size
>>> # The smallest room for 960 m² of floor
>>> least = tr_size(960)
>>> least.width_mm, least.depth_mm
(3000.0, 3400.0)
```

This guide uses 4.2 m by 3.6 m. The wider wall leaves space for a third rack, and for the cabinets of building
systems, which always arrive late and want to be near the network.

## What stands where

Racks need 0.9 m in front and 0.6 m behind, so that a person can work on both sides:

```pycon
>>> from ictdesign.spaces.backbone import Riser
>>> from ictdesign.spaces.clearances import clearance
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> outline = rect(0, 0, 4200, 3600)
>>> # The room as a floor of its own, with two racks, a runway and two risers
>>> room = Layout(Floor("TR-3", outline), spaces=[Space("telecommunications-room", "TR-3", outline)])
>>> around = clearance("tia-569-equipment-room")
>>> for name, x in (("A01", 900), ("A02", 1600)):
...     _ = room.place(Rack(rack_type("generic-4-post-42u"), name=name), x, 1300, clearance=around)
>>> room.pathways.append(Pathway("RW-1", ((300, 1850), (3900, 1850)), width_mm=300, elevation_mm=2400))
>>> room.risers += [Riser("R-3A", 300, 3300, "SLV-A"), Riser("R-3B", 3900, 300, "SLV-B")]
>>> # An empty list: no errors
>>> [p for p in room.check() if p.severity == "error"]
[]
>>> # Draw the plan, then add the walls and the door
>>> door = WallOpening(3, 900, 2100, name="Door", hinge="end", swing="out", offset_mm=300)
>>> shell = plan_shapes(walls(outline), [door])
>>> plan = floor_plan(room, title="TR-3: equipment", dimensions=True).add(*shell)
```

<!-- output: plan as room-plan.svg -->
![The plan of TR-3, 4.2 m by 3.6 m: two racks with their clearances, a runway over them, riser sleeves in two opposite corners, and a door in the south wall that opens outward](images/room-plan.svg)

- **The racks stand free of the walls**, so that the cables can be reached from behind.
- **The two riser sleeves are in opposite corners.** The two backbone cables never share a hole, so one accident
  can't cut both.
- **The door opens outward**, is 0.9 m wide and has a lock. A rack in its box must fit through it.
- **The third rack** goes to the right of A02, and still leaves the way in clear.

## Bonding

Every metal part in the room is bonded to one copper busbar, and the busbar to the building's ground. Without
that, a lightning strike or a fault can put a dangerous voltage between two racks, or between the shields of two
cables. ANSI/TIA-607 describes how.

```pycon
>>> from ictdesign.spaces.bonding import Bond, Busbar, plan_check
>>> # A busbar on the wall, with nothing bonded to it yet
>>> room.bonding.append(Busbar("SBB-3", 2900, 200, panel=True))
>>> for p in plan_check(room):
...     print(p.message)
TR-3: rack A01 has no RBC to SBB-3 (6 AWG min).
TR-3: rack A02 has no RBC to SBB-3 (6 AWG min).
TR-3: bond RW-1 to SBB-3 (6 AWG min).
TR-3: bond the panelboard's ACEG bus to SBB-3 (6 AWG min).
```

The model lists what is missing. Here are the bonds:

```pycon
>>> # Bond it to the building, the racks, the runway and the panel
>>> room.bonding += [
...     Bond("BC-1", "tbb", "SBB-3", "TBB-1", "2/0", points=((3900, 200), (3900, 400)), rise_m=4),
...     Bond("BC-2", "rbc", "SBB-3", "A01", points=((1200, 200),)),
...     Bond("BC-3", "rbc", "SBB-3", "A02", points=((1900, 200),)),
...     Bond("BC-4", "pathway", "SBB-3", "RW-1", points=((2900, 1850),)),
...     Bond("BC-5", "panel", "SBB-3", "Panel L3A", points=((2900, 700), (4100, 700))),
... ]
>>> # An empty result: every bond is there
>>> plan_check(room)
[]
>>> bonds = floor_plan(room, title="TR-3: bonding", clearances=False, risers=False).add(*shell)
```

<!-- output: bonds as bonding-plan.svg -->
![The bonding of TR-3: busbar SBB-3 on the north wall, with conductors to both racks, the runway, the panelboard and the bonding backbone in the riser](images/bonding-plan.svg)

Each rack has a conductor of its own. Chaining one rack to the next would leave the second without a bond when the
first is removed.

## The rest of the room

| Item | This guide's choice |
| --- | --- |
| Walls | Two of them lined with 19 mm plywood, painted with fire-retardant paint, for wall-mounted equipment |
| Floor | Sealed or antistatic, never carpet |
| Ceiling | None. Open to the structure, with at least 2.4 m clear |
| Light | Bright enough to read a label behind the rack, and not fed by the UPS |
| Power | Two 20 A circuits used for nothing else, on different phases, plus outlets for tools |
| Cooling | Day and night, for the heat worked out on [the next page](rack.md) |
| Access | A card reader or a key held by few people, and a record of who enters |

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
