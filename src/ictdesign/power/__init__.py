"""Power for ICT designs: the circuits that feed network and IT equipment, and what they cost
upstream in supply, battery and heat (#324).

* ``conductors``: conductor sizes (AWG, kcmil, mm²) and materials (copper, tinned copper,
  aluminum, copper-clad aluminum and steel), their DC resistance, and a run's voltage drop:
  the one table of conductor data, which PoE, bonding and cable assemblies read too
* ``poe``: Power over Ethernet: each port's power after cable loss, a switch's PoE budget,
  supply and heat, and the heating of powered cable bundles. The endpoints it works on, PSE
  types, power classes, ports and switches, stay in ``copper.poe``.

Still to come, as #324 scopes them: rack branch circuits and PDUs, −48 V DC plants and their
batteries, rack-scale UPS and up, single-pair power over SPE, and fault managed power (NEC
Class 4).

Every quantity carries its unit in its name: ``_w``, ``_v``, ``_a``, ``_ohm``, ``_m``, ``_c``.
"""
