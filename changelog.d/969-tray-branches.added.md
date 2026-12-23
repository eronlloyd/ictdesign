Tray studies: `routing.tray_study` puts cable assemblies on given A-to-B routes, each a list of
tray nodes (the centerpoint of every end of a tray section or fitting, and every waterfall over
a rack, `tray_nodes`), in one tray tier or more. `add_tier`, `remove_tier`, `move`, `put`
and `spread` give new cases, `compare` sets two side by side, and `problems` names overfull
tray tiers, assemblies too short for their route, racks that do not face the edge of their tray, and
trays where a pre-connectorized trunk's pulling grip has no room over the cables. Each load has a
`phase`, so `by_phase`, `fills`, `branches` and `problems` show a tray as any phase of the buildout
leaves it, or with everything in.
`routing.branches` follows one rack's cables outward: every tray they turn onto is a branch,
every assembly a flow with its own share of the fill. `routing.branch_views` draws them over the
floor plan, each cross, tee and bend one fitting with openings as wide as its trays, with the
tray's cross-section at each branch point (`branch_plan`) and each tray tier's flows and sections on
PDF layers of their own, and optionally each tray's fill from rack to rack (`densities=True`),
unrolled as a Sankey diagram (`branch_diagram`), one section alone (`branch_section`), and the tray nodes
numbered (`tray_node_plan`). `routing.tray_coils`
counts slack coiled at a point of a tray in its fill and height (`coil_piles`), says when a pile
stands out of the tray or blocks a pulling grip, and draws it in plan and section (`coil_views`), on
the other cables or under them with what stands in the way of taking it out.
A new guide, "Follow cables from one rack through every tray
branch", shows them (#969). Every section says in words whether its fill is over or under the limit
and the target. `pathway_components.toml` gains the 30 in ladder tray, `ladder-30x4`.
`routing.tray_records` reads a whole study from one JSON file (the `tray-study` record, with its
JSON Schema): the racks, trays, assemblies, and each cable's equipment and ports, which add the
length inside the racks and find ports used twice. `routing.tray_report` draws the study as a
sheet set, and `ictutils tray-study hall.json -o report.pdf` does both. The guide "Report on cable
trays from one JSON file" lists the data to gather.
