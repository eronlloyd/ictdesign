"""Calculations and reference data for ICT design.

Subpackages:

* ``pathways``: conduit fill, cable tray fill and load, pulling tension, duct banks, microtrenches
* ``cabling``: cable types and lines, assemblies and channels, connectors and panels, polarity,
  fiber splices
* ``optical``: fiber classes and optical loss and power budgets
* ``copper``: twisted-pair categories and coaxial cables, with their limits across frequency
* ``power``: Power over Ethernet budgets and bundle heating, with DC, UPS and fault managed
  power to come
* ``network``: IPv4 and IPv6 subnets, GPON split plans, leaf-spine fabrics, and wireless
  (RF arithmetic and radio bands, for DAS and Wi-Fi design)
* ``security``: electronic security design, starting with door openings and hardware sets
* ``spaces``: racks and cabinets, with NetBox DCIM names
* ``av``: audiovisual rooms, with their surfaces, occupant loads and divisible room states
  (in progress for 0.6)
* ``geometry``: circle packing for cable cross-sections
* ``draw``: drawings described once and written as SVG, PDF or DXF, and network topologies
* ``schematic``: single line diagrams and schematics, drawn by adding elements one after
  another
* ``ifc``: IFC models of a layout through IfcOpenShell (optional extra ``ictdesign[ifc]``, in
  progress for 0.6)

The package has no runtime dependencies. ``draw`` writes SVG with the standard library; its PDF
and DXF outputs need the optional extras ``ictdesign[pdf]`` (reportlab) and
``ictdesign[dxf]`` (ezdxf).

Every error the library raises for a value it rejects is an ``ICTDesignError`` (a
``ValueError``), from ``ictdesign.errors``; each module raises its own subclass of it.
"""

from .errors import ICTDesignError

__version__ = "0.5.1"
__release_date__ = "2026-12-13"  # this version's date in CHANGELOG.md, set with the version
__all__ = ["ICTDesignError", "__version__", "__release_date__"]
