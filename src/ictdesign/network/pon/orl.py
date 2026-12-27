"""The optical return loss of an ODN, seen from the OLT and from each ONU, against the class floor.

Every reflection in the ODN comes back to the transmitter that lit it, weakened by the loss
there and back: mated connectors (their return loss grade, ``optical.components``), splitters
(ITU-T G.671 clause 6.6 lets a PON splitter reflect up to -55 dB), open splitter ports (an
unmated plug of the grade, or a flat glass end at the Fresnel -14.7 dB), and the fiber's own
Rayleigh backscatter. The OLT sees every branch of the tree at once: behind a 1:n splitter
each branch returns its light through the splitter's loss twice, and the n branches add up.
An ONU sees only its own path back to the OLT, since the splitter's directivity keeps the
other branches out. The total is checked against the class's ``min_orl_db`` (32 dB for the
GPON and XGS-PON classes in ``data/pon.toml``).

The losses are the least the path can have, which gives the worst return loss: each splitter's
G.671 minimum, no connector or splice loss, and fiber at the planning coefficient of
``optical.budget``. The backscatter of a long single-mode fiber is taken as ``backscatter_db``
(-32 dB by default, a typical figure that needs validation for your fiber and wavelength), and
a shorter run returns its share of that.

>>> from ictdesign.network.pon import gpon, odn_return_loss
>>> plan = gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
>>> r = odn_return_loss(plan, pon_class="gpon-b-plus")
>>> round(r.from_olt_db, 1), round(r.from_onu_db["ont-1"], 1), r.passes
(37.9, 48.7, True)

With 35 dB connectors (grade 3) the same ODN falls under the 32 dB floor from both ends:

>>> worn = odn_return_loss(plan, pon_class="gpon-b-plus", rl_grade="3", write=False)
>>> len(worn.problems), worn.problems[0]
(33, 'From the OLT the ODN returns 30.81 dB, under the class minimum of 32 dB.')
"""

import itertools
import math
from collections.abc import Hashable
from dataclasses import dataclass

from ..._compat import keywords
from ...draw.graph import Graph
from ...optical.budget import POWER_PRESETS, WAVELENGTHS, OpticalError, require_range
from ...optical.components import (
    PON_SPLITTER_REFLECTANCE_DB,
    ComponentError,
    return_loss_grade,
)
from ...precision import at_least, fmt
from .classes import PathClass, PonError, path_class
from .tree import _edge_map, _hop_loss, _paths, _splitter_loss

FRESNEL_RETURN_LOSS_DB = 14.7  # a flat, clean glass end in air
DEFAULT_BACKSCATTER_DB = -32.0  # long single-mode fiber, typical; needs validation


@dataclass(frozen=True, slots=True)
class OdnReturnLoss:
    """The ODN's optical return loss from the OLT, and from each ONU, against the class."""

    pon_class: PathClass
    from_olt_db: float  # at the class's downstream wavelength
    from_onu_db: dict[Hashable, float]  # at its upstream wavelength
    downstream_nm: int
    upstream_nm: int

    @property
    def min_orl_db(self) -> float:
        return self.pon_class.min_orl_db

    @property
    def worst_onu(self) -> Hashable | None:
        """The ONU that sees the least return loss."""
        return min(self.from_onu_db, key=lambda n: self.from_onu_db[n], default=None)

    @property
    def problems(self) -> tuple[str, ...]:
        floor = self.min_orl_db
        out = []
        if not at_least(self.from_olt_db, floor):
            out.append(f"From the OLT the ODN returns {fmt(self.from_olt_db, 'db')}, under the "
                       f"class minimum of {floor:g} dB.")  # fmt: skip
        for n, rl in self.from_onu_db.items():
            if not at_least(rl, floor):
                out.append(f"From {n} the ODN returns {fmt(rl, 'db')}, under the class minimum of "
                           f"{floor:g} dB.")  # fmt: skip
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.problems


@keywords(
    "pon_class",
    "rl_grade",
    "connectors_per_splitter",
    "end_connectors",
    "backscatter_db",
    "write",
)
def odn_return_loss(g: Graph, root: Hashable = "olt", *, pon_class: str = "gpon-b-plus",
                    rl_grade: str = "1", connectors_per_splitter: int = 2,
                    end_connectors: int = 2,
                    backscatter_db: float | None = DEFAULT_BACKSCATTER_DB,
                    write: bool = True) -> OdnReturnLoss:  # fmt: skip
    """The optical return loss of the ODN from ``root``: from the OLT at the downstream
    wavelength of ``pon_class``, and from each ONT (``role == "ont"``) at its upstream one.
    Connectors are of return loss grade ``rl_grade`` (``1``, angled, by default): half of
    ``end_connectors`` at each end of every path, and at each splitter half of
    ``connectors_per_splitter`` on its input and half on each output in use. A splitter's
    ``open_ports`` attribute counts its unterminated outputs. ``backscatter_db`` is the
    long-fiber backscatter (``None`` leaves it out). With ``write`` the OLT node and each ONT
    node get ``orl_db``."""
    cls = path_class(pon_class)
    try:
        grade = return_loss_grade(rl_grade)
    except ComponentError as e:
        raise PonError(str(e)) from None
    if backscatter_db is not None:
        try:
            require_range(backscatter_db, "fiber backscatter (dB)", -60, -20)
        except OpticalError as e:
            raise PonError(str(e)) from None
    down_nm = POWER_PRESETS[cls.slug].wavelength_nm or 1490
    up_nm = POWER_PRESETS[f"{cls.slug}-up"].wavelength_nm or 1310
    mated = 10 ** (-grade.min_db / 10)
    open_port = 10 ** (-(grade.unmated_min_db or FRESNEL_RETURN_LOSS_DB) / 10)
    splitter_refl = 10 ** (PON_SPLITTER_REFLECTANCE_DB / 10)
    paths = _paths(g, root)

    edges = _edge_map(g)
    half = connectors_per_splitter / 2  # on the input, and on each output

    def fiber_term(meters: float, nm: int) -> tuple[float, float]:
        """(backscatter fraction, one-way loss) of a run of fiber."""
        loss = WAVELENGTHS[nm][1] * meters / 1000
        if backscatter_db is None:
            return 0.0, loss
        return 10 ** (backscatter_db / 10) * (1 - 10 ** (-2 * loss / 10)), loss

    def seen(fraction: float, loss_db: float) -> float:
        """A reflection's share of the launched power, behind ``loss_db`` there and back."""
        return fraction * 10 ** (-2 * loss_db / 10)

    def is_splitter(n) -> bool:
        return g.nodes[n].get("role") == "splitter"

    # From the OLT: the whole tree. Each node's input sits behind the loss to it; a splitter's
    # input connector and its own reflectance at its input, each output's connector behind that
    # output's loss, and its open ports behind the least of them.
    children: dict[Hashable, list[Hashable]] = {}
    for path, _ in paths.values():
        for a, b in itertools.pairwise(path):
            if b not in children.setdefault(a, []):
                children[a].append(b)
    total = 0.0
    queue: list[tuple[Hashable, float]] = [(root, 0.0)]
    while queue:
        n, before = queue.pop()
        if is_splitter(n):
            total += seen(mated * half + splitter_refl, before)
            hops = []
            for c in children.get(n, []):
                hop = _hop_loss(g, n, c, down_nm, least=True, edges=edges)
                hops.append(hop)
                total += seen(mated * half, before + hop)
                frac, loss = fiber_term(float(edges[n, c].get("length_m", 0.0)), down_nm)
                total += seen(frac, before + hop)
                queue.append((c, before + hop + loss))
            opened = int(g.nodes[n].get("open_ports", 0))
            if opened:
                least = min(hops) if hops else _splitter_loss(g.nodes[n], down_nm, least=True)
                total += seen(open_port * opened, before + least)
        else:
            total += seen(mated * end_connectors / 2, before)
            for c in children.get(n, []):
                frac, loss = fiber_term(float(edges[n, c].get("length_m", 0.0)), down_nm)
                total += seen(frac, before)
                queue.append((c, before + loss))
    from_olt = _db(total)

    # From each ONU: only its own path, back to the OLT. At a splitter it meets the connector
    # of its own output first, then, behind that output's loss, the splitter and its input.
    from_onu = {}
    for ont, (path, _) in paths.items():
        back = list(reversed(path))
        before = 0.0
        total = seen(mated * end_connectors / 2, 0.0)
        for below, n in itertools.pairwise(back):
            frac, loss = fiber_term(float(edges[below, n].get("length_m", 0.0)), up_nm)
            total += seen(frac, before)
            before += loss
            if is_splitter(n):
                hop = _hop_loss(g, n, below, up_nm, least=True, edges=edges)
                total += seen(mated * half, before)
                total += seen(splitter_refl + mated * half, before + hop)
                before += hop
            else:
                total += seen(mated * end_connectors / 2, before)
        from_onu[ont] = _db(total)

    out = OdnReturnLoss(cls, from_olt, from_onu, down_nm, up_nm)
    if write:
        if root in g.nodes:
            g.nodes[root]["orl_db"] = round(from_olt, 1)
        for ont, rl in from_onu.items():
            g.nodes[ont]["orl_db"] = round(rl, 1)
    return out


def _db(fraction: float) -> float:
    return math.inf if fraction <= 0 else -10 * math.log10(fraction)


__all__ = ["DEFAULT_BACKSCATTER_DB", "FRESNEL_RETURN_LOSS_DB", "OdnReturnLoss", "odn_return_loss"]
