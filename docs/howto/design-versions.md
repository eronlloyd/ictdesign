---
index: 187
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
>>> room = placing.from_text("""
... room TR-1, 12 ft x 10 ft
... rack R1, generic-2-post-45u, facing south
...   rear 24 in from north wall
...   left 30 in from west wall
... """)
>>> racks = add_rack(Design("TR-1"), "R1", "generic-2-post-45u")
>>> racks = place(racks, "R1", "patch-panel-24-1u", 45, name="PP-A")
>>> p = package.package("TR-1", room, racks)
>>> p = versions.save(p, "First layout", date="2026-12-01", by="Sam")

```

An **issue** is what you sent to someone, with its purpose. The purposes are those of a
[transmittal](../reference/draw/transmittal.md):

```pycon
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
>>> p = p.replace(placing.place(room, "R1", ["left 36 in from west wall"]))
>>> racks = move(racks, "PP-A", 43)
>>> racks = place(racks, "R1", "patch-panel-24-1u", 41, name="PP-B")
>>> p = p.replace(connect(racks, "PP-A 1-12 > PP-B 1-12"))
>>> for change in versions.diff(versions.at(p, "C01"), p):
...     print(change.message)
R1 moves 6 in east.
PP-A moves from U45 to U43 in rack R1.
PP-B (patch-panel-24-1u) is added to rack R1, U41.
Cable PP-A 1-12 > PP-B 1-12 is added.

```

`versions.at` opens a version as a package of its own, so anything that draws or checks a design
works on an old one too.

## Go back

`restore` loses nothing. It saves what you have now, if no version has it yet, and then puts the
old state back as a new version:

```pycon
>>> p = versions.restore(p, "C01", date="2026-12-15", by="Sam")
>>> [v.name for v in versions.versions(p)]
['First layout', 'C01', 'Before restoring C01', 'Restored from C01']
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
sent it.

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

## What it costs

A file is kept once however many versions have it, so ten versions that changed only the racks hold
the room plan once. A photo is kept once too, but each new photo stays in the file for good, since a
version is never deleted.

## With git

The folder form works in git as any folder does. Two people who each save a version on their own
branch will both have made, say, `versions/0003.ict.json`, and git will report a conflict. Keep one,
merge the design, and save it as the next version.
