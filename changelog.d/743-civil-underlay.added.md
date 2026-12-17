`ictdesign.underlay`: read a civil plan PDF onto the site grid and review the duct bank it
proposes (#743). `calibrate` ties a page to the site by two points, a least-squares fit or the
sheet's scale text; `linework` reads every path and word of a vector page with its CAD layer;
`features` sorts them into civil features by the rules of `data/underlay.toml` and gives the
existing utilities as `pathways.locates.Utility`; `ductbank` turns the proposed duct bank into a
`spaces.site.Site`; `review` checks it against an owner's requirements (new example checklist
`osp-ductbank`, with `ductbank:` tests that `provisions.resolves` knows), routes the planned
cables, writes the issues and the changes `revise` makes as markups, and `overlay` writes the
fiber routing plan onto the sheet as its own optional content layers. `synth` draws a synthetic
Civil 3D style sheet with planted problems. How-to: *Review a civil sheet's duct bank and overlay
the fiber routing*.
