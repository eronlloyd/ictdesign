`modules.module_ifc`: the IFC model of a floor with copies of modules. A prefab copy
(`Module(prefab=True)`) is an `IfcElementAssembly` typed by its module, with its racks,
keepouts and pathway pieces aggregated under it; a logical copy is an `IfcGroup` of its members.
Sub-modules nest the same way, and every copy records its roll-up in `ICT_Module` (#548,
phase 6).
