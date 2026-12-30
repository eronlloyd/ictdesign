# Weight overhead

This page settles what everything over a row weighs, and what carries it. The structural engineer has to approve it. They will ask you for a
number, and the one that is usually missing is yours: the trays, full.

## Add it up

For one meter of the fullest row:

```pycon
>>> from ictdesign.pathways.services import RowService, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Five racks of the row, with everything that hangs over them
>>> cabinet, group = rack_type("generic-cabinet-42u-600x1070"), RackGroup("row-7", "Row 7")
>>> racks = [
...     PlacedRack(Rack(cabinet, name=f"GPU{n}"), 600 * n, 1500, "south", group) for n in range(1, 6)
... ]
>>> part = Layout(Floor("Part of row 7", rect(0, 0, 4800, 4200), ceiling_mm=4000), racks=racks)
>>> services = [
...     RowService("telecom-tray", back_mm=200, elevation_mm=2700, size="generic:ladder-18x4"),
...     RowService("coolant-supply", back_mm=620, elevation_mm=2700, size="dn150"),
...     RowService("coolant-return", back_mm=880, elevation_mm=2700, size="dn150"),
... ]
>>> for layer, elevation_mm in enumerate((3160, 3495), start=1):
...     for path, back_mm in zip("ABCD", (235, 435, 635, 835)):
...         name = f"Busway {path}{layer}"
...         services.append(
...             RowService("ac-busway", back_mm, elevation_mm, size="track-1000a", name=name)
...         )
>>> row = over_row(part, "Row 7", services)
>>> # Add up the weight over each meter, by service
>>> busways = sum(run.kg_per_m for run in row.service_runs if run.service == "power")
>>> pipes = sum(run.kg_per_m for run in row.service_runs if run.service == "coolant")
>>> tray = 40.0  # the tray with its cables: this page's own figure
>>> round(busways, 1), round(pipes, 1), round(busways + pipes + tray)
(221.6, 70.0, 332)
```

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> overhead = BarChart(
...     ("Eight busways", "Two 6 in pipes, full", "Tray with its cables"),
...     (Series("Weight", (round(busways), round(pipes), tray)),),
...     value_axis=Axis("Weight (kg for each meter of row)", lo=0),
...     title="What hangs over the fullest row",
...     value_labels=True,
...     across=True,
...     height_mm=52,
... )
```

<!-- output: overhead as overhead-weight.svg -->
![Bar chart of the weight over one meter of the fullest row: eight busways 222 kg, two full pipes 70 kg and the tray with its cables 40 kg](images/overhead-weight.svg)

A third of a ton for each meter, and five tons over a row of 15 m. The tray is the smallest part and the only one that grows after
the handover. [The recipe on cable weight](../../../howto/cable-weight.md) works yours out from the cables in it.

!!! mep "MEP for ICT: loads the structural engineer talks about"

    **Dead load** is what is always there: steel, busways, pipes, trays. **Live load** comes and goes: people, a lift, a rack on its way in.
    **Seismic load** is sideways, a share of the weight, and its size depends on the site.

    A **point load** acts at one place, such as a rod or the foot of a post. A **uniform load** is spread, in kilograms or pounds for each
    square meter or foot. A ceiling that takes its uniform load easily may not take the point load of one rod. So give both: the weight for each
    meter, and where the hangers are.

## Hang it or stand it

It can hang from the building, or stand on the floor on its own steel frame, which is called **racking** here. A frame costs posts between the cabinets
and frees you from the ceiling. It is often chosen for just that reason: the building can be finished before anyone knows the racks.

Put a frame under this part of the row and check it:

```pycon
>>> from ictdesign.pathways.racking import check_racking, put_up
>>> from ictdesign.supports.racking import Racking
>>> # A steel frame on posts: its size, and the heights of its levels
>>> frame = Racking("Row 7", (500, 3700), (1200, 2720), (2700, 3160, 3495))
>>> [(steel, result)] = check_racking(put_up(row, frame))
>>> result.problems
()
>>> # Each part of the frame, beside its limit
>>> for check in result.checks:
...     print(f"{check.kind:<8}{check.value:>6.1f} of {check.limit:g} {check.unit}")
bending  597.8 of 6131 N·m
sag        0.7 of 6.33 mm
post       4.0 of 100 %
sway       1.8 of 17.5 mm
joint    505.6 of 4329 N·m
>>> # The load the heaviest post puts on the floor
>>> heaviest = max(post.down_kg for post in result.posts)
>>> heaviest
482.0
```

The steel has much in reserve. Each foot of the frame puts up to 482 kg on the floor, beside racks that weigh well over a ton each. The tray in this
check counts as full, at a load typical of its kind, so use your maker's rating before you pass the figure on.

That check covers weight and a sideways push. Seismic bracing, anchors and the slab are for the structural engineer.

## Give them this

| For each row | From |
| --- | --- |
| Kilograms for each meter, by service, full | This page |
| The spacing of the hangers or posts | Your section, and the makers of busway and pipe |
| The heaviest single point | The check above |
| What may be added later | You: say how full the trays may become |
| What swings: long hoses, coils of slack | You and the mechanical engineer |

## What goes wrong

**The trays were reported empty.** The hangers were sized for the steel. Three years later the tray is full to its limit and weighs three times as much, and
nobody asks before the next pull. Put the greatest cable weight on the drawing, next to the tray's size.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Busway weight | One maker's data sheet, without tap boxes | The busway's maker |
| Pipe weight | Computed from its size, full of coolant, without valves or insulation | Mechanical engineer |
| Tray and cables | 40 kg/m, this page's own | You |
| The frame | Our own checks, which need validation | Structural engineer |

## Sources

The frame is checked with [`pathways.racking`](../../../reference/pathways/racking.md), as in [the guide to racking for a
pod](../../../howto/pod-racking.md). Pipes and busways are rows of [`row_services.toml`](../../../reference/data/row_services.md) and
[`busway.toml`](../../../reference/data/busway.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
