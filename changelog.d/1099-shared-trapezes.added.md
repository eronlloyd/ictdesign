`pathways.trapezes`: a layout's trapezes as strut frames. With `share=True`, trays and conduit that
line up side by side or one above another hang from one trapeze with a strut for each height, in
`trapezes`, `pathways.assemblies.bom` and `pathways.components.check_supports`. `check_trapezes`
loads each tray to its full rating, or with a cable plan's cables, and checks every strut, rod and
anchor. [Count what a room's trays are made of](https://www.ictdesign.dev/howto/pathway-assemblies/)
shows it (#1099, step 3).
