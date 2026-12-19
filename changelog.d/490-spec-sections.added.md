Specification section references: `draw.specs` reads and writes CSI MasterFormat section
numbers (`spec_number`, `find_specs`, `spec_column` for schedules); `SheetSet.specs` holds the
project's sections, `specs_used` lists every section the set cites (notes, page text, keynotes),
the general sheet prints them, and `check` reports malformed and unlisted sections (#490).
