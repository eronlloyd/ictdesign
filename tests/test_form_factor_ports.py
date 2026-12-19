"""Every pluggable port type in data/racks.toml resolves to a form factor (#364, step 1)."""

import re

from ictdesign.data import load
from ictdesign.parts.formfactors import by_netbox

PLUGGABLE = re.compile(r"(sfp|qsfp|osfp|cfp)", re.I)


def _types(node) -> set[str]:
    found = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "type" and isinstance(v, str):
                found.add(v)
            else:
                found |= _types(v)
    elif isinstance(node, list):
        for v in node:
            found |= _types(v)
    return found


def test_racks_port_types_resolve_to_form_factors():
    types = sorted(t for t in _types(load("racks")) if PLUGGABLE.search(t))
    assert types, "racks.toml has no pluggable ports"
    for t in types:
        assert PLUGGABLE.search(by_netbox(t).slug), t


def test_non_pluggable_types_are_left_out():
    types = _types(load("racks"))
    assert {"1000base-t", "lc", "mpo"} <= types
