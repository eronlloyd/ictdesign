# The heat left to the air

This page settles how the heat that the coolant doesn't take gets out of the room. The mechanical engineer chooses the
equipment. It concerns you twice: your own switches are cooled by this air, and some of the equipment stands or swings where
your cables are.

## It is not a small number

Each GPU rack leaves 18 kW to the room, and a pod's network racks add theirs:

```pycon
>>> from ictdesign.spaces.cooling import airflow_m3_per_h, limit
>>> # 32 GPU racks leave 18 kW each to the air; 12 network racks give off 16 kW
>>> air_kw = 32 * 18 + 12 * 16
>>> air_kw, airflow_m3_per_h(air_kw, 12)
(768, 190855)
>>> # One GPU rack's airflow, and the load at which air alone runs out
>>> airflow_m3_per_h(18, 12), limit("air-cooled-rack-kw")
(4473, 15)
```

One pod sends 768 kW into the air, and it takes about 191,000 m³ of air an hour to carry that away at a rise of 12 °C. Each
GPU rack alone is over the 15 kW that a closed aisle handles well.

!!! mep "MEP for ICT: CRAH, CRAC, in-row and rear door"

    A **CRAH** (computer room air handler) blows air over a coil of chilled water. A **CRAC** has its own compressor. Both
    stand along a wall or in a gallery, and push air through the room or under a raised floor.

    An **in-row cooler** stands between the racks and takes a cabinet position. A **rear door heat exchanger** replaces the
    rack's rear door with a coil, so the air is cooled again as it leaves the rack.

    The closer to the heat, the less air has to travel, and the closer the pipes come to your equipment.

## Three ways, and what each costs you

| | Takes | What it does to your design |
| --- | --- | --- |
| **Air handlers** along the walls | No positions, much wall and height | The air's path over the racks has to stay open: large trays are in it |
| **In-row coolers** | One or two positions every few racks | Rows get longer, trunks too, and pipes run over or under the row |
| **Rear doors** | No positions, but depth in the hot aisle | The back of the rack is a coil on a hinge, with two hoses |

## What a rear door does to the aisle

```pycon
>>> from ictdesign.spaces.cooling import rear_door
>>> # A rear door adds depth to the back of every rack
>>> door = rear_door()
>>> door.added_depth_mm
426.72
>>> hot_aisle_mm = 1829  # the example hall's, 6 ft
>>> # What is left of the hot aisle with doors on both sides
>>> round(hot_aisle_mm - 2 * door.added_depth_mm)
976
```

Behind each rack the door takes 427 mm, its gap included. With one on both sides, the example hall's hot aisle shrinks from
1,829 to 976 mm. That is before a door is opened, or a hose bends. If rear doors are possible, the hall needs wider hot
aisles from the first sketch, and that costs rows.
[Cool a planned hall with rear doors](../../../howto/rear-doors-and-coolant-loops.md) lets the planner say how many.

For your cabling it means this. Nothing may come out of the back of the rack, nothing may hang in front of the coil, and rear
cable managers have to be reachable with the door open. Bring everything in through the roof, at the front.

## Which way your switches blow

Air goes in at the front of a server and out at the back. A switch can blow either way, and you order it that way:

- **Ports at the cold aisle:** order air from port side to power side. The ports are cool and easy to reach.
- **Ports at the hot aisle**, next to the servers' own ports: order air from power side to port side. Otherwise the switch
  breathes the servers' exhaust.

Get it wrong and one switch at the top of a rack takes in air at 40 °C and more. It will be the first to fail, and nobody will
think of the fans. Write the airflow direction in the equipment schedule, next to the part number.

Close every open rack unit with a blanking panel too, and every hole where cables go through with a brush. Hot air comes back
to the front through any gap, and the gaps are nearly always around the cabling.

## What goes wrong

**The hall is called liquid cooled, so nobody plans the air.** The check does:

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, open_places, power_and_cooling
>>> # Lay out the example hall, and check its air
>>> found = search(**example().request()).best
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> plan = power_and_cooling(found.layout, loads, open_places(found.cabling.plan))
>>> print(next(p for p in plan.check() if p.kind == "air"))
warning (air): 368 racks leave more than 15 kW each to the room's air, up to 18 kW: give them rear doors or in-row coolers.
```

It counts every rack over 15 kW, the network racks among them.

The library says how much air has to move. It doesn't place air handlers in the room yet.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Heat left to the air | 15 % of a GPU rack, an assumption | The rack's maker |
| What a closed aisle handles | 15 kW a rack, the top of one maker's range | Mechanical engineer |
| The rear door's depth | 332 mm and a gap of 95 mm, one design | The door's maker |
| The air's rise | 12 °C, a planning default | Mechanical engineer |

## Sources

The 15 kW is from Legrand's data center cooling guide, and the rear door from the Open Compute Project's [Project
Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf), version 1.0.0, section 18.10. Both are in
[`cooling.toml`](../../../reference/data/cooling.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
