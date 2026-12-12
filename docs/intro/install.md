# Installation

`ictdesign` needs Python 3.14 or newer.

=== "uv"

    ```sh
    uv add ictdesign
    ```

=== "pip"

    ```sh
    python -m pip install ictdesign
    ```

## Optional extras

The core library has no dependencies. Three extras add output formats to the drawing engine:

| Extra | Adds | Installs |
| --- | --- | --- |
| `pdf` | [`draw.pdf`](../reference/draw/pdf.md): drawings as PDF | reportlab |
| `dxf` | [`draw.dxf`](../reference/draw/dxf.md): drawings as DXF for CAD | ezdxf |
| `png` | [`draw.png`](../reference/draw/png.md): drawings as PNG images | Pillow |

```sh
python -m pip install "ictdesign[pdf,dxf,png]"
```

## Check the installation

```pycon
>>> import ictdesign
>>> ictdesign.__version__  # doctest: +SKIP
'0.4.1'
```

## Upgrading from ictdesigntools

Until 0.5 the library was called `ictdesigntools`. Install `ictdesign` instead, and change the
name in your imports:

```python
from ictdesign.pathways import conduit
```

The old package's last release, `ictdesigntools` 0.5.0, installs `ictdesign` and forwards every
`ictdesigntools` import to it with a `FutureWarning`, so code written for 0.4 keeps running
while you move. Files saved by 0.4 and earlier (records, stored drawings, capacity plans) read
as they are.
