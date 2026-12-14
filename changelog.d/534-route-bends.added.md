`routing.bends(route)` lists the bends along a route as vertices, `B1`, `B2`, … from its
start (#534): where each sits on the cable, how far it turns in which plane, its inside radius,
its distance along the route, the margin it leaves the cable's bend radius and the damage risk
that gives (`ok`, `near`, `tight`, `square`, or `free` in free air), and for a fiber category
the most loss its macrobending can add, bounded from the category's limits in
`data/fibers.toml` (`loss_db` sums them). `routing.plan` and `routing.iso` mark each bend at its
vertex, colored by risk and tagged with its name, radius, margin and loss; a tag with no room
beside its mark moves to the first clear place round it, with a callout line back.
