"""The routing engine for pathways and the cables in them (#534).

Phase 1 is the physical graph and a deterministic route search:

* ``build(layout)`` turns a layout's pathways into a ``Graph`` (``routing.graph``): ports at
  the mouths of fittings, runs, the ways through each fitting with their turns, risers, and
  drops into racks, in whole millimeters with stable ids;
* ``shortest(graph, a, b)`` finds the cheapest route between two racks (``routing.search``),
  by a total order, so the same layout and request always give the same route and the same
  ``stamp``;
* ``plan`` and ``iso`` draw the graph and its routes (``routing.views``).

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("TR", rect(0, 0, 8000, 4000), ceiling_mm=3000))
>>> cab = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> a, b = lay.place(cab, 1000, 1000), lay.place(cab, 6000, 1000)
>>> a.facility_id, b.facility_id = "A01", "A02"
>>> lay.pathways.append(Pathway("Tray", ((500, 1200), (7500, 1200)),
...                             product="generic:ladder-12x4", elevation_mm=2400))
>>> r = shortest(build(lay), "rack:A01", "rack:A02", slack_mm=3000)
>>> r.length_mm, r.rise_mm, r.keys
(11800, 800, ('rack:A01', 'pathway:Tray:1:s1', 'pathway:Tray:1:s2', 'rack:A02'))

The cable runs 5 m along the tray, drops 400 mm at each end and has 3 m of slack at each.
"""

from .graph import ALGORITHM_VERSION, Edge, Graph, Node, RoutingError, build
from .search import Cost, Route, shortest
from .views import iso, plan

__all__ = ["ALGORITHM_VERSION", "Cost", "Edge", "Graph", "Node", "Route", "RoutingError",
           "build", "iso", "plan", "shortest"]  # fmt: skip
