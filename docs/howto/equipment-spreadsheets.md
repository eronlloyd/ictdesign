---
index: 193
group: "Spaces and data halls"
summary: "a project's equipment list, from Excel or CSV, held against the catalog: what differs, what is missing, and the decisions a person makes."
---

# Check a project's equipment spreadsheet

Most projects keep their equipment in spreadsheets, often a different one for each trade, and they
drift apart. This guide reads such a list, holds it against the library's catalog, and lists every
value that disagrees or is missing. A person decides each one, and the result is the project's own
version of each part. It uses
[`spaces.equipment_sheets`](../reference/spaces/equipment_sheets.md).

## Read the spreadsheet

`read_equipment` takes the path of an Excel workbook (`.xlsx`) or a CSV file, or the text of a CSV
file as here:

```pycon
>>> from ictdesign.spaces.equipment_sheets import read_equipment
>>> # An equipment list, as a project might keep it
>>> text = """Model,Qty,Height (U),Weight (lb),Power,Owner
... server-2u,12,2,66,1400 W,IT
... switch-48-1u,4,1,9.9,,Network
... power-shelf-72kw,2,2,99,,Facilities
... Storage shelf 60,2,4,210,1.2 kW,IT
... KVM drawer,1,1,30 stone,,IT
... """
>>> sheet = read_equipment(text, name="equipment.csv")
>>> for item in sheet.items:
...     print(item.row, item.quantity, item.name, item.values)
2 12 server-2u {'height_u': 2.0, 'weight_kg': 29.937, 'load_w': 1400.0}
3 4 switch-48-1u {'height_u': 1.0, 'weight_kg': 4.491}
4 2 power-shelf-72kw {'height_u': 2.0, 'weight_kg': 44.906}
5 2 Storage shelf 60 {'height_u': 4.0, 'weight_kg': 95.254, 'load_w': 1200.0}
6 1 KVM drawer {'height_u': 1.0}
```

It finds the columns by their headings. A unit comes from the heading, such as `Weight (lb)`, or from
the cell, such as `1.2 kW`, and every value is turned into the library's units. Nothing is guessed: a
number with no unit, or one it doesn't know, is reported and left out, and so is a heading that
means nothing to it:

```pycon
>>> # What could not be read
>>> for problem in sheet.problems:
...     print(problem)
error (unit): Row 6: weight “30 stone” is in no unit known here: use kg, g, lb, lbs.
>>> sheet.ignored
('Owner',)
```

For a heading of your own, say what it is: `headings={"Mass loaded": "weight (kg)"}`. `sheet=`
picks a worksheet of a workbook.

## Compare it with the catalog

`compare` matches each row by slug, part number or name. It never matches a name that is only close.
A value agrees when the catalog's rounds to what the sheet says, so 59.5 lb is not reported against
27 kg:

```pycon
>>> from ictdesign.spaces.equipment_sheets import compare
>>> # Every value that isn't the same in both
>>> found = compare(sheet)
>>> for difference in found.differences:
...     print(difference)
Server, 2U: weight_kg is 29.937 in the sheet and 27 in the catalog (row 2)
Switch, 48-port, 1U: weight_kg is 4.491 in the sheet and 6 in the catalog (row 3)
Switch, 48-port, 1U: load_w is missing in the sheet and 450 in the catalog (row 3)
Power shelf, 1 OU, 72 kW installed, 60 kW with one spare: weight_kg is 44.906 in the sheet and missing in the catalog (row 4)
Power shelf, 1 OU, 72 kW installed, 60 kW with one spare: load_w is missing in both (row 4)
>>> # Rows the catalog has no part for, with the nearest names
>>> for item in found.unmatched:
...     print(item.row, item.name, found.suggestions[item.row])
5 Storage shelf 60 ()
6 KVM drawer ()
```

If a row is a catalog part under another name, pass its slug in `aliases={"R-2U node":
"server-2u"}`. To compare quantities too, pass the counts of a design in `design=`, and
`found.counts()` gives the sheet's. `found.check()` has all of this as problems.

## Decide

Neither side wins by itself. `to_csv` writes the list with an empty `decision` column, to open in a
spreadsheet and send around:

```pycon
>>> # The list to decide on
>>> print(found.to_csv(), end="")
part,name,field,sheet,catalog,what,rows,decision
server-2u,"Server, 2U",weight_kg,29.937,27,differs,row 2,
switch-48-1u,"Switch, 48-port, 1U",weight_kg,4.491,6,differs,row 3,
switch-48-1u,"Switch, 48-port, 1U",load_w,,450,not in the sheet,row 3,
power-shelf-72kw,"Power shelf, 1 OU, 72 kW installed, 60 kW with one spare",weight_kg,44.906,,not in the catalog,row 4,
power-shelf-72kw,"Power shelf, 1 OU, 72 kW installed, 60 kW with one spare",load_w,,,in neither,row 4,
storage-shelf-60,Storage shelf 60,part,,,not in the catalog,row 5,
kvm-drawer,KVM drawer,part,,,not in the catalog,row 6,
```

Write `sheet` or `catalog` beside a value, and `add` beside a new part. `read_decisions` reads the file
back, and `decided` makes the parts:

```pycon
>>> from ictdesign.spaces.equipment_sheets import read_decisions
>>> # The file again, with two decisions in it
>>> answers = """part,field,decision
... server-2u,weight_kg,sheet
... storage-shelf-60,part,add
... """
>>> decisions = read_decisions(answers)
>>> parts = found.decided(decisions)
>>> parts["server-2u"].weight_kg, parts["storage-shelf-60"].maximum_draw
(29.937, 1200.0)
>>> # Each value says where it came from
>>> parts["storage-shelf-60"].source
'equipment.csv, row 5'
>>> # What nobody has decided yet
>>> for line in found.undecided(decisions):
...     print(line)
Switch, 48-port, 1U: weight_kg is 4.491 in the sheet and 6 in the catalog (row 3)
Switch, 48-port, 1U: load_w is missing in the sheet and 450 in the catalog (row 3)
Power shelf, 1 OU, 72 kW installed, 60 kW with one spare: weight_kg is 44.906 in the sheet and missing in the catalog (row 4)
KVM drawer is not in the catalog (row 6)
```

A part needs a size and a source before a design uses it. Its weight and load may come later, but
[`check_parts`](../reference/spaces/part_checks.md) lists what is missing, so that no total is short
without saying so:

```pycon
>>> from ictdesign.spaces.part_checks import check_parts
>>> from ictdesign.spaces.racks import DeviceType
>>> # The agreed parts, and one still waiting for its data sheet
>>> drawer = DeviceType("KVM drawer", 1)
>>> for p in check_parts([*parts.values(), drawer]):
...     print(p)
error (source): KVM drawer has no source: say where its values come from.
warning (weight): KVM drawer has no weight: totals leave it out.
warning (power): KVM drawer has no load: totals leave it out.
```

The catalog itself doesn't change. Keep the spreadsheet and the decisions with the project: the same
two files always give the same parts. The project's own version then goes in its racks, so the weight
and power checks use the values that were agreed:

```pycon
>>> from ictdesign.spaces.racks import Device, Rack, rack_report, rack_type
>>> # A rack with the project's own server in it
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> rack = Rack(cabinet, [Device(parts["server-2u"], unit) for unit in (1, 3, 5)])
>>> round(rack_report(rack).weight_kg, 1)
89.8
```

## Keep the parts with the project

The catalog grows and its values get better, but a design should not change by itself. `ProjectParts`
in [`spaces.project_parts`](../reference/spaces/project_parts.md) keeps the project's own copy of each
part, beside the catalog's row as it was that day:

```pycon
>>> from ictdesign.spaces.project_parts import ProjectParts
>>> # Keep the parts that were agreed
>>> ours = ProjectParts("Main Street").take(*parts.values())
>>> # Change a value in the project's copy, and say where it comes from
>>> ours = ours.override("server-2u", "maker's data sheet, rev. B", maximum_draw=1100)
>>> for change in ours.own_changes():
...     print(change)
Server, 2U: weight_kg is 29.937, where the catalog gave 27
Server, 2U: maximum_draw is 1100, where the catalog gave 1400
```

Save them with the project. Years later, with a newer release, `check` says what the catalog has
changed since. This example makes up a newer catalog:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.serialize import dumps, loads
>>> from ictdesign.spaces.project_parts import catalog_parts
>>> # Save and load
>>> text = dumps(ours)
>>> loads(text) == ours
True
>>> # A catalog with another depth for the server
>>> rows = catalog_parts()
>>> newer = {**rows, "server-2u": replace(rows["server-2u"], depth_mm=810)}
>>> for p in ours.check(newer):
...     print(p)
warning (catalog): Server, 2U: the catalog now gives depth_mm as 810, and gave 750. The project keeps its copy.
>>> # Take the new row, and keep the project's own values
>>> new = ours.update("server-2u", newer)["server-2u"]
>>> new.depth_mm, new.weight_kg, new.maximum_draw
(810, 29.937, 1100)
```

`check(used=...)` also compares the devices in your racks with the project's parts.

See also [Build a rack from its parts](fitted-racks.md) and
[Count a hall of fitted racks](hall-of-fitted-racks.md).
