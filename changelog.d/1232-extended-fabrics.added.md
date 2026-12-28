`network.rail.superpod(..., extend=True)` builds compute fabrics past the largest size a DGX SuperPOD
generation is published for, in three tiers with spines shared between scalable units
(`rail_optimized(sus_per_group=...)`). The data hall planner (`planning.case`, `ictutils plan`) uses
it, so halls of more than 256 DGX B200 nodes or 2,304 GB200 nodes can be planned, up to 8,192
and 9,216. Those values say they are for the network's designer to confirm (#1232).
