# tallymark

**Numbers that keep their receipts.**

A number gets copied into a report. Later someone asks where it came from, how sure you are,
and whether the formula even applied. tallymark keeps the answers attached to the number.

```python
import tallymark as tm

L = tm.measured(1.200, "m", 0.002, source="ruler, bench 3")
T = tm.measured(2.20, "s", 0.05, source="stopwatch")
print(4 * tm.pi**2 * L / T**2)
```

```text
9.79 ± 0.45 m/s²  [measured]
```

That is gravity, measured with a string. The unit and the ± were worked out for you.

## Install

Python 3.11 or newer. tallymark is not on PyPI yet, so install it from this folder:

```text
pip install .
```

## What you can ask a number

**Which measurement should I improve?**

```python
>>> import tallymark as tm
>>> L = tm.measured(1.200, "m", 0.002, source="ruler, bench 3")
>>> T = tm.measured(2.20, "s", 0.05, source="stopwatch")
>>> g = 4 * tm.pi**2 * L / T**2
>>> tm.budget(g)
Where the uncertainty comes from
  T   99.9%  ± 0.44 m/s²
  L    0.1%  ± 0.016 m/s²

```

A better ruler would not help. A better stopwatch would.

**Where did it come from?**

```python
>>> tm.explain(g)
g = 9.79 ± 0.45 m/s²
<BLANKLINE>
How
  g = 4 × π² × L / T²
<BLANKLINE>
Inputs
  π = 3.14159265359  exact  mathematical constant
  L = 1.2000 ± 0.0020 m  measured  ruler, bench 3
  T = 2.200 ± 0.050 s  measured  stopwatch
<BLANKLINE>
Basis: measured

```

**Does the formula apply here?**

```python
>>> @tm.model(valid={"reynolds": (4000, 100_000)}, source="Blasius, smooth pipes")
... def friction_factor(reynolds):
...     return 0.316 * reynolds**-0.25
>>> friction_factor(2000)
0.047253  [cited, extrapolated]

```

The right answer at 2000 is 0.032, so that number is 48% too high. The label is what tells you,
and everything you calculate from it carries the label too.

## Say how you know

| Use | For |
| --- | --- |
| `tm.measured` | something you read from an instrument |
| `tm.cited` | something you found in a document |
| `tm.assumed` | something you chose |
| `tm.estimated` | a guess, yours or an AI model's |

A result is labelled with the weakest of its inputs. Plain Python numbers still work, and count
as exact.

The third argument is the standard uncertainty. If you don't know it, leave it out. tallymark
shows `?` instead of pretending it is zero.

## Good to know

- In a script, use `print(...)`. In a notebook, the last line of a cell shows itself.
- It handles one number at a time, not arrays.
- The ± comes from your inputs. It does not include errors in the formula itself.
- The ± is approximate where a curve bends sharply. `tm.monte_carlo(x)` gives a second opinion.
- It can't tell whether a source is right, only what you said the source was.

## Learn

Three short notebooks in [lessons](lessons): a pendulum, a resistor and a pipe.
[SPEC.md](SPEC.md) defines exactly what everything means.

## How it compares

[pint](https://pint.readthedocs.io) does the units and
[uncertainties](https://uncertainties.readthedocs.io) does the ±. tallymark is built on both. It
adds sources, how you know each number, and the limits of formulas. If you only need units or
error propagation, use those directly. For formal metrology, look at
[GTC](https://gtc.readthedocs.io).

## Licence

Apache-2.0
