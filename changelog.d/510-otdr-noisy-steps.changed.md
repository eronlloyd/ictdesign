`otdr.analyze()` finds small steps on noisy traces that its sliding windows miss, such as a
0.3 dB splice on a multimode trace with 0.1 dB of noise: after the search, it fits lines over
the whole sections either side of each candidate and keeps a step they disagree at clearly.
**Changes results** on such traces; none of the committed sample files changes.
