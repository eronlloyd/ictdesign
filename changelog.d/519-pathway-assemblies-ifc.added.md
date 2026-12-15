IFC export: every pathway piece names its assembly type in `ICT_Assembly`, its accessories
(splice kits, hold-down clips, junction kits) are written as `IfcDiscreteAccessory` parts
aggregated under it at its placement, and its hardware (bolts, nuts, anchors) is counted in
`ICT_Hardware` rather than written as elements; `ifc.mapping` knows `IfcDiscreteAccessory`
(#519, phase 3).
