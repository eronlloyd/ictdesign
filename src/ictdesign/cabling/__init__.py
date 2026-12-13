"""Cabling: what joins one equipment port to another.

* ``cables``: cable types, cable lines, weights and tension limits
* ``assemblies``: patch cords, trunks, breakouts and hybrid cables with NetBox cable profiles
* ``build``: assemblies from one line of text, or built element by element like a schematic
* ``hybrids``: deprecated; a hybrid cable is an assembly with ``power`` now
* ``connectors``: connector footprints, port layouts and patch panel faces
* ``connections``: cables between ports, with lane-by-lane traces and duplex polarity
* ``channels``: whole channels through assemblies and the parts that join them: checks, loss
  budgets and drawings
* ``chain``: channels from lines of text, one item a line, or chained item by item
* ``polarity``: array polarity methods A, B, C, U1 and U2
* ``crossconnect``: cross-connect drawings between racks
* ``patching``: cross-connects from lines of text, the racks then a line for each cable
* ``trace``: TRACE records of rack connections, their checks, schedule and path traces
* ``splices``: fiber color code, splice plans, schedules and splice diagrams
* ``splicing``: splice plans from lines of text, the cables then a line for each run
"""
