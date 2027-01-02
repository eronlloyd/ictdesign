Photos and other people's details on a sheet (#1466, step 1): `draw.graphics.read_graphic` reads a
PNG, JPEG or SVG file as a static graphic, a view that is kept apart from the model. It is on the
layer `static`, is one part with its id, and prints who made it, its source and its license under the
view and in the file's metadata. `SheetSet.check` warns about a graphic with no license and a picture
too coarse to print. See
[Put photos and other people's details on a sheet](https://www.ictdesign.dev/howto/static-graphics/).
