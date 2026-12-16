"""Product and reference data, kept as TOML files in this package.

One file per product family or published table. Each row cites its ``source``, and values are
written as published, with the unit in the key (``od_in``, ``weight_lb_per_ft``, ``od_mm``);
the modules that use a file convert them to metric when they load. Edit a file like code: the
change is reviewed in a pull request and the tests check every row.

Files: ``cables.toml`` (typical cable types), ``nema_ve1.toml`` (cable tray load/span classes),
``depth.toml`` (burial depth requirements), ``duraline.toml`` (MicroDucts, FuturePath and the
jetting fill ratio) and ``microtrench_cover.toml`` (cover examples from published standards) and
``micro_cables.toml`` (typical micro cables for jetting into MicroDucts) and ``racks.toml``
(generic racks, cabinets and rack-mounted equipment, with NetBox DCIM field names),
``fiber_colors.toml`` (the TIA-598 fiber and tube color code), ``fabric_cords.toml`` (AI fabric
cords as NVIDIA's data center guides give them), ``fiber_constructions.toml``
(optical cables by fiber count: loose tube, flat ribbon and rollable ribbon), ``connectors.toml``
(connector footprints for drawing ports, with NetBox port types) and ``assemblies.toml``
(generic patch cords, trunks and breakouts, with NetBox cable profiles), ``plugs.toml``
(plug geometry for detailed connector drawings) and ``joins.toml`` (adapters, cassettes,
splitters and splices that join assemblies in a channel), ``fibers.toml`` (optical fiber
categories and their ITU-T, ISO/IEC and TIA limits), ``components.toml`` (connector grades
and splitter limits), ``interfaces.toml`` (optical transceiver interfaces) and
``inspection.toml`` (connector end-face inspection criteria) and ``pon.toml`` (PON systems
and their optical path loss classes, ITU-T G.984.2 and G.9807.1) and ``clearances.toml``
(clearances around racks and NEC 110.26 working space) and ``copper_cables.toml``
(twisted-pair categories with their limits across frequency, and coaxial cables) and
``copper_links.toml`` (twisted-pair channel and permanent link limits),
``copper_components.toml`` (connecting hardware by category and coaxial splitters),
``copper_interfaces.toml`` (BASE-T, DOCSIS and SDI) and ``poe.toml``
(Power over Ethernet types, classes and conductor resistance) and ``device_numbers.toml``
(IEEE C37.2 device function numbers for power single lines) and ``bonding.toml``
(TIA-607 bonding conductor sizes and minimums) and ``outlets.toml`` (telecommunications
outlet faceplates, mountings and work area minimums) and ``devices.toml`` (devices served by
outlets, with ports and PoE class) and ``access_points.toml`` (Wi-Fi access points and their
radios) and ``drops.toml`` (horizontal pathway fill, support and pull point limits) and
``firestop.toml`` (barrier constructions and penetrants by UL firestop system category) and
``entrance.toml`` (entrance conduit, protector and unlisted cable rules) and
``enclosures.toml`` (splice closures, TE cabinets and ZDA enclosures) and
``room_sizing.toml`` (telecommunications room, equipment room and TE sizes) and
``backbone.toml`` (TIA-568 backbone distances by media), ``network.toml`` (network tiers and
their oversubscription limits),
``optics.toml`` (fabric optics and the fibers each port lights), ``ethernet_pmds.toml``
(Ethernet optical PMDs and their reach on each fiber category), ``ipv4_special.toml`` (IPv4
special-purpose blocks and the RFCs that set them aside), ``form_factors.toml``
(pluggable transceiver form factors: module sizes, lanes, management and power),
``specifications.toml`` (the MSA and SFF documents behind them, with revision and status),
``superpods.toml`` (the compute fabrics of NVIDIA DGX SuperPOD generations and AMD Helios)
and ``capacity.toml`` (cooling fluids and planning rules for a building's capacity plan)
and ``planning.toml`` (BICSI 002 availability classes, compute rack data and planning defaults) and
``hatches.toml`` (hatch patterns by their AutoCAD names, as line families) and
``linetypes.toml`` (line types by their AutoCAD names, to ISO 128-2 proportions) and
``rf_bands.toml`` (public safety, cellular, CBRS and Wi-Fi radio bands), ``rf_cables.toml``
(generic 50 Ω coax by nominal size) and ``rf_passives.toml`` (generic splitters, couplers and
hybrid combiners), ``antennas.toml`` (generic indoor and donor antenna types),
``rf_materials.toml`` (ITU-R P.2040 building materials), ``rf_propagation.toml`` (ITU-R P.1238
indoor path loss coefficients), ``erces.toml`` (IFC and NFPA emergency responder communication
enhancement system profiles, ERCES, formerly ERRCS), ``av_rooms.toml`` (A/V room types and IBC
2021 occupant load factors), ``av_seating.toml`` (seat layouts, row clearances and accessible
seating counts), ``av_displays.toml`` (aspect ratios, flat panel sizes, viewing categories and
contrast minimums), ``av_devices.toml`` (A/V room devices: panels, backboxes and floor boxes)
and
``pathway_components.toml`` (cable tray, runway, wireway and J-hook products, one table per
catalog, starting with generic standard sizes) and ``security_hardware.toml`` (door hardware
categories by BHMA standard, lock functions and finishes) and ``security_video.toml``
(observation task pixel densities and planning target heights for video surveillance) and
``pens.toml`` (the ISO 128-2 line widths drawing sets print in, and the pen each standard layer
takes) and ``transport.toml`` (road envelopes and trailers that prefab modules ship on) and
``modules.toml`` (generic module types: rows, pods, power and cooling blocks, hall blocks).
The ``provisions/`` folder holds one file per code or standard edition: its requirements and
recommendations, one discrete point per row (``ictdesign.provisions``).
"""

import tomllib
from functools import cache
from importlib import resources
from typing import Any

from ..errors import ICTDesignError
from ..units import ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m, lbf_to_n

# Key suffix -> factor to the metric unit, for value().
LENGTH_MM = {"mm": 1.0, "in": in_to_mm(1.0)}
WEIGHT_KG_PER_M = {"kg_per_m": 1.0, "lb_per_ft": lb_per_ft_to_kg_per_m(1.0)}
FORCE_N = {"n": 1.0, "lbf": lbf_to_n(1.0), "lb": lbf_to_n(1.0)}
PRESSURE_N_PER_M = {"n_per_m": 1.0, "lbf_per_ft": lbf_to_n(1.0) / ft_to_m(1.0)}


class DataError(ICTDesignError):
    """A data file is missing a field or has a value of the wrong kind."""


@cache
def load(name: str) -> dict[str, Any]:
    """The parsed contents of ``<name>.toml``; read once per process."""
    text = resources.files(__package__).joinpath(f"{name}.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)


def rows(name: str, table: str) -> list[dict[str, Any]]:
    """The rows of an array of tables (``[[table]]``) in ``<name>.toml``, each with a source.

    Parameters
    ----------
    name
        The data file's name, without ``.toml``.
    table
        The array of tables.

    Returns
    -------
    list[dict[str, Any]]
        The rows.

    Raises
    ------
    DataError
        The file has no such rows, or a row has no source.
    """
    found = load(name).get(table)
    if not isinstance(found, list) or not found:
        raise DataError(f"{name}.toml has no [[{table}]] rows.")
    for i, row in enumerate(found, 1):
        if not str(row.get("source", "")).strip():
            raise DataError(f"{name}.toml: [[{table}]] row {i} has no source.")
    return found


def required(row: dict[str, Any], quantity: str, units: dict[str, float]) -> float:
    """A quantity a row must give, in any one of ``units`` (see ``value``); raises ``DataError``
    naming the row and the quantity when it gives none.

    Parameters
    ----------
    row
        The row.
    quantity
        The quantity's name.
    units
        Each unit's key suffix and its factor to the metric unit.

    Returns
    -------
    float
        The quantity, in the metric unit.

    Raises
    ------
    DataError
        The row gives none of the units, or more than one.
    """
    found = value(row, quantity, units)
    if found is None:
        raise DataError(f"{row.get('slug', row)}: give {quantity} (in {', '.join(units)}).")
    return found


def value(row: dict[str, Any], quantity: str, units: dict[str, float]) -> float | None:
    """A quantity given in any one of ``units`` (key suffix -> factor to the metric unit), e.g.
    ``value(row, "od", {"mm": 1, "in": 25.4})``; None when the row has none of them.

    Parameters
    ----------
    row
        The row.
    quantity
        The quantity's name.
    units
        Each unit's key suffix and its factor to the metric unit.

    Returns
    -------
    float | None
        The quantity, in the metric unit, or None.

    Raises
    ------
    DataError
        The row gives the quantity in more than one unit.
    """
    found = [
        (suffix, row[f"{quantity}_{suffix}"]) for suffix in units if f"{quantity}_{suffix}" in row
    ]
    if len(found) > 1:
        raise DataError(f"{row.get('slug', row)}: give {quantity} in one unit only.")
    if not found:
        return None
    suffix, raw = found[0]
    if not isinstance(raw, int | float) or isinstance(raw, bool):
        raise DataError(f"{row.get('slug', row)}: {quantity}_{suffix} must be a number.")
    return raw * units[suffix]
