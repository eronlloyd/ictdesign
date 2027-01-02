**Vertical cable managers in a hall template** (#761): `HallTemplate(managers=...)` gives the compute,
network and spine racks their own, on one side or both. A size you leave out is worked out from the
cords of the fullest rack, at a maker's fill (`manager_basis`), and
`planning.floor.rack_managers.check_managers` warns of managers that are too full. The guide is
[Study a hall from a template](https://www.ictdesign.dev/howto/study-a-hall-template/).
