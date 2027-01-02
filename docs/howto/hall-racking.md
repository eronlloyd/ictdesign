---
index: 124
group: "Pathways"
summary: "racking laid out for every pod of a hall plan, clear of its aisles, cabinets and columns, the choices compared by posts and steel, and the same from `ictutils hall-plan`."
---

# Stand a whole hall's trays on racking

[Racking](pod-racking.md) carries trays from the floor when they can't hang from the building.
[`planning.floor.racking`](../reference/planning/floor/racking.md) lays it out for a whole hall from the
plan's own rows, aisles, corridors and trays, and sizes its steel for every tray's full rated load.

## Keep a gap for each post

Posts have to stand clear of the aisles and corridors, so they stand in the rows. `post_gap_mm` keeps a gap
for one at each end of a row and between bays of `bay_cabinets` cabinets. Here is
[the example hall](plan-a-hall.md) with a post every four cabinets and every six:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # Plan the hall with a post at every 4 cabinets, then at every 6
>>> hall = example()
>>> ask = hall.request()
>>> plans = []
>>> for bay in (4, 6):
...     sizes = replace(Spacing.of(ask["rules"]), post_gap_mm=120, bay_cabinets=bay)
...     fit = fit_pods(Room.of(ask["room"]), sizes, ask["racks"], ask["trays"])
...     plans.append(fit.plans[0])
...     print(bay, len(fit.plans[0].pods), "pods")
4 8 pods
6 8 pods
```

The gaps cost no pods in this hall: it holds eight without them too. In a hall where the rows only just
fit, they can, so compare the two.

## Compare the choices

`best_racking` lays out each plan's racking in two ways: one frame for all the pods along a main corridor,
or one for each pod. It tries the listed steel tubes, lightest first, until every check passes. The racking
frames the closed aisles too, so close them first:

```pycon
>>> from ictdesign.planning.floor.racking import best_racking
>>> from ictdesign.spaces.containment import close_aisles
>>> # Close the cold aisles in each plan, then find the best frame
>>> def place(plan):
...     return close_aisles(plan.place(ask["room"], ask["rack"]), "cold")
>>> found = best_racking(plans, place)
>>> # What each frame takes
>>> for f in found:
...     steel = f.layout.racking[0]
...     print(
...         f"{f.frame:<9}{len(f.posts)} posts, {f.steel_kg / 1000:.1f} t, "
...         f"{f.heaviest_kg:.0f} kg on a post, {f.hung} hung, {steel.post}"
...     )
corridor 200 posts, 21.9 t, 681 kg on a post, 2 hung, hss-4x4x3/16
corridor 294 posts, 19.8 t, 331 kg on a post, 2 hung, hss-3x3x3/16
pod      294 posts, 17.5 t, 331 kg on a post, 38 hung, hss-3x3x3/16
pod      200 posts, 13.8 t, 357 kg on a post, 39 hung, hss-3x3x3/16
```

A choice that fails a check is never in the list. The order is the fewest tray supports still hung from the
building, then the fewest posts, the least steel, the lowest load on a post and the fewest different
lengths to cut. More posts make lighter steel, so the second line may suit a floor that can't take the
load of the first.

## Look at the best

```pycon
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> # Show the best one on the plan
>>> best = found[0]
>>> d = floor_plan(best.layout, clearances=False, problems=False)
```

<!-- output: d as hall-racking.svg -->
![The example hall with dark posts in the gaps of every row, dashed beams along the rows and over the aisles and corridors, and the contained cold aisles under them](images/hall-racking.svg)

Basket trays need a support every 1.5 m, and the posts are further apart than that, so **joists** rest
between the beams under each tray. A joist also goes over the end of a closed aisle where no beam is near
enough to hang its doors from. Where a column of the building stands in a row, posts go on either side of
it and no beam runs through it. No post stands in an [area kept free](reserve-floor-areas.md), and beams
run over it. The supports still hung are on the two cross trays, halfway between the two frames.

Every post is a keepout on the floor, so the [walks](pods-and-trays.md) and
[equipment routes](equipment-routes.md) of the layout go round them. For the slab or the raised floor,
`posts` has the load under each:

```pycon
>>> # The post that carries the most
>>> worst = max(best.posts, key=lambda p: p.down_kg)
>>> worst.x_mm, worst.y_mm, worst.down_kg
(9450.0, 11561.0, 681.1)
```

The checks and their limits are those of [the racking guide](pod-racking.md), which are our own choices in
part and need validation. A structural engineer has to approve the frame, its anchors and any seismic
bracing before it is built.

## Ask for it in the hall's file

With a `[racking]` table in `hall.toml`, [`ictutils hall-plan`](plan-a-hall.md) searches for layouts whose
rows have the gaps, puts the racking up in each, and adds its posts and steel to the table it prints:

```toml
[racking]
gap_mm = 120             # in the row, for each post
bay_cabinets = [4, 6]    # how many cabinets between two gaps: each is tried
```

Layouts that the rules can't tell apart are put in the order of their racking. `frames` narrows the choice
to `"corridor"` or `"pod"`, and `posts` and `beams` to the tubes you can buy. `plate_mm` is the size of
the plate under each post, along the row and then across it. Without it, a plate fills the gap in the row
and leaves some room beside it. `tray_rating_kg_per_m` is the most a meter of your trays may hold, from their
maker: without it each tray counts at a load typical of its kind, and the notes that `hall-plan` prints say
which. They also say what no check of the racking covers.

On a raised floor the posts stand on the slab, so they are longer: see
[Put a hall plan on a raised floor](raised-floor-hall.md).
[Check a hall's structural loads](structural-loads.md) checks what each post puts on the slab.

Under [cabinets of two sizes](mixed-halls.md#carry-the-trays-on-racking), one frame goes over both where their gaps
line up, and the racking is split between them where they don't.

Where [an expansion joint of the building](building-expansion-joints.md) goes through the hall, the racking
is split in two, so that no beam goes over it.
