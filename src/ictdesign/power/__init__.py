"""Power for ICT designs: the circuits that feed network and IT equipment, and what they cost
upstream in supply, battery and heat (#324).

* ``conductors``: conductor sizes (AWG, kcmil, mm²) and materials (copper, tinned copper,
  aluminum, copper-clad aluminum and steel), their DC resistance, and a run's voltage drop:
  the one table of conductor data, which PoE, bonding and cable assemblies read too
* ``circuits``: branch circuits shaped as NetBox power feeds: available power, standard
  breaker and fuse ratings by NEC edition, current, voltage drop and what fails, and a rack's
  draw on its A and B feeds
* ``dc``: −48 V DC plants, their rectifiers and battery string, and whether each fused feed
  keeps its equipment inside ETSI EN 300 132-2's voltage window
* ``poe``: Power over Ethernet: each port's power after cable loss, a switch's PoE budget,
  supply and heat, and the heating of powered cable bundles. The endpoints it works on, PSE
  types, power classes, ports and switches, stay in ``copper.poe``.

Still to come, as #324 scopes them: ampacity, battery runtime, rack-scale UPS and up,
single-pair power over SPE, and fault managed power (NEC Class 4).

Every quantity carries its unit in its name: ``_w``, ``_v``, ``_a``, ``_ohm``, ``_m``, ``_c``.
"""
