---
index: 303
group: "Automation and agents"
summary: "each edition of a standard kept as its own file, a design held to the edition its owner or authority names, and a warning when a newer one is out."
---

# Pin a design to an edition of a standard

A standard's values change between editions, and a design often has to stay on an older one:
the code its authority having jurisdiction adopted, or the edition its owner's contract
names. This recipe keeps both editions of a standard as [provisions](provisions.md), pins one
design to each, and shows that a new edition or a corrected row never changes a design without
saying so. It uses [`references`](../reference/references.md),
[`provisions`](../reference/provisions.md) and [`design`](../reference/design.md).

## See which editions exist

The library lists the editions of the documents it cites in
[`references.toml`](../reference/data/references.md): facts about each document (its title,
publisher, editions and dates), and nothing it says.

```pycon
>>> from ictdesign.references import references
>>> # The editions of one standard, newest first
>>> tia = references()["tia-569"]
>>> [(e.edition, e.status, e.published) for e in tia.editions]
[('F', 'announced', ''), ('E', 'current', '2019-05-23'), ('D', 'superseded', '2015')]
>>> tia.last_checked
'2026-12-25'
```

*Current* is the publisher's newest edition. The edition that governs your design is the one
your authority or owner adopts, so check it before you pin.

## Keep one file per edition

Each edition is a provisions file of its own. `release` numbers the issues of its rows: raise
it each time you correct a row and issue the file again. Here are two editions of a standard
invented for this guide; the newer one asks for wider aisles:

```pycon
>>> from ictdesign import provisions
>>> # An invented standard, in its 2019 edition
>>> text = """
... [document]
... slug = "inv-100"
... name = "An invented standard"
... edition = "2019"
... release = 1
... source = "Written for this guide"
...
... [[provision]]
... point = "aisle-width"
... clause = "5.1"
... page = "12"
... kind = "requirement"
... summary = "Aisles wide enough to pass"
... source = "Invented 5.1"
...
... [[provision.value]]
... name = "width_mm"
... op = ">="
... value = 1300
... stated = "1.3 m"
... """
>>> # The old edition, and a new one with wider aisles
>>> old = provisions.loads(text)
>>> new = provisions.loads(
...     text.replace("2019", "2024").replace("1300", "1700").replace("1.3 m", "1.7 m")
... )
>>> old.id, new.id
('inv-100:2019', 'inv-100:2024')
```

On your machine, keep the files in a folder and read them all with
`provisions.load_all("standards")`. A licensed standard's rows can stay there: nothing below
needs them in a repository. To have fewer files, put many standards in one, which reads the same
way:

```pycon
>>> # Both editions as the text of one file, and back
>>> one_file = provisions.dumps_all([old, new])
>>> [doc.id for doc in provisions.loads_all(one_file)]
['inv-100:2019', 'inv-100:2024']
```

List the editions in a file of your own, laid out as the library's, and read it with
`references.load`:

```pycon
>>> from ictdesign import references as refs
>>> # Where to look for new editions, and how often
>>> known = refs.loads("""
... [[reference]]
... slug = "inv-100"
... title = "An invented standard"
... publisher = "Nobody"
... access = "restricted"
... review_by = "2027-06-01"
... source = "Written for this guide"
...
... [[reference.edition]]
... edition = "2024"
... status = "current"
... published = "2024-05"
... source = "Written for this guide"
...
... [[reference.edition]]
... edition = "2019"
... status = "superseded"
... source = "Written for this guide"
... """)
>>> from datetime import date
>>> # What needs a look by July 2027
>>> [r.slug for r in known.due(date(2027, 7, 1))]
['inv-100']
```

`access` says who may read the document: `open` to all, `licensed`, or `restricted` when its
terms keep it out of AI tools, so only people read it. `review_by` is when to look for a new
edition, and `due` lists the references whose day has come.

## Pin each design

`pin` takes the current edition unless you name one. When a design stays on an older edition,
say why:

```pycon
>>> from ictdesign.design import Design, add_basis
>>> # Pin each hall to the edition it is designed to
>>> mine = [old, new]
>>> hall_a = add_basis(
...     Design("Hall A"),
...     refs.pin("inv-100", "2019", reason="Named in the contract", documents=mine, editions=known),
... )
>>> hall_b = add_basis(Design("Hall B"), refs.pin("inv-100", documents=mine, editions=known))
>>> [(d.name, b.id, b.release) for d in (hall_a, hall_b) for b in d.basis]
[('Hall A', 'inv-100:2019', 1), ('Hall B', 'inv-100:2024', 1)]
```

The pin is saved with the design. For a document the library has provisions for, the slug is
enough: `add_basis(d, "tia-569")`. An agent does the same with the `add-basis` edit of
[`design_edit`](../reference/api.md).

## Check against the pinned edition

`pinned` gives the documents a design is held to, so a check reads the right limit. The same
1.5 m aisle passes in Hall A and fails in Hall B:

```pycon
>>> # Each hall is checked against its own edition
>>> for hall in (hall_a, hall_b):
...     [standard] = refs.pinned(hall.basis, mine)
...     limit = standard.limit("aisle-width", "width_mm")
...     print(hall.name, limit.value, limit.meets(1500))
Hall A 1300 True
Hall B 1700 False
```

## See when a pin needs a look

`check` finds nothing wrong with either design today: Hall A is on a superseded edition, but
its pin says why. Then someone corrects a row of the 2024 edition. Issued as release 2, it
gives a warning, and the release the design was checked against is still there to read. Changed
in place, it gives an error, since the pin's fingerprint no longer matches:

```pycon
>>> # An empty list: the pins still match
>>> refs.check(hall_a.basis, mine, known) + refs.check(hall_b.basis, mine, known)
[]
>>> # A corrected release of the same edition gives a warning
>>> fixed = provisions.dumps(new).replace("1700", "1750")
>>> release_2 = provisions.loads(fixed.replace("release = 1", "release = 2"))
>>> for p in refs.check(hall_b.basis, [*mine, release_2], known):
...     print(p.severity, "|", p.message)
warning | inv-100:2024 has a newer release, 2; the design is pinned to 1.
>>> # Changing the rows without a new release is an error
>>> for p in refs.check(hall_b.basis, [old, provisions.loads(fixed)], known):
...     print(p.severity, "|", p.message)
error | The rows of inv-100:2024 release 1 have changed since the design was pinned to them.
```

To move a design to the new rows, take its pin off with `remove_basis` and pin it again, then
run its checks. `design.check` reports the pins to the library's own documents with the rest
of a design's problems.

## Step through a new edition

When a new edition comes out, most of its clauses ask what they did before, a few change and many
get a new number. [`new_edition`](../reference/new_edition.md) starts from the rows you have. Compare each one
with the new edition, and give it a step: `copy` when it asks the same, `change` when it asks
something else, `remove` when it is gone:

```pycon
>>> from ictdesign.new_edition import Step, carry
>>> # In the next edition the aisle rule moved to 7.1, and its width changed
>>> steps = [
...     Step("aisle-width", "copy", changes={"clause": "7.1", "page": "16"}, by="R. Lee"),
...     Step(
...         "aisle-width",
...         "change",
...         name="width_mm",
...         changes={"value": 1800, "stated": "1.8 m"},
...         by="R. Lee",
...     ),
... ]
>>> draft = carry(new, "2029", steps, source="Written for this guide")
>>> print(draft)
inv-100:2029: 0 copied, 1 changed, 0 removed, 0 added, 0 left
>>> # The new rule, and who compared it with the new edition
>>> rule = draft.document["aisle-width"]
>>> rule.clause, rule.values[0].value, rule.status, rule.validated_by
('7.1', 1800, 'validated', 'R. Lee')
```

`by` is the person who compared the row with the new edition. A step without it, such as one an
agent drafted, leaves the row `proposed` for a person to check. A row with no step yet is carried
over too, and marked as not compared, so [`distill.unready`](../reference/distill.md) holds the
release back until every row has been looked at:

```pycon
>>> from ictdesign.distill import unready
>>> # Nothing compared yet
>>> for p in unready(carry(new, "2029", source="Written for this guide").document):
...     print(p.message)
inv-100:2029/aisle-width (width_mm) is not reviewed yet.
```

On a long standard, work on a sheet. `step_csv` writes a line for each row of the old edition, to
fill in a spreadsheet, and `read_steps` reads it back. Give it the steps taken so far to go on
another day:

```pycon
>>> from ictdesign.new_edition import read_steps, step_csv
>>> sheet = step_csv(new, steps)
>>> # A line for the provision and one for its value, under the column names
>>> len(sheet.splitlines()), read_steps(sheet) == steps
(3, True)
```

The old edition's file stays as it is, so designs pinned to it don't change.
