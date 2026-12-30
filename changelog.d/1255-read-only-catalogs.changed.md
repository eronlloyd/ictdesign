Catalog tables, such as `rack_types()` and `connectors()`, are read-only: one caller can no longer
change them for every other. They still read, compare and serialize as a `dict`; use
`table.copy()` for one to change (#1255).
