`api.design_edit` and `api.layout_edit` answer an edit with a missing, unknown or wrong key with a
`hint`: a line that works. `design_edit` refuses a value of the wrong kind, such as a `position` of
`"U40"`, as a problem instead of raising an error, and takes null for a key that can be left out.
A whole result passed in place of its `design` or `layout` is told so (#1388).
