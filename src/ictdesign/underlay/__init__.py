"""Civil plan sheets as underlays: read a civil PDF onto the site grid, review the duct bank it
proposes against an owner's requirements, mark up what is wrong, route cables through it and
write the plant back onto the sheet as a layer of its own (#743).

* ``calibrate``: tie a page to the site grid, by two points, by least squares or by the
  sheet's scale and one point.
* ``linework``: every path and word on a vector page, with its layer.
* ``features``: paths sorted into civil features (curbs, pavement, right-of-way, buildings,
  existing utilities) by the rules of ``data/underlay.toml``.
* ``ductbank``: the proposed duct bank as a ``spaces.site.Site``.
* ``follow``: a duct bank laid out along a curb (or any civil line) at an offset, with
  structures at turns and at a set spacing, checked against the right-of-way, the roadway
  and the existing utilities.
* ``review``: the duct bank checked against an owner's requirements, the issues as markups,
  the cables routed through it, and fixes tried.
* ``overlay``: our plant drawn onto the civil sheet as an optional content layer.
* ``synth``: a synthetic Civil 3D style sheet with planted problems and its answer.

Needs ``ictdesign[pdf,markups]``.
"""

from . import calibrate, ductbank, features, linework
from .synth import synth

__all__ = ["calibrate", "ductbank", "features", "linework", "synth"]
