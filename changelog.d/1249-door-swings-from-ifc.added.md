Doors read from an IFC model swing the way the model says (#1249): [`ifc.site`](https://www.ictdesign.dev/reference/ifc/site/)
reads each door's `OperationType`, or its type's, so a floor plan draws the leaf standing open. Sliding doors, doors that swing
both ways and doors in slanted walls are left as they were.
