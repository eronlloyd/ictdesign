"""Wireless and distributed antenna systems (DAS): radio treated the way the library treats
fiber, as a chain of parts with losses, checked against cited limits.

* ``rf``: power in dBm and milliwatts, EIRP and ERP, kTB noise floors, noise figure cascades
  (Friis), SINR, and field strength in dBµV/m
* ``bands``: public safety, FirstNet, cellular, CBRS and Wi-Fi bands, with their edges and
  the rule that defines each
* ``passives``: generic 50 Ω coax by nominal size, splitters, couplers and hybrid combiners,
  with their loss at a frequency and the power and PIM ratings a design is checked against
* ``antennas``: generic ceiling omni, panel, sector, Yagi and dipole types with a simple
  pattern model, gain toward any direction or point, and MSI (Planet) pattern files read
  and written
* ``das``: passive DAS trees from a source through coax, splitters, couplers, pads and in-line
  two-ports to antennas, with downlink and uplink levels at every node, couplers balanced for
  an even spread, and the checks a design review makes
* ``propagation``: indoor path loss: free space (ITU-R P.525), ITU-R P.1238 site-general with
  its fitted ranges and floor losses, log-distance and multi-wall, never P.1238 with walls
* ``materials``: ITU-R P.2040 building materials, the loss through a wall of one, and walls on a
  floor plan that a path crosses
* ``placement``: the tree's antennas on the floor plan, with height, facing and tag
* ``coverage``: the predicted coverage grid on a floor, best server, downlink and uplink per
  cell, the share above a threshold (of the floor or its critical areas, with a fade margin),
  and calibration from measured points
* ``erces``: emergency responder communication enhancement system (ERCES, formerly ERRCS)
  profiles (IFC 2021 section 510, NFPA 1225 chapter 18), the acceptance test grid, grading of
  predicted or measured readings, and the plan review's checks
* ``heatmap``: the coverage grid drawn on its floor in bands from the threshold up, with walls,
  antennas, critical areas and a legend, on its own or as a layer of ``spaces.floor``'s plan
* ``wifi``: Wi-Fi access point types with their radios, placed on the plan as devices at
  outlets (``cabling.devices``), patched and powered from the model, and their schedule
* ``rfof``: analog RF over fiber links (the optical leg of an active DAS, a remoted donor
  antenna): optical and RF budgets, noise figure from thermal, shot and RIN noise, intercept
  and SFDR, modulation depth and clipping, dispersion, fading and return loss, the longest
  fiber and what sets it, and uplink noise rise at the head-end
* ``problems``: the ``Problem`` every wireless check reports

A tree's block diagram is ``schematic.rf.block_diagram``. Every quantity carries its unit in
its name: ``_dbm``, ``_dbi``, ``_db``, ``_mhz``, ``_hz``, ``_m``, ``_k``.
"""
