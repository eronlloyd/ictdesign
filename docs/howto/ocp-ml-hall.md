---
index: 85
group: "Spaces and data halls"
summary: "the OCP ML profile's aisles, 24 ft pitch, ceiling for two busways, row density in kW/ft and rack envelope, checked on a hall."
---

# Lay out an OCP ML hall and check it

The OCP *Open Data Center: Next-Generation ML Infrastructure Design Principles* v1.0.0 sets how
an AI data hall is laid out: wide aisles, a 24 ft row pitch, a tall ceiling for two busways,
row densities in kW per foot and heavy racks. This recipe lays out a hall to that profile with
[`spaces.floor`](../reference/spaces/floor.md) and checks it with
[`spaces.hall`](../reference/spaces/hall.md). The whole script is
[`examples/floor/ocp_ml_hall.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/floor/ocp_ml_hall.py).
For a general data hall, start with [Lay out a data hall](floor-plan.md) and
[Coordinate a data hall in height](hall-views.md).

## The profile

`aisle_profile("ocp-ml")` reads the profile from `data/clearances.toml`, with its source. The
spec gives inches and feet; the library keeps millimeters:

```pycon
>>> from ictdesign.spaces.hall import aisle_profile
>>> # The published profile: its aisles, in millimeters
>>> p = aisle_profile("ocp-ml")
>>> round(p.cold_aisle_mm), round(p.hot_aisle_mm), round(p.transit_aisle_mm)
(2083, 1372, 3658)
>>> # How often the rows repeat, how high the ceiling is, and the busways
>>> round(p.aisle_pitch_mm), round(p.ceiling_mm), p.ceiling_busways
(7315, 5486, 2)
>>> # Power per foot of row
>>> p.blended_kw_per_ft, p.peak_kw_per_ft
(25, 350)
>>> p.also
('generic',)
```

`also` names the profiles whose stricter values still govern: an aisle is checked against the
widest least width of them all. The rack envelope is the largest rack the hall is laid out for,
and the load it brings onto the floor:

```pycon
>>> # The space one rack takes, and its weight
>>> env = p.rack
>>> env.name, round(env.width_mm), round(env.depth_mm), round(env.height_mm), round(env.load_kg)
('OCP ML rack', 711, 1219, 2540, 3629)
>>> round(env.row_depth_mm), round(env.load_kn_m2, 1)
(1803, 41.0)
```

## The hall

Four rows of eight racks, in hot and cold aisle pairs. A 90 in cold aisle and a 56 in hot
aisle, both wider than the profile's least widths, make the rows repeat at 24 ft. Each row
gets two busways and a fiber tray over it, and each rack a 50 kW power budget. Set
`profile="ocp-ml"` on the layout, and `Layout.check` checks it against the profile too:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, Structure, rect
>>> from ictdesign.spaces.racks import Rack, RackType
>>> # A rack of that size, and a hall of them to try things in
>>> ml_rack = RackType(
...     "OCP ML rack",
...     52,
...     outer_width_mm=env.width_mm,
...     outer_depth_mm=env.row_depth_mm,
...     outer_height_mm=env.height_mm,
...     weight_kg=env.load_kg,
...     slug="ocp-ml-rack",
... )
>>> def hall(ceiling_mm=5486, kw=(50, 50, 50, 50), hot_mm=1422, floor_kn_m2=48):
...     floor = Floor(
...         "ML hall 1",
...         rect(0, 0, 14000, 19000),
...         ceiling_mm=ceiling_mm,
...         structure=Structure(distributed_kn_m2=floor_kn_m2),
...     )
...     layout = Layout(floor, name="ML hall 1", profile="ocp-ml")
...     y = 1500.0
...     for k, row_kw in enumerate(kw):
...         group = RackGroup(f"row-{'abcd'[k]}", f"Row {'ABCD'[k]}")
...         racks = [
...             Rack(ml_rack, name=f"{'ABCD'[k]}{n:02}", power_budget_w=row_kw * 1000)
...             for n in range(1, 9)
...         ]
...         layout.row(racks, (4000, y), facing="south" if k % 2 == 0 else "north", group=group)
...         mid = y + env.row_depth_mm / 2
...         span = ((3800, mid), (4000 + 8 * env.width_mm + 200, mid))
...         for i, dy in enumerate((-450, 450)):
...             pts = tuple((x, py + dy) for x, py in span)
...             layout.pathways.append(
...                 Pathway(
...                     f"{group.name} busway {i + 1}", pts, 200, 3600, service="power", depth_mm=150
...                 )
...             )
...         layout.pathways.append(Pathway(f"{group.name} fiber tray", span, 600, 3000))
...         y += env.row_depth_mm + (2286 if k % 2 == 0 else hot_mm)
...     return layout
>>> good = hall()
>>> # The aisles between the rows
>>> [(a, b, kind, round(w)) for a, b, kind, w, _ in good.aisles()]
[('row-a', 'row-b', 'cold', 2286), ('row-b', 'row-c', 'hot', 1422), ('row-c', 'row-d', 'cold', 2286)]
>>> # An empty list: it follows the profile
>>> good.check()
[]
```

`floor_plan` draws it, with the busways and trays over each row:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> d = floor_plan(good, title="ML hall 1, OCP ML profile")
```

<!-- output: d as ocp-ml-hall.svg -->
![ML hall 1 in plan: four rows of eight OCP ML racks in a cold, hot and cold aisle, each row with two busways and a fiber tray drawn over it](images/ocp-ml-hall.svg)

## Row density in kW per foot

`row_density` adds up each row's IT load (a rack's power budget, else its devices' planned
draw) over the row's length:

```pycon
>>> from ictdesign.spaces.hall import row_density
>>> # How much power each row has per foot and per meter
>>> [
...     (r.group, r.racks, r.it_kw, round(r.kw_per_ft, 1), round(r.kw_per_m, 1))
...     for r in row_density(good)
... ][:2]
[('row-a', 8, 400.0, 21.4, 70.3), ('row-b', 8, 400.0, 21.4, 70.3)]
```

## The profile checks

`check_profile` (part of `Layout.check` when the layout names a profile) reports:

- a cold or hot aisle narrower than the profile's, or a stricter profile's it names in `also`;
- rows facing the same way that don't repeat at the aisle pitch (a warning);
- a row denser than the peak, and a hall whose rows average more than the blended density it
  is built for (a warning);
- a row with as many busways over it as the profile's ceiling is set for, under a lower ceiling;
- a rack outside the rack envelope (a warning);
- a floor rated below the load the rack envelope brings onto its footprint.

Here is the same hall with a mistake for each: a 1,200 mm hot aisle, row D at 1 MW a rack, a
4,500 mm ceiling and a floor rated 35 kN/m²:

```pycon
>>> # The same hall with four mistakes in it
>>> bad = hall(ceiling_mm=4500, kw=(50, 50, 50, 1000), hot_mm=1200, floor_kn_m2=35)
>>> for problem in bad.check():
...     print(problem)
error (aisle): The hot aisle between row-b and row-c is 1200 mm wide; the OCP Open Data Center ML hall profile keeps at least 1371.6 mm.
warning (pitch): Rows row-b and row-d repeat at 7092.8 mm, not the OCP Open Data Center ML hall aisle pitch of 7315.2 mm.
warning (pitch): Rows row-a and row-c repeat at 7092.8 mm, not the OCP Open Data Center ML hall aisle pitch of 7315.2 mm.
error (density): Row row-d is 428.6 kW/ft (1,406.1 kW/m), over the OCP Open Data Center ML hall peak of 350 kW/ft.
warning (density): The hall's rows average 123.2 kW/ft, over the 25 kW/ft blended density the OCP Open Data Center ML hall profile is built for.
error (ceiling): Row row-a has 2 busways over it under a 4500 mm ceiling; the OCP Open Data Center ML hall profile needs 5486.4 mm for 2.
error (ceiling): Row row-b has 2 busways over it under a 4500 mm ceiling; the OCP Open Data Center ML hall profile needs 5486.4 mm for 2.
error (ceiling): Row row-c has 2 busways over it under a 4500 mm ceiling; the OCP Open Data Center ML hall profile needs 5486.4 mm for 2.
error (ceiling): Row row-d has 2 busways over it under a 4500 mm ceiling; the OCP Open Data Center ML hall profile needs 5486.4 mm for 2.
error (load): The floor's 35 kN/m² rating is less than the 41.0 kN/m² an OCP ML rack (3628.7 kg on 711.2 × 1219.2 mm) puts on its footprint.
>>> d = floor_plan(bad, title="ML hall 1 with mistakes")
```

<!-- output: d as ocp-ml-hall-checks.svg -->
![ML hall 1 with mistakes in plan: the narrow hot aisle between rows B and C and every rack of the overloaded row D outlined in red](images/ocp-ml-hall-checks.svg)

Each problem carries the spec's section in its `source`. The profile's values are planning
values from the spec: the spec, the adopted codes and the equipment's manuals govern, and
where TIA, BICSI or code is stricter, it still governs.

[Check a hall against an OCP platform](check-a-hall-against-ocp.md) grades a finished layout clause by
clause, with the floor's ratings and the doors, for this hall and two other OCP profiles.
