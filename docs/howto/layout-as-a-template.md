---
index: 163
group: "Spaces and data halls"
summary: "a saved hall layout used again: the same rows and pods with other cables, other pods on the same rows, and the same layout in another hall."
---

# Use a saved layout as a template

[`ictutils hall-plan`](plan-a-hall.md) searches for a hall's best layouts and saves each one. Once a layout
is agreed, you often want to keep it and change something else: a cable, the size of a pod, or the hall it
stands in. Name the saved layout as the template, and no other rows are looked for. Its rows stay where they
are, and the trays, the cables and every rule are worked out again.
[`planning.floor.layout_template`](../reference/planning/floor/layout_template.md) does the work.

## Save a layout

Here is the example hall, and its best layout saved as a file. `ictutils hall-plan hall.toml -o layouts`
writes the same file, `layout-1.json`, for a hall of your own:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import load, write_example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.serialize import dumps
>>> # Write the example's files and find its best layout
>>> files = write_example("hall-1")
>>> best = search(**load("hall-1/hall.toml").request()).best
>>> best.goals
{'pods': 8, 'tray-room': 22.3}
>>> # Save it as the command does
>>> Path("hall-1/layouts").mkdir()
>>> _ = Path("hall-1/layouts/layout-1.json").write_text(dumps(best.layout))
```

## Change the cables and keep the layout

Write a file that [extends the hall's own](plan-a-hall.md#keep-a-variation-in-a-file-of-its-own), and name
the layout under `[template]`. Its path starts at the folder of the file that names it. This one asks what
thicker cords do to the trays:

```pycon
>>> _ = Path("hall-1/thicker.toml").write_text("""
... format = "ictdesign.hall-layout"
... schema = 1
... extends = "hall.toml"
... name = "Hall 1, 4.5 mm cords"
...
... [template]
... layout = "layouts/layout-1.json"
...
... [[assembly]]
... name = "MPO cord"
... od_mm = 4.5
... """)
>>> thicker = search(**load("hall-1/thicker.toml").request()).best
>>> # The fullest tray, in percent
>>> thicker.goals
{'pods': 8, 'tray-room': 44.37}
>>> # Every cabinet is where it was
>>> [r.box_mm for r in thicker.layout.racks] == [r.box_mm for r in best.layout.racks]
True
```

The command reads such a file as any other, and writes the plan, the bill of cables and the rest of its
files for it:

```console
$ ictutils hall-plan hall-1/thicker.toml -o hall-1/thicker --quiet
From hall-1/thicker.toml, which extends hall-1/hall.toml.

Layout  Pods  Fullest tray (%)  Longest walk to a door (m)  Pods left out
------  ----  ----------------  --------------------------  -------------
1       8     44.37             37.693                      0

From the template layouts/layout-1.json. Its rows, pods and MDAs stand as they did, and no others were tried.
...
```

If the cables no longer fit, the pods that fill the trays most are left out, as in any search, and *Pods left
out* counts them. Write the new layouts to a folder of their own: the command doesn't write into the one that
has the template.

## Put other pods on the same rows

`keep = "rows"` keeps only the rows. The pods and the MDAs of the hall's file are dealt onto them, in every
way they fit, and the best come first. Here the pods have four scalable units in place of eight, and two spine
racks:

```pycon
>>> from ictdesign.planning.floor.hall_results import plan
>>> _ = Path("hall-1/small-pods.toml").write_text("""
... format = "ictdesign.hall-layout"
... schema = 1
... extends = "hall.toml"
... name = "Hall 1, four units a pod"
...
... [template]
... layout = "layouts/layout-1.json"
... keep = "rows"
...
... [pods]
... sus = 4
... network = {SPINE = 2}
... """)
>>> hall = load("hall-1/small-pods.toml")
>>> small = search(**hall.request()).best
>>> small.goals
{'pods': 12, 'tray-room': 13.94}
>>> # Draw them
>>> d = plan(hall, small)
```

<!-- output: d as layout-as-a-template-rows.svg -->
![The same seven lines of cabinets as in the saved layout, now with twelve smaller pods around the two MDAs, and every tray shaded by how much of its fill limit is used](images/layout-as-a-template-rows.svg)

The rows haven't moved, so work that depends only on where they stand doesn't have to be done again. What the
cabinets weigh and draw may have changed.

## Use the layout in another hall

The template's rows keep their distance from the room's north-west corner, so a second hall of the same size
gets the same layout. Its own columns and doors count. In this one, a column stands 1.3 m further west:

```pycon
>>> _ = Path("hall-1/hall-2.toml").write_text("""
... format = "ictdesign.hall-layout"
... schema = 1
... extends = "hall.toml"
... name = "Hall 2"
...
... [template]
... layout = "layouts/layout-1.json"
...
... [room]
... column = [{name = "A3", x_mm = 36000}]
... """)
>>> second = search(**load("hall-1/hall-2.toml").request()).best
>>> second.goals
{'pods': 8, 'tray-room': 22.3}
```

For a hall that is the first one's mirror image, [mirror the layout](mirror-a-hall.md) first.

## When it doesn't fit

Nothing is moved to make a template fit. Where its rows break a rule, the message says which one and who has to
agree to a change. Here the column stands further north, under the trays of a row:

```pycon
>>> from ictdesign.planning.floor.rules import RuleError
>>> text = Path("hall-1/hall-2.toml").read_text()
>>> _ = Path("hall-1/hall-3.toml").write_text(text.replace("x_mm = 36000", "y_mm = 11600"))
>>> try:
...     search(**load("hall-1/hall-3.toml").request())
... except RuleError as e:
...     print(e)
The rows of layout-1.json break the rules here. The trays over rows 13 to 16 would run into a column or within 50 mm of one.
```

Then [move the row](../reference/planning/floor/moving.md), or leave `[template]` out and search the hall.

These can't be a template:

- a layout of a hall [that mixes several kinds of pod](mixed-halls.md), or whose cabinets have several sizes;
- a layout for cabinets of another size than the hall's;
- a layout whose cabinets were moved one by one, out of their rows.

`--target` looks for other layouts, so the command refuses it beside a template. A layout file has no record of
the rows that stood empty past the last one in use: those positions aren't counted as free when it is read.

## Halls made from a `HallTemplate`

A study hall that [`planning.floor`](../reference/planning/floor.md) deals from a reference
architecture comes back from its saved layout as well, to fill with another fabric:

```pycon
>>> from ictdesign.planning.floor import HallTemplate, deal
>>> from ictdesign.serialize import loads
>>> # A hall of GB300 systems, saved
>>> saved = dumps(deal(HallTemplate(name="Hall B", positions=24), "dgx-gb300", 16).layout)
>>> # Its template again, with H100 systems
>>> template = HallTemplate.from_layout(loads(saved))
>>> template.name, template.positions, len(deal(template, "dgx-h100", 8).blocks)
('Hall B', 24, 8)
```

What a layout doesn't hold, such as the fill limits and the number of tray tiers, has the usual value unless
you give it: `HallTemplate.from_layout(layout, fill_limit_pct=40)`.
