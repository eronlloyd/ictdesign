`pathways.pole_lines`: `pole_lines(site)` sets a pole line along every street of a site, in
the alleys behind lots that back onto one, with poles inside the right of way no more than 45 m
apart, a shared corner pole where two lines meet, each span's street, rail and creek crossings,
higher attachments on taller poles over rails, and down guys at dead ends and sharp angles
(#758). `network.pon.ftth.design(..., guide="aerial")` routes the FTTH design pole to pole on
those lines, serving each lot from the line nearest it; `lashed` lashes its cables to the spans
for the strand and pole checks; `pathways.pole_loading.guy` guys the poles left over half their
capacity; `routing.streets.build(..., crossings=False)` joins lines only where they share a
point. The route plan draws the poles and spans on their own layers.
