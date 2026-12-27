`cabling.risers`: a building's riser from its floors. `propose` adds up the strands each
telecommunications room needs for its tenants and its outlets, sizes and measures a fiber cable to it
from the main room, and lines the sleeves up through the rooms that stand over each other. `place`
puts them on the plans and gives a `BuildingBackbone` to check and draw. `cabling.building_sheets`
puts the whole building on a drawing set: a plan of each floor, the riser and the schedules (#1020).
