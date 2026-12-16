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
>>> [p.id for p in owner.children("power")]
['owner-dc:2026/power/routes', 'owner-dc:2026/power/substations']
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
>>> documents()
['nesc', 'nfpa-70', 'tia-569', 'tia-758']
>>> print(document("tia-569").coverage())
requirements: 3 of 4 covered, 1 partial
recommendations: 1 of 1 covered
>>> [p.clause for p in covering("routing.rules:shared-with-power")]
['800.133(A)', '770.133(A)']
```

`results_from_findings(document("tia-569"), rules.check(route))` turns the findings of a
route from [`routing`](../reference/routing.md) into results for `assess`: a rule that found
a problem, or a soft rule kept only at a cost, misses its provisions.

## Put the coverage matrix on a sheet

`coverage_table` and `assessment_table` give schedules for a drawing set, filtered by kind,
authority or coverage, and `csv()` writes either as CSV for a spreadsheet:

```pycon
>>> from ictdesign.provisions import coverage_table
>>> t = coverage_table(document("nfpa-70"), kind="requirement")
>>> print("\n".join(t.csv().splitlines()[:3]))
Point,Clause,Kind,Summary,Check,Coverage,Status
working-space,110.26(A),requirement,Working space in front of electrical equipment serviced while energized,,covered,proposed
working-space/depth,110.26(A)(1),requirement,Depth by voltage to ground and condition,spaces.clearances.working_space,covered,proposed
```

`coverage_sheets(sheets, doc, "T-901")` splits a long matrix over as many sheets as it takes,
numbered on from the first, for a [drawing set](drawing-sets.md).
