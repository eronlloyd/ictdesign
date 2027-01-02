"""The routing engine for pathways and the cables in them (#534).

Phase 1 is the physical graph and a deterministic route search:

* ``build(layout)`` turns a layout's pathways into a ``Graph`` (``routing.graph``): ports at
  the mouths of fittings, runs, the ways through each fitting with their turns, risers, and
  drops into racks, in whole millimeters with stable ids;
* ``shortest(graph, a, b)`` finds the cheapest route between two racks (``routing.search``),
  by a total order, so the same layout and request always give the same route and the same
  ``stamp``, and never takes a turn tighter than the cable's bend radius, nor a square one;
* ``assign(graph, layout, requests)`` routes many cables into the room there is, and names the
  ``Bottleneck`` runs that can't hold the cables that must pass them (``routing.assign``,
  ``routing.bottleneck``);
* ``bends(route)`` lists the bends along a route as vertices (``routing.bends``): where each
  is, its radius, the margin it leaves the cable, its damage risk and, for fiber, the most
  loss it can add;
* ``horizontal.route(layout, zones, runs)`` routes each outlet's cables from its room
  through tray, J-hook runs given by their ends and open ceiling, under the ceiling zones'
  stated assumptions (``routing.horizontal``);
* ``diverse(graph, a, b, by=...)`` finds two or more routes between the same racks that share
  no edge, junction or shared-risk group (tray run, fitting, riser, hanger, wall, room), found
  together; ``fail(graph, routes, risk)`` says what losing one takes out and how each cut route
  goes round it (``routing.diverse``);
* ``plan`` and ``iso`` draw the graph and its routes, each bend marked by risk
  (``routing.views``);
* ``demand.demand(topology)`` gathers a fabric's links between racks into bundles of one
  preterminated part each, and ``demand.plan(graph, layout, need)`` routes them, splits a
  bundle only where it has no room whole, keeps each within its optic's reach and the longest
  stock length, cuts each to stock (``data/stock_lengths.toml``) and bills the parts
  (``routing.demand``);
* ``dressing.dress(assignment, layout)`` lays each tray's cables out across it: lanes by
  kind, each cable on the side it leaves by so it drops off without crossing the cables that
  stay, layers with the first to drop on top, and fill by section between drop-offs;
  ``dressing.section_view`` draws the cross-section at a point (``routing.dressing``);
* ``fitting_fill.fitting_fills(assignment, layout)`` measures the tees, crosses, risers and
  waterfalls the cables pass, each at its fullest point, and ``fitting_fill.check`` warns of the
  ones over their limit (``routing.fitting_fill``);
* ``branches.branches(assignment, layout, start)`` follows the cables of one rack outward: a
  branch for each tray they turn onto, each cable type a flow of its own, with the tray's fill
  in every step (``routing.branches``); ``branch_views`` draws them over the plan, or unrolled
  as a Sankey diagram, with a cross-section where each branch begins (``routing.branch_views``);
* ``tray_study.tray_study(layout, assemblies, routes, loads)`` puts cable assemblies on routes
  given by their tray nodes, in one tray tier or more, and shows what adding a tray tier
  or moving a quantity does to the congestion (``routing.tray_study``);
  ``tray_coils.coil_piles`` counts the slack coiled in them, in fill and in height
  (``routing.tray_coils``);
* ``review.review(narrative, decision, reason, ...)`` records a person's verdict on a route
  with its stamp and narrative, and ``review.log``/``review.read`` keep them as JSON lines
  (``routing.review``); ``bench.measure`` times the engine on generated halls and counts the
  states its searches settle (``routing.bench``, ``core.counting``);
* ``site.build(site)`` makes the routing graph of a site's outside plant: a node for each
  structure, pole, building and site space, a run for each duct route and span, each tagged
  with its systems as shared risks; ``site.route`` and ``site.diverse_routes`` route between
  them by name and ``site.placement`` places an outside plant cable on the way
  (``routing.site``);
* ``verify(route, layout)`` checks a finished route with none of the search's code: connected,
  ends at its racks, its length, no square turn, every bend radius, no pruned edge
  (``routing.verify``).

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
(12092, 800, ('rack:A01', 'pathway:Tray:1:s1', 'pathway:Tray:1:s2', 'rack:A02'))
>>> r.turns
(('rack:A01', 90, 101), ('rack:A01', 90, 152), ('rack:A02', 90, 152), ('rack:A02', 90, 101))

The cable runs along the tray and has 3 m of slack at each end. At each rack it never turns a
square corner: it leaves the centerline 152.4 mm before the rack's center and sweeps across
to the tray's edge round that radius (239 mm), bends over the waterfall's 4 in (101.6 mm)
curve (160 mm) and drops to the top of the cabinet, 400 mm below the tray (298 mm more). The
run between the sweeps is 5 m less two of them: 4695 mm, so 12090 mm in all, give or take a
millimeter at each edge's rounding. Every turn keeps its radius: a cable whose least bend
radius is more than 101 mm finds no route here (``shortest(..., cable=...)``).
"""

from .assign import Assignment, Fill, Placed, Request, assign
from .bends import BendPoint, bends, loss_db
from .bottleneck import Bottleneck
from .diverse import Diverse, Failure, diverse, fail
from .explain import Alternative, Narrative, explain
from .graph import ALGORITHM_VERSION, Edge, Graph, Node, RoutingError, build
from .horizontal import CeilingZone, HookRun, Horizontal
from .ranked import ranked
from .rules import Barrier, Finding, Plenum, Rules
from .search import Cost, Route, shortest
from .verify import verify, verify_assignment
from .views import (
    congestion,
    congestion_map,
    fill_frames,
    fills,
    horizontal_frames,
    horizontal_plan,
    iso,
    plan,
    slack_plan,
)

__all__ = ["ALGORITHM_VERSION", "Alternative", "Assignment", "Barrier", "BendPoint",
           "Bottleneck", "CeilingZone", "Cost", "Diverse", "Edge", "Failure", "Fill", "Finding",
           "Graph",
           "HookRun", "Horizontal", "Narrative", "Node", "Placed", "Plenum", "Request", "Route",
           "Rules", "RoutingError", "assign", "bends", "build", "congestion", "congestion_map",
           "diverse", "explain", "fail",
           "fill_frames", "fills", "horizontal_frames", "horizontal_plan", "iso", "loss_db", "plan",
           "ranked", "shortest", "slack_plan", "verify", "verify_assignment"]  # fmt: skip
