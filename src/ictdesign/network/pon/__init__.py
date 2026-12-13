"""Passive optical networks: PON systems and classes, split plans, and the loss to every ONT.

* ``classes``: PON systems (GPON, XGS-PON) and their optical path loss classes, with the
  launch power, sensitivity, overload and path penalty of each direction, from
  ``data/pon.toml``
* ``tree``: a split plan as a graph (``gpon``) and the link attenuation to every ONT against
  a class (``ont_losses``)

The names of both are importable from here, as ``network.pon.gpon`` always was.
"""

from .classes import (
    DifferentialDistance,
    Direction,
    Link,
    PathClass,
    PonError,
    System,
    differential_distances,
    path_class,
    path_classes,
    system,
    systems,
)
from .tree import PON_CLASSES, OntLoss, gpon, ont_losses

__all__ = [
    "PON_CLASSES",
    "DifferentialDistance",
    "Direction",
    "Link",
    "OntLoss",
    "PathClass",
    "PonError",
    "System",
    "differential_distances",
    "gpon",
    "ont_losses",
    "path_class",
    "path_classes",
    "system",
    "systems",
]
