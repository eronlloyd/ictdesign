Rules per cable (`routing.assign`): each `Request` now carries its own NEC `listing` (judged by
`Rules.for_listing`, so a plenum-rated and a riser-rated cable in one assignment each keep their
own rules) and a `segregation` class (a run never carries two classes unless its pathway has a
divider; new rule row `segregation`, also kept by the exact model). Rated walls with their
sleeves (`layout.barriers`, `layout.pathway_items`) and plenums (new `Layout.plenums`) are read
from the layout. Every routing rule row names its `edition` and `validated_by`;
`routing.rules.unvalidated()` lists the rows still to check, a count each release reports. Every
data row a route reads (`routing.graph.DATA_FILES`, tray fill rules), the layout's keep-outs,
barriers, plenums and pathway items now go into each graph's stamp.
