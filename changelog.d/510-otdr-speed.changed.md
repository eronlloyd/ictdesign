`optical.otdr` is faster. `analyze()` reuses each window's line, keeps compensated running
sums (exact far down a long trace, where the plain ones lost digits and windows were summed
again one by one), and takes a window of one clipped value as it is: 1.5 to 7 times faster on
real traces, with the same events. Trace drawings are about half the size and take about 30 % less
time, as does reading a file with wrapped samples. `scripts/bench_otdr.py --analyze`
times analysis and drawing. (#510)
