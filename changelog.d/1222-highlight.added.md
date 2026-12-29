`draw.styles.highlight(drawing, condition, style)` colors the parts a condition holds for. `renderers_merge = "over"` in a style
file lays a rule's style over a part's own, so a rule that only sets a fill keeps the outline (#1222).
