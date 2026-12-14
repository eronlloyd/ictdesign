"""Deprecated: ``network.wireless.erces``, under the newer name for these systems, emergency
responder communication enhancement systems (ERCES), which the fire codes use in place of the
former emergency responder radio coverage systems (ERRCS).

This module keeps the old names for one minor version; importing it warns. ``ERRCSError`` is
``erces.ERCESError``, and the profiles are read from ``data/erces.toml``.
"""

import warnings

from .erces import (
    AcceptanceGrid,
    AreaResult,
    ERCESError,
    Grade,
    GridArea,
    Installation,
    Profile,
    Shares,
    acceptance_grid,
    check,
    grade,
    profile,
    profiles,
    shares,
)

ERRCSError = ERCESError

warnings.warn("ictdesign.network.wireless.errcs is deprecated: use network.wireless.erces "
              "(ERCES is the newer name for ERRCS); the module goes in the next minor version.",
              DeprecationWarning, stacklevel=2)  # fmt: skip

__all__ = [
    "AcceptanceGrid", "AreaResult", "ERCESError", "ERRCSError", "Grade", "GridArea",
    "Installation", "Profile", "Shares", "acceptance_grid", "check", "grade", "profile",
    "profiles", "shares",
]  # fmt: skip
