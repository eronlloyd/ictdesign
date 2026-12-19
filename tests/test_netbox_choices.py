"""ictdesign.netbox gathers the NetBox choice sets the packages write (#130)."""

from ictdesign import netbox
from ictdesign.cabling import assemblies, connections, connectors
from ictdesign.power import circuits
from ictdesign.spaces import floor, racks


def test_choice_sets_are_the_packages_own():
    assert netbox.RACK_STATUSES is floor.STATUSES
    assert netbox.CABLE_STATUSES is connections.CABLE_STATUSES
    assert netbox.CABLE_TYPES is assemblies.NETBOX_CABLE_TYPES
    assert netbox.CABLE_PROFILES is assemblies.NETBOX_CABLE_PROFILES
    assert netbox.POWER_FEED_STATUSES is circuits.STATUSES
    assert netbox.POWER_OUTLET_FEED_LEGS is racks.FEED_LEGS


def test_every_port_type_maps_back_to_a_footprint_or_is_other():
    for t in netbox.PORT_TYPES:
        if t != "other":
            assert netbox.connector_for(t) is not None, t
    assert {c.netbox_type for c in connectors.connectors().values()} == set(netbox.PORT_TYPES)


def test_choice_values_are_netbox_slugs():
    for values in (
        netbox.RACK_STATUSES,
        netbox.CABLE_STATUSES,
        netbox.CABLE_TYPES,
        netbox.CABLE_PROFILES,
        netbox.POWER_FEED_STATUSES,
        netbox.PORT_TYPES,
    ):
        assert len(set(values)) == len(values)
        assert all(v == v.lower() and " " not in v for v in values)
