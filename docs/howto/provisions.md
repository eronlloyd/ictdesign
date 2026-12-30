---
index: 301
group: "Automation and agents"
summary: "requirements and recommendations as provisions, a clause broken out into points, a design assessed with its deviations, and the coverage matrix on a sheet."
---

# Check a design against codes and standards

Codes say what a design must do; standards also say what it should do, and a single clause
often holds several separate points. This recipe writes those points down once, as
*provisions*, and checks a design against them: which requirements and recommendations it
meets, which it misses, and which it sets aside on purpose. It uses
[`provisions`](../reference/provisions.md); the design is discussed in
[#639](https://github.com/eronlloyd/ictdesign/issues/639).

A provision never holds a standard's text. Each one cites its document and clause and says in
a few words of your own what it asks.

## Write a design standard as provisions

A provisions file is TOML: a `[document]` table and one `[[provision]]` row per point. A
point's path breaks a clause out into sub-points (`power/routes` sits under `power`), and
`kind` says how strongly each one binds: a `requirement` (*shall*), a `recommendation`
(*should*), a `permission` (*may*) or `information`. Here is a client's design standard, with
one requirement that applies only at the higher availability classes:

```pycon
>>> from ictdesign.provisions import Deviation, assess, check, loads
>>> # An owner's own standard, as rules
>>> owner = loads("""
... [document]
... slug = "owner-dc"
... name = "Owner data center design standard"
... edition = "2026"
... authority = "owner"
... source = "The owner's design standard, issued for the project"
...
... [[provision]]
... point = "power"
... clause = "4"
... kind = "requirement"
... summary = "Utility service"
... source = "Owner standard, section 4"
...
... [[provision]]
... point = "power/routes"
... clause = "4.1"
... kind = "requirement"
... summary = "Two utility feeds on separate routes"
... applies_when = "availability_class >= 3"
... check = "manual"
... coverage = "covered"
... source = "Owner standard, section 4.1"
...
... [[provision]]
... point = "power/substations"
... clause = "4.2"
... kind = "recommendation"
... summary = "Feeds from separate substations"
... source = "Owner standard, section 4.2"
...
... [[provision]]
... point = "cooling"
... clause = "5"
... kind = "requirement"
... summary = "Cooling units: one of these arrangements"
... combine = "any"
... source = "Owner standard, section 5"
...
... [[provision]]
... point = "cooling/n-plus-1"
... clause = "5.1"
... kind = "requirement"
... summary = "N+1 units in each room"
... source = "Owner standard, section 5.1"
...
... [[provision]]
... point = "cooling/two-plants"
... clause = "5.2"
... kind = "requirement"
... summary = "Two cooling plants, each sized for the load"
... source = "Owner standard, section 5.2"
... """)
>>> # The points under one heading
>>> [p.id for p in owner.children("power")]
['owner-dc:2026/power/routes', 'owner-dc:2026/power/substations']
>>> # An empty list: the document is sound
>>> check(owner)
[]
```

`combine = "any"` says the cooling clause is met by either arrangement; `"all"` (the
default) needs every sub-point and `"n_of"` with `n` a number of them. `check` reports what a
reviewer should look at in the file: a parent with too few children for its `n`, a point
marked covered with no check named, a check the library doesn't have. `load(path)` reads the
same file from disk.

## Assess a design

Give `assess` what you know of the design: whether it meets each point (`True`, `False`, or
`None` when not yet known), what the design is (for `applies_when`), and the points set
aside on purpose, each with its reason and who accepted it. Every parent then takes its
outcome from its children:

```pycon
>>> # Say which points the design meets
>>> a = assess(
...     owner,
...     {
...         "power/routes": True,
...         "power/substations": False,
...         "cooling/n-plus-1": True,
...         "cooling/two-plants": False,
...     },
...     context={"availability_class": 3},
...     deviations=[Deviation("power/substations", "one substation serves the site", "Owner")],
... )
>>> # How each part came out
>>> a.outcome("power"), a.outcome("cooling")
('deviation', 'met')
>>> print(a)
requirements: 2 of 2 met
recommendations: 0 of 1 met, 1 deviation recorded
```

The cooling clause is met through its first arrangement, and it counts as one point: an
arrangement not taken is not a miss. At availability class 2 the routes requirement would not apply at all
(`not-applicable`). `a.problems()` gives what the design misses: an error for a requirement,
a warning for a recommendation, and a `variance` warning for any requirement set aside,
since the authority having jurisdiction or the owner has to approve it.

## Use the library's own documents

The library keeps the provisions it checks in `data/provisions/`, one file per document and
edition, each row `proposed` until reviewed. `covering` finds the provisions a library check
tests, and a routed design's rule findings become results directly:

```pycon
>>> from ictdesign.provisions import covering, document, documents, results_from_findings
>>> # The standards the library knows
>>> documents()
['nesc', 'nfpa-70', 'osha-1910-303', 'tia-569', 'tia-758']
>>> # How much of one of them it can check
>>> print(document("tia-569").coverage())
requirements: 3 of 4 covered, 1 partial
recommendations: 1 of 1 covered
>>> # Which clauses one check is for
>>> [p.clause for p in covering("routing.rules:shared-with-power")]
['800.133(A)', '770.133(A)']
```

`results_from_findings(document("tia-569"), rules.check(route))` turns the findings of a
route from [`routing`](../reference/routing.md) into results for `assess`: a rule that found
a problem, or a soft rule kept only at a cost, misses its provisions.

## Audit a design for completeness

A *checklist* is a provisions document whose rows say what a design should hold rather than
how well it does it: a busbar in every telecommunications room, a legend on every sheet. Each
row's `check` is a test, such as `audit: count busbar per telecommunications-room >= 1` or
`audit: every sheet has legend`, and [`audit`](../reference/audit.md) runs them on a *scene*,
the things a design holds, read from a floor layout, a [drawing set](drawing-sets.md) or a
PDF's part map. Nobody has to look through the sheets to find what is missing (the
`osp-ductbank` checklist, an example owner's duct bank requirements, holds `ductbank:` tests
instead, which [reviewing a civil sheet](civil-underlay.md) runs):

```pycon
>>> from ictdesign.audit import audit, checklist, checklists, scene_from_layout
>>> from ictdesign.spaces.bonding import Busbar
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Lists to check a design against
>>> checklists()
['construction-set', 'osp-ductbank', 'telecom-room']
>>> # A floor with two telecom rooms, one not finished
>>> lay = Layout(Floor("L1", rect(0, 0, 20000, 10000)))
>>> lay.spaces += [
...     Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000)),
...     Space("telecommunications-room", "TR-2", rect(10000, 0, 4000, 3000)),
... ]
>>> _ = lay.place(Rack(rack_type("generic-4-post-42u"), name="A1"), 1000, 1000)
>>> _ = lay.place(Rack(rack_type("generic-4-post-42u"), name="B1"), 11000, 1000)
>>> lay.pathways.append(Pathway("Runway", ((500, 500), (3500, 500))))
>>> lay.bonding.append(Busbar("SBB-1", 3800, 200, role="SBB"))
>>> # What is there, and what isn't
>>> a = audit(scene_from_layout(lay), checklist("telecom-room"))
>>> print(a)
Telecom room completeness: 25% complete
requirements: 1 of 2 met, 1 missed
recommendations: 0 of 2 met, 2 missed
missing: Each telecommunications room has a telecommunications busbar (TR-2)
missing: Each telecommunications room has a ladder rack, tray or other pathway (TR-2)
missing: Every rack has its working clearances set (A1, B1)
```

The plan has no entrance room, so the entrance-room rows don't apply and aren't counted. A
scene says which kinds of thing it can see: a part map knows which parts are on a sheet but
not which room each stands in, so a per-room test on it is `unknown`, never passed.

Something left out on purpose is a `Deviation`, as in any assessment, and `missing()` lists
what is still missing, requirements first:

```pycon
>>> from ictdesign.provisions import Deviation
>>> # Say why one point is met another way
>>> why = Deviation("tr/pathway", "TR-2 is fed through the floor from the room below")
>>> a = audit(scene_from_layout(lay), checklist("telecom-room"), deviations=[why])
>>> # What is still missing, and where
>>> [(r.provision.point, r.where) for r in a.missing()]
[('tr/busbar', ('TR-2',)), ('racks', ('A1', 'B1'))]
```

To run a checklist with every other check of a design, [validate the design](validate-a-design.md)
with one command.

`scene_from_sheet_set(ss)` audits a set against `checklist("construction-set")`: a cover and
an index, a number, date, drawn and checked on the title block, a scale and notes on each
sheet, and a legend and north arrow on each plan. A checklist of your own, an owner's or your
firm's, is a provisions file like any other: write the rows as above and load it with
`load`. `a.table_rows()` and `a.csv()` give the same schedule as `assessment_table`.

## Put the coverage matrix on a sheet

`coverage_table` and `assessment_table` give schedules for a drawing set, filtered by kind,
authority or coverage, and `csv()` writes either as CSV for a spreadsheet:

```pycon
>>> from ictdesign.provisions import coverage_table
>>> # Each clause and the check that covers it
>>> t = coverage_table(document("nfpa-70"), kind="requirement")
>>> print("\n".join(t.csv().splitlines()[:3]))
Point,Clause,Kind,Summary,Check,Coverage,Status
working-space,110.26(A),requirement,Working space in front of electrical equipment serviced while energized,,covered,proposed
working-space/depth,110.26(A)(1),requirement,Depth by voltage to ground and condition,spaces.clearances.working_space,covered,proposed
```

`coverage_sheets(sheets, doc, "T-901")` splits a long matrix over as many sheets as it takes,
numbered on from the first, for a [drawing set](drawing-sets.md).

To write a code's or standard's numbers into provisions as value rows, checked against the
text and reviewed value by value, see
[Distill a standard's section into provisions](distill.md). When a new edition comes out, keep
the designs already under way on theirs:
[Pin a design to an edition of a standard](editions.md).
