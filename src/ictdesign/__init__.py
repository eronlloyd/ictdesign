"""Calculations and reference data for ICT design.

Subpackages:

* ``pathways``: conduit fill, cable tray fill and load, pulling tension, duct banks, microtrenches
* ``supports``: strut channel framing that hangs trays, conduit and equipment overhead, and
  racking that carries them from the floor, with load checks and the loads for the engineer
* ``cabling``: cable types and lines, assemblies and channels, connectors and panels, polarity,
  fiber splices
* ``optical``: fiber classes and optical loss and power budgets
* ``copper``: twisted-pair categories and coaxial cables, with their limits across frequency
* ``power``: Power over Ethernet budgets and bundle heating, conductors and ampacity, branch
  circuits and overcurrent protection, DC plants, batteries and UPS, PoDL and fault managed
  power
* ``network``: IPv4 and IPv6 subnets, PON split plans, leaf-spine and rail-optimized fabrics,
  ROADM paths, GPU cluster builds for NetBox, and wireless (RF arithmetic, radio bands,
  passives and antennas, for DAS and Wi-Fi design)
* ``security``: electronic security design, starting with door openings and hardware sets
* ``spaces``: racks and cabinets and their views, floors and data halls laid out with spaces,
  grids, rows and pathways, cable routes, bonding, backbones and capacity plans, with NetBox
  DCIM names
* ``modules``: rows, pods and hall blocks defined once and stamped many times, turned and
  mirrored, into a floor layout
* ``planning``: data halls planned from a compute requirement, test fits, failure graphs and
  sweeps
* ``parts``: detailed plugs, joins and transceiver form factors for drawings
* ``av``: audiovisual rooms, with their surfaces, occupant loads and divisible room states
  (in progress for 0.6)
* ``geometry``: circle packing for cable cross-sections
* ``draw``: drawings described once and written as SVG, PDF, PNG or DXF, and network
  topologies
* ``schematic``: single line diagrams and schematics, drawn by adding elements one after
  another
* ``refsheets``: one-page reference sheets drawn from the library's models and data
* ``ifc``: IFC models of a layout through IfcOpenShell (optional extra ``ictdesign[ifc]``, in
  progress for 0.6)

Top-level modules: ``identifiers`` (TIA-606 identifiers), ``lines`` (the one-line text
formats' words and errors), ``serialize`` (records as JSON, with schemas), ``units``
(conversions) and ``errors``. ``ictutils`` (``python -m ictdesign``) is the command line.

The package has no runtime dependencies. ``draw`` writes SVG with the standard library; its PDF
and DXF outputs need the optional extras ``ictdesign[pdf]`` (reportlab) and
``ictdesign[dxf]`` (ezdxf).

Every error the library raises for a value it rejects is an ``ICTDesignError`` (a
``ValueError``), from ``ictdesign.errors``; each module raises its own subclass of it.
"""

from .errors import ICTDesignError

__version__ = "0.6.1"
__release_date__ = "2026-12-26"  # this version's date in CHANGELOG.md, set with the version
__all__ = ["ICTDesignError", "__version__", "__release_date__"]
