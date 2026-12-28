A hall's list of parts counts the rods and clamps that hold each trapeze. It counted 3/8 in rods for all of
them, even where `pathways.trapezes.fit_trapezes` and `PowerCooling.supports` pick larger ones for the
busways. `planning.floor.quantities.quantities` and `planning.floor.hall_parts.materials` now pick them
too, and `occurrences`, `bom`, `bom_table` and `bom_drawing` in `pathways.assemblies` take the trapezes to
count as `hung=`. `bom_table` and `bom_drawing` take `share=` as well. See
[Put power and cooling on a hall plan](https://docs.ictdesign.dev/howto/power-and-cooling/) (#1208).
