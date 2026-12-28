A building model writes a busway as a busbar (`IfcCableSegment`, `BUSBARSEGMENT`) and no longer as a
wireway. With the shared trapezes of a hall (`hung=` or `share=True`) it also draws what holds the coolant
pipes and DC busbars. The quantities of a layout count its pipes, busbars, hoses and whips, and
`planning.floor.overhead` counts their hangers in every clear height (#1139).
