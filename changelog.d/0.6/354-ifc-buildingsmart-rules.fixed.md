IFC files follow the newer buildingSMART validation rules (#354). A typed occurrence leaves
`PredefinedType` to its type (OJT001; the reader takes it from the type); IFC 4.3 files write
`JUNCTION` for tees and crosses, `TRANSITION` for reducers and `SPACE` for spaces instead of
the deprecated `TEE`, `CROSS`, `REDUCER` and `INTERNAL`, and leave the storey's deprecated
`Elevation` empty, its placement carrying it (IFC102, `ifc.mapping.DEPRECATED`); standard
`Qto_` sets say `MethodOfMeasurement` 'BaseQuantities' (QTY001).
