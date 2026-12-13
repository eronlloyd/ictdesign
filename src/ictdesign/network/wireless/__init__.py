"""Wireless and distributed antenna systems (DAS): radio treated the way the library treats
fiber, as a chain of parts with losses, checked against cited limits.

* ``rf``: power in dBm and milliwatts, EIRP and ERP, kTB noise floors, noise figure cascades
  (Friis), SINR, and field strength in dBµV/m
* ``bands``: public safety, FirstNet, cellular, CBRS and Wi-Fi bands, with their edges and
  the rule that defines each

Passive parts, antennas, DAS trees, propagation, coverage and ERRCS grading follow in 0.5.3
(issue #373). Every quantity carries its unit in its name: ``_dbm``, ``_dbi``, ``_db``,
``_mhz``, ``_hz``, ``_m``, ``_k``.
"""
