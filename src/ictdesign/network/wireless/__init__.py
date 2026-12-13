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
* ``problems``: the ``Problem`` every wireless check reports

Propagation, coverage and ERRCS grading follow in 0.5.3
(issue #373). Every quantity carries its unit in its name: ``_dbm``, ``_dbi``, ``_db``,
``_mhz``, ``_hz``, ``_m``, ``_k``.
"""
