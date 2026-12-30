---
index: 330
group: "Drawings and sheets"
summary: "fractions, subscripts, powers, roots and units set from the drawing's own text and lines, worked calculations lined up on their equals signs, and SymPy expressions, with alt text."
---

# Set equations on a drawing

A reference sheet or a detail often needs its working shown: the formula, the values put in
and the result. [`draw.equations`](../reference/draw/equations.md) sets equations from the
drawing's own text and lines, in IBM Plex Math, which comes with the library, so an equation is
vector in SVG and PDF, draws as other text does in PNG, and is the same, byte for byte, every
time. Its extents are measured, so it is placed like any other part of a drawing.

## An equation

Build an expression from symbols, operators and the constructs a formula needs: `Sub` and
`Sup` for subscripts and powers, `Frac`, `Sqrt`, `Paren` and `Unit` for a value and its unit.
A string stands for a `Sym`. `Equation` sets it at a size, in drawing units:

```pycon
>>> from ictdesign.draw.equations import Equation, Frac, Op, Paren, Row, Sub, Sup, log10
>>> # Build the equation from left to right
>>> loss = Equation(
...     Row(
...         Sub("L", "total"),
...         Op("="),
...         Sub("L", "fiber"),
...         Op("+"),
...         Sub("N", "c"),
...         Op("×"),
...         Sub("L", "c"),
...     ),
...     size=5,
... )
>>> # Its size on paper, in millimeters
>>> round(loss.width, 1), round(loss.height, 1)
(49.2, 4.5)
>>> d = loss.drawing(margin=2)
```

<!-- output: d as equation-loss.svg -->
![The total loss equation set from the code: L sub total equals L sub fiber plus N sub c times L sub c](images/equation-loss.svg)

`drawing()` gives the equation on its own, framed by its extents; `draw(x, y)` gives its
shapes with its top left corner at a point, to add to a larger drawing. Fractions sit on a bar
at the height of a minus sign, and parentheses grow to what they hold:

```pycon
>>> # Fractions, powers and logarithms
>>> fspl = Equation(Row("FSPL", Op("="), Sup(Paren(Frac(Row("4", "π", "d"), "λ")), "2")), size=5)
>>> dbm = Equation(Row("P", Op("="), "10", Op("×"), log10(Frac(Sub("P", "mW"), "1 mW"))), size=5)
>>> from ictdesign.draw import Drawing
>>> d = Drawing().add(*fspl.draw(0, 0), *dbm.draw(0, fspl.height + 4)).fit(2)
```

<!-- output: d as equation-constructs.svg -->
![Two equations: free-space path loss equals open 4 pi d over lambda close squared, and P equals 10 times log base 10 of P sub mW over 1 mW](images/equation-constructs.svg)

A letter on its own is a variable and is set in italics. Numbers, units, words, function names,
π and subscripts that are labels are upright, as ISO 80000-2 sets them. `Sym("e", upright=True)`
sets another letter upright, such as the constant e. The spacing, the radicals and the tall
parentheses are the font's own. In a PDF an italic *P* is copied and found as a plain P.

## Alt text

Every equation reads aloud, for the alt text a sheet or a post needs:

```pycon
>>> # The words a screen reader says
>>> fspl.alt
'FSPL equals open open 4 π d close over λ close squared'
>>> loss.alt
'L sub total equals L sub fiber plus N sub c times L sub c'
```

## A worked calculation

`worked()` sets three lines lined up on their equals signs: the formula, the formula with its
values put in, and the result. Take the values and the result from the library's own model
call, never from the drawn expression, so the sheet shows exactly what the library computes.
Here the fiber loss of a 2.5 km link at 1310 nm comes from
[`optical.budget`](../reference/optical/budget.md):

```pycon
>>> from ictdesign.draw.equations import Unit, worked
>>> from ictdesign.optical.budget import LossInput, calculate_loss
>>> # Work out a loss, then show how
>>> result = calculate_loss(LossInput(wavelength_nm=1310, length_km=2.5))
>>> fiber = result.items[0]
>>> fiber.quantity, fiber.unit, fiber.loss_db
('2.5 km', '0.4 dB/km', 1.0)
>>> value, unit = fiber.unit.split(" ")
>>> # The formula, the numbers in it, and the answer
>>> w = worked(
...     Sub("L", "fiber"),
...     Row("α", Op("×"), "ℓ"),
...     Row(Unit(value, unit), Op("×"), Unit(*fiber.quantity.split(" "))),
...     Unit(f"{fiber.loss_db:g}", "dB"),
...     size=5,
... )
>>> w.alt
'L sub fiber equals α times ℓ; equals 0.4 dB/km times 2.5 km; equals 1 dB'
>>> d = w.drawing(margin=2)
```

<!-- output: d as equation-worked.svg -->
![A worked calculation on three lines: L sub fiber equals alpha times ell, equals 0.4 dB/km times 2.5 km, equals 1 dB](images/equation-worked.svg)

## From SymPy

With SymPy installed, `from_sympy` sets a SymPy expression or equality, so a formula checked
symbolically can be drawn as it is. Symbols named `alpha` or `lambda` are set as Greek letters
and `L_total` as L with a subscript:

```pycon
>>> import sympy
>>> # Or let SymPy write it
>>> P, R = sympy.symbols("P R")
>>> from ictdesign.draw.equations import from_sympy
>>> rms = Equation(from_sympy(sympy.Eq(sympy.Symbol("I_rms"), sympy.sqrt(P / R))), size=5)
>>> rms.alt
'I sub rms equals the square root of P over R'
>>> d = rms.drawing(margin=2)
```

<!-- output: d as equation-sympy.svg -->
![I sub rms equals the square root of P over R, set from a SymPy expression](images/equation-sympy.svg)
