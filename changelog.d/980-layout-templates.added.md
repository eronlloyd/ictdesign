**Use a saved hall layout again** (`planning.floor.layout_template`, `[template]` in a hall's file):
`ictutils hall-plan` and `search` start from a saved layout in place of a search. They keep its rows,
pods and MDAs, or its rows alone for other pods, in the same hall or another, and measure every rule
again. `HallTemplate.from_layout` reads a dealt hall's template back from its layout. See
[Use a saved layout as a template](https://www.ictdesign.dev/howto/layout-as-a-template/)
([#980](https://github.com/eronlloyd/ictdesign/issues/980)).
