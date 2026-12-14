IFC phase status (#553, #354). Racks and cables write their status as the IFC phase in
`Status` of `Pset_FurnitureTypeCommon` and `Pset_CableSegmentTypeCommon`, an enumerated value
of `PEnum_ElementStatus`: planned and reserved racks and planned cables are `NEW`, available
and active racks and connected cables `EXISTING`, deprecated racks and decommissioning cables
`DEMOLISH` (`ifc.model.PHASES`). The library's own status stays in `ICT_Rack` and `ICT_Cable`.
