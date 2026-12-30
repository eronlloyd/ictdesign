---
index: 182
group: "Spaces and data halls"
summary: "list every value a planned hall assumes, print a sheet for the architect and each engineer to confirm it on, and put what comes back into the hall's file."
---

# Hand a hall plan over

[Plan a hall](plan-a-hall.md) gives you a layout from a short file. What the file leaves out, the plan
assumes: the size of the trays, what the floor carries, the spare cooling units. Those are other people's
decisions. This guide lists every assumed value, prints a sheet for each person who has to agree, and records what
they answer.

## Print the sheets

`--handoff` writes them for the best layout:

```sh
ictutils hall-plan --example hall-1
ictutils hall-plan hall-1/hall.toml -o hall-1/layouts --handoff
```

- `layout-1-handoff.pdf` is the set, A3 in landscape.
- `layout-1-assumptions.csv` lists every assumed value, with what rests on it, who confirms it and where the
  number comes from.

The last lines of the command say how many values each person is asked for. Without the option, nothing changes.

## See what the plan assumes

The same in Python. This hall gives its cabinets a load, so its power and cooling are planned too:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.assumptions import assumptions
>>> from ictdesign.planning.floor.hall_file import example_texts, load
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> # Give the hall its power, and save it in a folder
>>> power = """[power]
... it_kw = {"GPU*" = 60, "*" = 10}
... liquid_pct = {"GPU*" = 80, "*" = 0}
...
... """
>>> folder = Path("handoff")
>>> folder.mkdir()
>>> text = example_texts()[0].replace("[search]", power + "[search]")
>>> _ = (folder / "hall.toml").write_text(text)
>>> _ = (folder / "rules.toml").write_text(example_texts()[1])
>>> # Lay it out, then list what was assumed
>>> hall = load("handoff/hall.toml")
>>> best = finish(hall, search(**hall.request()).designs)[0]
>>> listed = assumptions(hall, best)
>>> # Who has to confirm how many values
>>> for who, values in listed.by_person().items():
...     print(who, len(values))
electrical engineer 8
mechanical engineer 5
owner 7
structural engineer 5
telecom designer 12
>>> # What to ask the structural engineer
>>> for v in listed.by_person()["structural engineer"]:
...     print(f"{v.what}: {v.said} ({v.used})")
structure.floor: suspended-slab (Which ratings decide)
structure.above: steel (The anchors of every rod, and their count)
room.distributed_kn_m2: 7.18 kN/m² (The floor load checks)
structure.concentrated_kn: 8.9 kN (The floor load checks)
structure.hanging_kn_m2: 1.2 kN/m² (The hung load check)
```

A value that the file gives is not in the list, even when it is the usual one. The list's names are those of the
file: `trays.elevation_mm` is `elevation_mm` under `[trays]`.

## Read the sheets

[`handoff_pages`](../reference/planning/floor/handoff.md) draws them:

```pycon
>>> from ictdesign.planning.floor.handoff import handoff_pages
>>> # One page for each reader
>>> pages = handoff_pages(hall, best)
>>> print("\n".join(p.title for p in pages))
Hall 1: what the words mean
Hall 1: the limits it is planned to
Hall 1: for the architect
Hall 1: for the structural engineer
Hall 1: for the mechanical and electrical engineers
Hall 1: for the mechanical and electrical engineers, continued
Hall 1: for the owner
Hall 1: for the telecom designer
```

The first says what the words mean, since a corridor, a row or a pod is not the same thing in every office. Each
word has a number at its place on this hall's plan, and a word that the hall has no use for is left out:

```pycon
>>> # The first page explains the words
>>> d = pages[0]
```

<!-- output: d as handoff-terms.svg -->
![A sheet with the hall's plan at the left, a red number at the place of each word, and a table at the right that says what each means and what it is not](images/handoff-terms.svg)

The second has every rule beside what the layout measures, with its basis, its source and who must agree before it
changes. Then come the sheets for the architect, the structural engineer, and the mechanical and electrical
engineers. Each has the numbers its reader needs, a blank for what nobody has given yet, and the assumed values to
confirm:

```pycon
>>> # The page for the structural engineer
>>> d = next(p for p in pages if "structural" in p.title)
```

<!-- output: d as handoff-structural.svg -->
![The structural engineer's sheet: the plan shaded by floor load with the place of the most hung load outlined, and tables of loads against ratings, blank ratings, assumed values to confirm and loads by type](images/handoff-structural.svg)

Here nobody has rated the floor or the structure above, so each check uses an assumed rating, marked with a star.
A load over an assumed rating is a question for the engineer, not yet a fault of the plan.
[Check a hall's structural loads](structural-loads.md) explains the checks.

```pycon
>>> # The page for the mechanical engineer
>>> d = next(p for p in pages if "mechanical" in p.title)
```

<!-- output: d as handoff-mechanical.svg -->
![The mechanical and electrical engineers' sheet: the plan shaded by heat with its cooling units in blue, and tables of each pod's load, heat and coolant, the feed, what each unit connects to and each row's busways](images/handoff-mechanical.svg)

Everybody else with something to confirm, such as the owner or the telecom designer, gets a sheet with just their
values.

## Record what comes back

A sheet comes back with one of two answers. When the value is right, say who confirmed it and when:

```pycon
>>> # An answer comes back: who said it, and when
>>> answers = """
... [[confirmed]]
... what = "trays.elevation_mm"
... value = 2700
... by = "A. Mason"
... on = "2027-01-15"
... """
>>> # Add it to the file, and one less is assumed
>>> _ = (folder / "hall.toml").write_text(text + answers)
>>> hall = load("handoff/hall.toml")
>>> listed = assumptions(hall, best)
>>> len(listed.assumed), [(v.what, v.by, v.on) for v in listed.confirmed]
(36, [('trays.elevation_mm', 'A. Mason', '2027-01-15')])
```

When it is another value, put that in its own place in the file. The structural engineer rated what hangs from the
structure above, so it goes under `[structure]`, and the checks use it:

```pycon
>>> # Now the structural engineer's rating
>>> rated = text.replace("[search]", "[structure]\nhanging_kn_m2 = 2.4\n\n[search]")
>>> _ = (folder / "hall.toml").write_text(rated + answers)
>>> hall = load("handoff/hall.toml")
>>> from ictdesign.planning.floor.assumptions import structural
>>> # The check uses it, and it is off the list
>>> hung = structural(hall, best).checks[-1]
>>> print(f"{hung.load_value} of {hung.rating_value} {hung.unit}")
1.41 of 2.4 kN/m²
>>> hung.assumed
False
>>> "structure.hanging_kn_m2" in assumptions(hall, best)
False
```

## When a confirmed value changes

A confirmation is for one value. If the trays are raised later, what A. Mason agreed to no longer holds, so the new
height counts as assumed again, and the list and the command's notes name both:

```pycon
>>> # Change a value somebody confirmed
>>> raised = rated.replace("[search]", "[trays]\nelevation_mm = 2850\n\n[search]")
>>> _ = (folder / "hall.toml").write_text(raised + answers)
>>> hall = load("handoff/hall.toml")
>>> # It is open again, with the old answer beside it
>>> best = finish(hall, search(**hall.request()).designs)[0]
>>> v = assumptions(hall, best)["trays.elevation_mm"]
>>> v.open, v.said, v.was_said, v.by
(True, '2,850 mm', '2,700 mm', 'A. Mason')
```

A confirmation of something the plan doesn't use stops the command with a message that names it, and the nearest
name there is.

## Learn more

- [Plan a hall from one command](plan-a-hall.md): the file and the rest of what the command writes.
- [Power and cool a planned hall](power-and-cool-a-planned-hall.md): the numbers on the engineers' sheet.
- [Say what each door is for](hall-doors.md): the uses and access on the architect's sheet. `swing` under
  `[[doors.door]]` adds which way a door opens.
- [Give the hall back to the architect as IFC](hall-ifc.md).
