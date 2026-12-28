`ifc.view.model_view` draws what hides what correctly: a post in front of a long beam or cabinet no
longer shows it through. It sorted faces by how far away their middles were;
[`geometry.visible.paint_order`](https://www.ictdesign.dev/reference/geometry/visible/) now compares
them where they cover each other, and cuts a face only when two hide each other. Most faces stay whole,
glass has no lines across it, and a face's holes are open (#1099).
