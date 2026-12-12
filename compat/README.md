# ictdesigntools is now ictdesign

The library was renamed in 0.5.0. Install it under its new name:

```sh
pip install ictdesign
```

and change `ictdesigntools` to `ictdesign` in your imports:

```python
from ictdesign.pathways import conduit
```

This package, `ictdesigntools` 0.5.0, is the last under the old name. It installs `ictdesign`
and forwards every `ictdesigntools` import to it, with a `FutureWarning`, so code written for
0.4 keeps running while you move. It follows `ictdesign` up to 1.0.

Documentation: https://docs.ictdesign.tools
