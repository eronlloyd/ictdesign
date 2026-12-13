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

The core library has no dependencies. Three extras add output formats to the drawing engine,
a fourth plots OTDR traces with matplotlib, and a fifth, still being built, writes and reads
IFC models through IfcOpenShell:

| Extra | Adds | Installs |
| --- | --- | --- |
| `pdf` | [`draw.pdf`](../reference/draw/pdf.md): drawings as PDF | reportlab |
| `dxf` | [`draw.dxf`](../reference/draw/dxf.md): drawings as DXF for CAD | ezdxf |
| `png` | [`draw.png`](../reference/draw/png.md): drawings as PNG images | Pillow |
| `plot` | [`optical.otdr.draw.plot()`](../reference/optical/otdr/draw.md): OTDR traces in notebooks and as PNG | matplotlib |
| `ifc` | [`ifc`](../reference/ifc/index.md): IFC models (in progress for 0.6, [#354](https://github.com/eronlloyd/ictdesign/issues/354)) | IfcOpenShell (LGPL-3.0-or-later, about 260 MB with its dependencies) |

```sh
python -m pip install "ictdesign[pdf,dxf,png]"
```

## Check the installation

```pycon
>>> import ictdesign
>>> ictdesign.__version__  # doctest: +SKIP
'0.5.0'
```

## Upgrading from ictdesigntools

Until 0.5 the library was called `ictdesigntools`. Install `ictdesign` instead, and change the
name in your imports:

```python
from ictdesign.pathways import conduit
```

Files saved by 0.4 and earlier (records, stored drawings, capacity plans) read as they are.
