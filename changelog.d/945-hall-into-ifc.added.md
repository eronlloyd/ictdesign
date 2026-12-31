`ifc.into`: a planned hall written into the architect's own IFC model. `add_to_ifc` adds the layout's parts to
an open model, in its schema and units and with the GlobalIds that `ifc.beside` gives them, and changes nothing
that was there: openings, other stories and what stands on the site stay. Adding a later layout updates the
parts and takes out those it no longer has. `write_ifc_into` and `ictutils hall-ifc --whole` do it from file to
file (#945).
