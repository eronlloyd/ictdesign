Tray studies: `routing.tray_study` puts cable assemblies on given A-to-B routes, each a list of
tray nodes (the centerpoint of every end of a tray section or fitting, and every waterfall over
a rack, `tray_nodes`), in one level of tray or more. `add_level`, `remove_level`, `move`, `put`
and `spread` give new cases, `compare` sets two side by side, and `problems` names overfull
levels, assemblies too short for their route, racks that do not face the edge of their tray, and
trays where a pre-connectorized trunk's pulling grip has no room over the cables.
`routing.branches` follows one rack's cables outward: every tray they turn onto is a branch,
every assembly a flow with its own share of the fill. `routing.branch_views` draws them over the
floor plan with the tray's cross-section at each branch point (`branch_plan`), unrolled as a
Sankey diagram (`branch_diagram`), one section alone (`branch_section`), and the tray nodes
numbered (`tray_node_plan`). A new guide, "Follow cables from one rack through every tray
branch", shows them (#969).
