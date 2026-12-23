"""Power for ICT designs: the circuits that feed network and IT equipment, and what they cost
upstream in supply, battery and heat (#324).

* ``conductors``: conductor sizes (AWG, kcmil, mm²) and materials (copper, tinned copper,
  aluminum, copper-clad aluminum and steel), their DC resistance, and a run's voltage drop:
  the one table of conductor data, which PoE, bonding and cable assemblies read too
* ``ampacity``: what an insulated conductor may carry (NEC 310.16), corrected for the room
  and for conductors together, held to its terminations, with NEC 240.4(D)'s limits on
  small conductors' protection, and the smallest conductor for a load
* ``batteries``: battery strings and their discharge tables: runtime at a load, corrected
  for temperature and aging (IEEE 485 practice), and the strings a runtime needs
* ``circuits``: branch circuits shaped as NetBox power feeds: available power, standard
  breaker and fuse ratings by NEC edition, current, voltage drop and what fails, and a rack's
  draw on its A and B feeds; NEC 2026, 2023 and 2020, with each conductor's ampacity checked
* ``dc``: −48 V and 380 V DC plants, their rectifiers and battery string, and whether each
  fused feed keeps its equipment inside ETSI EN 300 132-2's or -3's voltage window
* ``netbox``: power as NetBox keeps it: power panels, feeds and power cables from a feed to a
  PDU and from its outlets to each power supply, with each feed's allocated draw and a check
  that a device's supplies reach two feeds; the TRACE power plane reads into it
* ``ocp``: OCP Open Rack V3 48 V racks: the busbar's voltage options, the power shelves with
  a rectifier spare, and each node's current against its input connector
* ``ups``: rack-scale UPS: operating modes and their IEC 62040-3 classes, module redundancy
  (N+1, 2N), efficiency, loading from racks, PoE budgets and circuits, and battery runtime
* ``generator``: a small building's standby generator: its running load, the hardest starting
  step, and how long its fuel lasts
* ``fmp``: fault managed power (NEC Class 4, Article 726): VoltServer's transmitters and
  receivers, and whether each link's cable, conductor, run and load are inside the code's
  limits and the equipment's, with NEC 2023 and 2026's differences
* ``limited``: NEC Class 2 and Class 3 power-limited sources, their voltage and power limits,
  and the power one circuit brings its load over a run
* ``podl``: Power over Data Lines on single-pair Ethernet (IEEE 802.3bu and 802.3cg): its
  classes, and whether a PD gets its power over a run of one pair
* ``poe``: Power over Ethernet: each port's power after cable loss, a switch's PoE budget,
  supply and heat, and the heating of powered cable bundles. The endpoints it works on, PSE
  types, power classes, ports and switches, stay in ``copper.poe``.

Still to come, as #324 scopes them: row and room UPS, and OCP battery backup units.

Every quantity carries its unit in its name: ``_w``, ``_v``, ``_a``, ``_ohm``, ``_m``, ``_c``.
"""
