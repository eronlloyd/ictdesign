Provisions hold several editions of one document: `data/provisions/<slug>.<edition>.toml` beside
`<slug>.toml`, `provisions.editions(slug)` and `document(slug, edition)`, and `load_all(folder)` for
a project's own. A document has a `release` and a `fingerprint` of its rows, and a provision or value
the `page` it is printed on (#639).
