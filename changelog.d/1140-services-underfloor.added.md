**Planning:** a hall's power and cooling can run under its raised floor. A `[[service]]` with an `elevation_mm`
below 0 is laid between the pedestals, as near the place asked for as they and the trays leave room, with a hose or
whip up through a panel into the bottom of every cabinet that uses it. The panels' openings, the airflow panels, the
floor's loads, the plan, the building model and the bill of materials all count them. The guide
[Power and cool a hall from under its floor](https://www.ictdesign.dev/howto/power-and-cool-from-below/) shows it.
`pathways.underfloor.services_between_posts` does it for any layout, `pathways.connections.connect` joins cabinets
from below round a `floor` it is given, and `underfloor_section` draws the pipes, hoses and whips (#1140).
