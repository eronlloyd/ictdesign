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

>>> from ictdesign import netbox
>>> netbox.RACK_STATUSES
('planned', 'reserved', 'available', 'active', 'deprecated')
>>> "smf-os2" in netbox.CABLE_TYPES, "trunk-2c12p" in netbox.CABLE_PROFILES
(True, True)
>>> netbox.PORT_TYPES
('8p8c', 'f', 'lc', 'mpo', 'other', 'sc', 'sn')
"""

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
from .spaces.racks import FEED_LEGS as POWER_OUTLET_FEED_LEGS

__all__ = [
    "CABLE_PROFILES", "CABLE_STATUSES", "CABLE_TERMINATION_TYPES", "CABLE_TYPES", "PORT_TYPES",
    "POWER_FEED_PHASES", "POWER_FEED_STATUSES", "POWER_FEED_SUPPLIES", "POWER_FEED_TYPES",
    "POWER_OUTLET_FEED_LEGS", "RACK_STATUSES", "connector_for",
]  # fmt: skip

# The front and rear port types the connector footprints map to (dcim PortTypeChoices);
# connector_for() turns one back into a footprint.
PORT_TYPES: tuple[str, ...] = tuple(sorted({c.netbox_type for c in connectors().values()}))
