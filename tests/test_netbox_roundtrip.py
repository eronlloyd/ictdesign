"""Every GPU cluster generation, an address plan (#391) and whole fitted racks (#1041), loaded into
a live NetBox and read back (#194, #303).

Deselected by default. With a NetBox at ``NETBOX_URL`` and a write token in ``NETBOX_TOKEN``,
``pytest --netbox=one`` runs the representative generation and ``--netbox=all`` runs them all.
Each case runs ``scripts/netbox_roundtrip.py`` for its generation on a site of its own.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from ictdesign.network.rail import superpods

SCRIPT = Path(__file__).parents[1] / "scripts" / "netbox_roundtrip.py"

# The largest build with all three fabrics (compute, converged Ethernet, OOB) and every cable
# kind; the coverage behind the choice is in #303.
REPRESENTATIVE = "dgx-vera-rubin-nvl72"


@pytest.mark.parametrize(
    "slug",
    [pytest.param(s, marks=pytest.mark.netbox(one=s == REPRESENTATIVE)) for s in superpods()]
    # The address plan (network.ipam): small, so pull requests run it too.
    + [pytest.param("ipam-campus", marks=pytest.mark.netbox(one=True))]
    # Racks with their modules, power and mounting kits (spaces.fitted_racks): small too.
    + [pytest.param("fitted-rack", marks=pytest.mark.netbox(one=True))],
)
def test_round_trip(slug):
    run = subprocess.run(
        [sys.executable, str(SCRIPT), slug], capture_output=True, text=True, check=False
    )
    out = run.stdout + run.stderr
    print(out)
    if "exists; skipped" in out:
        pytest.skip(f"{slug} is already in this NetBox; use a fresh one")
    assert run.returncode == 0, out


def test_representative_is_a_generation():
    assert REPRESENTATIVE in superpods()
