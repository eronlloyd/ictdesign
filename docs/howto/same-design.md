---
index: 191
group: "Drawings and sheets"
summary: "the design's id in a schedule, a label file, a NetBox import and a drawing, so you can tell whether two of them were made from the same issue."
---

# Tell whether two outputs came from the same design

The installer has a label file, the cabinet already has a printed plan on its door, and NetBox was loaded
last month. Were all three made from the same design, or did an outlet move in between? This recipe puts
the design's id in each output, and reads it back from the files.

## Draw a floor

The [floor](../reference/spaces/floor.md) has one telecom room with a cabinet and two outlets:

```pycon
>>> from ictdesign.cabling.horizontal import Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # One room, one cabinet and two outlets
>>> walls = rect(0, 0, 9000, 6000)
>>> tr = Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000))
>>> cabinet = Rack(rack_type("generic-4-post-42u"), name="A")
>>> layout = Layout(Floor("Level 1", walls), [tr], racks=[PlacedRack(cabinet, 1200, 900, space=tr)])
>>> layout.outlets += [Outlet("101A", 5000, 500), Outlet("101B", 7500, 500)]
```

## Stamp each output

[`stamped`](../reference/provenance.md) takes an output and the design it was made from, and gives the same
output with the design's id. In a CSV file the id is the last column, so the others stay where they were:

```pycon
>>> from ictdesign.cabling.horizontal import schedule_csv
>>> from ictdesign.provenance import designs_of, stamped
>>> # The outlet schedule, with the design it came from
>>> schedule = stamped(schedule_csv(layout), layout)
>>> for line in schedule.splitlines():
...     print(line)
Id,Tag,Space,Served from,Use,Faceplate,Mounting,Height (mm),Jacks,Labels,X (mm),Y (mm),Design
outlet:101A,101A,,,data,"Single-gang faceplate, 2 ports",wall,457,2 × cat6a,,5000,500,ict-c839-5993-1dd8
outlet:101B,101B,,,data,"Single-gang faceplate, 2 ports",wall,457,2 × cat6a,,7500,500,ict-c839-5993-1dd8
```

It takes what `label_csv` and every other `schedule_csv` write too, and the objects for
[NetBox](../reference/spaces/netbox.md). There the id is the custom field `design_id`, on each part that has
a `part_id`. The definitions of both fields come first, since NetBox refuses an object whose custom field it
doesn't know:

```pycon
>>> from ictdesign.spaces.netbox import to_netbox
>>> # The same floor for NetBox
>>> records = stamped(to_netbox(layout, "hq"), layout)
>>> rack = records["racks"][0]["custom_fields"]
>>> rack["part_id"], rack["design_id"]
('rack:A', 'ict-c839-5993-1dd8')
```

A drawing keeps the id in its metadata, where nobody sees it until they look: the SVG's `dc:identifier`, and
the keywords of a PDF.

```pycon
>>> # And the plan
>>> plan = stamped(floor_plan(layout), layout)
```

<!-- output: plan as same-design-plan.svg -->
![Plan of Level 1 with telecom room TR-1, cabinet A and outlets 101A and 101B](images/same-design-plan.svg)

To print the id on paper, give the sheet set a [design stamp](smart-drawings.md#stamp-the-sheet-for-when-it-is-printed).
It goes in every title block, and the set's files carry it too.

## Compare two outputs

`designs_of` reads the ids back, from the output itself or from a file: the path of a CSV, SVG or PDF, or a
scan of a stamped sheet. Reading a PDF or a scan needs the `qr` extra.

```pycon
>>> # Were they made from the same design?
>>> designs_of(schedule) == designs_of(records) == designs_of(plan)
True
>>> # Move an outlet, and write the schedule again
>>> layout.outlets[1] = Outlet("101B", 7000, 500)
>>> later = stamped(schedule_csv(layout), layout)
>>> # The plan is older than this schedule
>>> designs_of(later) == designs_of(plan)
False
```

The id changes with any change to the design, even one that an output doesn't show, such as a new name for a
room that isn't in the outlet schedule. So different ids mean "not the same issue", and only comparing them
says what changed. Save the design as an [issue](design-versions.md), make its outputs from the saved one, and pass
`versions.for_drawing(p, "C01")` as the design: then each output carries the id of that issue. A list of several ids means the file was put together from several designs, and an empty list
means it was never stamped.

The id says which design, not who made it or whether it was approved. To find the design that
a drawing was made from, keep your designs in a folder and use
[`recover`](smart-drawings.md#when-it-comes-back-without-the-design).
To find one part in two outputs, use [its own id](hall-netbox.md#find-a-part-in-every-output).
