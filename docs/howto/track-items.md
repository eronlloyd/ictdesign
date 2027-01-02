---
index: 12
group: "Automation and agents"
summary: "one list of what a design still needs settled, each item linked to a rack, a sheet or a rule: raised by the checks or by you, and reported again when its subject changes."
---

# Track what a design still needs settled

A check says what is wrong today. It doesn't say who is dealing with it, what was decided last week, or
which answer no longer holds because the rack moved.
[`tracking`](../reference/tracking.md) keeps one list for all of that in the design's own file: what
the checks found, questions, decisions and punch items, each linked to what it is about.

This guide takes one telecom room from its first draft to its closed items. The people and dates are
made up.

## Start with a design

The room has two racks and a ladder rack over them:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> floor = Layout(Floor("Level 2", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> room = Space("telecommunications-room", "TR-2A", rect(0, 0, 6000, 4000))
>>> floor.spaces.append(room)
>>> for n in range(2):  # two cabinets side by side
...     rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name=f"R{n + 1}")
...     placed = floor.place(rack, x_mm=2000 + 600 * n, y_mm=1000)
>>> ladder = Pathway("LR-1", ((300, 1745), (5700, 1745)), width_mm=450, elevation_mm=2300)
>>> floor.pathways.append(ladder)

```

It is drawn on sheet T-201:

```pycon
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> plan = floor_plan(floor)
>>> part = (-300, -300, 7500, 5600)  # the part of the plan to show: x, y, width, height
>>> view = View(plan, (15, 25, 165, 130), "1:50", "Plan", crop=part)
>>> project = Project("SAMPLE room", issue="SAMPLE, not for construction")
>>> sheets = SheetSet(project, [Sheet("T-201", "Telecom room TR-2A", [view])], paper="ANSI B")

```

<!-- output: none (the sheet is shown below, with the open items on it) -->

## Turn what the checks find into items

[`validate`](validate-a-design.md) runs every check that applies, and `sync` makes an item of each
failure. `subjects` is everything that an item can be linked to:

```pycon
>>> from ictdesign.design_validation import validate
>>> from ictdesign.tracking import Tracker, subjects, sync
>>> here = subjects(floor, sheets=sheets)
>>> first = sync(Tracker(), validate(floor), here, on="2027-01-12")
>>> print(first)
raised: 1, 2, 3; open again: none; done: none
>>> print(first.tracker)
No.  Status  Owner  Due  About        Item
1    open    -      -    space:TR-2A  Each telecommunications room has a telecommunications busbar: not TR-2A.
2    open    -      -    rack:R1      Every rack has its working clearances set: not R1.
3    open    -      -    rack:R2      Every rack has its working clearances set: not R2.

```

Run it after every change. A failure that is still there isn't raised twice.

## Add your own

`add` opens an item by hand. This one is about a rack and the sheet that shows it:

```pycon
>>> from ictdesign.tracking import add, record
>>> about = [("part", "rack:R2"), ("sheet", "T-201")]
>>> items = add(
...     first.tracker, "Is there room to open the door of R2?", about, here,
...     on="2027-01-12", by="A. Sample", owner="B. Example", due="2027-01-19", kind="question",
... )  # fmt: skip
>>> items = record(items, 1, on="2027-01-12", by="A. Sample", owner="A. Sample", due="2027-01-15")
>>> [(i.number, i.title) for i in items.items if i.overdue("2027-01-16")]
[(1, 'Each telecommunications room has a telecommunications busbar: not TR-2A.')]
>>> [i.number for i in items.about("part", "rack:R2")]  # everything about one rack
[3, 4]

```

A part is named by its [key](../reference/spaces/keys.md), the same id it has in the drawings, the IFC
model and the schedules. A link to something that isn't there is refused:

```pycon
>>> items = add(items, "Move it", [("part", "rack:R9")], here, on="2027-01-12", by="A. Sample")
Traceback (most recent call last):
  ...
ictdesign.tracking.TrackingError: There is no part “rack:R9” to link to. Did you mean rack:R2 or rack:R1?

```

## Put the open items on the sheet

`schedule` is a table for a drawing sheet:

```pycon
>>> from ictdesign.tracking import schedule
>>> listed = schedule([i for i in items.items if i.open], title="Open items on January 12", item_mm=55)
>>> sheet = Sheet("T-201", "Telecom room TR-2A", [view], tables=[(listed, 190, 30)])
>>> printed = SheetSet(project, [sheet], paper="ANSI B")
>>> printed.check()
[]
>>> page = printed.pages()[-1]

```

<!-- output: page as track-items-sheet.svg -->
![Sheet T-201: the plan of the telecom room with two racks under a ladder rack, and beside it a schedule of four open items with what each is about, its owner and its due date](images/track-items-sheet.svg)

For a spreadsheet, `items.csv()` gives every item with who raised it and its last note.

## Fix the design, and close what is settled

The busbar goes in, and R1 gets its clearances:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.spaces.bonding import Bond, Busbar
>>> from ictdesign.spaces.clearances import clearance
>>> floor.bonding.append(Busbar("SBB-2A", 1600, 3700, role="SBB", space="TR-2A"))
>>> for name in ("R1", "R2"):  # bond each rack to the busbar
...     floor.bonding.append(Bond(f"RBC-{name}", "rbc", "SBB-2A", name))
>>> front_and_rear = clearance("generic-cold-aisle")
>>> floor.racks[0] = replace(floor.racks[0], clearance=front_and_rear)
>>> here = subjects(floor, sheets=sheets)
>>> second = sync(items, validate(floor), here, on="2027-01-14")
>>> print(second)
raised: 5; open again: none; done: 1, 2
>>> second.tracker[5].title
'TR-2A: bond LR-1 to SBB-2A (6 AWG min).'

```

The checks see that two failures are gone and mark their items *done*. Now that
there is a busbar, they also ask for a bond from the ladder rack to it, as item 5. A check that passes isn't a
person who agrees, so *done* waits for somebody to close it. Closing an item marks what it is about as it
is now, and can hand in a file as evidence:

```pycon
>>> from ictdesign.tracking import file_link
>>> memo = file_link("door-memo.pdf", b"SAMPLE memo: the door opens in 600 mm")
>>> items = record(
...     second.tracker, 4, here, on="2027-01-14", by="B. Example", status="closed",
...     note="It opens in 600 mm.", evidence=[memo],
... )  # fmt: skip
>>> for n in second.done:
...     items = record(items, n, here, on="2027-01-14", by="A. Sample", status="closed")
>>> [(i.number, i.status) for i in items.items]
[(1, 'closed'), (2, 'closed'), (3, 'open'), (4, 'closed'), (5, 'open')]

```

To accept a failure and leave the design as it is, *decline* its item with a note that says why. It
isn't opened again while the check still fails. An item that you close while its check still fails is opened
again by the next `sync`.

## See what no longer holds

Later, R2 moves 300 mm to the east (the sheet isn't drawn again here, or it would be reported too). The question about its door was answered for the old place, and
`check` says so:

```pycon
>>> from ictdesign.tracking import check
>>> floor.racks[1] = replace(floor.racks[1], x_mm=2900)
>>> later = subjects(floor, sheets=sheets)
>>> for problem in check(items, later):
...     print(problem.message)
Item 4 was closed on 2027-01-14, and rack:R2 has changed since.

```

The item stays closed until a person decides. Here the door needs another look, so it is opened again,
and its history has every step:

```pycon
>>> items = record(items, 4, on="2027-01-20", by="A. Sample", status="open", note="R2 moved 300 mm.")
>>> for e in items[4].log:
...     print(e.on, e.by, e.status)
2027-01-12 A. Sample open
2027-01-14 B. Example closed
2027-01-20 A. Sample open

```

Nothing is ever taken out of the history: an item's status, owner and due date are the last ones it
gives.

## Keep it with the design

The list is saved in the design's `.ict` file, beside the layout. Deleting it changes nothing in the
design:

```pycon
>>> from ictdesign import package
>>> package.save(package.package("Level 2", floor, items), "level-2.ict")
>>> package.load("level-2.ict").only("tracker") == items
True

```

The [ictdesign format](../standards/format.md#56-things-to-settle-tracker) says how it is written, for
programs in other languages.

## What to know before you rely on it

- People are names as typed. Who somebody is, and what they may close, is for the app around the
  library to check.
- Any change to a part is reported, even a move of 1 mm.
- A part that gets another name is another part. Link its items to the new one with
  `record(..., about=...)`.
- A sheet is watched by its title, its notes and its views. What its tables say isn't.
- A rule that `validate` can't answer (*not known*) doesn't raise an item. It stays in the report.
- Validate the same thing each time, the whole file or one layout of it: a failure is known by where it
  was found.
