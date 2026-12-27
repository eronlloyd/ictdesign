Conduit runs are counted as built: `pathways.assemblies` lists 10 ft lengths, elbows by angle and
radius, couplings, straps, and the connectors, locknuts and bushings at each end and pull box, for
EMT, rigid and PVC. The new `pathways.conduit_parts` and `data/conduit_fittings.toml` hold the
sizes and counts, and the IFC export writes elbows as swept tubes and pull boxes as
`IfcJunctionBox` ([guide](https://www.ictdesign.dev/howto/pathway-assemblies/), #519).
