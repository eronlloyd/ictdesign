IFC models of telecom rooms (#354, steps 6 to 8 and 13). `ifc.model.ifc_model(layout,
plant)` builds the whole model as plain data, and `ifc.write.to_ifc` and `write_ifc`
write it through IfcOpenShell (extra `ictdesign[ifc]`), as IFC4X3_ADD2 or IFC4: the building story
and its spaces and keepouts; pathway segments (cable ladder, tray, trunking, conduit and
J-hook brackets), fittings, waterfalls and trapeze supports (an assembly of rods and a
strut), joined port to port; cabinets (`IfcFurniture` TECHNICALCABINET) with mapped type
geometry, their devices aggregated in them (patch panels as `IfcCommunicationsAppliance`
PATCHPANEL) with a port for every front port, rear port and interface; cables from a
`Plant`, swept along their route and connected to the device ports, each listing the
segments it runs in (`ICT_Cable.Carriers`); COMMUNICATION and ELECTRICAL systems; standard and `ICT_` property
sets and base quantities. The same layout and `issued` time give the same bytes; the
header credits `ictdesign.dev` and takes an optional `notice`. `ifc.mapping` falls back to
`USERDEFINED` where IFC4 lacks an IFC4X3 type. Geometry is tessellated (`IfcPolygonalFaceSet`,
cables `IfcSweptDiskSolid`) to stay inside the IFC4.3 Reference View. Files pass
IfcOpenShell's schema and EXPRESS rule validation in both schemas, and buildingSMART's
validation rules (ifc-gherkin-rules) and IFC Lite with no errors or warnings.
