---
index: 432
group: "Spaces and data halls"
summary: "a data hall described as a few fields and filled with a reference architecture's scalable units, with vertical cable managers sized for each kind of rack and its trays cut where their density changes."
---

# Study a hall from a template

Early on, a hall is a handful of numbers: how many rows, how many cabinets in each, how wide the
corridor is, and which system goes in it. A `HallTemplate` holds those numbers, and
[`planning.floor`](../reference/planning/floor.md) fills it with an NVIDIA reference architecture, so
changing the hall is changing a field. This guide deals one, sizes its vertical cable managers and cuts
its trays where the cords thicken and thin out. To plan a real room, with its columns and doors, use
[`ictutils hall-plan`](plan-a-hall.md).

## Fill a hall

The usual template has five rows of 2 × 20 cabinets, 600 mm wide, on either side of a 6 ft corridor. The
middle row is for the spine switches. Here it takes eight scalable units (SUs) of GB300 systems:

```pycon
>>> from ictdesign.planning.floor import HallTemplate, deal
>>> # Eight GB300 scalable units in one template.
>>> hall = deal(HallTemplate(name="Hall C"), "dgx-gb300", 8)
>>> len(hall.layout.racks), hall.spine_racks, len(hall.empty_positions)
(76, 4, 88)
```

## Size the vertical cable managers

A dense network rack fills its vertical cable managers before its tray, while a compute rack hardly uses
them. So each role a rack has (`compute`, `network` and `spine`) gets its own, one on each side. Unless you
give a size, they are as wide as the cabinet leaves room for beside its rails, and as deep as the cords of
the fullest rack of that role need:

```pycon
>>> from ictdesign.planning.floor.rack_managers import manager_fills, rack_role
>>> # One of the fullest managers of each role.
>>> fullest = {}
>>> for f in manager_fills(hall):
...     fullest[rack_role(f.rack)] = f
>>> for role, f in sorted(fullest.items()):
...     print(f"{role}: {f.count} cords a side, {f.fill_pct:.0f} % of {f.inside_mm2:,.0f} mm²")
compute: 36 cords a side, 4 % of 5,870 mm²
network: 576 cords a side, 29 % of 14,088 mm²
spine: 576 cords a side, 29 % of 14,088 mm²
```

They are held to 30 %, the most that Leviton calls practical for patch cords, since no standard sets a fill
for cable managers. `HallTemplate(manager_basis="leviton-front-initial")` leaves more room to grow, and
[`pathways.managers`](../reference/pathways/managers.md) lists the others.

The managers stand at the front of the cabinet, and the row tray's waterfalls come down over them, never
over the equipment between them:

```pycon
>>> from ictdesign.pathways.components import components
>>> # The waterfalls of the first rack.
>>> [c.key for c in components(hall.layout) if c.kind == "waterfall"][:2]
['waterfall:SU1-NET:Row 2W/front left manager', 'waterfall:SU1-NET:Row 2W/front right manager']
```

If your cabinets come with shallower managers, say so, and check what it does:

```pycon
>>> from ictdesign.planning.floor.rack_managers import RackManagers, check_managers
>>> # Network managers 150 mm deep, the others sized by their cords.
>>> yours = (RackManagers("compute"), RackManagers("network", depth_mm=150), RackManagers("spine"))
>>> shallow = deal(HallTemplate(name="Hall C", managers=yours), "dgx-gb300", 8)
>>> for problem in check_managers(shallow):
...     print(problem.message)
The vertical managers of 8 network racks are past the 30 % they are held to: 46 % in SU1-NET, with 576 cords in each. Make them deeper, or use a wider cabinet.
```

In a template's TOML file, each role is a table:

```toml
positions = 20

[[managers]]
role = "network"
depth_mm = 150

[[managers]]
role = "spine"
```

A role that the file leaves out has no managers.

## Cut the trays where their density changes

`route` lays the cords of the compute fabric in the trays, and `tray_cuts` picks the places that tell most
about them: where the backbone is fullest and emptiest, and where the network row and a compute row are
fullest, half as full, and down to their last cords.

```pycon
>>> from ictdesign.planning.floor.tray_cuts import draw_cuts, route, tray_cuts
>>> # Lay the cords in the trays, then pick where to cut.
>>> cuts = tray_cuts(hall, route(hall))
>>> for c in cuts:
...     print(f"{c.letter}: {c.pathway}, {c.why}: {c.cluster:,} cords, {c.fill_pct:.0f} % full")
A: Backbone 3, the backbone at its fullest: 2,304 cords, 19 % full
B: Row 3E, the network row at its fullest: 1,152 cords, 12 % full
C: Row 2E, a compute row at its fullest: 1,080 cords, 21 % full
D: Row 2E, a compute row at half of that: 576 cords, 11 % full
E: Row 2E, a compute row at its last cords: 72 cords, 1 % full
```

Lane 1 holds the compute fabric's cords, counted one by one. Lane 2 holds the rest, and those are estimates
from the system's cables per megawatt: front-end cords, and in the compute rows the out-of-band Cat6. Storage
and power are left out. Draw two of the cuts:

```pycon
>>> # The fullest cut of the backbone and of a compute row.
>>> d = draw_cuts([cuts[0], cuts[-3]], title="Hall C, tray sections")
```

<!-- output: d as hall-template-tray-sections.svg -->
![The backbone tray and a compute row's tray in section, each with its cords packed in two lanes and lines at 25 % and 50 % of the depth](images/hall-template-tray-sections.svg)

The cords are packed as tight as they go, so the pile is the least depth they could take. Real cords lie
looser. The fill is their area over the tray's, with no allowance for slack.

`cut_table(cuts)` lists the cuts for a sheet, and `cut_marks(cuts)` marks them on the hall's plan.

## What to check next

- [Plan a hall](plan-a-hall.md) fits pods to a room with columns, doors and walls.
- [Use a saved layout as a template](layout-as-a-template.md#halls-made-from-a-halltemplate) reads a
  `HallTemplate` back from a layout you saved.
