A firm can lay out its own title block in a TOML file: `SheetSet(title_block="ours.toml")`, read by
the new `draw.title_block`. It goes down the right edge or along the bottom, with fields of your own
filled in from `Project(fields=...)` and `Sheet(fields=...)`. The set's check reports a field with no
value and text that doesn't fit. The library's own title block is written in the same format.
