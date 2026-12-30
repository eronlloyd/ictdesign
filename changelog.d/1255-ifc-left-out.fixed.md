The IFC export warns (`ifc.model.LeftOutWarning`) when a layout has outlets, devices or other parts
that it doesn't write yet, and `ifc.model.left_out` counts them, so an incomplete model no longer
passes for a whole one (#1255).
