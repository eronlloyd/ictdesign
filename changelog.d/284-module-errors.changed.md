No library function raises a bare `ValueError` any more: the 215 that did now raise their
module's own error or `ICTDesignError`, so `except ICTDesignError` catches everything the library
rejects. New module errors: `AssemblyError`, `CatalogError`, `ConnectorError`, `HybridError`,
`PlantError`, `PolarityError`, `RackSheetError` and `SpliceError` in `cabling`; `RackError`,
`LayoutError`, `HallError`, `CapacityError` and `ClearanceError` in `spaces`; `DrawingError`,
`PlacementError` and `PngError` in `draw`; `RailError` and `FrontendError` in `network`; and
`IdentifierError`. Each is a `ValueError`, so `except ValueError` keeps working (#284).
