A split-ratio planner per serving area (#374, step 8): `network.pon.plan_area()` takes an
area's premises (or desks, for a passive optical LAN), take rate, growth, spare share and the
distance to its farthest unit, and weighs each split ratio (1:8 to 1:64 by default) against the
PON class: whether a balanced split at that distance closes the budget in both directions and
its reach, whether the nearest units would need an attenuator, and the splitters, OLT ports
(from filled in order to one per splitter) and fill it gives. It picks the largest ratio that
fits unless one is given. `plan_areas()` plans several areas and sums their splitters, ports
and subscribers.
