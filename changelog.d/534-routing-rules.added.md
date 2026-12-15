`routing.rules` and `routing.explain`, the routing engine's second phase (#534): rules from
`data/routing_rules.toml` (each with its kind and source, pending validation) as filters, costs
and checks. Hard rules take pathways through another trade's keep-out (ducts, beams, columns),
a power-shared pathway with no divider, and a plenum for a cable not listed for one out of the
search; a soft rule makes runs closer to power than the separation cost more; checks report
sprinkler and lighting clearances, rated barriers crossed with no sleeve (each crossing counted
as a penetration in the tie order), and unlisted outside plant cable run too far inside.
`shortest(..., rules=)` keeps them and records what they found on the route; `explain` gives
the narrative of a request as data and prose: the rules applied, what they pruned, and the best
alternatives with the part of the order each lost on. `Pathway.divider` marks a divided
`shared` pathway. The catalog gains fixtures S1 to S8.
