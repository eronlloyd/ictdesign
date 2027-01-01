"""NetBox in one place: every choice set the library writes to NetBox, and where each kind of
object goes to and comes from.

The choice sets are the values NetBox accepts for a field, as the modules that write them keep
them; this module names them after the NetBox field, so a plugin author need not know which
package holds which.

Where each kind of NetBox object is written (and read):

- Sites, locations, racks, rack types, rack groups and roles: ``spaces.netbox.to_netbox``
  (and ``spaces.netbox.from_netbox`` to read them back onto a floor).
- A planned hall, as files for NetBox's own import: ``planning.floor.hall_netbox``.
- Device types and their port templates: ``spaces.racks.DeviceType.to_netbox``.
- Cables between front and rear ports: ``cabling.connections.Cable.to_netbox``.
- Cable assemblies, with their type and profile: ``cabling.assemblies.Assembly.to_netbox``.
- A fabric's devices, interfaces and cables: ``network.netbox.to_netbox``.
- Prefixes, VLANs, VLAN groups and gateway addresses: ``network.ipam.netbox.to_netbox``.
- Power panels, feeds, PDUs and power ports: ``power.netbox.PowerPlan.to_netbox``; one feed:
  ``power.circuits.Feed.to_netbox``.

``with_ids`` adds each part's id to what any of these gives, in the custom field ``part_id``, so a
record in NetBox can be matched with the same part on a drawing or in a model.

>>> from ictdesign import netbox
>>> netbox.RACK_STATUSES
('planned', 'reserved', 'available', 'active', 'deprecated')
>>> "smf-os2" in netbox.CABLE_TYPES, "trunk-2c12p" in netbox.CABLE_PROFILES
(True, True)
>>> netbox.PORT_TYPES
('8p8c', 'cs', 'f', 'fc', 'lc', 'lsh', 'mdc', 'mpo', 'other', 'sc', 'sn', 'st')
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .cabling.assemblies import NETBOX_CABLE_PROFILES as CABLE_PROFILES
from .cabling.assemblies import NETBOX_CABLE_TYPES as CABLE_TYPES
from .cabling.connections import CABLE_STATUSES
from .cabling.connections import OBJECT_TYPES as CABLE_TERMINATION_TYPES
from .cabling.connectors import connector_for, connectors
from .power.circuits import KINDS as POWER_FEED_TYPES
from .power.circuits import PHASES as POWER_FEED_PHASES
from .power.circuits import STATUSES as POWER_FEED_STATUSES
from .power.circuits import SUPPLIES as POWER_FEED_SUPPLIES
from .spaces.floor import STATUSES as RACK_STATUSES
from .spaces.netbox import PART_ID, PART_ID_SAYS
from .spaces.racks import FEED_LEGS as POWER_OUTLET_FEED_LEGS

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Mapping, Sequence

__all__ = [
    "CABLE_PROFILES", "CABLE_STATUSES", "CABLE_TERMINATION_TYPES", "CABLE_TYPES", "PORT_TYPES",
    "POWER_FEED_PHASES", "POWER_FEED_STATUSES", "POWER_FEED_SUPPLIES", "POWER_FEED_TYPES",
    "POWER_OUTLET_FEED_LEGS", "RACK_STATUSES", "connector_for", "with_ids",
]  # fmt: skip

# The front and rear port types the connector footprints map to (dcim PortTypeChoices);
# connector_for() turns one back into a footprint.
PORT_TYPES: tuple[str, ...] = tuple(sorted({c.netbox_type for c in connectors().values()}))

# The kinds of object that are parts of a design, by the lists the library writes: their NetBox
# type, what their id starts with (``spaces.keys``) and the field that names them.
_PARTS = {
    "racks": ("dcim.rack", "rack", "name"),
    "devices": ("dcim.device", "device", "name"),
    "cables": ("dcim.cable", "cable", "label"),
    "power_cables": ("dcim.cable", "cable", "label"),
}


def with_ids(data: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """NetBox objects with the id of each rack, device and labeled cable in the custom field
    ``part_id``, and the definition of that field in ``custom_fields``, to create first. An object
    that has its id already, as from ``spaces.netbox.to_netbox``, keeps it, and one with no name
    gets none.

    Parameters
    ----------
    data
        The objects by kind, from any of the library's ``to_netbox`` functions. It is not changed.

    Returns
    -------
    dict[str, list[dict[str, Any]]]
        The objects with their ids.

    Examples
    --------
    >>> made = with_ids({"devices": [{"name": "SW-1", "device_type": "switch-48"}]})
    >>> made["devices"][0]["custom_fields"]
    {'part_id': 'device:SW-1'}
    >>> made["custom_fields"][0]["name"], made["custom_fields"][0]["object_types"]
    ('part_id', ['dcim.device'])
    """
    out = {kind: [dict(x) for x in rows] for kind, rows in data.items()}
    for kind, (_, start, named) in _PARTS.items():
        for x in out.get(kind, ()):
            fields = x.get("custom_fields") or {}
            if x.get(named) and not fields.get(PART_ID):
                x["custom_fields"] = {PART_ID: f"{start}:{x[named]}", **fields}
    types = {"locations": "dcim.location", "rack_groups": "dcim.rackgroup",
             **{kind: what for kind, (what, *_) in _PARTS.items()}}  # fmt: skip
    used = [
        what
        for kind, what in types.items()
        if any((x.get("custom_fields") or {}).get(PART_ID) for x in out.get(kind, ()))
    ]
    defined = out.pop("custom_fields", [])
    if used and not any(x["name"] == PART_ID for x in defined):
        defined = [{"name": PART_ID, "label": "Part id", "type": "text",
                    "object_types": list(dict.fromkeys(used)), "description": PART_ID_SAYS},
                   *defined]  # fmt: skip
    return {**({"custom_fields": defined} if defined else {}), **out}
