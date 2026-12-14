`av.display` sizes and checks displays in A/V rooms: `farthest_viewer_mm` and `image_height_mm`
by the AVIXA V202.01 DISCAS methods (basic decision making from element height, analytical
decision making from pixel rows), `Image` by diagonal, height and aspect ratio, `panel` for the
smallest generic flat panel tall enough, and `Display` on any wall at a mounting height.
`check` measures a display against a seating plan: an image off its wall or over the ceiling,
the farthest seat beyond the DISCAS distance (with the image height it needs), seats outside
the horizontal viewing area and seats looking up too steeply. `throw_distance_mm`,
`projected_contrast` and `check_contrast` cover projector throw and image contrast against the
ANSI/AVIXA V201.01 minimums. Aspect ratios, panel sizes, categories and viewing geometry are
in `data/av_displays.toml`, pending validation (#411, step 3).
