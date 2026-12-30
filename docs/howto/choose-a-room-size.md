---
index: 409
group: "Spaces and data halls"
summary: "find the room lengths that suit a pod, the least floor for each number of pods, and what matters more: a room's length, its width or its shape."
---

# Choose a room size for your pods

Is there a golden ratio for a data hall, a shape that uses its floor best? We compared thousands of empty
rooms to find out. There is no such shape. There are lengths that suit a pod, and they come from the pod.

[`planning.floor.room_sizes`](../reference/planning/floor/room_sizes.md) finds them for your own pods, aisles
and cabinets. Use it early, while the walls can still move.

## The best lengths

Describe the pod and the sizes to keep, as for
[the most pods in a room](pods-and-trays.md). The pod here has 44 cabinets:

```pycon
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.room_sizes import best_lengths
>>> from ictdesign.planning.floor.rows import Spacing
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> # 8 SUs of 5 cabinets and 4 network racks in each pod, with two MDAs of 8 racks in the room
>>> pod = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3", "GPU4"), sus=8, network=(("SPINE", 4),), mda=8)
>>> for best in best_lengths(sizes, pod):
...     print(f"{best.length_mm / 1000:.2f} m, rows of {best.rows}: {best.used_share:.0%} of the most")
34.29 m, rows of (10, 12, 10, 12): 75% of the most
47.49 m, rows of (10, 12, 18, 26): 83% of the most
60.69 m, rows of (18, 26, 18, 26): 88% of the most
77.55 m, rows of (10, 12, 18, 26, 18, 26): 88% of the most
90.75 m, rows of (18, 26, 18, 26, 18, 26): 91% of the most
```

The length is measured along the rows. The percentage is the floor under cabinets, held against the most that
these aisles and rows allow (33 % of the floor here, from
[`most_cabinet_share`](compare-hall-layouts.md#where-the-floor-goes)).

Look at the rows in pairs, one on each side of a main corridor. At 60.69 m each pair holds 18 + 26 = 44
cabinets, a whole pod in every line. At 34.29 m each pair holds 22, half a pod. That is the closest thing to
a golden ratio that we found: **the cabinets in a line, on both sides of a main corridor, make up a whole pod or
a simple part of one.** With nothing left over, no place is empty.

It held for other pods too. One of 22 or 28 cabinets does best with a whole pod in each pair of rows. One of 72
cabinets doesn't fit in rows of 26, and does best with half.

## What decides it: length, width or shape

`study_rooms` compares rooms of every size in a range, 800 to 3,000 m² unless you say otherwise:

```pycon
>>> from ictdesign.planning.floor.room_sizes import study_rooms
>>> study = study_rooms(sizes, pod)
>>> f"{len(study.rooms):,} rooms"
'8,008 rooms'
>>> # How much of the difference between the rooms each part of their size explains
>>> {part: round(study.explained_pct(part)) for part in ("length", "width", "ratio")}
{'length': 65, 'width': 18, 'ratio': 5}
>>> # The mean for rooms 1.6 times as long as wide, near the golden ratio, and twice as long
>>> means = dict(study.means("ratio"))
>>> f"{means[1.6]:.0%} and {means[2.0]:.0%}"
'71% and 71%'
>>> d = study.chart()
```

<!-- output: d as room-sizes.svg -->
![Three charts of the floor under cabinets. By length it has sharp peaks near 34, 47, 61, 78 and 91 m, by width many small ones, and by length over width it is nearly flat.](images/room-sizes.svg)

- **Length** matters most here. Each peak is a length at which more pods fit. Just before a peak is the worst
  place to be: the floor is paid for, and the pods don't fit yet.
- **Width** goes in small steps, one for each line of cabinets, so it is easier to get right.
- **Shape** hardly matters. Rooms from 1.2 to 3.5 times as long as wide do about equally well.

We ran the same study for 36 mixes of pod, aisle, corridor, row and cabinet sizes. Length explained 26 to 82 %
of the difference (66 % in the middle), width 8 to 41 % (18 %) and shape 3 to 16 % (about 6 %). Width caught up with
length for pods too big for one line. The three overlap, so they don't add up to 100 %.

## The least floor for a number of pods

`snug_rooms` finds the smallest room for each number of pods, and checks each with a full layout:

```pycon
>>> from ictdesign.planning.floor.room_sizes import snug_rooms
>>> # Leave out rooms longer than 65 m or wider than 36 m
>>> rooms = snug_rooms(sizes, pod, most_length_mm=65_000, most_width_mm=36_000)
>>> for r in rooms:
...     print(
...         f"{r.pods:2} pods: {r.length_mm / 1000:.2f} x {r.width_mm / 1000:.2f} m, {r.area_m2:,.0f} m²"
...     )
 1 pods: 33.09 x 9.41 m, 311 m²
 2 pods: 34.29 x 9.41 m, 323 m²
 3 pods: 47.49 x 9.41 m, 447 m²
 4 pods: 34.29 x 15.07 m, 517 m²
 5 pods: 64.35 x 9.41 m, 605 m²
 6 pods: 34.29 x 20.86 m, 715 m²
 7 pods: 47.49 x 17.96 m, 853 m²
 8 pods: 34.29 x 26.66 m, 914 m²
 9 pods: 64.35 x 15.07 m, 969 m²
10 pods: 60.69 x 17.96 m, 1,090 m²
12 pods: 47.49 x 26.66 m, 1,266 m²
13 pods: 64.35 x 20.86 m, 1,343 m²
14 pods: 60.69 x 23.76 m, 1,442 m²
15 pods: 47.49 x 32.46 m, 1,542 m²
16 pods: 60.69 x 26.66 m, 1,618 m²
17 pods: 64.35 x 26.66 m, 1,716 m²
18 pods: 60.69 x 29.56 m, 1,794 m²
20 pods: 60.69 x 32.46 m, 1,970 m²
21 pods: 64.35 x 32.46 m, 2,089 m²
22 pods: 60.69 x 35.36 m, 2,146 m²
```

The smallest rooms come in every shape. A number of pods is missing when a room with no more floor holds more.
Each room has its `plan`, to draw or to lay cables in.

## Leave room for columns

These rooms are empty. Columns take places from the rows, so a room that fits to the millimeter doesn't hold
as many pods with columns in it. Try your column grid:

```pycon
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room
>>> def pods_with_columns(length_mm):
...     """The pods that fit with 400 mm columns every 9 m."""
...     columns = [
...         (x, y, x + 400, y + 400)
...         for x in range(9000, length_mm - 400, 9000)
...         for y in range(9000, 34_000, 9000)
...     ]
...     return len(fit_pods(Room(length_mm, 35_359, tuple(columns)), sizes, pod).best.pods)
>>> # The best length holds 22 pods when empty
>>> [pods_with_columns(length) for length in (60_690, 63_000, 66_000)]
[18, 19, 20]
```

Start from a best length, add a few meters, and let [`fit_pods`](pods-and-trays.md) judge the real room.

## What this doesn't know

- Doors, reserved areas, and the cooling and power equipment in the room.
- How full the trays get, or how long the cables are.
- What a room costs. A longer wall or a wider roof span may cost more than the floor it saves.

## Learn more

- [Size a hall for a number of pods](size-a-hall.md): rooms side by side when you know how many pods you need,
  around a column grid if you like.
- [Compare two hall layouts](compare-hall-layouts.md): where the floor of one hall goes, and how far it is from
  the next pod.
- [Fit rows of cabinets around a room's columns](rows-around-columns.md).
- [Search for a hall's layouts](search-a-hall.md).
