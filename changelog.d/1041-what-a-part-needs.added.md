[`spaces.part_checks`](https://www.ictdesign.dev/reference/spaces/part_checks/) says what a part
of a catalog needs before a design uses it: a size and a source. `check_parts` warns of a missing
weight or load, so no total is short without saying so, and a fitted rack's own check now refuses
a part with no source (#1041)
