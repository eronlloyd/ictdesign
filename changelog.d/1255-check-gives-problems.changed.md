`check()` now always returns a list of problems. The ones that returned figures too have names of
their own: `Circuit.calculate`, `racks.rack_report`, `topology.topology_report`, `backbone.backbone_report`,
`bonding.bonding_report`, `otdr.draw.grade_events`, and `calculate` in `power.ups`,
`power.generator`, `power.ocp`, `optical.dispersion`, `optical.osnr`, `copper.transmission` and
`pathways.managers`. The old names work until 0.8, with a warning (#1255).
