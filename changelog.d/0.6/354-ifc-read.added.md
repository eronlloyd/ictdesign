Reading IFC files (#354, step 9). `ifc.read.read_ifc(path)` and `from_ifc(file)` read one
story of any IFC4 or IFC4X3 file into the same plain `IfcModel` the writer uses: spaces,
types, elements placed in the story's frame in millimeters (whatever the file's units),
property sets, quantities, ports, parts, systems and port connections, keyed by their
GlobalIds so the model writes back with the same ones; tessellated solids come back as
`mesh` geometry and cables as swept disks. `layout_from_ifc(path)` and `to_layout(model)`
rebuild the `Layout` and `Plant` of a file the library wrote: floor, spaces, keepouts,
pathways, racks with their devices, and cables between device ports; writing them again
gives the same bytes. The writer now records what that needs: `ICT_Floor` on the story,
`ICT_PathwayDesign` on each pathway piece, and a device type's `Slug` and, for rack and
device types not in the catalog, their record as `Definition`.
