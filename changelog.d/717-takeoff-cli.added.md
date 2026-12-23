`ictutils takeoff` counts what a telecom room holds on a bare vector PDF, from a box round one rack
(`--rack X,Y,W,H`): racks by type, other objects by footprint, doors, floor area and wall length, as
a table, CSV (`--csv`) or JSON (`--json`). `--markup` writes the marked sheet and
`--fail-on-clearance` exits 1 when a rack is short of clearance. `Takeoff.quantities()` gives the
same lines in Python. The box round an example symbol may now be a little too big: its size is taken
from its lines (#717). How-to: *Recreate a drawing from a PDF*.
