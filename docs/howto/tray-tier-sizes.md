---
index: 158
group: "Spaces and data halls"
summary: "give each stacked tray tier of a planned hall its own width and depth, lay one for later growth, and send the hall's cables to a tray study with one option."
---

# Size each tray tier of a planned hall

Trays stacked over a row seldom carry the same cables, so they are seldom the same size: cords on a
wide tray, trunks on a narrow one over it, and perhaps a third tray that waits for the next phase.
[Plan a hall](plan-a-hall.md) lays every tray tier as large as the first unless its file says
otherwise. This guide sizes the second tier of the example hall, then sends the plan to
[a tray study](tray-study-file.md) for the details a plan can't show.

## Say what each tier is

A `[[trays.tier]]` table has the width and depth in inches of one tray tier, from 2 up. What it leaves
out is as large as in tray tier 1. Here the trunks run in 12 in trays over the rows, on a 36 in backbone:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import example_texts, load
>>> # A second tray, 12 in over the rows and 36 in over the corridors
>>> tier = """[[trays.tier]]
... tray_tier = 2
... row_in = [12, 4]
... backbone_in = [36, 6]
...
... [search]"""
>>> # Save the hall and its rules in a folder
>>> folder = Path("tiers")
>>> folder.mkdir()
>>> _ = (folder / "hall.toml").write_text(example_texts()[0].replace("[search]", tier))
>>> _ = (folder / "rules.toml").write_text(example_texts()[1])
>>> # Read them
>>> hall = load("tiers/hall.toml")
>>> # The sizes it read
>>> hall.trays.tier
(TraySizes(tray_tier=2, row_in=(12, 4), backbone_in=(36, 6), cross_in=None),)
```

## See what it changes

```pycon
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> # Plan the hall
>>> made = finish(hall, search(**hall.request()).designs)
>>> best = made[0].design.cabling
>>> # The fullest tray on each tier
>>> for tier in (1, 2):
...     fullest = max((f for f in best.fills() if f.tier == tier), key=lambda f: f.fill_pct)
...     print(tier, fullest.pathway, f"{fullest.fill_pct} %")
1 Row 19 tray 19.72 %
2 Row 10 tray 24.39 %
```

The example held eight pods with 24 in trays on both tiers. It holds seven now: with the trunks of an
eighth, one of the 12 in trays would pass its limit. Each tier is measured by its own size, here and in every check:

- The widest tier decides how far a line of trays keeps from a column.
- A fitting opens to each tray at that tray's own width, and no tray is made narrower to match another.
- The supports and the building carry each tier at its own size, filled to its limit.
- The parts list counts each tier's sections. A tier you list is laid even with no cables in it yet, so it
  can wait for a later phase at 0 %.

The section through the row shows both:

```pycon
>>> from ictdesign.planning.floor.overhead import overhead_section
>>> # Draw what hangs over a row
>>> d = overhead_section(made[0].layout)
```

<!-- output: d as tray-tier-sizes.svg -->
![A section through a row of cabinets with two tray tiers over it, the upper one half as wide as the lower](images/tray-tier-sizes.svg)

Tray tiers are 300 mm apart. A tray too deep for the room under the next one is refused:

```pycon
>>> from ictdesign.planning.floor.pods import PodTrays, TraySizes
>>> # This tray is too deep to leave room for the next
>>> PodTrays(row_in=(24, 11), tier=(TraySizes(2, row_in=(12, 4)),))
Traceback (most recent call last):
ictdesign.planning.floor.rules.RuleError: trays: the row trays of tray tier 1 are 11 in (279 mm) deep, and tray tier 2 leaves them 259 mm.
```

A tray tier that has cables but no `[[trays.tier]]` of its own counts in the fills at the size of tier 1, but
not in the parts list or the clearances. List every tier you mean to build. Trays
[under a raised floor](plan-underfloor.md) are all of one size, and the tiers left overhead are then
numbered from 1.

## Study the trays

The plan says how full each tray is. [The density report](tray-study-file.md) says which cabinets fill it,
where it is tight along the way and what would clear it. `--study` writes the best layout as the file it
reads. `'P01-*'` keeps the cables that start or end in pod 1, which is quick to study; `'*'` keeps them all:

```console
$ ictutils hall-plan tiers/hall.toml -o tiers/layouts --study 'P01-*' --quiet
Layout  Pods  Fullest tray (%)  Longest walk to a door (m)  Pods left out
------  ----  ----------------  --------------------------  -------------
1       7     24.39             37.693                      0
2       7     24.39             37.693                      0
3       7     24.39             37.693                      0
4       7     24.39             37.693                      0
5       7     48.78             37.693                      0

No layout under these rules can hold more than 9 pods.
Plans ruled out by a limit: Fullest tray (16).

Cables to buy for layout 1:
Assembly   Listed by  Stock (m)  Longest run (m)  Quantity
---------  ---------  ---------  ---------------  --------
MPO cord   routed                18.09            48384
MPO trunk  routed                48.31            672
Note: the room is made up: give a building model (ifc) before relying on it.
Note: no stock lengths were given for MPO cord, MPO trunk: the bill lists the routed lengths.
Note: the trunks of MDA A and MDA B share main corridors 1 and 2 and 105.9 m of tray. Losing one tray or fitting can take a pod off both: Pod 3, Pod 4, Pod 5, Pod 6 and Pod 7. Diverse paths are preferred; the hall's availability requirement says whether they are required.
Note: these limits are design choices. Where the adopted code or the authority having jurisdiction asks for more, that wins.
Written: tiers/layouts/layout-1.json, tiers/layouts/layout-2.json, tiers/layouts/layout-3.json, tiers/layouts/layout-4.json, tiers/layouts/layout-5.json, tiers/layouts/layouts.csv, tiers/layouts/layout-1.svg, tiers/layouts/layout-1-bom.csv, tiers/layouts/layout-1-overhead.svg, tiers/layouts/layout-1-study.json
```

[`planning.floor.study_file`](../reference/planning/floor/study_file.md) does the same in Python:

```pycon
>>> from ictdesign.planning.floor.study_file import study_files
>>> from ictdesign.routing.density_report import density_pages
>>> from ictdesign.routing.tray_records import run
>>> # Save the study of one pod's cables
>>> records = study_files(hall, best, "P01-*")["overhead"]
>>> # It reminds you that other cables are there too
>>> print(records.notes[0])
Only the cables of P01-* are here: 7,008 of the 49,056 in these trays. The trays are fuller with the others in.
>>> # Run it and draw a page
>>> case = run(records)
>>> d = density_pages(case)[1]
```

<!-- output: d as tray-tier-study.svg -->
![The summary page of the density report: the trays that pod 1's cables use, by tray tier, each with its share of the fill limit](images/tray-tier-study.svg)

The report repeats that note, because trays with only one pod's cables look emptier than they will be. A
hall with cables overhead and under its floor gets two files, `layout-1-study.json` and
`layout-1-study-underfloor.json`: a study mixes no cables that go different ways.
