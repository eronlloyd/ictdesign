Routing from the fabric: `routing.demand.demand(topology)` turns a `network.rail` or
`network.clos` topology, its devices placed in racks, into one bundle per rack pair and
preterminated part (MPO-12 or MPO-16 jumpers by the optic, Category 6A patch cords by media,
from the new `data/stock_lengths.toml`), and `routing.demand.plan` routes the bundles. A bundle
is split only where it has no room whole, and no cable runs farther than its optic's reach or
the part's longest stock length. Each route is cut to the shortest stock length that holds it,
with the spare left over, and the plan bills the parts by length.
