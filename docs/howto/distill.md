---
index: 302
group: "Automation and agents"
summary: "one section of a code or standard turned into provisions with value rows, checked against its text by machine and reviewed value by value."
---

# Distill a standard's section into provisions

A design check needs a code's numbers, not only its meaning: 0.9 m of working space, when
the voltage to ground is at most 150 V. This recipe turns one section of a code or standard
into [provisions](provisions.md) that carry those numbers as value rows, checks the draft
against the section's text by machine, and has a person review every value. It uses
[`provisions`](../reference/provisions.md) and [`distill`](../reference/distill.md); the
design is discussed in [#744](https://github.com/eronlloyd/ictdesign/issues/744).

Keep the section's text on your own machine. It never goes into git, an issue or a
pull request, and a paid standard least of all. The rows hold a summary in your own words,
the clause cited and the numbers with their units: never the document's sentences or its
tables.

## 1. Read the section's text

`read_source` splits the text at each line that starts with a clause designation
(`4.2.1`, `1910.303(g)(1)(i)`, `Table 4-1`), after any Markdown heading or emphasis marks, so
notes kept in Markdown read as they are. Here is a short section written for this guide:

```pycon
>>> from ictdesign.distill import read_source
>>> # Read a document into its clauses
>>> src = read_source("""
... ## 4.2 Aisles
... 4.2.1 An aisle shall be at least 1.2 m (4 ft) wide, or 1.5 m (5 ft) over a raised floor.
... 4.2.2 A row should not exceed 14 m (46 ft) between exits.
... 4.2.3 Rooms taller than 4.5 m (15 ft) need room for a lift.
... """)
>>> src.clauses()
['4.2', '4.2.1', '4.2.2', '4.2.3']

```

On your machine, read the file instead: `read_source(Path("section.md").read_text())`.

When the text gives a number twice (a table continued on the next page, or a number the
document uses again), the second is kept apart as `4.2.1#2`. Cite the one a row means:
`verify` asks when a row cites a repeated number without saying which, and `4.2.1#1` says the
first on purpose. `page` on a provision or a value records where it is printed, for the person
who reviews it.

## 2. Draft the rows

Write one `[[provision]]` per discrete point and one `[[provision.value]]` per number it
fixes. Each value names its quantity with the unit last (`width_mm`), says how a design must
compare with it (`op`), gives the number in that unit, and writes it as the document does in
`stated`, so a reviewer can find it. `when` says which row applies; a number that only says
when the provision applies is a `threshold`. Every row starts `proposed`, and
`extracted_by` says who drafted it: a person's name, or `agent` for a draft an agent wrote.

```pycon
>>> from ictdesign.provisions import loads
>>> # The values an agent took from it, each with its clause
>>> draft = loads("""
... format = "ictdesign.provisions"
... schema = 1
...
... [document]
... slug = "sample"
... name = "A sample standard"
... edition = "1"
... source = "Written for this guide"
...
... [[provision]]
... point = "aisle-width"
... clause = "4.2.1"
... kind = "requirement"
... summary = "Aisles wide enough, wider over a raised floor"
... extracted_by = "agent"
... source = "Sample 4.2.1"
...
... [[provision.value]]
... name = "width_mm"
... op = ">="
... value = 1200
... when = "not raised_floor"
... stated = "1.2 m (4 ft)"
...
... [[provision.value]]
... name = "width_mm"
... op = ">="
... value = 1500
... when = "raised_floor"
... stated = "1.5 m (5 ft)"
...
... [[provision]]
... point = "row-length"
... clause = "4.2.2"
... kind = "recommendation"
... summary = "Rows short enough to leave quickly"
... extracted_by = "agent"
... source = "Sample 4.2.2"
...
... [[provision.value]]
... name = "row_length_mm"
... op = ">="
... value = 1400
... stated = "14 m (46 ft)"
... """)
>>> # Ask for the limit that applies over a raised floor
>>> draft.limit("aisle-width", "width_mm", {"raised_floor": True}).value
1500

```

`limit` gives the one row that applies to a subject, so a drawing test reads its limit
from the provision it reports against.

## 3. Check the draft by machine

`verify` compares the draft with the text: a clause the text doesn't have, a stated value
its clause doesn't hold, a value that doesn't convert from what is stated, two units that
disagree, a summary that repeats a run of the text's words, words around a value that point
the other way from its `op`, verbs that don't fit the `kind`, and numbers in a cited clause
that no row states. The draft above has two mistakes and leaves a number out:

```pycon
>>> from ictdesign.distill import verify
>>> # Compare each value with the words it came from
>>> for p in verify(draft, src):
...     print(p.kind, "|", p.message)
op | sample:1/row-length row_length_mm: the text near “14 m (46 ft)” reads as a maximum, but the op is >=.
conversion | sample:1/row-length row_length_mm: “14 m (46 ft)” is 14000 mm, but the value is 1400.

```

Fix the draft and run `verify` again until it reports only what a person should decide.

`verify` reads only the clauses a row cites, so it said nothing of 4.2.3 and its 4.5 m. `uncited`
lists the clauses that no row cites, with the word in each that gives an order, such as *shall*:

```pycon
>>> from ictdesign.distill import uncited
>>> # The clauses the draft passed over
>>> uncited(draft, src)
{'4.2.3': ''}

```

An empty word means the clause has none of them, not that it asks for nothing: 4.2.3 asks for room
for a lift. Give each clause a row, and mark one that is no rule as
[`not-a-rule`](#6-say-what-was-not-checked).

## 4. Review every value

A machine check catches wrong numbers, units, clauses and quotes. It can't tell whether a
row's condition picks the right cases or whether a clause was read the right way, so a
person checks every value against the document. `review_csv` gives the sheet, one line per
value; fill `verdict` with `ok`, `wrong` (with the kind of error in `error` and the right
value in `correct_value`) or `missing` (a value the draft left out), then write it back:

```pycon
>>> from ictdesign.distill import apply_review, review_csv
>>> # A sheet for a person to review
>>> sheet = review_csv(draft)
>>> print(sheet, end="")
id,name,op,value,when,clause,page,stated,extracted_by,verdict,error,correct_value,note
sample:1/aisle-width,width_mm,>=,1200,not raised_floor,4.2.1,,1.2 m (4 ft),agent,,,,
sample:1/aisle-width,width_mm,>=,1500,raised_floor,4.2.1,,1.5 m (5 ft),agent,,,,
sample:1/row-length,row_length_mm,>=,1400,,4.2.2,,14 m (46 ft),agent,,,,
>>> # Fill it in as the reviewer would
>>> lines = sheet.splitlines()
>>> filled = "\n".join(
...     [
...         lines[0],
...         lines[1].replace(",agent,,", ",agent,ok,"),
...         lines[2].replace(",agent,,", ",agent,ok,"),
...         lines[3].replace(",agent,,,,", ",agent,wrong,value,14000,op is <="),
...     ]
... )
>>> # Bring the verdicts back in
>>> review = apply_review(draft, filled, reviewer="A. Reviewer")
>>> print(review)
3 values reviewed: 2 right, 1 wrong (value 1), 0 missing; error rate 33%
>>> # The wrong value is now corrected and signed
>>> v = review.document["row-length"].values[0]
>>> v.value, v.status, v.validated_by, v.note
(14000.0, 'validated', 'A. Reviewer', 'op is <=')

```

A corrected value is validated, since the reviewer checked it; fix its `op` by hand and
save the document with `provisions.dumps`. The error rate counts wrong and missing values
over all the values there should have been, so you can compare ways of drafting: a person,
an agent, or an agent followed by `verify`.

### When the text has to stay with you

Some standards' terms keep their text out of other tools. Read your own copy and draft the rows
yourself: `verify` with no text still checks each number against what you wrote in `stated`,
its unit and its second unit, and `stated_value` works the number out for you.

```pycon
>>> from ictdesign.distill import stated_value
>>> # Read the length in a phrase, in millimeters
>>> stated_value("width_mm", "1.5 m (5 ft)")
1500
>>> [p.kind for p in verify(draft)]
['conversion']

```

`unready` lists what is left before the rows can be issued, and `release` numbers them once
every provision and value is validated. A design is then
[pinned](editions.md) to that release.

## 5. Try each rule

A number can be right and the rule still wrong: the comparison reversed, a condition on the wrong
row, an exception forgotten. So write a few made-up designs for each rule, with the outcome *you*
expect from reading the document: one that meets it, one that misses it, one exactly at the limit,
and one it doesn't apply to, when it has a condition. Each is a `[[provision.case]]` row (`Case`). `try_cases` works out
every case and compares:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.distill import try_cases, untried
>>> from ictdesign.provisions import Case
>>> # Two designs for the aisle rule, and what each should come to
>>> cases = (
...     Case({"raised_floor": False, "width_mm": 1200}, "met", "slab, at the limit"),
...     Case({"raised_floor": True, "width_mm": 1200}, "missed", "raised floor, too narrow"),
... )
>>> aisle = replace(review.document["aisle-width"], cases=cases)
>>> rows = tuple(aisle if p.point == aisle.point else p for p in review.document)
>>> tried = replace(review.document, provisions=rows)
>>> for t in try_cases(tried):
...     print(t.ok, "|", t.label, "|", t.says)
True | case “slab, at the limit” | met: width_mm is 1200, and must be at least 1200.
True | case “raised floor, too narrow” | missed: width_mm is 1200, and must be at least 1500.
>>> # The kinds of case each rule still lacks
>>> untried(tried)
{'row-length': ('met', 'missed', 'at the limit')}

```

`judge` works out one design without a case. A field it needs and isn't given makes the outcome
`unknown`, never `met`:

```pycon
>>> from ictdesign.provisions import judge
>>> # Nobody said whether the floor is raised
>>> j = judge(tried, "aisle-width", {"width_mm": 1600})
>>> j.outcome, j.why
('unknown', 'raised_floor is not given')

```

When a clause has an exception, write it in your own words in `exceptions` and as a condition in
`except_when`; a design it holds for is `not-applicable`. A case that comes out otherwise than
expected holds a release back (`unready`).

## 6. Say what was not checked

A check knows only the rules it was given, so its report has to say what it left out. Give each
clause a `clause_type`, and keep the ones you won't automate as rows too: `checkable`, `needs-data`
(a calculation or a field the design lacks), `judgment`, `outside-design` (installation, testing,
paperwork) or `not-a-rule`. `unchecked` then lists every row that no check decides, with the reason:

```pycon
>>> from ictdesign.distill import UNCHECKED, unchecked
>>> # What a clean result would not tell you
>>> for u in unchecked(tried):
...     print(u.point, "|", UNCHECKED[u.group], "|", u.why)
aisle-width | No check in the library tests it on a design | Compare it by hand.
row-length | No check in the library tests it on a design | Compare it by hand.
aisle-width | Not yet compared with the document by a person | Its clause, meaning and numbers are a draft.
row-length | Not yet compared with the document by a person | Its clause, meaning and numbers are a draft.

```

The review marked each value, and the provisions themselves are still `proposed`: a person also
confirms each clause and summary. `unchecked_csv` writes the same report for a spreadsheet. It can't
list a clause that no row cites, so compare the clause numbers with the document's own contents.

## 7. Keep it and use it

Save the reviewed document as a provisions file. A project's own goes beside the design;
the library's are in `data/provisions/`. Each edition is a document of its own, so the next
edition never overwrites this one, and `release` numbers each issue of its rows: see
[Pin a design to an edition of a standard](editions.md). When that edition comes out,
[step through it](editions.md#step-through-a-new-edition) from these rows. The record also travels as JSON with the ictdesign
format's header:

```pycon
>>> from ictdesign.provisions import document
>>> # A document that comes with the library
>>> osha = document("osha-1910-303")
>>> data = osha.to_dict()
>>> data["format"], data["schema"]
('ictdesign.provisions', 1)
>>> # Say what the room is like, and ask how deep the space must be
>>> ctx = {"voltage_to_ground_v": 277, "condition": "C", "built": "2020-06-01"}
>>> depth = osha.limit("working-space/depth", "depth_mm", ctx)
>>> depth.value, depth.stated, depth.status
(1200, '1.2 m (4.0 ft)', 'proposed')
>>> # Is 1100 mm enough?
>>> depth.meets(1100, ctx)
False

```

## What the sample showed

The library's `osha-1910-303` file is this process's public sample: 29 CFR 1910.303(g),
OSHA's working space rule for electric equipment at 600 V or less, a public-domain federal
regulation that parallels NEC 110.26. An agent drafted 22 provisions with 21 values.

- `verify` found one summary that repeated eight words of its paragraph, now reworded. It
  also found that the regulation's own metric and imperial values disagree in two table cells
  (1.0 m against 3.5 ft, and 0.7 m against 2.5 ft): which governs is for a person to decide.
- A text copy of the table, as a web page's text gives it, joins the footnote mark to the
  number (0.9 m reads as 10.9), and an automatic summary of the page repeated that error. The
  footnote check is there for it.
- A second, careful read against the text (by the agent; a person's review is still to come)
  found two values wrong (a missing condition on the rear working space and
  a voltage named for the wrong quantity) and one left out (the 600 V scope), none of which a
  machine check could see: 3 errors in 21 values.
- Errors seeded into the draft, one at a time, were caught as follows:

| Seeded error | Caught by `verify` |
| --- | --- |
| A typo in a value | 18 of 18 |
| The value and its stated form both wrong | 18 of 18 |
| A value in the other unit | 14 of 14 |
| A wrong clause | 21 of 21 |
| A footnote mark glued to a number | 5 of 5 |
| A summary that quotes the text | 22 of 22 |
| The kind flipped (requirement to recommendation) | 17 of 22 |
| The comparison flipped | 14 of 21 |
| A value row left out | 11 of 21 |
| A condition swapped between rows | 0 of 5 |

So the machine checks catch errors of fact (numbers, units, clauses, quoting) and miss errors
of meaning: which row applies when, what a list's minimum is, what was left out. Those are
what the reviewer's time goes to.
