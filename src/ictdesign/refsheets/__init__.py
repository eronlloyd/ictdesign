"""Reference sheets: ICT topics explained on one page, drawn from the library's models and
data, for the docs and for sharing.

Each sheet is a function that returns a ``ReferenceSheet`` (``refsheets.layout``): a title,
its drawing, alt text, notes and the sources of every value on it. The same library version
always draws a sheet the same way, byte for byte, so a sheet can be pinned in a test and
regenerated when its data improves; nothing on it is typed by hand. ``page(fmt)`` lays it out
on a social image size or a paper size from ``FORMATS``. A ``LinkCard`` (``refsheets.cards``)
is the 1200 × 630 px picture a page shows when it is shared, as each blog post's is; a
``ReleaseCard`` is a release announcement's, its highlights in labeled drawings.

>>> len(SHEETS), sorted(SHEETS)[:3]
(29, ['aerial-clearances', 'cable-tray-sizes', 'connector-field-guide'])
>>> sheet("rj45-pinouts").formats
('wide', 'letter', 'a4')
"""

from collections.abc import Callable

from .aerial_clearances import aerial_clearances
from .cards import Highlight, LinkCard, ReleaseCard
from .connector_types import connector_types
from .connectors import connector_field_guide
from .copper_channel import copper_channel
from .das_passives import das_passives
from .data import DataSheetError, DataTable, Field
from .door_hardware import door_hardware_at_a_glance
from .dori import dori_at_a_glance
from .erces import erces_at_a_glance
from .fiber_cables import fiber_cables
from .fiber_colors import fiber_color_code
from .fiber_reach import fiber_reach
from .form_factors import pluggable_form_factors
from .handholes import handholes_and_vaults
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
from .osp_cables import osp_cables_compared
from .osp_symbols import outside_plant_symbols
from .otdr import reading_an_otdr_trace
from .pathways import horizontal_pathways
from .poe import poe_at_a_glance
from .polarity import mpo_polarity
from .pon import pon_at_a_glance
from .rf_basics import rf_basics
from .rj45 import rj45_pinouts
from .strand import messenger_strand
from .subnetting import ipv4_subnetting
from .tray_sizes import cable_tray_sizes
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
    "osp-cables": osp_cables_compared,
    "messenger-strand": messenger_strand,
    "outside-plant-symbols": outside_plant_symbols,
    "aerial-clearances": aerial_clearances,
    "hand-holes-and-vaults": handholes_and_vaults,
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
    "erces_at_a_glance", "osp_cables_compared", "messenger_strand",
    "outside_plant_symbols", "aerial_clearances",
]  # fmt: skip
