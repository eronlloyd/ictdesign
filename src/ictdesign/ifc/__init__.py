"""IFC models of a layout, written and read through IfcOpenShell (work in progress for 0.6).

The plan is in `#354 <https://github.com/eronlloyd/ictdesign/issues/354>`_. A layout becomes an
IFC model in two steps: a pure part, with no dependency, that makes every mapping decision, and
thin adapters that hand the result to `IfcOpenShell <https://ifcopenshell.org/>`_:

* ``ifc.guid``: deterministic GlobalIds from element keys (``spaces.keys``);
* ``ifc.mapping``: the IFC class and predefined type of each part, per schema (IFC4X3_ADD2,
  with an IFC4 fallback to ``USERDEFINED``);
* ``ifc.model``: ``ifc_model(layout, plant)``, the whole model as plain data: spaces,
  pathways (segments, fittings, supports, J-hooks, waterfalls), cabinets with their devices
  and ports, and cables connected port to port and assigned to the segments they run in;
* ``ifc.write``: ``to_ifc`` and ``write_ifc``, the model as an IFC file, the same bytes for
  the same layout and ``issued`` time, crediting ictdesign.dev in its header.
* ``ifc.read``: ``read_ifc`` and ``from_ifc``, any IFC4 or IFC4X3 file back as that plain model,
  and ``layout_from_ifc`` and ``to_layout``, the layout and plant a file of the library's own
  came from, which write again to the same bytes.
* ``ifc.raised``: a raised floor's panels, pedestals and stringers, and its bonding grid, in that
  model and back.
* ``ifc.site``: ``site_layout`` and ``site_from_ifc``, an architect's or MEP model (rooms,
  columns, walls, shafts, ducts and the cable trays already there) as the site ``Layout`` a
  design is planned on, and ``building_from_ifc``, every floor of a building at once.
* ``ifc.beside``: ``write_ifc_beside``, a design as a file of its own that lies on the architect's
  model with nothing in it twice, and ``part_changes``, what changed between two issues of it.
* ``ifc.into``: ``add_to_ifc`` and ``write_ifc_into``, the same design written into the architect's
  own model, which keeps all it has.
* ``ifc.osp``: ``osp_model``, ``osp_to_ifc`` and ``write_osp_ifc``, a ``spaces.site.Site``'s
  outside plant (structures, poles and guys, ducts, strand, cables and splice closures) on the
  ``IfcSite`` itself.
* ``ifc.racks``: ``equipment_model``, ``rack_model`` and ``write_rack_ifc``, a rack-scale part or
  a whole fitted rack (``spaces.fitted_racks``).
* ``ifc.igz`` and ``ifc.mesh``: ``write_igz`` and ``write_obj``, any of these models as a native
  IngeTrazo document, or as a mesh for programs that don't read IFC.
* ``ifc.ids`` and ``ifc.ids_check``: IDS files, what a model must hold, written, read and checked
  against a model of any program.
* ``ifc.bcf``: BCF files, issues about a model with the elements and a camera, written and read.

>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> m = ifc_model(Layout(Floor("TR", rect(0, 0, 3000, 3000))))
>>> [(e.ifc_class, e.name) for e in m.spaces]
[('IfcSpace', 'TR')]

The adapters need the optional extra ``ictdesign[ifc]``. IfcOpenShell is LGPL-3.0-or-later; the
library does not include or ship it, and imports it only inside the functions that need it, so
``import ictdesign.ifc`` works without it.
"""

from types import ModuleType

from .guid import ALPHABET, NAMESPACE, from_uuid, global_id, to_uuid

__all__ = ["ALPHABET", "NAMESPACE", "from_uuid", "global_id", "require_ifcopenshell", "to_uuid",
           "ifc_model", "to_ifc", "write_ifc", "read_ifc", "layout_from_ifc",
           "site_layout", "site_from_ifc", "building_from_ifc",
           "floors_from_ifc"]  # fmt: skip


def require_ifcopenshell() -> ModuleType:
    """Import and return ``ifcopenshell``, or say which extra installs it.

    >>> import importlib.util
    >>> installed = importlib.util.find_spec("ifcopenshell") is not None
    >>> not installed or require_ifcopenshell().__name__ == "ifcopenshell"
    True
    """
    try:
        import ifcopenshell
    except ImportError as e:
        raise ImportError("IFC needs ifcopenshell: pip install ictdesign[ifc]") from e
    return ifcopenshell


from .model import ifc_model  # noqa: E402 (after require_ifcopenshell, which write imports)
from .read import layout_from_ifc, read_ifc  # noqa: E402 (as above)
from .site import building_from_ifc, floors_from_ifc, site_from_ifc, site_layout  # noqa: E402 (as above)
from .write import to_ifc, write_ifc  # noqa: E402 (as above)
