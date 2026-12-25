`planning.floor.rules`: rule files for hall layouts. One TOML file holds the limits every design
must meet, each with its basis, the standard or code value it is tied to, why it is there and who
has to agree before it changes, and the goals that make one design better, in order.
`RuleSet.judge` measures a tray study against them, `rank` puts several in order, a project's file
can extend another, and `@measure` adds something new to measure. A how-to guide,
[Judge a hall's designs by a rule file](https://docs.ictdesign.dev/howto/layout-rules/), goes with
it (#980).
