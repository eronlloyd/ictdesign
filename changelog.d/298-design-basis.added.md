`ictdesign.references`: the editions of the codes and standards the library cites
(`data/references.toml`), and pins that hold a design to one edition and release of its provisions,
with a warning when it is superseded and an error when its rows changed. A design carries them as its
`basis` (`design.add_basis`, `remove_basis`), agents set them with the `add-basis` edit, and a new
guide, *Pin a design to an edition of a standard*, shows it (#298, #639).
