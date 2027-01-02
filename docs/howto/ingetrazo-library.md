---
index: 324
group: "Spaces and data halls"
summary: "every cataloged part as an IngeTrazo component, some with options, formulas and doors that open on a click."
---

# Build an IngeTrazo component library

[IngeTrazo](https://ingetrazo.com) keeps the components you place again and again in *My Library*:
a folder tree in which each folder is a category and each `.igz` file is one component. This recipe
writes the parts catalog that way with
[`ifc.igz_library`](../reference/ifc/igz_library.md), then gives a component options of its own. It
follows [Build a rack from its parts](fitted-racks.md#take-it-into-3d), which writes one rack. For a whole
room, see [Fit out a building drawn in IngeTrazo](ingetrazo-round-trip.md).

IngeTrazo isn't needed to write the files. The components with options need version 0.6.6 or later.

## Write the whole catalog

```pycon
>>> from collections import Counter
>>> from ictdesign.ifc.igz_library import write_igz_library
>>> # Write every component to a folder, and count them
>>> files = write_igz_library("ICT components")
>>> for folder, n in Counter(str(f.parent.as_posix()) for f in files).items():
...     print(n, folder)
6 ICT components/Rack frames
13 ICT components/Rack equipment/Power
4 ICT components/Rack equipment/Servers and trays
3 ICT components/Rack equipment/Network
9 ICT components/Rack equipment/Cooling
17 ICT components/Modules
3 ICT components/Chassis
2 ICT components/Complete racks
5 ICT components/Dynamic
```

In IngeTrazo, open the *Components* tray and add the folder beside *My Library*. Each part has its
IFC class, its materials and layers, and what its front shows: ports, handles, vents and lights.

Run it again after the catalog changes, and the same files are written over. A component that is
already placed in a model stays as it was until you right click it and choose *Reload*, which reads
its file again for every copy.

## The components with options

The *Dynamic* folder has components that IngeTrazo lays out again when an option changes, under
*Component options*:

| Component | Options | A click |
| --- | --- | --- |
| Ladder cable tray | length, inside width, rail height, rung spacing | |
| Server cabinet with doors | rack units, width, depth, doors, side panels | opens a door |
| Storage server in standard bays | how many modules are fitted | slides a module out |
| Complete rack | | slides a tray or a shelf out |
| Row of racks | number of racks, gap between them | |

The row works out its length and its IT load from the number of racks. The cabinet and the tray are
generic: their sheet, rail and rung sizes are assumptions, not a product's.

Each has a function, for another part of the catalog or another number to begin with:

```pycon
>>> from ictdesign.ifc.igz_library import rack_row
>>> # One model of eight racks
>>> row = rack_row("mgx-1.2-example", racks=8)
>>> top = row["scene"]["groups"][0]
>>> top["name"], len(top["children"])
('Row of MGX 1.2 example rack, 490 kW', 8)
```

## Give a component your own options

`make_dynamic` takes a component and its `Attribute` records: a value, a formula that sets it, and
how a person changes it. Here a management switch gets a choice of depth, and a line that says how
much room is left behind it in a cabinet with 740 mm between its rails:

```python
import json
from pathlib import Path

from ictdesign.ifc.igz import igz_document
from ictdesign.ifc.igz_library import Attribute, make_dynamic
from ictdesign.ifc.racks import equipment_model
from ictdesign.spaces.rack_equipment import equipment

# A switch whose depth can be changed
switch = equipment("management-switch-1ru")
doc = igz_document(equipment_model(switch))
top = doc["scene"]["groups"][0]
top["component"] = True
make_dynamic(
    top,
    "Switch",
    [
        Attribute(
            "leny",
            switch.depth_mm,
            label="Depth",
            access="LIST",
            unit="MILLIMETERS",
            choices=(("As cataloged", switch.depth_mm), ("450 mm", 450), ("600 mm", 600)),
        ),
        Attribute(
            "a_behind",
            740 - switch.depth_mm,
            "740-LenY",
            label="Room behind it",
            access="VIEW",
            unit="MILLIMETERS",
        ),
    ],
    summary="Choose the depth.",
)
# Save it where IngeTrazo can open it
Path("Switch with a choice of depth.igz").write_text(json.dumps(doc), encoding="utf-8")
```

Give lengths in millimeters, in the values and in the formulas. A formula can use the component's
own attributes, and with `Parent!` those of the component it is in: `Parent!LenX-38` keeps a part
38 mm shorter than the whole. IngeTrazo shows the options in the order of their names, which is why
they begin with `a_`, `b_` and so on.
