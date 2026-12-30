# API stability

Code written against the library should keep working when you upgrade, whether a person or an
agent wrote it. The library isn't at 1.0 yet, and some of it is still finding its shape, so each
public module says which of two levels it is at.

| Level | What it means |
|---|---|
| **Stable** | A name or an argument is only renamed or removed after a release in which the old one still works and warns with `DeprecationWarning`. |
| **Provisional** | Names may change in any release. The changelog says what changed. |

What the guides, the tools site and the plugins already build on is stable. A module that is new
in a release starts as provisional, and moves up once its names have held for a release. The level
is at the top of each page of the [API reference](../reference/index.md).

## Ask the library

[`ictdesign.stability`](../reference/stability.md) gives the level of a module, or of a class or
function in one. An agent can check a name before it builds on it.

```python
from ictdesign.spaces.floor import Layout
from ictdesign.stability import level

print(level(Layout))
print(level("ictdesign.planning.floor.search"))
```

```text
stable
provisional
```

It raises a `StabilityError` for a name that isn't public.

## What is public

- A name with a leading underscore is internal, in a module or in a class.
- Where a module has an `__all__`, only the names in it are public.
- Anything else a module defines is public.

An internal name can change or go at any time, with no warning. If you need one, open an
[issue](https://github.com/eronlloyd/ictdesign/issues) that says what for.

## What the promise doesn't cover

- **Values.** A row of [reference data](data.md) changes when its source does, or when it turns out
  to be wrong. The changelog says so.
- **The look of a drawing.** Line weights, colors and the exact SVG may change.
- **The words of a message.** Test an error by its class and a problem by its `kind`
  ([errors and problems](errors-and-problems.md)).
- **A provisional class in a stable one.** A `Layout` is stable, and holds some parts that are
  still provisional, such as its guide lines.

## Upgrade without surprises

Run your tests with warnings turned into errors, on the release you have, before you move to the
next one:

```sh
python -W error::DeprecationWarning -m pytest
```

Each warning names the new name to use. Once none is left, the next minor release has nothing that
stops your code in the stable modules.
