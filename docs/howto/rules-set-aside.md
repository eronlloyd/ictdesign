---
index: 411
group: "Spaces and data halls"
summary: "keep a placement that breaks a rule, say why, record who approved a code requirement, and list it all on a sheet."
---

# Keep a placement that breaks a rule

A real room sometimes leaves no place that meets every rule. [`spaces.placing`](../reference/spaces/placing.md)
warns about a placement and doesn't refuse it, so the choice stays yours. This recipe records why you made it,
and lists it where a reviewer will look.

## Place it and see what is wrong

This room has two racks and an electrical panel. A third rack goes in front of the panel, because the conduits
come up there:

```pycon
>>> from ictdesign.spaces import placing
>>> room = placing.from_text("""
... room TR-1, 12 ft x 10 ft
... rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
...   rear 36 in from north wall
...   left 24 in from west wall
... rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
...   left 6 in from R1 right
...   front aligned with R1 front
... panel LP-1, 20 in x 6 in, facing west, clearance nec-110-26-150v
...   rear 0 in from east wall
...   center 36 in from north wall
... """)
>>> # Each line after the first says where the rack stands
>>> tight = placing.add(
...     room,
...     "rack R3, generic-2-post-45u, facing south",
...     ["right 30 in from LP-1 front", "front aligned with R1 front"],
... )
>>> for problem in placing.check(tight):
...     print(problem)
error (clearance): LP-1 has 30 in clear at its front, up to R3: 5 7/16 in short of the 35 7/16 in NEC working space.

```

`check` calls it an error because the [NEC working space](../reference/spaces/clearances.md) is a code
requirement. A clearance you chose yourself is a warning.

## Say why

End a statement with `because` and the reason. It stays with the design, in its text and on its drawing:

```pycon
>>> kept = placing.place(
...     tight, "R3", ["right 30 in from LP-1 front, because the conduits come up there"]
... )
>>> kept = placing.place(
...     kept, "R1", ["rear 20 in from north wall, because the lift needs room in front"]
... )
>>> for one in placing.set_aside(kept):
...     print(one)
LP-1 has 30 in clear at its front, up to R3: 5 7/16 in short of the 35 7/16 in NEC working space. Kept because the conduits come up there; not approved yet.
R1 has 20 in clear at its rear, up to the north wall: 4 in short of the 24 in clearance. Kept because the lift needs room in front.
R2 has 20 in clear at its rear, up to the north wall: 4 in short of the 24 in clearance. Kept because the lift needs room in front.

```

[`set_aside`](../reference/spaces/placing.md) gives each rule with its reason. R2 is in the list with no reason
of its own: it stands in line with R1, so R1's reason is why it is there. A problem with no reason isn't in the
list. It is still to be solved, and `check` has it.

## Record who approved it

A reason is enough for a recommendation. Only the authority having jurisdiction can approve less than a code
requires, so LP-1 reads *not approved yet*. When the approval comes, `approve` puts it with the reason:

```pycon
>>> # The item is the one the rule is about, as the list names it
>>> kept = placing.approve(kept, "LP-1", "J. Ruiz, county inspector")
>>> print(kept.item("R3").at[0].reason)
the conduits come up there, approved by J. Ruiz, county inspector
>>> placing.set_aside(kept)[0].needs_approval
False

```

The library keeps what you write and can't tell whether it is so. It checks the rule again each time, so the
list always shows the space there is now. If something moved since the approval, ask again.

## Put the list in the drawing set

`set_aside_table` is a table for a sheet, beside the room itself:

```python
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.spaces import placing

room = placing.from_text("""
room TR-1, 12 ft x 10 ft
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  rear 20 in from north wall, because the lift needs room in front
  left 24 in from west wall
rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 6 in from R1 right
  front aligned with R1 front
panel LP-1, 20 in x 6 in, facing west, clearance nec-110-26-150v
  rear 0 in from east wall
  center 36 in from north wall
rack R3, generic-2-post-45u, facing south
  right 30 in from LP-1 front, because the conduits come up there
  front aligned with R1 front
""")
sheet = Sheet(
    "T-401",
    "Telecom room",
    [
        View(
            placing.drawing(room),
            (25, 15, 290, 195),
            '1/2" = 1\'-0"',
            "Room TR-1",
            "1",
            min_text_mm=1.8,
        )
    ],
    tables=[(placing.set_aside_table(room), 30, 218)],
)
sheets = SheetSet(
    Project("Example office", issue="For review"), [sheet], "ANSI B", cover=False, index_number=""
)
page = sheets.pages()[0]
print([p.message for p in sheets.check()])
```

<!-- output: page as rules-set-aside.svg -->
![Sheet T-401 for review: a telecom room whose third rack stands in the working space of an electrical panel, over a table of the three rules set aside with the reason for each and a panel clearance marked not approved yet](images/rules-set-aside.svg)

The approval that is missing says so in its row. A set with *Not approved yet* on it isn't ready to issue for
construction.
