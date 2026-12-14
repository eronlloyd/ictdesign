IP address planner, phase 4 (#391): `network.ipam.netbox.to_netbox()` gives a plan as NetBox
IPAM objects in bulk import order: its sites, a VLAN group per site scoped to it (so a VLAN ID
can repeat from site to site), the VLANs, the parent and site blocks as container prefixes, a
prefix per subnet with its VLAN and site scope, and each gateway as an IP address, with a status
of `active`, `reserved` or `deprecated`. `counts()` gives what a round trip should find again,
and `scripts/netbox_roundtrip.py ipam-campus` loads a two-site plan into a live NetBox (4.2 or
later) and compares; the NetBox workflow runs it on pull requests.
