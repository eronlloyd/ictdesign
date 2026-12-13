Transceiver specifications (#369): `data/specifications.toml` tracks 35 MSA and SFF documents
in three layers (form factor, management interface, optical PMD), each with its latest
revision and date, its download link or portal and its status (active, maintenance, dormant
or superseded, with what replaced it). `parts.specifications` loads them; a test checks that
every form factor in `data/form_factors.toml` has a defining document and its management
interface. QSFP112 now carries its power classes (1.5 to 5.0 W, and declared above) from the
QSFP112 MSA Rev 2.1.2, which confirms it takes the SFF-8661 module.
