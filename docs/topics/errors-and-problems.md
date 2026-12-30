# Errors and problems

A function answers in one of three ways, and you can tell which before you call it:

| You give it | It answers with | You read it with |
| --- | --- | --- |
| Input it can't use | an `ICTDesignError` | `except ICTDesignError` |
| A design to check | a list of `Problem`s, empty when all is well | `errors(problems)` |
| Numbers to work out | a result that says whether it passes | `result.passes` |

So an exception means that something is wrong with the call, and never that the design is a bad
one. A design that breaks a rule is an answer, and you get it with everything else the function
found.

## Input it can't use raises

A cable type that doesn't exist, a negative length or a record that doesn't parse gives the
function nothing to work with. It raises an [`ICTDesignError`](../reference/errors.md), or its
module's own kind of one, and the message says what was wrong:

```pycon
>>> from ictdesign.errors import ICTDesignError
>>> from ictdesign.optical.media import fiber
>>> # An unknown name raises an error: there is nothing to work out
>>> try:
...     fiber("OM9")
... except ICTDesignError as error:
...     print(type(error).__name__)
FiberError
```

Every error the library raises this way is an `ICTDesignError`, which is a `ValueError`, so one
`except` covers them all.

## A design that breaks a rule comes back as problems

Two devices in the same rack unit are a mistake in the design, not in the call. A check reads the
whole design and returns each thing it found as a [`Problem`](../reference/problems.md):

```pycon
>>> from ictdesign.problems import errors
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_report, rack_type
>>> # Two devices in the same place: the rack exists, but has a problem
>>> server, switch = device_type("server-2u"), device_type("switch-48-1u")
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), [Device(server, 10), Device(switch, 11)])
>>> [problem] = errors(rack_report(rack).problems)
>>> problem.kind, problem.severity, problem.refs
('overlap', 'error', (0, 1))
```

A problem is an *error* for a mistake or a *warning* for advice, and `errors` and `warnings` split
them. An empty list means the check found nothing.

## Check a whole layout at once

Each check sits beside what it checks, so there are dozens. `Layout.review()` runs every one that
the layout has something for ([`spaces.review`](../reference/spaces/review.md)):

```python
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.racks import Rack, rack_type

layout = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
rack = Rack(rack_type("generic-4-post-42u"), name="R1")
layout.racks.append(PlacedRack(rack, x_mm=8800, y_mm=2500))
layout.pathways.append(Pathway("Tray 1", ((500, 2800), (8900, 2800))))
found = layout.review()

print(found.ok)
print(found.problems[0])
print([r.name for r in found.ran])
```

```text
False
error (floor): R1 is not wholly on the floor.
['floor', 'overhead', 'supports', 'fittings', 'tray-widths', 'waterfalls', 'moves', 'joints']
```

A check that didn't run is in `found.skipped` with the reason. Either the layout has none of what
it checks, or it needs something a layout doesn't hold, such as the weight of the cables, and the
reason names the function to call.

```python
why = {s.name: s.why for s in found.skipped}
print(why["outlets"])
print(why["trapezes"])
```

```text
The layout has no outlets.
It needs the weight of the cables on each pathway: call ictdesign.pathways.trapezes.check_trapezes.
```

To check a design file as a whole, with checklists and an owner's rules too,
[validate it](../howto/validate-a-design.md) with one command.

`Layout.check()` is the quicker one: it covers only racks, spaces and how pathways lie over them.

## A calculation says whether it passes

A calculation gives its numbers either way. An overfilled conduit still has a fill, and you
usually want to know how far over it is, so the result carries the number, its limit and
`passes`:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.conduit import calculate
>>> # A result carries its own verdict, and the size that would pass
>>> result = calculate("emt", 27, [CableLine.of("cat6a", 12)])
>>> result.passes, round(result.fill_pct, 1), result.limit_pct
(False, 98.2, 40.0)
>>> result.min_size
53
```

## When nothing fits

One case looks like the second and behaves like the first. A function that you ask to pick
something, such as a breaker for a load or a PoE class for a device, has nothing to return when
no choice is big enough, so it raises:

```pycon
>>> from ictdesign.copper.poe import class_for
>>> # One class catches every error the library raises
>>> try:
...     class_for(120)
... except ICTDesignError as error:
...     print(error)
120 W is more than Class 8 gives (71.3 W).
```

## In your own code

Check the design, then decide. Catch errors where the input comes in, from a form, a file or an
agent, and let them name what to correct:

```python
from ictdesign.errors import ICTDesignError
from ictdesign.problems import errors
from ictdesign.spaces.racks import Device, Rack, device_type, rack_report, rack_type


# A tool for an agent: return the message, so it can correct itself
def review(device: str, unit: int) -> str:
    try:
        rack = Rack(rack_type("generic-cabinet-42u-600x1070"), [Device(device_type(device), unit)])
        found = errors(rack_report(rack).problems)
    except ICTDesignError as error:
        return f"Correct the input: {error}"
    return "\n".join(p.message for p in found) or "Nothing to fix."


print(review("server-2u", 10))
```

An [agent](../howto/mcp-server.md) working through the MCP server sees the same split: an error to
correct its call, and problems to correct the design.
