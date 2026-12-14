Architects' and MEP models as the site a layout is planned on (#354, step 15).
`ifc.site.site_layout(model)` (and `site_from_ifc(path)`) makes a `Layout` of a model from
another tool: the floor from its largest slab, each `IfcSpace` as a `Space` (an L-shaped
room stays L-shaped; its kind from `kinds=` or guessed from its names), columns, walls,
doors, beams, ducts, pipes, lights, sprinklers and electrical and cooling equipment as
keepouts with their height range, shafts as `shaft` keepouts, and each existing
`IfcCableCarrierSegment` as a `Pathway` with its width, depth, elevation, carrier and
service. `spaces.floor.pack` then places rows in the real rooms and `planning.fit.drift`
compares them with a plan. `ifc.read` now reads extrusions (rectangle, circle and polyline
profiles, at any angle) as meshes and boolean cuts as the solid they cut, and
`read_ifc(kernel=True)` reads any other shape through IfcOpenShell's geometry kernel. Tests
build the architect's model with plain IfcOpenShell; the IFC how-to plans on one.
