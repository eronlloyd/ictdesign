"""Reference sheets: ICT topics explained on one page, drawn from the library's models and
data, for the docs and for sharing.

Each sheet is a function that returns a ``ReferenceSheet`` (``refsheets.layout``): a title,
its drawing, alt text, notes and the sources of every value on it. The same library version
always draws a sheet the same way, byte for byte, so a sheet can be pinned in a test and
regenerated when its data improves; nothing on it is typed by hand. ``page(fmt)`` lays it out
on a social image size or a paper size from ``FORMATS``. A ``LinkCard`` (``refsheets.cards``)
is the 1200 × 630 px picture a page shows when it is shared, as each blog post's is; a
``ReleaseCard`` is a release announcement's, its highlights in labeled drawings.

>>> "ipv4-subnetting" in SHEETS, sorted(SHEETS)[:3]
(True, ['cable-tray-sizes', 'connector-field-guide', 'connector-types'])
>>> sheet("rj45-pinouts").formats
('wide', 'letter', 'a4')
"""

from collections.abc import Callable

from .cards import Highlight, LinkCard, ReleaseCard
from .connector_types import connector_types
from .connectors import connector_field_guide
from .copper_channel import copper_channel
from .das_passives import das_passives
from .data import DataSheetError, DataTable, Field
from .dc_plants import dc_plants
from .displays import display_size
from .door_hardware import door_hardware_at_a_glance
from .dori import dori_at_a_glance
from .erces import erces_at_a_glance
from .fiber_cables import fiber_cables
from .fiber_colors import fiber_color_code
from .fiber_reach import fiber_reach
from .form_factors import pluggable_form_factors
from .horizontal import horizontal_cabling
from .labels import tia_606_identifiers
from .layout import (
    CREDIT,
    FORMATS,
    LICENSE,
    LICENSE_URL,
    YEAR,
    Format,
    Problem,
    ReferenceSheet,
    ReferenceSheetError,
    credit,
    format_of,
    notice,
)
from .loss_budget import optical_loss_budget
from .otdr import reading_an_otdr_trace
from .pathways import horizontal_pathways
from .podl import single_pair_ethernet
from .poe import poe_at_a_glance
from .poe_bundles import poe_bundle_limits
from .polarity import mpo_polarity
from .pon import pon_at_a_glance
from .power_systems import power_side_by_side
from .rf_basics import rf_basics
from .rj45 import rj45_pinouts
from .seating import seating_and_access
from .subnetting import ipv4_subnetting
from .tray_sizes import cable_tray_sizes
from .ups import ups_topologies
from .wifi import wifi_bands_and_walls

SHEETS: dict[str, Callable[[], ReferenceSheet]] = {
    "rj45-pinouts": rj45_pinouts,
    "connector-field-guide": connector_field_guide,
    "connector-types": connector_types,
    "pluggable-form-factors": pluggable_form_factors,
    "poe-at-a-glance": poe_at_a_glance,
    "mpo-polarity": mpo_polarity,
    "fiber-cables": fiber_cables,
    "fiber-color-code": fiber_color_code,
    "reading-an-otdr-trace": reading_an_otdr_trace,
    "fiber-reach": fiber_reach,
    "ipv4-subnetting": ipv4_subnetting,
    "optical-loss-budget": optical_loss_budget,
    "copper-channel": copper_channel,
    "pon-at-a-glance": pon_at_a_glance,
    "door-hardware-at-a-glance": door_hardware_at_a_glance,
    "dori-at-a-glance": dori_at_a_glance,
    "horizontal-cabling": horizontal_cabling,
    "horizontal-pathways": horizontal_pathways,
    "cable-tray-sizes": cable_tray_sizes,
    "tia-606-identifiers": tia_606_identifiers,
    "rf-basics": rf_basics,
    "wifi-bands-and-walls": wifi_bands_and_walls,
    "das-passives": das_passives,
    "erces-at-a-glance": erces_at_a_glance,
    "single-pair-ethernet": single_pair_ethernet,
    "ups-topologies": ups_topologies,
    "dc-plants": dc_plants,
    "poe-bundle-limits": poe_bundle_limits,
    "power-side-by-side": power_side_by_side,
    "display-size": display_size,
    "seating-and-access": seating_and_access,
}


def sheet(slug: str) -> ReferenceSheet:
    """The sheet named ``slug``, drawn from the library as it is now.

    Parameters
    ----------
    slug
        The sheet's slug.

    Returns
    -------
    ReferenceSheet
        The sheet.

    Raises
    ------
    ReferenceSheetError
        No sheet has that slug.
    """
    try:
        return SHEETS[slug]()
    except KeyError:
        raise ReferenceSheetError(f"No sheet {slug!r}; use one of {', '.join(SHEETS)}.") from None


__all__ = [
    "CREDIT", "LICENSE", "LICENSE_URL", "YEAR", "credit", "notice",
    "FORMATS", "Format", "LinkCard", "Problem", "ReferenceSheet", "ReferenceSheetError",
    "format_of", "Highlight", "ReleaseCard",
    "DataTable", "Field", "DataSheetError",
    "SHEETS", "sheet", "connector_field_guide", "connector_types", "poe_at_a_glance",
    "mpo_polarity", "fiber_cables", "fiber_color_code", "pluggable_form_factors",
    "rj45_pinouts", "reading_an_otdr_trace", "fiber_reach",
    "ipv4_subnetting", "optical_loss_budget", "copper_channel",
    "pon_at_a_glance", "door_hardware_at_a_glance", "dori_at_a_glance",
    "horizontal_cabling", "horizontal_pathways", "cable_tray_sizes", "tia_606_identifiers",
    "rf_basics", "wifi_bands_and_walls", "das_passives",
    "erces_at_a_glance", "single_pair_ethernet", "ups_topologies", "dc_plants",
    "poe_bundle_limits", "power_side_by_side", "display_size", "seating_and_access",
]  # fmt: skip
