---
index: 122
group: "Spaces and data halls"
summary: "what a hall's layout yields, in GPUs, megawatts and where the floor goes, what limited its count, and two layouts side by side: tray fill, cable lengths, walks and floor load, on sheets to hand over."
---

# Compare two hall layouts

A search ranks a hall's layouts by the goals of [its rule file](layout-rules.md). Before anyone builds
one, they ask more: how many GPUs and megawatts it holds, how much of the floor it uses, why it isn't
more, and what the second-best layout would give up. `ictutils hall-score` answers from the same file
as [`hall-plan`](plan-a-hall.md), and
[`planning.scorecard`](../reference/planning/scorecard.md) does it in Python. It measures layouts that
the planner has made; it moves nothing.

## What one layout yields

Make the example hall and find its layouts:

```console
$ ictutils hall-plan --example hall-1
written: hall-1/hall.toml, hall-1/rules.toml
```

Then score the best. `--searched` takes the search that `hall-plan` kept, so that nothing is searched
twice. A layout knows its scalable units (SUs) but not what is in them, so say how many GPUs and kilowatts
one holds, or name a reference architecture with `--ra dgx-gb200`:

```console
$ ictutils hall-score hall-1/hall.toml --searched hall-1/layouts/searched --su-gpus 288 --su-kw 480
Hall 1, layout 1                                      Note
--------------------------------------------  ------  ------------------------------------------------
Pods                                          8
SUs                                           64      8 a pod
GPUs                                          18,432  assumed
IT load (MW)                                  30.7    assumed, compute racks alone
IT load over the white space (kW/m²)          23.63   assumed
White space (m²)                              1,300
White space used (%)                          49.2    cabinets and half their aisles
Cabinets placed                               368     in 457 positions
Stranded positions                            89      45 beside pods and MDAs, 44 in rows neither uses
Positions lost to columns                     5       of 462
Under cabinets (%)                            18.2    33 % at most with these aisles and rows
In aisles (%)                                 33.4    between the lines
In corridors (%)                              7.8     between the rows
Along the walls (%)                           36.0    all outside the rows
Rows with no cabinet (%)                      4.6     stranded and lost positions
In reserved areas (%)                         0.0
Under columns (%)                             0.0
Floor for each cabinet (m²)                   3.5
Longer room for more pods (m)                 2.9     then 9 pods fit, before cables
Length to spare (m)                           3.7     8 pods would still fit
Fullest tray (%)                              22.3    Corridor 2 backbone tray, tray tier 2
Tray tiers over their limit                   0       of 45
MDA A to MDA B (m)                            15.0    nearest cabinets
All cables, end to end (km)                   404.8
All cables for each SU (m)                    6,325
MPO cord for each SU (m)                      6,055
MPO cord, longest (m)                         18.1    it is made 30 m long
MPO trunk for each SU (m)                     270.4
MPO trunk, longest (m)                        37.4    it is made 60 m long
Longest walk to a door (m)                    37.7
Heaviest cabinet on its footprint (kN/m²)     15.3    assumed
Heaviest cabinet and half its aisles (kN/m²)  5.6     assumed, not checked: no floor rating given
Average over the hall (kN/m²)                 2.8     assumed, cabinets alone

What limited the count: The room: 8 pods is the most found, and none could pass 9. The most would rise without: doors (10).
Assumed: Room, columns and doors: Hall 1 (no building model named). To confirm: architect, structural engineer.
Assumed: Narrowest aisle: 1829 mm (tied to NFPA 70, 110.26 working space: wider). To confirm: owner.
Assumed: Widest aisle: 2440 mm (tied to the narrowest aisle: a third wider). To confirm: owner.
Assumed: Narrowest corridor: 1830 mm (tied to IBC 1005 egress width: wider). To confirm: owner.
Assumed: Widest corridor: 3050 mm (tied to the narrowest corridor: two thirds wider). To confirm: owner.
Assumed: Shortest row: 10 cabinets (tied to one scalable unit in every row half). To confirm: owner.
Assumed: Longest row: 26 cabinets (tied to the owner's limit on the way round a row). To confirm: owner.
Assumed: What an SU holds: 288 GPUs, 480 kW (as given). To confirm: owner.
Assumed: IT load: compute racks alone (network racks, MDA racks and cooling are not counted). To confirm: electrical engineer.
Assumed: Cable lengths: 0 m of slack at each end (laid the shortest way in the trays, each turn square; none inside the cabinets). To confirm: cabling designer.
Assumed: Loaded cabinets: MDA, SPINE, NET, GPU1, GPU2, GPU3, GPU4: 1,000 kg each (all that Cabinet, 42U, 600 × 1070 mm is rated to hold). To confirm: equipment maker.
Assumed: Floor rating: not given (loads are given, not checked). To confirm: structural engineer.
```

What the words mean:

| Line | What it is |
|---|---|
| White space used | Each cabinet's own floor and half the aisle on either side of it, over the room's floor |
| Stranded positions | Places for a cabinet that have none: beside a pod or an MDA that didn't need them, or in rows that neither uses |
| Positions lost to columns | What the same rows would hold with no column in the room, less what they hold |
| Under cabinets | The floor that cabinets stand on, over the room's floor |
| Along the walls | All the floor outside the block of rows, from the first line to the last |
| Rows with no cabinet | Floor in the rows for stranded and lost positions, and gaps kept for posts |
| Longer room for more pods | How much longer the room must be, along its rows, for another pod to fit |
| Length to spare | How much shorter it could be and hold as many pods |
| Fullest tray | The fullest stretch of any tray tier, and where it is |
| MDA A to MDA B | The gap between their nearest cabinets: how far apart two diverse paths start |
| Heaviest cabinet and half its aisles | Its weight over its share of the floor, to hold against the floor's rating |

**What limited the count** is tested, not guessed. The most pods the room could hold is worked out again
without its doors, without its columns and with no limit on the length of a row. Here only the doors
matter, and not enough to be sure of a ninth pod: "none could pass 9" is a proof, not a layout.

## Where the floor goes

The lines from *Under cabinets* to *Under columns* split the whole floor, so they add up to 100 %. No hall
gets near 100 % under cabinets, because each row needs an aisle and each pair of rows a corridor. The note
says the most these sizes allow, in a hall without end: 33 % here, against the 18.2 % this layout has.

Most of the rest of this hall is along its walls. A room holds more pods in steps, when one more set of rows
fits, so a little more length can be worth more than it looks. This room is 2.9 m short of a ninth pod, and
3.7 m of its length does nothing for the eight it has. Both are found before any cable is laid, with the
columns where they are.

[`planning.floor.floor_use`](../reference/planning/floor/floor_use.md) does this for any plan:

```pycon
>>> from ictdesign.planning.floor.floor_use import floor_use, length_steps, most_cabinet_share
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # The most pods that fit in one room, then the share of floor they use
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> pod = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3", "GPU4"), sus=8, network=(("SPINE", 4),), mda=8)
>>> plan = fit_pods(Room(length_mm=46_000, width_mm=26_000), sizes, pod).best
>>> use = floor_use(plan)
>>> f"{use.share_pct('cabinets'):.1f} % of the floor, {most_cabinet_share(sizes):.0%} at most"
'15.0 % of the floor, 33% at most'
>>> # How much longer the room must be to gain a line
>>> length_steps(plan)
LengthSteps(pods=6, spare_mm=11700, more_mm=300, more_pods=9)
```

This empty room of 46 m is only 0.3 m short of three more pods.
[Choose a room size for your pods](choose-a-room-size.md) finds the lengths that suit a pod before there is a
room.

## What was assumed

Every value that no one has confirmed is marked `assumed`, and the list at the end says who can confirm
it. Give the real values as you learn them. The room, the weights and the floor leave the list then;
what an SU holds stays on it with the source you gave, for the owner to confirm:

| Give | With |
|---|---|
| The room | `ifc` in `hall.toml` |
| What an SU holds | `--ra`, or `--su-gpus` and `--su-kw`; in [a mixed hall](mixed-halls.md#count-what-each-block-yields), `su_gpus` and `su_kw` in each `[[block]]` |
| What a loaded cabinet weighs | `--rack-kg "GPU*=1400"`, once for each kind of cabinet |
| What the floor can carry | `--floor-rating 12`, in kN/m² |

The limits in `rules.toml` whose basis is `assumed` are listed too. With no floor rating, the loads are
shown and not checked. Its structural engineer has to say what a floor can carry, and where.

## Two layouts side by side

Give `--layout` twice for two layouts of a hall, or name two halls' files:

```console
$ ictutils hall-score hall-1/hall.toml --searched hall-1/layouts/searched --layout 1 --layout 3 -o hall-1/scorecard.pdf
Measure                                       A      B      B less A  Better
--------------------------------------------  -----  -----  --------  ------
Pods                                          8      7      -1        A
SUs                                           64     56     -8        A
GPUs                                          -      -      -
IT load (MW)                                  -      -      -
IT load over the white space (kW/m²)          -      -      -
White space (m²)                              1,300  1,300  0.0
White space used (%)                          49.2   43.4   -5.9      A
Cabinets placed                               368    324    -44       A
Stranded positions                            89     133    +44       A
Positions lost to columns                     5      5      0
Under cabinets (%)                            18.2   16.0   -2.2      A
In aisles (%)                                 33.4   33.4   0.0
In corridors (%)                              7.8    7.8    0.0
Along the walls (%)                           36.0   36.0   0.0
Rows with no cabinet (%)                      4.6    6.8    +2.2      A
In reserved areas (%)                         0.0    0.0    0.0
Under columns (%)                             0.0    0.0    0.0
Floor for each cabinet (m²)                   3.5    4.0    +0.5      A
Longer room for more pods (m)                 2.9    2.9    0.0
Length to spare (m)                           3.7    3.7    0.0
Fullest tray (%)                              22.3   19.7   -2.6      B
Tray tiers over their limit                   0      0      0
MDA A to MDA B (m)                            15.0   17.4   +2.4      B
All cables, end to end (km)                   404.8  352.4  -52.4
All cables for each SU (m)                    6,325  6,293  -32.0     B
MPO cord for each SU (m)                      6,055  6,019  -36.0     B
MPO cord, longest (m)                         18.1   18.1   0.0
MPO trunk for each SU (m)                     270.4  274.4  +4.0      A
MPO trunk, longest (m)                        37.4   38.1   +0.8      A
Longest walk to a door (m)                    37.7   37.7   0.0
Heaviest cabinet on its footprint (kN/m²)     15.3   15.3   0.0
Heaviest cabinet and half its aisles (kN/m²)  5.6    5.6    0.0
Average over the hall (kN/m²)                 2.8    2.4    -0.3
A is Hall 1, layout 1.
B is Hall 1, layout 3.

A: What limited the count: The room: 8 pods is the most found, and none could pass 9. The most would rise without: doors (10).
B: What limited the count: This layout, not the room: 8 pods fit before any cable is laid, and it has 7.
Assumed: Room, columns and doors: Hall 1 (no building model named). To confirm: architect, structural engineer.
Assumed: Narrowest aisle: 1829 mm (tied to NFPA 70, 110.26 working space: wider). To confirm: owner.
Assumed: Widest aisle: 2440 mm (tied to the narrowest aisle: a third wider). To confirm: owner.
Assumed: Narrowest corridor: 1830 mm (tied to IBC 1005 egress width: wider). To confirm: owner.
Assumed: Widest corridor: 3050 mm (tied to the narrowest corridor: two thirds wider). To confirm: owner.
Assumed: Shortest row: 10 cabinets (tied to one scalable unit in every row half). To confirm: owner.
Assumed: Longest row: 26 cabinets (tied to the owner's limit on the way round a row). To confirm: owner.
Assumed: Cable lengths: 0 m of slack at each end (laid the shortest way in the trays, each turn square; none inside the cabinets). To confirm: cabling designer.
Assumed: Loaded cabinets: MDA, SPINE, NET, GPU1, GPU2, GPU3, GPU4: 1,000 kg each (all that Cabinet, 42U, 600 × 1070 mm is rated to hold). To confirm: equipment maker.
Assumed: Floor rating: not given (loads are given, not checked). To confirm: structural engineer.
Written: hall-1/scorecard.pdf
```

Each line says which layout is better at that one thing. The scorecard names no winner, because only the
owner can say what a pod is worth in cable or in walking. Lengths are also given for each SU, so that a
smaller hall doesn't look better for having less in it.

The exit code is 0 when both layouts meet every limit, 1 when one doesn't, with the reason on a line
that starts with `Problem`, and 2 when a file or an option can't be used. `--json` prints the same as
data.

## The sheets

`-o` writes a sheet set: the scorecard, each layout with its yield, and the assumptions to confirm.
In Python:

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.scorecard import SuLoad, compare, score_hall, score_sheets
>>> # Search the example hall, and score two of the plans it finds
>>> hall = example()
>>> found = search(**hall.request())
>>> su = SuLoad(288, 480, "the owner's brief")
>>> one, two = (score_hall(hall, found, n, su=su, rack_kg={"*": 900}) for n in (0, 2))
>>> # Where the first plan is better
>>> [r.name for r in compare(one, two).rows if r.better == 1]
['Fullest tray', 'MDA A to MDA B', 'All cables for each SU', 'MPO cord for each SU']
>>> # The two scores as a set of sheets
>>> sheets = score_sheets(one, two)
>>> [(s.number, s.title) for s in sheets.ordered()]
[('T-001', 'Scorecard'), ('T-101', 'Layout A and its yield'), ('T-102', 'Layout B and its yield'), ('T-601', 'Assumptions to confirm')]
>>> scorecard = sheets.pages()[0]
```

<!-- output: scorecard as hall-scorecard.svg -->
![The scorecard sheet: a table of the measures for layouts A and B with the difference and which is better, beside a plan of each layout, eight pods above and seven below, their trays shaded by fill](images/hall-scorecard.svg)

The next sheet is the first layout's, with its yield and what limited it:

```pycon
>>> layout_a = sheets.pages()[1]
```

<!-- output: layout_a as hall-yield.svg -->
![The first layout's sheet: its plan with eight named pods, two MDAs and shaded trays, over a table of its yield and score, and a table of what limited the number of pods](images/hall-yield.svg)

## Score a layout you placed yourself

`score` takes any [`cabling`](../reference/planning/floor/pod_cables.md) of a
[`PodPlan`](pods-and-trays.md), so a variant that no search would propose can be held up against one that
it did. Give it the rules to hold the layout to:

```pycon
>>> from ictdesign.planning.scorecard import score
>>> # Make one rule stricter, and score the same plan again
>>> strict = hall.ruleset().changed("tray-fill", 20)
>>> tight = score(found.best.cabling, rules=strict, name="Trays kept to 20 %")
>>> tight.ok, tight["tray_fill"].text
(False, '22.3')
>>> tight.problems[0]
'Fullest tray is 22.3 %; the limit is at most 20 %. To change it, ask: owner.'
```

The floor load here is the heaviest cabinet with half of its aisles.
[Check a hall's structural loads](structural-loads.md) has the rest: wheels, feet and trays overhead.
