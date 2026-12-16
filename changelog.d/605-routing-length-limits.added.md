Length limits and severity classes in routing: `shortest(..., max_length_mm=)` and
`Request.max_length_mm` keep a cable's reach inside the search (labels carry their length, with
dominance pruning), so the route is the cheapest one within the limit rather than the cheapest
one and then a check, and `assign` names `length` when it blocks a cable; the exact model keeps
the limit too. Check rows in `data/routing_rules.toml` carry a `severity`: a `major` problem
still outranks any length, a `minor` one (lighting clearance) costs its `penalty_mm` (3 m)
instead, and narratives mark it "Problem (minor)". `ALGORITHM_VERSION` is 6 (stamps only).
