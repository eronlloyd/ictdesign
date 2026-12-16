Diverse routes (`routing.diverse`, `routing.fail`). Every edge of the routing graph now carries
its shared-risk tags (`Edge.risks`: tray run, fitting, riser, a hanger shared by stacked tiers,
a wall between spaces, the room), and `diverse(graph, a, b, by="edge" | "node" | "risk", n=2)`
finds two or more routes between the same racks together, as one minimum-cost flow
(Suurballe/Bhandari, never one route and then a second around it), or with the exact model
(the `exact` extra) for node and risk diversity; where no fully diverse set exists it shares the
fewest groups and names them. `fail(graph, routes, risk)` reports the routes one lost tray, room
or hanger cuts and how each is rerouted. A rack under a second tray, clear of the first, now gets
a waterfall on it too, so it can be fed from both. Catalog rows D1 to D4. `ALGORITHM_VERSION` 5.
