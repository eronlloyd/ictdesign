---
index: 72
group: "Spaces and data halls"
summary: "write issues about a building model as a BCF file, with the elements and a camera, and read the answers from Revit and other programs."
---

# Exchange issues about a building model

A room has no busbar, and the people who can fix it work in Revit.
[BCF](https://github.com/buildingSMART/BCF-XML) (BIM Collaboration Format) is buildingSMART's format for such a
remark: it carries what was said, the elements it is about and where to look from, and not the model. This recipe
writes one and reads the answer. It is all in [`ifc.bcf`](../reference/ifc/bcf.md) and needs no extra.

## Write an issue

An element is named by its IFC GlobalId. A camera has a place, a direction and what is up, in meters in the
model's own coordinates. With a `height_m` it draws without perspective, and with a `field_of_view_deg` with it.

```pycon
>>> from ictdesign.ifc.bcf import Bcf, Camera, Component, Topic, Viewpoint, write_bcf
>>> # Look straight down on the room, with north up
>>> down = Camera((1.5, -1.5, 12.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), height_m=6.0)
>>> room = Component("2diduO47TJT8yaFVgGZz48")
>>> # The issue, with the room selected
>>> topic = Topic(
...     "TR-1 has no busbar",
...     "ana@example.com",
...     "2027-01-04T09:00:00+00:00",
...     description="Please add a secondary bonding busbar.",
...     priority="High",
...     assigned_to="lee@example.com",
...     labels=("Bonding",),
...     viewpoints=(Viewpoint(down, selection=(room,)),),
... )
>>> write_bcf(Bcf((topic,), project_name="Office"), "issues.bcf")
```

That is version 2.1, which the most programs read. Version 3.0 is the current one:

```pycon
>>> write_bcf(Bcf((topic,)), "issues-3.bcf", version="3.0")
```

A `Viewpoint` can also hide elements, color them, cut the model with planes, draw lines in it and carry a
`snapshot`, a picture as PNG or JPEG. A `Topic` can have documents, links and the model files it is about.

## Read the answer

`read_bcf` reads versions 2.0, 2.1 and 3.0 into the same records. Here Lee answers and settles the issue, which
their program would do:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.ifc.bcf import Comment, read_bcf
>>> # What Lee's program does: add a comment and close the issue
>>> theirs = read_bcf("issues.bcf")
>>> said = Comment("lee@example.com", "2027-01-05T10:00:00+00:00", "Added, 300 mm long.")
>>> answered = replace(theirs.topics[0], status="Closed", comments=(said,))
>>> write_bcf(replace(theirs, topics=(answered,)), "answer.bcf")
```

A topic keeps its `guid`, so that is how to find yours again:

```pycon
>>> # Match the answer to what was sent, by guid
>>> sent = {t.guid: t for t in read_bcf("issues.bcf").topics}
>>> for t in read_bcf("answer.bcf").topics:
...     print(sent[t.guid].title, "|", sent[t.guid].status, "to", t.status)
...     for c in t.comments:
...         print(c.author, "|", c.text)
TR-1 has no busbar | Open to Closed
lee@example.com | Added, 300 mm long.
```

What is in a file is what somebody else wrote. Show it, and don't act on it unasked. Read a file from somebody
you don't know with `pictures=False`, which leaves out its pictures and documents.

## From a check or a markup

Two parts of the library make these files for you:

* [Check an IFC model against an owner's requirements](ids.md) makes an issue of each requirement that a model
  doesn't meet.
* [`markups.bcf`](../reference/markups/bcf.md) sends the markups on a floor plan, and puts the answers back on it:
  [Send them to somebody in Revit](markups.md#send-them-to-somebody-in-revit).
