`optical.otdr.draw.bidirectional_sheet()` puts a fiber's acceptance from both ends on one sheet
(#152): the A-to-B and B-to-A traces on one chart, the B-to-A trace mirrored to the A end and
each marker carrying its own direction's reading, over `bidirectional_table()`'s table of the
pairs with the pass or fail on their mean. It takes a `window_m` for the chart and a `result`
from `bidirectional()`, and `draw.pdf.pdf_file()` makes it a page.
