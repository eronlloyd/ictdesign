`planning.floor.fabrics`: lay the cables of several fabrics, such as production, storage and out-of-band
management, over one hall and turn them on and off. A hall's file gives each cable its `fabric`, takes
whole fabrics from map files that several halls share (`fabric_maps`), and names each `[[scenario]]`, a
list of the fabrics that are on. The search plans for every fabric together, the worst case, or for the
scenario it is given, and says which fabric adds most to a tray that is too full. `compare` puts the
scenarios side by side on one plan, `add_fabrics` draws each fabric on a layer of its own, and
`ictutils hall-plan` does both and lists every cable with its fabric. A how-to guide, [Lay several
fabrics over one hall](https://docs.ictdesign.dev/howto/fabric-maps/), goes with it (#980, #994).
