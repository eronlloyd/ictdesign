"""Electronic security systems (ES&S) design: door openings and their hardware first, then
video, access control, intrusion and perimeter detection (#412).

* ``doors``: openings (size, rating, handing), hardware items by BHMA category and grade, lock
  functions and finishes, and hardware sets in schedule order
* ``products``: your own maker-and-model products as ``[[product]]`` rows, checked against the
  generic BHMA rows and turned into hardware set lines, with an electrified item's voltage,
  current and fail mode
* ``schedule``: a project's door schedule, its openings and sets, and the checks that they
  agree and that each set is complete
* ``egress``: egress and fire door rules for locked openings, each citing its clause
* ``fit``: hardware that fits its door, accessible heights, and the schedule checked against
  the plan's ``spaces.walls`` openings (size, leaves and hand)
* ``sheets``: the door schedule and hardware set tables (SVG, PDF, CSV) and a door plan with
  swings and tags
* ``locks``: electrified locking devices and what each draws at its lock voltage, held and as
  it moves, from your products or generic planning loads
* ``lock_power``: lock power supplies and their fused circuits: held load, inrush, voltage at
  the farthest lock and battery standby for a UL 294 level
* ``wiring``: the conductors each door device takes, cables one per device or composite, the
  cable schedule, and a door's wiring detail in elevation
* ``riser``: a building's system floor by floor (panels, supplies, cameras, head end), its
  riser drawing, its security VLANs as ``network.ipam`` needs, and its NetBox devices
* ``access``: access controlled doors, their readers and links (OSDP, Wiegand), the points
  each door takes and whether a controller's ports and licensed doors hold them
* ``intrusion``: intrusion sensors on zones, zones in partitions, a panel's zones, partitions
  and auxiliary power, entry and exit delays (ANSI/SIA CP-01) and motion coverage of a room
* ``perimeter``: a fence split into detection zones, gates and vehicle barriers with ASTM F2656
  ratings, clear zones beside the fence and the standoff from a building
* ``analysis``: adversary path analysis the EASI way (chance of interruption, critical detection
  point), the most vulnerable path through a site's layers, and the path analysis sheet
* ``ifc``: doors (with their electrified hardware), security devices, fences and vehicle
  barriers as IFC elements, in IFC4X3 and IFC4
* ``video``: camera field of view, pixel density at a distance, the farthest distance for each
  observation task (DORI), and what a mounted camera sees of a standing person along the floor
* ``recording``: storage each camera's stream fills over its retention, a recorder's usable
  capacity after RAID, and the streams' load on its uplink
* ``coverage``: each camera's field of view on the plan in DORI bands, cut short behind walls
  and columns, the share of a room served at a task, its gaps, and a coverage plan
* ``lighting``: whether a scene's light lets a camera serve its task, in color, monochrome or
  by its own infrared, and whether that infrared reaches the task's band

Code values the package rests on are planning values: every data row carries
``needs_validation`` until it has been checked against the edition it cites (IBC 2021 for
egress).
"""
