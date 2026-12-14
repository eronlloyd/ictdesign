IFC: aisle containment and coordination zones (#354, step 12). `ifc_model` writes a
layout's containment as an `IfcBuildingElementProxy` (USERDEFINED `AISLECONTAINMENT`, with
`ICT_Containment`) over the aisle it closes, and its coordination zones as `IfcSpatialZone`
(RESERVATION; USERDEFINED in IFC4) referenced by the story, with `ICT_CoordinationZone`; a
zone over a space keeps its link. `ifc.read` reads both back, and racks keep their group and
role slugs (`ICT_Rack.GroupSlug`, `RoleSlug`), so a hall with containment and zones writes
again to the same bytes. The files pass buildingSMART's validation rules in both schemas.
