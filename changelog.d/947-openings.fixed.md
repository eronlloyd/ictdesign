A building read with `read_ifc(..., kernel=True)` has its doors and other openings cut out of its walls
and slabs. The openings themselves are no longer written as solid boxes to `.igz` and OBJ files, or to
IFC as openings that cut nothing, which wasn't valid (#945, #947).
