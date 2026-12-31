"""Cabling: what joins one equipment port to another.

* ``cables``: cable types, cable lines, weights and tension limits
* ``bends``: least bend radius installed and while pulling, drawn to scale, and a gauge to
  print at full size for field checks
* ``assemblies``: patch cords, trunks, breakouts and hybrid cables with NetBox cable profiles
* ``build``: assemblies from one line of text, or built element by element like a schematic
* ``catalog``: catalogs of assemblies and channel kits, with spec sheets and part numbers
* ``products``: assemblies as products you can buy, in the lengths they are sold in, at your prices
* ``constructions``: fiber cables by construction and fiber count, with cross-sections
* ``osp``: outside plant cable types and where each may go: duct, microduct, lashed,
  self-supporting or buried
* ``connectors``: connector footprints, port layouts and patch panel faces
* ``connections``: cables between ports, with lane-by-lane traces and duplex polarity
* ``channels``: whole channels through assemblies and the parts that join them: checks, loss
  budgets and drawings
* ``chain``: channels from lines of text, one item a line, or chained item by item
* ``polarity``: array polarity methods A, B, C, U1 and U2
* ``crossconnect``: cross-connect drawings between racks
* ``patching``: cross-connects from lines of text, the racks then a line for each cable
* ``trace``: TRACE records of rack connections, their checks, schedule and path traces
* ``racksheet``: TRACE rack sheets, drawn to scale from a record
* ``details``: TRACE detail sheets, port by port where a rack sheet is too small
* ``splices``: fiber color code, splice plans, schedules and splice diagrams
* ``functions``: jacket colors by cable function, from OCP's cable color schema
* ``splicing``: splice plans from lines of text, the cables then a line for each run
* ``horizontal``: telecommunications outlets placed on a floor, their faceplates and jacks,
  and work area checks
* ``devices``: devices at outlets (phones, cameras, card readers, access points), the access
  switches they are patched to and each switch's PoE budget from the model
* ``enclosures``: splice closures, wall-mount telecommunications enclosures and ZDA enclosures
  placed on a floor, with their capacity checked
* ``labels``: the ANSI/TIA-606 labels of a floor's outlets, jacks, cables, pathways, firestop,
  bonding, entrance and enclosures, checked and exported for a label printer
* ``listings``: NEC cable listings (CMP, CMR, OFNP...), the space each is listed for and the
  listings each may replace
"""
