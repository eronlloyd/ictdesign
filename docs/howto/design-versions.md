---
index: 187
group: "Drawings and sheets"
summary: "named versions kept in a design's own file: save a checkpoint, record an issue, see what changed in words, and go back without losing anything."
---

# Keep versions of a design in its file

Copies named `TR-1 final 2.ict` don't say what changed or which one the contractor has. A design's
`*.ict` file can hold its own versions instead, with no git and no second file.
[`versions`](../reference/versions.md) saves them, compares them and goes back to one. The
[ictdesign format](../standards/format.md#6-versions) says how they are kept.

## Save one

A **checkpoint** is a state you may want to come back to. This room has one rack, and its design
has one panel in it:

```pycon
>>> from ictdesign import package, versions
>>> from ictdesign.design import Design, add_rack, connect, move, place
>>> from ictdesign.spaces import placing
>>> # A room and a rack in it, written as text
>>> room = placing.from_text("""
... room TR-1, 12 ft x 10 ft
... rack R1, generic-2-post-45u, facing south
...   rear 24 in from north wall
...   left 30 in from west wall
... """)
>>> racks = add_rack(Design("TR-1"), "R1", "generic-2-post-45u")
>>> racks = place(racks, "R1", "patch-panel-24-1u", 45, name="PP-A")
>>> # Put both in one package, and save the first version
>>> p = package.package("TR-1", room, racks)
>>> p = versions.save(p, "First layout", date="2026-12-01", by="Sam")

```

An **issue** is what you sent to someone, with its purpose. The purposes are those of a
[transmittal](../reference/draw/transmittal.md):

```pycon
>>> # A purpose makes it an issue, not only a checkpoint
>>> p = versions.save(p, "C01", purpose="For construction", date="2026-12-10", by="Sam")
>>> [(v.name, v.kind, v.date) for v in versions.versions(p)]
[('First layout', 'checkpoint', '2026-12-01'), ('C01', 'issue', '2026-12-10')]

```

The library never fills in the date or the name of the person: they are what you give. A version
can't be changed, so a mistake in C01 is put right by issuing C02.

## See what changed

Work goes on after the issue. The rack moves, the panel goes down two units, and another panel
and a cable come in:

```pycon
>>> # Move the rack, move a panel, add another and connect them
>>> p = p.replace(placing.place(room, "R1", ["left 36 in from west wall"]))
>>> racks = move(racks, "PP-A", 43)
>>> racks = place(racks, "R1", "patch-panel-24-1u", 41, name="PP-B")
>>> p = p.replace(connect(racks, "PP-A 1-12 > PP-B 1-12"))
>>> # What changed since C01
>>> for change in versions.diff(versions.at(p, "C01"), p):
...     print(change.message)
R1 moves 6 in east.
PP-A moves from U45 to U43 in rack R1.
PP-B (patch-panel-24-1u) is added to rack R1, U41.
Cable PP-A 1-12 > PP-B 1-12 is added.

```

`versions.at` opens a version as a package of its own, so anything that draws or checks a design
works on an old one too.

A [floor layout](../reference/spaces/floor.md) is compared the same way: racks and what is in them,
trays, outlets, devices, and the rooms and walls around them. `compare` in
[`spaces.layout_changes`](../reference/spaces/layout_changes.md) also does it for two layouts on
their own:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
>>> from ictdesign.spaces.layout_changes import compare
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The same hall twice, with other racks and a wider tray
>>> def hall(names, tray_mm):
...     cabinet = rack_type("generic-cabinet-42u-600x1070")
...     racks = [PlacedRack(Rack(cabinet, name=n), x, 1500) for n, x in names.items()]
...     tray = Pathway("Tray 1", ((900, 900), (6000, 900)), width_mm=tray_mm)
...     return Layout(Floor("Hall 1", rect(0, 0, 9000, 6000)), racks=racks, pathways=[tray])
>>> before = hall({"A1": 1200, "A2": 1800, "A3": 2400}, 300)
>>> after = hall({"A1": 1200, "A3": 3000, "A4": 3600}, 450)
>>> # What changed between the two
>>> for change in compare(before, after):
...     print(change.message)
Rack A2 is removed.
Rack A4 is added.
Rack A3 moves 600 mm east.
Pathway Tray 1: width changes from 300 mm to 450 mm.

```

## Save a round of markups

A review goes in rounds: markups are left, dealt with and closed, and the result goes out again. Each
version closes a round, as a commit in git can close issues. `round_note` writes its note from the
[markups](../reference/markups/design.md) themselves:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.markups.design import DesignMarkup, DesignMarkups
>>> # Two questions asked on the drawing
>>> ask = DesignMarkup(1, "dot", ((1000, 800),), comment="Can PP-A go lower?", by="Sam")
>>> look = DesignMarkup(2, "dot", ((2500, 800),), comment="Check the door swing", by="Sam")
>>> p = versions.save(p.replace(DesignMarkups((ask, look))), "C02", by="Sam")
>>> # Settle the first one, then say so in the next issue
>>> p = p.replace(DesignMarkups((replace(ask, status="closed"), look)))
>>> versions.round_note(p)
'Settles markup 1.'
>>> p = versions.save(p, "C03", note=versions.round_note(p), by="Sam")
>>> # The questions raised and settled in each round
>>> [(r.version, r.raised, r.settled) for r in versions.rounds(p)][-2:]
[('C02', (1, 2), ()), ('C03', (), (1,))]

```

So markup 1 was raised in C02 and settled in C03, and `versions.diff` says what else changed between
the two. A markup is settled once its author closes it, or once it is declined. `done` is what whoever
did the work says, and doesn't settle it.

## Go back

`restore` loses nothing. It saves what you have now, if no version has it yet, and then puts the
old state back as a new version. Here C03 has it all already:

```pycon
>>> # Go back to C01; the later versions are kept
>>> p = versions.restore(p, "C01", date="2026-12-15", by="Sam")
>>> [v.name for v in versions.versions(p)]
['First layout', 'C01', 'C02', 'C03', 'Restored from C01']
>>> # An empty list: nothing differs from C01
>>> versions.diff(versions.at(p, "C01"), p)
[]

```

## Check them

Each version has an `id`, a hash of its record, and names the `id` of the one before. `check` finds
a version that was changed, or a copy of a file that is missing:

```pycon
>>> versions.check(p)
[]

```

That catches damage and slips. It doesn't prove who made a version, because someone who changes one
can work out the hashes again. To compare with what you sent, note the `id` of the issue where you
sent it, or let the drawing carry it.

## Put the issue in its drawings

`versions.for_drawing(p, "C01")` gives what a drawing of an issue carries. Pass it as `design` when you
write the PDF, SVG, DXF or PNG, and the file names the issue and opens as the design it had.
[Put a design in its drawing file](smart-drawings.md#say-which-issue-it-shows) shows how.

## From the command line

`ictutils` does the same on a `*.ict` file or on the folder that `ictutils unpack` makes. It dates a
version today unless you give `--date`:

```sh
ictutils checkpoint TR-1.ict "First layout" --by Sam
ictutils issue TR-1.ict C01 --purpose "For construction" --by Sam
ictutils versions TR-1.ict
ictutils diff TR-1.ict C01
ictutils restore TR-1.ict C01
```

`diff` compares with the latest version when you name none, and two versions when you name both.

## A design written in Python

The same commands take a design you write in code. Name the Python file in place of the package:

```sh
ictutils issue library.py C01 --purpose "For construction" --by Sam
ictutils diff library.py
ictutils restore library.py C01
```

The file is run, and the layout it makes is kept in `library.ict` beside it, with `library.py` itself and the TOML,
CSV and IFC files in the folder. Call the layout `level`, `layout` or `design` if the file makes more than one. `diff`
says what changed in the design. `restore` saves what you have now as a checkpoint, then puts back the version's
files, even when the file as it stands fails.

## What it costs

A file is kept once however many versions have it, so ten versions that changed only the racks hold
the room plan once. A photo is kept once too, but each new photo stays in the file for good, since a
version is never deleted.

## With git

The folder form works in git as any folder does. Two people who each save a version on their own
branch will both have made, say, `versions/0003.ict.json`, and git will report a conflict. Keep one,
merge the design, and save it as the next version.
