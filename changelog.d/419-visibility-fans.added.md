`geometry.plan.visibility` casts a fan of rays from a point, stopped by walls and other
occluders, with a ray either side of every wall end so shadows are exact, and
`geometry.plan.fan_polygon` turns it into the region it covers, whole or as a band between two
distances. `draw.fans.fan_bands` draws a fan in translucent bands of distance, such as a
camera's identify, recognize and observe zones (#419).
