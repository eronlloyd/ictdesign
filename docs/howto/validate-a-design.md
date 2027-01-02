---
index: 11
group: "Automation and agents"
summary: "one command that runs every check and checklist on a design, adds an owner's own rules, says what it couldn't tell, and stops a pipeline on an error."
---

# Validate a whole design with one command

The library has dozens of checks, and an owner has rules of their own. `ictutils validate` runs all
that apply to a design and gives one report: what failed, what passed, and what the design doesn't
say enough to answer. From Python, [`design_validation`](../reference/design_validation.md) does the same.

A design that passes met the rules that ran. It isn't proof that the design is right.

## A design to validate

This floor has a telecom room with a rack, and a tray that leaves it. It is saved in one `*.ict`
file:

```pycon
>>> from ictdesign import package
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A floor with one telecom room in its corner
>>> floor = Layout(Floor("Level 1", rect(0, 0, 20000, 10000)))
>>> room = Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000))
>>> floor.spaces.append(room)
>>> # A rack in the room, and a tray from the room to the floor
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A1")
>>> placed = floor.place(rack, x_mm=1000, y_mm=1000)
>>> floor.pathways.append(Pathway("T-1", ((500, 1500), (15000, 1500)), elevation_mm=2300))
>>> # Save it
>>> package.save(package.package("Level 1", floor), "level-1.ict")

```

## Validate it

```console
$ ictutils validate level-1.ict
Level 1: 1 error, 2 warnings, 0 not known, 11 passed, 2 not run

Errors:
  telecom-room:2026/tr/busbar: Each telecommunications room has a telecommunications busbar: not TR-1.

Warnings:
  waterfalls: waterfall:A1:T-1: the waterfall's lip is 320 mm behind the front of A1: move the tray 320 mm forward, so the waterfall's lip meets the cabinet face.
  telecom-room:2026/racks: Every rack has its working clearances set: not A1.

Not run:
  trapezes: It needs the weight of the cables on each pathway: call ictdesign.pathways.trapezes.check_trapezes.
  deliveries: It needs the loads to bring in and the doors they come through: call ictdesign.planning.floor.equipment.check_equipment.
$ echo $?
1
```

The exit code is 1 when there is an error, so a script or a CI job stops there. Warnings don't stop it.

The missing busbar shows why checks and checklists run together. The library's bonding check had
nothing to look at, so it could find nothing wrong. The `telecom-room`
[checklist](provisions.md#audit-a-design-for-completeness) says what a telecom room should hold.

*Not run* lists the checks that need something a floor layout doesn't hold, such as the weight of
the cables, and the function to call with it.

## Add your own rules

An owner's design standard is a [provisions](provisions.md) file: a row for each rule, with where it
comes from. A `requirement` that isn't met is an error, and a `recommendation` is a warning:

```pycon
>>> from pathlib import Path
>>> # Two rules a test can answer, and one that a person has to
>>> rules = """
... format = "ictdesign.provisions"
... schema = 1
...
... [document]
... slug = "owner"
... name = "Owner's design standard"
... edition = "2026"
... authority = "owner"
... source = "Owner's design standard"
...
... [[provision]]
... point = "two-racks"
... kind = "recommendation"
... summary = "Each telecom room has two racks"
... check = "audit: count rack per telecommunications-room >= 2"
... source = "Section 3"
...
... [[provision]]
... point = "named-racks"
... kind = "requirement"
... summary = "Every rack has a name"
... check = "audit: every rack has name"
... source = "Section 3"
...
... [[provision]]
... point = "quiet-room"
... kind = "requirement"
... summary = "No water pipes cross the telecom room"
... check = "manual"
... source = "Section 4"
... """
>>> length = Path("owner.toml").write_text(rules)

```

```console
$ ictutils validate level-1.ict --rules owner.toml
Level 1: 1 error, 3 warnings, 1 not known, 12 passed, 2 not run

Errors:
  telecom-room:2026/tr/busbar: Each telecommunications room has a telecommunications busbar: not TR-1.

Warnings:
  waterfalls: waterfall:A1:T-1: the waterfall's lip is 320 mm behind the front of A1: move the tray 320 mm forward, so the waterfall's lip meets the cabinet face.
  telecom-room:2026/racks: Every rack has its working clearances set: not A1.
  owner:2026/two-racks: Each telecom room has two racks: not TR-1.

Not known:
  owner:2026/quiet-room: No water pipes cross the telecom room: no test here answers it.

Not run:
  trapezes: It needs the weight of the cables on each pathway: call ictdesign.pathways.trapezes.check_trapezes.
  deliveries: It needs the loads to bring in and the doors they come through: call ictdesign.planning.floor.equipment.check_equipment.
```

A test counts things (`audit: count rack per telecommunications-room >= 2`) or asks whether each has
something (`audit: every rack has name`). No test answers the third rule, so it is *not known*.
That never counts as passed: it is in the first line of the report, and `--strict` makes it stop a
pipeline as an error does.

`--rules` can be given more than once.

## Use the results in a pipeline

`--json` gives every result with its rule, its outcome and what it is about, and `--csv` writes a row for
each to open in a spreadsheet:

```console
$ ictutils validate level-1.ict --rules owner.toml --csv results.csv --json > results.json
```

In GitHub Actions, one step checks each design in the repository:

```yaml
- run: pip install ictdesign
- run: |
    for f in designs/*.ict; do ictutils validate "$f" --rules owner.toml || exit 1; done
```

[Checking designs in a pipeline](command-line.md) has the rest of the commands.

To keep what it found as a list with owners and due dates, and to see what was settled, go on to
[tracking what a design still needs settled](track-items.md).
