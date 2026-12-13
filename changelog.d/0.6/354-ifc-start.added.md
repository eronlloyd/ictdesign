The start of IFC support for 0.6 (#354, step 1). An `ifc` extra (`ictdesign[ifc]`,
IfcOpenShell 0.9, LGPL-3.0-or-later, imported only at run time and never shipped), and the
`ictdesign.ifc` package: `global_id(key)`, a deterministic 22-character IFC GlobalId from an
element's key (UUID version 5 in the library's namespace), with `from_uuid` and `to_uuid`,
written with no dependency and checked against `ifcopenshell.guid` (#222), and
`require_ifcopenshell()`, whose error names the extra.
