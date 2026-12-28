`ifc.beside`: a planned hall as an IFC file of its own that lies on the architect's model.
`write_ifc_beside` writes only what you added, at the building's own place, story and map position,
with pods as `IfcSpatialZone`s and what each door is for as a note. GlobalIds are made for the room,
so two halls never share one, and they last from issue to issue. The building's file is only read.
[Give a hall's layout back to the architect](https://www.ictdesign.dev/howto/hall-ifc/) shows it
(#945, #980).
