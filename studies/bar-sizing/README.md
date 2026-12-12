# Bar sizing study (#323)

Each PNG shows one chart three ways: today's rule (`bar_mm=6`), a fixed 12 mm cap, and an
auto rule (bars fill 3/4 of their band, no thicker than 1/4 of the value axis). `study.py`
renders them through a temporary hook in `BarChart.items`; it is not part of the package.
This folder is for review on #323 and is not meant to merge.
