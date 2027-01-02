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
(82, ['25-pair-color-code', 'a-door-wired', 'aerial-clearances'])
>>> sheet("rj45-pinouts").formats
('wide', 'letter', 'a4')
"""

from collections.abc import Callable

from .acoustics import room_acoustics
from .aerial_clearances import aerial_clearances
from .ai_interconnects_sheet import ai_interconnects
from .bends import bend_radius
from .bonding_riser import bonding_and_grounding_riser
from .cards import Highlight, LinkCard, ReleaseCard
from .categories import cable_categories
from .clearances_sheet import working_clearances
from .conduit_pull import conduit_pulling
from .connector_types import connector_types
from .connector_variants import connector_variants
from .connectors import connector_field_guide
from .copper_cert import copper_certification
from .copper_channel import copper_channel
from .das_budget import das_link_budget
from .das_passives import das_passives
from .data import DataSheetError, DataTable, Field
from .dc_plant import dc_plants
from .dispersion import dispersion_limits
from .displays import display_size
from .door_hardware import door_hardware_at_a_glance
from .door_wired import a_door_wired
from .dori import dori_at_a_glance
from .duct_banks_sheet import duct_banks
from .equations_sheet import common_equations
from .erces import erces_at_a_glance
from .fabrics import fiber_per_gpu, leaf_spine_fabrics, rail_optimized_fabrics
from .fiber_cables import fiber_cables
from .fiber_colors import fiber_color_code
from .fiber_reach import fiber_reach
from .fiber_testing import end_face_zones, otdr_event_signatures, tier1_testing
from .fmp_sheet import fault_managed_power
from .form_factors import pluggable_form_factors
from .handholes import handholes_and_vaults
from .horizontal import horizontal_cabling
from .ipv6_sheet import ipv6_addressing
from .joins_loss import connector_splice_loss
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
    credited,
    format_of,
    notice,
)
from .link_faults import link_fault_guide
from .listings_sheet import cable_listings
from .loss_budget import optical_loss_budget
from .osp_cables import osp_cables_compared
from .osp_symbols import outside_plant_symbols
from .otdr import reading_an_otdr_trace
from .pathways import horizontal_pathways
from .placement import placing_by_statements
from .pluggables import breakouts, plug_id_card, rf_connectors, transceiver_names
from .poe import poe_at_a_glance
from .poe_bundles import poe_bundle_limits
from .polarity import mpo_polarity
from .pon import pon_at_a_glance
from .pon_splits import split_plans
from .power_compare import power_side_by_side
from .rack_anatomy_sheet import rack_anatomy
from .rack_power_cooling import busbar_and_liquid_loop
from .rf_bands_sheet import radio_bands
from .rf_basics import rf_basics
from .rj45 import rj45_pinouts
from .seating import seating_and_access
from .spe import spe_and_podl
from .speaker_lines import speaker_lines
from .splice_reading import reading_a_splice_diagram
from .standards_map import which_standard
from .strand import messenger_strand
from .subnetting import ipv4_subnetting
from .telco import pair_25_color_code, telco_console
from .transports import av_transports
from .tray_parts import cable_tray_parts
from .tray_sizes import cable_tray_sizes
from .tray_spans import tray_fill_and_spans
from .units_sheet import units_for_ict
from .ups_sheet import ups_topologies
from .vehicle_barriers import vehicle_barrier_ratings
from .wdm import dwdm_grids, wavelength_bands
from .wifi import wifi_bands_and_walls

SHEETS: dict[str, Callable[[], ReferenceSheet]] = {
    "rj45-pinouts": rj45_pinouts,
    "connector-field-guide": connector_field_guide,
    "connector-types": connector_types,
    "connector-variants": connector_variants,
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
    "a-door-wired": a_door_wired,
    "dori-at-a-glance": dori_at_a_glance,
    "vehicle-barrier-ratings": vehicle_barrier_ratings,
    "horizontal-cabling": horizontal_cabling,
    "horizontal-pathways": horizontal_pathways,
    "cable-tray-parts": cable_tray_parts,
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
    "connector-splice-loss": connector_splice_loss,
    "wavelength-bands": wavelength_bands,
    "dwdm-grids": dwdm_grids,
    "dispersion-limits": dispersion_limits,
    "reading-a-splice-diagram": reading_a_splice_diagram,
    "bend-radius": bend_radius,
    "otdr-event-signatures": otdr_event_signatures,
    "tier1-testing": tier1_testing,
    "end-face-zones": end_face_zones,
    "transceiver-names": transceiver_names,
    "breakouts": breakouts,
    "plug-id-card": plug_id_card,
    "rf-connectors": rf_connectors,
    "telco-console": telco_console,
    "25-pair-color-code": pair_25_color_code,
    "display-size": display_size,
    "seating-and-access": seating_and_access,
    "av-transports": av_transports,
    "speaker-lines": speaker_lines,
    "room-acoustics": room_acoustics,
    "spe-and-podl": spe_and_podl,
    "dc-plants": dc_plants,
    "ups-topologies": ups_topologies,
    "fault-managed-power": fault_managed_power,
    "poe-bundle-limits": poe_bundle_limits,
    "cable-categories": cable_categories,
    "conduit-pulling": conduit_pulling,
    "tray-fill-and-spans": tray_fill_and_spans,
    "working-clearances": working_clearances,
    "split-plans": split_plans,
    "units-for-ict": units_for_ict,
    "radio-bands": radio_bands,
    "das-link-budget": das_link_budget,
    "ipv6-addressing": ipv6_addressing,
    "common-equations": common_equations,
    "cable-listings": cable_listings,
    "which-standard": which_standard,
    "power-side-by-side": power_side_by_side,
    "copper-certification": copper_certification,
    "leaf-spine-fabrics": leaf_spine_fabrics,
    "rail-optimized-fabrics": rail_optimized_fabrics,
    "fiber-per-gpu": fiber_per_gpu,
    "rack-anatomy": rack_anatomy,
    "placing-by-statements": placing_by_statements,
    "bonding-riser": bonding_and_grounding_riser,
    "duct-banks": duct_banks,
    "ai-interconnects": ai_interconnects,
    "link-fault-guide": link_fault_guide,
    "busbar-and-liquid-loop": busbar_and_liquid_loop,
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
    "CREDIT", "LICENSE", "LICENSE_URL", "YEAR", "credit", "credited", "notice",
    "FORMATS", "Format", "LinkCard", "Problem", "ReferenceSheet", "ReferenceSheetError",
    "format_of", "Highlight", "ReleaseCard",
    "DataTable", "Field", "DataSheetError",
    "ai_interconnects", "link_fault_guide", "busbar_and_liquid_loop",
    "SHEETS", "sheet", "connector_field_guide", "connector_types", "poe_at_a_glance",
    "mpo_polarity", "fiber_cables", "fiber_color_code", "pluggable_form_factors",
    "rj45_pinouts", "reading_an_otdr_trace", "fiber_reach",
    "ipv4_subnetting", "optical_loss_budget", "copper_channel",
    "pon_at_a_glance", "door_hardware_at_a_glance", "a_door_wired", "vehicle_barrier_ratings",
    "dori_at_a_glance",
    "horizontal_cabling", "horizontal_pathways", "cable_tray_parts", "cable_tray_sizes",
    "tia_606_identifiers",
    "rf_basics", "wifi_bands_and_walls", "das_passives",
    "erces_at_a_glance", "osp_cables_compared", "messenger_strand",
    "outside_plant_symbols", "aerial_clearances",
    "connector_splice_loss",
    "wavelength_bands",
    "dwdm_grids",
    "dispersion_limits",
    "reading_a_splice_diagram",
    "bend_radius",
    "otdr_event_signatures",
    "tier1_testing",
    "end_face_zones",
    "transceiver_names",
    "plug_id_card",
    "rf_connectors",
    "telco_console",
    "pair_25_color_code",
    "display_size", "seating_and_access",
    "av_transports",
    "speaker_lines",
    "room_acoustics",
    "spe_and_podl",
    "dc_plants",
    "ups_topologies",
    "fault_managed_power",
    "poe_bundle_limits",
    "cable_categories",
    "conduit_pulling",
    "tray_fill_and_spans",
    "working_clearances",
    "split_plans",
    "units_for_ict",
    "radio_bands",
    "das_link_budget",
    "ipv6_addressing",
    "common_equations",
    "cable_listings",
    "which_standard",
    "power_side_by_side",
    "copper_certification",
    "leaf_spine_fabrics",
    "rail_optimized_fabrics",
    "fiber_per_gpu",
    "rack_anatomy", "placing_by_statements",
    "bonding_and_grounding_riser",
    "duct_banks",
]  # fmt: skip
