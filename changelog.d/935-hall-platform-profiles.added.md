`planning.platform_profiles` and `ictutils hall-profile` grade a hall's layout against what an OCP
platform asks of it: the OCP Ready colocation guidelines (`ocp-colo`, graded optimum or acceptable),
Project Deschutes' hot aisle containment (`deschutes-redmond-hac`) and the Open Data Center hall
(`ocp-ml`). It measures the aisles, the ways across the rows, the ceiling, the floor's ratings and
height, the cabinets and the doors equipment comes in by. Each finding names its clause, and what
nobody has given is "not known", never a pass. The values are in `data/platform_profiles.toml`, and the
guide [Check a hall against an OCP platform](https://www.ictdesign.dev/howto/check-a-hall-against-ocp/)
uses them (#935).
