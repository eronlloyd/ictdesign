[`ifc.read.from_ifc`](https://www.ictdesign.dev/reference/ifc/read/) and `read_ifc` take
`whole=True`, which reads every site, building and story of a model with what stands on them. Write
it back with `ifc.write.model_to_ifc` and the building's objects keep their class, GlobalId, place,
properties, openings, and the doors and windows in those (#945).
