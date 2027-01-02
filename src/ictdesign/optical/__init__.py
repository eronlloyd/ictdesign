"""Optical fiber links, in metric units following ITU-T.

* ``media``: fiber categories (ITU-T G.651.1 to G.657, OM1 to OM5) and their limits:
  attenuation by wavelength, dispersion bounds, PMD link value, macrobending; and the
  ANSI/TIA-568.3 cabled attenuation maxima a cabling design budgets with
* ``components``: connector attenuation and return loss grades (IEC 61753-1), splitter
  limits (ITU-T G.671), combined return loss
* ``dispersion``: chromatic dispersion and PMD along a link of spans, checked against a
  receiver's tolerances
* ``interfaces``: transceiver interfaces (ITU-T G.959.1 application codes, OIF 400ZR) and
  ``assess()``, whether one works over a planned link
* ``transceivers``: pluggable optical modules defined by standards: a form factor carrying a
  PMD, its reach by fiber category, connector, polish, fibers lit and breakout, generic part
  numbers, and checks against the fiber, the cage and the cord
* ``testing``: acceptance testing from the design: Tier 1 loss limits by reference method,
  expected OTDR events, IEC 61300-3-35 end-face inspection
* ``otdr``: OTDR trace files (Telcordia SR-4731 ``.sor``, versions 1 and 2): read and write
  them, synthesize test traces, find events and compare a trace against the design
* ``grid``: WDM wavelength grids: ITU-T G.694.1 fixed and flexible DWDM grids, G.694.2 CWDM,
  spectral bands, and channel plan checks
* ``filters``: WDM filters (mux/demux, OADM, WSS): cascaded loss and passband narrowing,
  crosstalk, and the G.671 limits for WWDM couplers
* ``osnr``: OSNR along a chain of amplified spans, checked against an interface
* ``budget``: optical loss and power budgets (ITU-T G.957, G.959.1, G.984.2, G.Sup39), drawn by
  ``budget_views``

Every quantity carries its unit in its name: ``_nm``, ``_km``, ``_db``, ``_dbm``, ``_db_per_km``.
"""
