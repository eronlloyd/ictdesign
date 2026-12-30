# Airflow panels in a raised floor

This page settles how many airflow panels a small room needs, and what your trays under the floor do to the air. The example hall
stands on a slab, so this page takes a different room: a colocation suite with a raised floor, as many retrofits have.

## The floor is a duct

Cooling units blow cold air under the floor. The space there is called the **plenum**. Perforated or grated panels let the air up in
the cold aisles. So everything you put under the floor stands in the duct, and every hole you cut for a cable is a leak from it.

!!! mep "MEP for ICT: static pressure"

    The fans keep the air under the floor at a slightly higher pressure than the room, by about 12 to 25 pascals. A pascal is
    very little: 25 Pa lifts a column of water by 2.5 mm. That difference pushes air up through each panel.

    Two rules follow. The airflow goes with the **square root** of the pressure, so doubling the pressure gives only 41 %
    more air. And the pressure is shared: a hole behind a rack takes air from every panel in the room.

## The room

Two rows of eight network cabinets at 5 kW, two of them at 12 kW, on a floor 750 mm over the slab. Three trays run under it:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, Structure, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> from ictdesign.spaces.raised_floor import RaisedFloor, rack_load
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> # A raised floor 750 mm high, with 600 mm tiles
>>> under = Structure(raised_floor_mm=750, tile_mm=600)
>>> suite = Floor("Suite 4", rect(0, 0, 7200, 7200), structure=under, ceiling_mm=3000)
>>> racks = []
>>> # Two rows that face each other over a cold aisle
>>> for n, y_mm, facing in ((1, 1330, "south"), (2, 4200, "north")):
...     group = RackGroup(f"row-{n}", f"Row {n}")
...     for i in range(8):
...         racks.append(
...             PlacedRack(Rack(kind, name=f"R{n}-{i + 1}"), 1200 + 600 * i, y_mm, facing, group)
...         )
>>> # Trays under the floor have a height below zero
>>> def tray(name, start, end, height_mm):
...     return Pathway(name, (start, end), 304.8, height_mm, "underfloor", depth_mm=101.6)
>>> trays = [
...     tray("Tray 1", (600, 1500), (6600, 1500), -300),
...     tray("Tray 2", (600, 5100), (6600, 5100), -300),
...     tray("Link", (900, 1500), (900, 5100), -450),
... ]
>>> layout = Layout(suite, racks=racks, pathways=trays)
>>> floor = RaisedFloor.of(layout)
```

## Lay the panels

```pycon
>>> from ictdesign.spaces.raised_floor_airflow import airflow_plan, check_airflow, lay_airflow
>>> # Heat by rack name: * stands for any name
>>> heat_kw = {"R1-[12]": 12, "R*": 5}
>>> # Swap in enough airflow panels for the heat, then check them
>>> cooled = lay_airflow(floor, layout, heat_kw)
>>> air = check_airflow(cooled, layout, heat_kw)
>>> aisle = air.aisles[0]
>>> aisle.heat_kw, aisle.need_m3_per_h, aisle.air_m3_per_h, len(aisle.panels)
(94, 23360, 24850, 8)
>>> loads = [rack_load(rack, rack.rack.name) for rack in racks]
>>> panels = airflow_plan(cooled, air, loads, title="Suite 4: airflow panels")
```

<!-- output: panels as suite-panels.svg -->
![Plan of the suite: two rows of eight cabinets with eight airflow panels in the cold aisle between them, more of them at the two racks with the most heat](images/suite-panels.svg)

Eight panels for 94 kW, and more of them where the two hot racks stand. These are directional grates, which blow at the rack. If the
racks change, the panels have to move with them, and they often don't. Put the panels on your floor plan so that somebody notices.

## What leaks

```pycon
>>> # Air through the panels, and air lost through leaks
>>> air.panels_m3_per_h, air.leaks_m3_per_h
(26720, 1885)
>>> f"{air.leaks_m3_per_h / air.supply_m3_per_h:.0%}"
'7%'
```

That is a floor whose joints are typical and whose cable cutouts are sealed as the library assumes. An unsealed cutout behind each of 16
racks is quite another matter. **Every cutout is yours.** Order the brush grommet with the cutout, not after it.

## What your trays take

```pycon
>>> from ictdesign.spaces.raised_floor_airflow import check_plenum, plenum_cuts
>>> # How much of the plenum's height each tray takes
>>> for cut in plenum_cuts(floor, trays):
...     print(cut.flow, f"{cut.blocked_percent} % blocked, {cut.clear_mm} mm left", cut.pathways)
x 9.4 % blocked, 611.3 mm left ('Tray 1', 'Tray 2', 'Link')
y 13.8 % blocked, 581.7 mm left ('Tray 1', 'Link')
>>> for problem in check_plenum(floor, trays):
...     print(problem.message)
Air along y has the room of a clear height of 582 mm under the floor: Tray 1, Link take up 13.8 % of it at y = 1500 mm. The advice is 610 mm.
```

The trays leave 582 mm of clear height for the air in one direction, a little under the 610 mm that is advised. One small tray decided
that. So:

- Run trays under the **hot** aisle or under the racks, never under the panels of the cold aisle.
- Run them **along** the air's way and not across it.
- Stack two narrow trays before you lay one wide one.
- Take out what is dead. Old cable is the most common blockage in an old floor.

## What goes wrong

**The perforated panels that came with the floor are left in.** One on every tile of the aisle still isn't enough here:

```pycon
>>> # The same rows with older, more closed panels
>>> old = lay_airflow(floor, layout, heat_kw, slug="perforated-1250", pressure_pa=12.5)
>>> short = check_airflow(old, layout, heat_kw, pressure_pa=12.5)
>>> len(short.aisles[0].panels), [problem.message for problem in short.problems]
(24, ['The cold aisle of Row 1 and Row 2 gets 20,557 m³/h of the 23,360 its racks need for 94 kW.'])
```

At 120 kW a rack this way of cooling is out of the question for the GPUs. It still serves the network room beside them, and most of the
rooms you will be asked to extend.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Pressure under the floor | 12.5 Pa, half of what panels are rated at | Mechanical engineer, by measurement |
| The panels' airflow | One maker's figures, not yet checked by a person | The panel's maker |
| Leaks | Those of a typical floor | Mechanical engineer |
| Heat of each cabinet | This page's own | Network designer |

The check takes the pressure as the same everywhere. Near a cooling unit it isn't, and only a flow model or a measurement shows that.

## Sources

The panels are rows of [`raised_floors.toml`](../../../reference/data/raised_floors.md). The clear height of 24 in is the US Department of
Energy's advice for data centers. [The recipe on airflow](../../../howto/raised-floor-airflow.md) has more on choosing a panel, and
[trays under a raised floor](../../../howto/underfloor-pathways.md) covers the trays themselves.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
