`optical.otdr.read()` checks the checksum by both rules makers use: a CRC-16/CCITT-FALSE over
the bytes before the value, or over the whole file with the value's own bytes as zero. Files of
the second kind read `checksum_ok` None; they now read True. A file that fits neither stays
None. `sor.toml` records both rules (`zeroed = true`) and what was learned about the makers'
own blocks, the averages count and the markers. (#510)
