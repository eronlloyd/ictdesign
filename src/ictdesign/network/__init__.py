"""Networks built on the cabling and optical layers.

* ``subnet``: IPv4 and IPv6 subnet calculations
* ``ipam``: IP address plans: subnets sized from the hosts they serve and carved from a parent
  block, and any plan checked for overlaps, misplaced gateways and subnets too small (#391)
* ``pon``: PON systems and loss classes (GPON, XGS-PON), split plans as a graph, and the loss
  to every ONT
* ``topology``: logical networks tier by tier: oversubscription, redundant uplinks and VLANs
  checked, and the fiber their links light between places, for
  ``schematic.models.from_topology`` to draw
* ``rail``: rail-optimized GPU cluster fabrics after NVIDIA's DGX SuperPOD, two tiers or
  three, on one plane or two, sized as its reference architectures size them, with every
  generation from DGX H100 to Vera Rubin NVL72 in ``data/superpods.toml``
* ``frontend``: a GPU cluster's other fabrics: the converged Ethernet fabric for storage and
  in-band management, and the out-of-band network, sized as NVIDIA tabulates them
* ``su_cables``: the cords and optics one scalable unit of each NVIDIA DGX SuperPOD takes, by
  fabric, with how each count and part number is known (#1040)
* ``netbox``: a GPU cluster's fabrics as NetBox objects, down to every device, interface,
  transceiver and cable, with ports assigned as NVIDIA's reference architectures assign them
* ``clos``: leaf-spine (two-tier Clos) fabrics: oversubscription and equal-cost paths
* ``wireless``: wireless networks and distributed antenna systems: RF arithmetic, radio
  bands, coax, passive parts, antennas, passive DAS trees, indoor propagation, walls,
  predicted coverage and ERCES grading (#373)
* ``roadm``: ROADM networks: routes, filter chains, OSNR, latency, and span diagrams with
  power-level charts
"""
