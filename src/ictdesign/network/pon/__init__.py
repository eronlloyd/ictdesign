"""Passive optical networks: PON systems and classes, split plans, and the loss to every ONT.

* ``classes``: PON systems (GPON, XGS-PON) and their optical path loss classes, with the
  launch power, sensitivity, overload and path penalty of each direction, from
  ``data/pon.toml``
* ``budget``: the power budget of every ONT in both directions, the lowest and highest power
  each receiver sees against its sensitivity and overload (``ont_budgets``)
* ``odn``: an ODN as built, with sites, balanced and unbalanced splitters, taps and spare legs
  (``Odn``), and builders for centralized, cascaded and tapped trees
* ``orl``: the ODN's optical return loss from the OLT and from each ONU against the class
  floor (``odn_return_loss``)
* ``planner``: the split ratio, splitters, OLT ports and fill of each serving area, from its
  units, take rate, growth, spares and distance (``plan_area``, ``plan_areas``)
* ``reach``: each ONT's fiber distance and the limit that binds it first (fiber distance,
  logical reach or power budget), and the port's differential distance (``port_reach``)
* ``text``: an ODN as lines of text and back (``parse_odn``, ``diagnose_odn``,
  ``describe_odn``)
* ``wavelengths``: wavelength plans for a shared fiber: each service's bands, clashes, the
  coexistence elements that fit and their loss (``wavelength_plan``)
* ``osp``: a PON defined on a site's outside plant, its OLTs, splitters and ONTs at the site's
  places and fed over its placed cables, with the ODNs and budgets that follow
  (``SitePon``, ``odns``, ``budgets``), each ONT's loss ladder (``ladder``) and the fiber each
  run takes (``assignments``); import it as ``network.pon.osp``
* ``ftth_osp``: a generated FTTH design carried over to the site model as plant and a
  ``SitePon`` (``to_site_pon``); import it as ``network.pon.ftth_osp``
* ``osp_views``: diagrams of that PON: the tree of each OLT port (``pon_tree``), an ONT's loss
  ladder (``loss_ladder``) and the fiber assignments (``assignment_diagram``); import it as
  ``network.pon.osp_views``
* ``tree``: a split plan as a graph (``gpon``) and the link attenuation to every ONT against
  a class (``ont_losses``)

The names of the other nine are importable from here, as ``network.pon.gpon`` always was.
"""

from .budget import LinkBudget, OntBudget, ont_budgets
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
from .odn import SITE_KINDS, Odn, cascaded, centralized, tapped
from .orl import OdnReturnLoss, odn_return_loss
from .planner import AreaPlan, PortPlan, SplitOption, plan_area, plan_areas
from .reach import OntReach, PortReach, port_reach
from .text import describe as describe_odn
from .text import diagnose as diagnose_odn
from .text import parse as parse_odn
from .tree import PON_CLASSES, OntLoss, gpon, ont_losses
from .wavelengths import (
    Band,
    CoexistenceElement,
    WavelengthPlan,
    coexistence_element,
    coexistence_elements,
    wavelength_plan,
)

__all__ = [
    "AreaPlan",
    "Band",
    "CoexistenceElement",
    "PON_CLASSES",
    "SITE_KINDS",
    "DifferentialDistance",
    "Direction",
    "Link",
    "LinkBudget",
    "Odn",
    "OdnReturnLoss",
    "OntBudget",
    "OntLoss",
    "OntReach",
    "PathClass",
    "PonError",
    "PortPlan",
    "PortReach",
    "SplitOption",
    "System",
    "WavelengthPlan",
    "cascaded",
    "centralized",
    "coexistence_element",
    "coexistence_elements",
    "describe_odn",
    "diagnose_odn",
    "differential_distances",
    "gpon",
    "odn_return_loss",
    "ont_budgets",
    "ont_losses",
    "parse_odn",
    "path_class",
    "path_classes",
    "plan_area",
    "plan_areas",
    "port_reach",
    "system",
    "systems",
    "tapped",
    "wavelength_plan",
]
