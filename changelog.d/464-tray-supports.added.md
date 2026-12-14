`pathways.components.check_supports` finds tray supports to check: a hanger rod through an
overhead keepout (a light, sprinkler, duct or beam) or another tray, and a fitting with no
support within 2 ft of each run (NEMA VE 2, needs validation). `rods()` places a trapeze's hanger
rods, `geometry.plan.inside` tests a point in a polygon, and `pathways.detail` rings the supports
to check in red (`problems=False` turns it off). The tray routing how-to gains a Supports section.
