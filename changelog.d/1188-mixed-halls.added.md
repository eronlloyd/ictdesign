Data halls that mix several kinds of block, such as GPU pods in deep liquid-cooled cabinets beside storage
and general compute rows. Each `[[block]]` in a hall's file has its own cabinet, make-up and count: exactly
so many, at least so many, or as many as fit. A `[[block_rule]]` keeps kinds together or apart, with the
reason. `planning.floor.mixed_fit` fits them all at once, with every aisle as wide as its stricter side
needs, and a hall that can't hold what was asked for says which kind falls short. Cables run between kinds
in the shared trays, a phase can open one kind before another, and the plan, results, scorecard, parts, IFC
and NetBox files say which kind each pod is. `planning.floor.block_totals` adds up power, cooling and weight
by kind ([guide](https://www.ictdesign.dev/howto/mixed-halls/)) (#1188, #994, #980).
