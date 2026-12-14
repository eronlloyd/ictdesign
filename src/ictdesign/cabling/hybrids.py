"""Deprecated: a hybrid cable is an ``Assembly`` with ``power`` (``cabling.assemblies``).

Fiber and DC power pairs under one jacket are one assembly now: ``cabling.build.parse`` reads
``2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m``, ``catalog.from_part_number``
reads ``2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B``, ``assembly_drawing`` draws the jacket breaking out
into the fiber and the power legs, ``Assembly.voltage_drop_v`` and ``Assembly.to_netbox``
replace the ``Hybrid`` methods, and a channel takes the assembly itself, without
``unit fiber,``. This module keeps the old names, the ``Hybrid`` type among them, for one
minor version; importing it warns. ``as_assembly`` and ``from_assembly`` convert.

==========================  ======================================================
Was                         Now
==========================  ======================================================
``hybrids.parse(line)``     ``build.parse(line)``
``hybrids.describe(h)``     ``build.describe(asm)``
``hybrids.diagnose(line)``  ``build.diagnose(line)``
``from_part_number(pn)``    ``catalog.from_part_number(pn)``
``hybrid_drawing(h)``       ``assemblies.assembly_drawing(asm)``
``h.unit("fiber")``         ``asm.fiber``, or the assembly itself in a channel
``h.conductors``            ``asm.power``
``Catalog.hybrids``         ``Catalog.assemblies``, those with ``power``
==========================  ======================================================
"""

import warnings

from ._hybrid import (
    JACKET_COLOR,
    KINDS,
    POWER_COLORS,
    Conductors,
    Hybrid,
    HybridError,
    Kind,
    as_assembly,
    checks,
    describe,
    diagnose,
    from_assembly,
    from_part_number,
    hybrid_drawing,
    is_hybrid,
    medium_kind,
    parse,
    part_number,
    plug_kind,
    spec,
    unit_of,
    unit_source,
)  # fmt: skip

warnings.warn("ictdesign.cabling.hybrids is deprecated: a hybrid cable is an Assembly with "
              "power, read by cabling.build and drawn by assembly_drawing; the module goes in "
              "the next minor version.", DeprecationWarning, stacklevel=2)  # fmt: skip

__all__ = [
    "JACKET_COLOR", "KINDS", "POWER_COLORS", "Conductors", "Hybrid", "HybridError", "Kind",
    "as_assembly", "checks", "describe", "diagnose", "from_assembly", "from_part_number",
    "hybrid_drawing", "is_hybrid", "medium_kind", "parse", "part_number", "plug_kind", "spec",
    "unit_of", "unit_source",
]  # fmt: skip
