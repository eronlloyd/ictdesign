`ictutils validate` checks a whole design with one command: every check that applies, the
library's checklist for telecom rooms, and your own rules with `--rules`. It says what failed, what
passed and what the design doesn't say enough to answer, as text, JSON or CSV, and exits with 1 on
an error. `ictdesign.design_validation` does the same from Python
([guide](https://www.ictdesign.dev/howto/validate-a-design/), #1289).
