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

> **Status:** version 0.3.0, early. 527 tests pass and two independent reviews are closed, but no
> one outside the project has tried it yet. Not on PyPI. See [PROGRESS.md](PROGRESS.md) for what
> has been measured and what is missing.

## What it does

Every number keeps:

- its **unit**, so metres and feet are converted rather than mixed up, and adding kilograms
  to metres is an error;
- its **uncertainty**, carried through the arithmetic, with shared inputs handled correctly;
- **how you know it**: measured, cited, assumed or estimated. A result is only as sure as its
  weakest input;
- **where it came from**: the source, and for a quote, the document and line;
- **its history**, every step from the inputs to the result;
- **the limits of its formulas**. A formula used outside its range marks the result, and
  everything worked out from it, as extrapolated.

Then it can hand all of that to someone else as one web page they can check.

## Who it is for

| You are | You use it to |
| --- | --- |
| A student in a lab course | get the ± right, see which measurement to improve, and hand in a report that shows its working |
| A teacher | show where uncertainty comes from, step by step, in a notebook |
| An engineer | keep design numbers tied to their sources, and notice when a formula is used outside its range |
| An analyst | trace each figure in a report back to the line of the filing it came from |
| Someone using an AI assistant | make it give a checkable quote for every number, and list the ones it made up |
| A reviewer | check a calculation someone sent you, without running their code |

## Install

You need Python 3.11 or newer. tallymark is not on PyPI yet. Install it straight from GitHub:

```text
pip install "git+https://github.com/pranavshantagiri/tallymark.git"
```

With the tools for AI assistants:

```text
pip install "tallymark[agent] @ git+https://github.com/pranavshantagiri/tallymark.git"
```

No git? Use the green **Code** button, choose **Download ZIP**, unzip it, and run `pip install .`
inside the folder. Step-by-step instructions for everything are in [GUIDE.md](GUIDE.md).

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

## Hand it to somebody else

```python
tm.report(g, title="Gravity from a pendulum").save("pendulum.html")
```

![The report: gravity as 9.79 ± 0.45 m/s², its inputs, and a chart of where the uncertainty comes from](docs/report.webp)

That is one web page with the result, the doubts, the steps and the sources. It works offline.
Anyone can check it:

```text
$ tallymark verify pendulum.html
OK           Data: matches its hash, so it was not changed by accident
OK           Page: what you see matches the data
OK           Arithmetic: 5 steps repeated, same answers
OK           Sources: no cited numbers to look up
```

This shows the page is consistent. It does not show who made it or whether the sources are
right.

If a number comes from a text or HTML file, tallymark can look it up for you, and refuse it if the
quote is missing or says something else:

```python
tm.cited(
    1.2,
    "million USD",
    source="2025 report",
    quote="Revenue was $1.2 million in 2025",
    document="report.txt",
)
```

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
- Where a formula curves too sharply for the usual ±, you see `?` or "at least".
  `tm.monte_carlo(x)` gives a better answer there.
- It can't tell whether a source is right. It can only check that a quote is really there.
- It reads quotes in English text and HTML files, not PDFs.

## Learn

- [GUIDE.md](GUIDE.md): how to use it, from installing to checking a report, with a table of what
  to do when something looks wrong.
- Four short notebooks in [lessons](lessons): a pendulum, a resistor, a pipe and a report.
- [SPEC.md](SPEC.md): exactly what everything means.
- [PROGRESS.md](PROGRESS.md): what has been built and measured so far, and what is next.

There is also a guide to
[using it with an AI assistant](docs/ai-tools.md), including [what that does not
prevent](docs/threats.md).

## How it compares

[pint](https://pint.readthedocs.io) does the units and
[uncertainties](https://uncertainties.readthedocs.io) does the ±. tallymark is built on both. It
adds sources, how you know each number, and the limits of formulas. If you only need units or
error propagation, use those directly. For formal metrology, look at
[GTC](https://gtc.readthedocs.io).

## Licence

Apache-2.0
