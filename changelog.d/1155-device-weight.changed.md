**Hall planner:** the structural loads and the ceiling grid count the cameras, access points and
lights that hang from the structure, with their struts and poles. `planning.floor.hang.drop_loads`
gives each rod's and pole's load, and `HallFile.check_loads`, `HallFile.ceilings` and
`structural_loads` take them as `hung` (#1155).
