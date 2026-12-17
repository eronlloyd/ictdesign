Outside plant in IFC: `ifc.osp` (`osp_model`, `osp_to_ifc`, `write_osp_ifc`) writes a site's
hand holes and maintenance holes (`IfcDistributionChamberElement`), pedestals and splice
closures (`IfcJunctionBox`), poles and guys (`IfcMember`), each duct down its profile
(`CONDUITSEGMENT`), sagged strand (`CATENARYWIRE`) and placed cables (`IfcCableSegment`,
assigned to the ducts and spans they run in) on the `IfcSite` itself, in IFC4X3_ADD2 or IFC4.
A model with no building (`IfcModel.building` empty) is now written with its elements on the
site (#670).
