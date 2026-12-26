`Drawing.bounds()` now counts a group with a `clip` only as far as its clip, so a sheet with
cropped views or a paginated page no longer reports, or zooms to fit, the parts cut off it.
