Medium-voltage sources for an 800 V DC hall (#936): `power.ocp.mv_feed` shares the pods' DC loads
among solid state transformers, with a spare and a list of what was assumed,
`schematic.models.from_mv_feed` draws the single line, `schematic.MvSource` is its source block, and
`PodService.dc_kw` gives a planned pod's DC load. See
[Feed the DC at medium voltage](https://www.ictdesign.dev/howto/power-and-cooling/#feed-the-dc-at-medium-voltage).
