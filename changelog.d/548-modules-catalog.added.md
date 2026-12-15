`modules.catalog`: modules as data. `data/modules.toml` holds generic module types (an AI
row and pod, a 2 MW power block, a 1 MW cooling block, a network room and a prefab hall block
of four pods), with their ratings as planning assumptions pending validation; `module(slug)`
gives one, and `loads`, `dumps` and `load` keep a project's own modules in the same TOML form
(#548, phase 7).
