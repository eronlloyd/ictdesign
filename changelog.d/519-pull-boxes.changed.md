A `PullBox` with no `size_mm` is sized from its conduit, 8 times the trade size rounded up to a
stock box, instead of always 300 mm. `pathways.drops.check` warns about a box shorter than its
conduit needs and one placed at a turn, and holds power conduit only to 360° of bends between
pull points (#519).
