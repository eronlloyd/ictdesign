`draw.styles.apply_style` and `highlight` now restyle parts placed with `Use`, by each placement's own
data. They passed them through unchanged, with no warning, so a cabinet over its limit could stay
gray (#1276).
