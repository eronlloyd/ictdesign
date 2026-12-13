"""The IFC package: the pure GlobalId encoder, and the guard that keeps IfcOpenShell optional."""

import doctest
import importlib.util
import random
import subprocess
import sys
import uuid

import pytest

import ictdesign.ifc
from ictdesign.ifc import NAMESPACE, from_uuid, global_id, guid, to_uuid
from ictdesign.ifc.guid import GlobalIdError

HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None

# Fixed vectors, checked once against ifcopenshell.guid.compress 0.9.0.post1 (and on every run
# below where it is installed), so the encoding cannot drift.
VECTORS = {
    "rack:1DC.AD02": "1UDCtQ03jLNfxWLWWK5dJF",
    "space:HDA-1": "1lhQrytV9I1OyKg0mcDUEB",
    "pathway:Row A fiber:2": "08hzL7EIrPpelSDaeC69Um",
}


def test_doctests():
    assert doctest.testmod(guid).failed == 0
    assert doctest.testmod(ictdesign.ifc).failed == 0


@pytest.mark.parametrize(("key", "expected"), VECTORS.items())
def test_global_ids_are_fixed(key, expected):
    assert global_id(key) == expected
    assert to_uuid(expected) == uuid.uuid5(NAMESPACE, key)


def test_round_trip_and_alphabet():
    r = random.Random(7)
    for _ in range(2000):
        u = uuid.UUID(int=r.getrandbits(128))
        g = from_uuid(u)
        assert len(g) == 22 and g[0] in "0123"
        assert to_uuid(g) == u


@pytest.mark.parametrize("bad", ["", "short", "4" + "0" * 21, "0" * 21 + "!", "0" * 23])
def test_rejects_what_is_not_a_global_id(bad):
    with pytest.raises(GlobalIdError):
        to_uuid(bad)


def test_an_empty_key_has_no_global_id():
    with pytest.raises(GlobalIdError):
        global_id("")


def test_importing_the_package_leaves_ifcopenshell_out():
    code = "import sys, ictdesign.ifc; print('ifcopenshell' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_the_guard_names_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "ifcopenshell", None)  # import now raises ImportError
    with pytest.raises(ImportError, match=r"pip install ictdesign\[ifc\]"):
        ictdesign.ifc.require_ifcopenshell()


@pytest.mark.skipif(not HAS_IFCOPENSHELL, reason="needs ifcopenshell")
def test_matches_ifcopenshell():
    import ifcopenshell.guid

    r = random.Random(11)
    for _ in range(2000):
        u = uuid.UUID(int=r.getrandbits(128))
        assert from_uuid(u) == ifcopenshell.guid.compress(u.hex)
        assert to_uuid(ifcopenshell.guid.compress(u.hex)) == u
    for key, expected in VECTORS.items():
        assert ifcopenshell.guid.compress(uuid.uuid5(NAMESPACE, key).hex) == expected
