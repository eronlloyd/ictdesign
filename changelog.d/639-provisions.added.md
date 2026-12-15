`ictdesign.provisions`: requirements, recommendations, permissions and information from codes,
standards and owner design standards, one discrete point per record. A clause breaks out into
sub-provisions by its point's path (`9.3.4/2/b`), parents combine their children (`all`,
`any`, `n_of`), and each point says which library check covers it. `loads` and `load` read a
project's own documents, `document(slug)` the library's in `data/provisions/` (first:
`nfpa-70` 2023 and `tia-569` E, mirroring the rules the library already cites, all proposed
and pending validation); `Document.coverage()` and `coverage_rows()` give the coverage matrix
and `check()` what a reviewer should look at (#639, phase 1).
