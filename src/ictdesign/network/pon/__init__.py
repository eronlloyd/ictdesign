"""Passive optical networks: PON systems and classes, split plans, and the loss to every ONT.

* ``classes``: PON systems (GPON, XGS-PON) and their optical path loss classes, with the
  launch power, sensitivity, overload and path penalty of each direction, from
  ``data/pon.toml``
* ``checks``: one review of a whole ODN, every analysis here as the library's ``Problem``
  type (``check``)
* ``draw``: the split plan with the loss at every stage and the worst ONT marked
  (``split_plan``), and charts of every ONT's loss and receive power against the class
  (``budget_charts``, ``budget_drawing``)
* ``cabinets``: what an FDH or splitter cabinet holds (splitter modules, feeder,
  distribution and parking ports) and its front elevation (``cabinets.fdh``,
  ``cabinets.elevation``)
* ``budget``: the power budget of every ONT in both directions, the lowest and highest power
  each receiver sees against its sensitivity and overload (``ont_budgets``)
* ``odn``: an ODN as built, with sites, balanced and unbalanced splitters, taps and spare legs
  (``Odn``), and builders for centralized, cascaded and tapped trees
* ``orl``: the ODN's optical return loss from the OLT and from each ONU against the class
  floor (``odn_return_loss``)
* ``planner``: the split ratio, splitters, OLT ports and fill of each serving area, from its
  units, take rate, growth, spares and distance (``plan_area``, ``plan_areas``)
* ``pol``: a passive optical LAN on a floor plan, its ONTs at the work areas or in zones, its
  splitters and attenuators in the room and PoE from the ONTs, and the switched LAN it
  replaces, compared as a sweep (``pol.plan``, ``pol.switched``, ``pol.compare``)
* ``parts``: generic line cards, ONTs, splitters, coexistence elements, hubs and terminals to give
  your own part numbers and prices, and the order list of a plan (``parts``, ``part``,
  ``order``); import it as ``network.pon.parts``
* ``reach``: each ONT's fiber distance and the limit that binds it first (fiber distance,
  logical reach or power budget), and the port's differential distance (``port_reach``)
* ``schedules``: splitter, ONT and OLT port schedules, a bill of materials and a NetBox export
  of the OLT, splitters and ONTs (``splitter_table``, ``ont_table``, ``port_table``, ``bom``,
  ``to_netbox``); import it as ``network.pon.schedules``
* ``testing``: the OTDR events to expect through the splitters from either end
  (``otdr_events``), each ONT's power meter limits (``power_meter_limits``) and the
  acceptance of the readings (``acceptance``); import it as ``network.pon.testing``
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

The names of the modules above but ``cabinets``, ``osp``, ``osp_views``, ``parts``, ``pol``,
``schedules`` and ``testing`` are importable from here, as ``network.pon.gpon`` always was;
theirs are used from ``network.pon.cabinets``, ``network.pon.osp`` and so on.
"""

from .budget import LinkBudget, OntBudget, ont_budgets
from .checks import check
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
from .draw import budget_charts, budget_drawing, split_plan, stage_losses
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
    "budget_charts",
    "budget_drawing",
    "cascaded",
    "centralized",
    "check",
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
    "split_plan",
    "stage_losses",
    "system",
    "systems",
    "tapped",
    "wavelength_plan",
]
