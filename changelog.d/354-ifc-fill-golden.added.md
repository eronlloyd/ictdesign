Fill and load in IFC, and golden files (#354, step 7). Each carrier segment cables run in
carries `ICT_PathwayFill`: the cable count, the fill and its limit with their basis
(`pathways.components.fill`) and whether it passes, and for a tray the cables' load per
meter against its working load at its support span. `scripts/ifc_goldens.py` writes a small
pathway layout in both schemas to `tests/data/ifc/`, and the tests compare the writer with
them, versions in the header left out, and validate them.
