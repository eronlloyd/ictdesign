"""What holds trays, conduit and equipment overhead, from the parts up.

* ``supports.strut``: channel profiles, threaded rods, channel nuts and anchors, with their
  sections, weights and rated loads;
* ``supports.frames``: ``Member``, ``Hanger``, ``Joint`` and ``Seat`` put together as a
  ``Frame``, with its cut list and its parts for ``parts.assembly.bom``;
* ``supports.checks``: the load on every member, joint, rod and anchor of a frame, what is over
  its rating, and the anchor loads the structural engineer needs;
* ``supports.grids``: ceiling grids of channel on rods, laid out around columns and beams, and
  bridges from beam to beam; ``supports.frame_views`` draws a frame in plan;
* ``supports.makers_grids``: structural ceilings sold as a system, by their makers' ratings, and
  which of them hold a set of loads;
* ``supports.racking`` and ``supports.racking_views``: racking of steel posts and beams that stands
  on the floor and carries the trays over a pod, its checks and its drawing;
* ``supports.device_mounts``: the boxes, brackets, screws and anchors that hold audiovisual and
  security devices.

Results are a design aid. The building's structure, seismic bracing and the final choice of
anchors stay with the structural engineer.
"""
