`network.cvt` writes a GPU cluster's cables as the workbook NVIDIA's Cable Validation Tool
checks an installed fabric against. `workbook(superpod_build("dgx-gb300"))` names every port as
its switch's operating system does, `check` lists what the tool would refuse, and `to_xlsx` and
`csv` save it. See
[Check an installed fabric against its design](docs/howto/cable-validation.md) (#925).
