---
index: 71
group: "Spaces and data halls"
summary: "ask for what an IFC model must hold in buildingSMART's IDS format, check a model against it, and send what is missing back as BCF issues."
---

# Check an IFC model against an owner's requirements

An owner wants every telecommunications room in the model named by their scheme and at least 9 m² in area.
[IDS](https://github.com/buildingSMART/IDS) (Information Delivery Specification) is buildingSMART's format for
such a request: a file that people can read and a program can check. This recipe writes one, checks a model
against it and sends what fails back as issues. An IDS file from an owner is checked the same way: start at
[Check a model](#check-a-model).

Files are read and written by [`ifc.ids`](../reference/ifc/ids.md), which needs nothing else. Checking a model
is in [`ifc.ids_check`](../reference/ifc/ids_check.md) and needs the `ifc` extra:

```sh
pip install "ictdesign[ifc]"
```

## Write the request

A file holds specifications. Each has an applicability, which picks elements of the model, and requirements,
which each of them must meet. Both are made of facets: `Entity` (the IFC class), `Attribute`, `Classification`,
`Property`, `Material` and `PartOf`. A value is a text or a `Restriction`: a list, a pattern or a range.

```pycon
>>> from ictdesign.ifc.ids import Attribute, Entity, Ids, Property, Restriction, Specification
>>> # Which elements: the rooms for telecommunications
>>> telecom_rooms = (Entity("IFCSPACE"), Attribute("LongName", "Telecommunications room"))
>>> # What each must have: a name like TR-1, and at least 9 square meters
>>> named = Specification(
...     "Telecom rooms are named by the scheme",
...     applicability=telecom_rooms,
...     requirements=(Attribute("Name", Restriction(patterns=("TR-[0-9]+",))),),
...     identifier="T-01",
... )
>>> roomy = Specification(
...     "Telecom rooms have 9 square meters",
...     applicability=telecom_rooms,
...     requirements=(
...         Property(
...             "Qto_SpaceBaseQuantities",
...             "NetFloorArea",
...             "IFCAREAMEASURE",
...             Restriction("xs:double", min_inclusive="9"),
...         ),
...     ),
...     identifier="T-02",
... )
>>> asked = Ids("Telecom rooms", (named, roomy), author="owner@example.com")
```

Numbers are in SI units, so an area is in square meters whatever the model uses. Read the requirements back
in words, and check the file itself: a class or an attribute that IFC doesn't have can never be met.

```pycon
>>> [f.describe() for s in asked.specifications for f in s.requirements]
['attribute Name is like TR-[0-9]+', 'property Qto_SpaceBaseQuantities.NetFloorArea is at least 9']
>>> # What is wrong with the file: nothing
>>> from ictdesign.ifc.ids import check
>>> check(asked)
[]
```

Write it to a file for the people who make the model:

```pycon
>>> from ictdesign.ifc.ids import read_ids, write_ids
>>> write_ids(asked, "telecom-rooms.ids")
>>> # Nothing is lost on the way
>>> read_ids("telecom-rooms.ids") == asked
True
```

## Check a model

Use any IFC file here, from any program. This one is a floor with two telecom rooms, written by the library:

```pycon
>>> from ictdesign.ifc import write_ifc
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> # A floor with one good room, and one that is small and has another name
>>> floor = Layout(Floor("Level 1", rect(0, 0, 12000, 8000)))
>>> floor.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000)))
>>> floor.spaces.append(Space("telecommunications-room", "Closet", rect(9000, 0, 2000, 2500)))
>>> write_ifc(floor, "level-1.ifc", issued="2027-01-04")
```

`check_model` runs every specification and says which elements fail it, and why:

```pycon
>>> from ictdesign.ifc.ids_check import check_model
>>> report = check_model("level-1.ifc", read_ids("telecom-rooms.ids"))
>>> report.passes
False
>>> print(report.text())
Telecom rooms: 0 of 2 specifications met
FAIL  Telecom rooms are named by the scheme: 1 of 2 elements
      IfcSpace Closet [1tVN7dZhjSIQemFGNNzV85]
        attribute Name is like TR-[0-9]+: it is Closet
FAIL  Telecom rooms have 9 square meters: 1 of 2 elements
      IfcSpace Closet [1tVN7dZhjSIQemFGNNzV85]
        property Qto_SpaceBaseQuantities.NetFloorArea is at least 9: Qto_SpaceBaseQuantities.NetFloorArea is 5
```

A specification can also pass because the model has nothing it applies to. `Result.status` tells that
(`"nothing"`) from one that was met (`"pass"`):

```pycon
>>> [(r.specification.identifier, r.status, r.applicable, len(r.failures)) for r in report.results]
[('T-01', 'fail', 2, 1), ('T-02', 'fail', 2, 1)]
```

`report.as_dict()` is the same as plain data, for JSON.

## Send back what is missing

`to_bcf` makes an issue of each specification that fails, with the elements that fail it selected. Written as
a [BCF file](bcf.md), it opens in the program the model was made in:

```pycon
>>> from ictdesign.ifc.bcf import read_bcf, write_bcf
>>> issues = report.to_bcf("owner@example.com", "2027-01-05T09:00:00+00:00")
>>> write_bcf(issues, "telecom-rooms.bcf")
>>> # What they will see
>>> for topic in read_bcf("telecom-rooms.bcf").topics:
...     print(topic.title, "|", topic.description)
Telecom rooms are named by the scheme | IfcSpace Closet: attribute Name is like TR-[0-9]+: it is Closet
Telecom rooms have 9 square meters | IfcSpace Closet: property Qto_SpaceBaseQuantities.NetFloorArea is at least 9: Qto_SpaceBaseQuantities.NetFloorArea is 5
```

An issue has the same id each time. Check the next version of the model, and the new file updates the issues
that are still open instead of making others.

## Where IDS stops

IDS asks whether the information is there and is written as it should be. It doesn't measure or route: that a
cable tray is wide enough, or that two paths run apart, is for the library's own checks, such as
[a hall's rule file](layout-rules.md) and [diverse trunks](diverse-trunks.md).
