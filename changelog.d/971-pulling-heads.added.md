Pulling heads on cable assemblies: `Assembly.head` records the end the head is on, the maker's
diameter and the stations its plugs are staggered in, and `Assembly.cable_od_mm` the jacket's
diameter, both in an assembly's line (`od 10.7 mm, head A 50.8 mm`). Without a maker's figure,
`cabling.pulling` estimates the head from its plugs and cable (`pulling_head`), with the sizes
makers publish beside it (`pathways.grips`, `data/pulling_grips.toml`). The spec sheet lists the
head and the clear way it needs, and `assembly_drawing` and `head_drawing` draw it at 1:1.
`routing.tray_study` takes it from the assembly to set a tray's fill limit (#971).
