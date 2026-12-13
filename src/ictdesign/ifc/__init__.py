"""IFC models of a layout, written and read through IfcOpenShell (work in progress for 0.6).

The plan is in `#354 <https://github.com/eronlloyd/ictdesign/issues/354>`_. A layout becomes an
IFC model in two steps: a pure part, with no dependency, that makes every mapping decision, and
thin adapters that hand the result to `IfcOpenShell <https://ifcopenshell.org/>`_. So far the
package holds the pure GlobalId encoder, ``ifc.guid``, and the guard the adapters will use.

The adapters need the optional extra ``ictdesign[ifc]``. IfcOpenShell is LGPL-3.0-or-later; the
library does not include or ship it, and imports it only inside the functions that need it, so
``import ictdesign.ifc`` works without it.
"""

from .guid import ALPHABET, NAMESPACE, from_uuid, global_id, to_uuid

__all__ = ["ALPHABET", "NAMESPACE", "from_uuid", "global_id", "require_ifcopenshell", "to_uuid"]


def require_ifcopenshell():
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
