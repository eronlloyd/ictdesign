`planning.floor.overhead`: a section across a planned hall's rows with everything over them at its
height: trays, busways, pipes, the trapezes or racking that hold them, closed aisles' roofs, lights,
sprinklers and ducts, with the clear heights as dimensions. `clear_heights` finds the least over each
row and aisle, and `check_overhead` what runs into what, such as a tray's rods through the busway over
it. `ictutils hall-plan` writes the section of the best layout to `layout-1-overhead.svg`. A how-to guide,
[See what hangs over a row](https://docs.ictdesign.dev/howto/overhead-section/), goes with it (#980).
