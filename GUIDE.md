# How to use tallymark

Step-by-step instructions, from installing to handing a checked report to someone else. Every
example on this page is run as a test, so the output shown is what you will get.

1. [Install](#1-install)
2. [Your first number](#2-your-first-number)
3. [Say how you know each number](#3-say-how-you-know-each-number)
4. [Units](#4-units)
5. [Uncertainty](#5-uncertainty)
6. [Formulas with limits](#6-formulas-with-limits)
7. [Asking a number questions](#7-asking-a-number-questions)
8. [Reports and checking them](#8-reports-and-checking-them)
9. [Numbers from documents](#9-numbers-from-documents)
10. [With an AI assistant](#10-with-an-ai-assistant)
11. [When something looks wrong](#11-when-something-looks-wrong)

## 1. Install

You need Python 3.11 or newer. Check with `python --version`.

tallymark is not on PyPI yet. Install it straight from GitHub:

```text
pip install "git+https://github.com/pranavshantagiri/tallymark.git"
```

That needs [git](https://git-scm.com/downloads). Without git, download the code with the green
**Code** button on the GitHub page, choose **Download ZIP**, unzip it, and run this inside the
folder:

```text
pip install .
```

Or, if you were given the built file:

```text
pip install tallymark-0.3.0-py3-none-any.whl
```

For the AI assistant tools, add the extra part:

```text
pip install "tallymark[agent] @ git+https://github.com/pranavshantagiri/tallymark.git"
```

From a downloaded folder, that is `pip install ".[agent]"`.

To check that it worked:

```text
python -c "import tallymark; print(tallymark.__version__)"
```

## 2. Your first number

Make a file called `first.py`:

```python
import tallymark as tm

length = tm.measured(1.200, "m", 0.002, source="ruler")
period = tm.measured(2.20, "s", 0.05, source="stopwatch")
g = 4 * tm.pi**2 * length / period**2
print(g)
```

Run it with `python first.py`. You will see `9.79 ± 0.45 m/s²  [measured]`.

In a `.py` file, a line such as `g` on its own prints nothing. Use `print(g)`. In a Jupyter
notebook the last line of a cell shows itself, so `g` is enough there.

## 3. Say how you know each number

```python
>>> import tallymark as tm
>>> tm.measured(20, "degC", 0.5)
20.00 ± 0.50 °C  [measured]
>>> tm.cited(9.81, "m/s^2", source="textbook")
9.81 ± ? m/s²  [cited]
>>> tm.assumed(0.8, "", 0.1, source="my guess for efficiency")
0.80 ± 0.10  [assumed]

```

| Use | For | Source |
| --- | --- | --- |
| `tm.measured` | read from an instrument | optional |
| `tm.cited` | found in a book, paper or report | required |
| `tm.assumed` | a value you chose | required |
| `tm.estimated` | a rough guess, yours or an AI model's | required |
| `tm.exact` | a definition or a count, with no doubt | not needed |

A result is labelled with the weakest of its inputs, in this order: exact, measured, cited,
assumed, estimated. One guess makes the whole result a guess:

```python
>>> (tm.measured(2, "m", 0.1) * tm.estimated(3, "", 1, source="rough")).basis
'estimated'

```

## 4. Units

Write units the way you would say them: `"m"`, `"km/h"`, `"kg*m/s^2"`, `"degC"`, `"percent"`,
`"million USD"`. Use `""` for a plain number.

```python
>>> tm.measured(3.0, "cm", 0.1).to("mm")
30.0 ± 1.0 mm  [measured]
>>> tm.measured(2, "m", 0.1) + tm.measured(30, "cm", 1)
2.30 ± 0.10 m  [measured]
>>> tm.measured(5, "kg", 0.1) + tm.measured(2, "m", 0.1)
Traceback (most recent call last):
tallymark.errors.UnitError: can't add kg and m: they measure different things

```

Currencies are never converted into each other, because the rate changes from day to day.

## 5. Uncertainty

The third argument is the standard uncertainty, the usual "±". If you don't know it, leave it
out. tallymark shows `?` rather than pretending it is zero:

```python
>>> tm.measured(5, "kg")
5 ± ? kg  [measured]

```

Each number keeps track of what it depends on, so shared inputs are handled correctly. Two
separate readings of 10 m differ by something. The same reading minus itself is exactly zero:

```python
>>> tm.measured(10, "m", 0.1) - tm.measured(10, "m", 0.1)
0.00 ± 0.14 m  [measured]
>>> x = tm.measured(10, "m", 0.1)
>>> x - x
0 m  [measured]

```

The usual ± assumes the formula is nearly straight over the range of the uncertainty. When it is
not, tallymark says so with `?` or "at least":

```python
>>> tm.measured(0, "m", 1) ** 2
0 ± ? m²  [measured]

```

Then `tm.monte_carlo` gives a second opinion by trying 20,000 random inputs. When a few answers
are extreme, it tells you to use the range:

```python
>>> tm.monte_carlo(1 / tm.measured(1, "", 0.3))
1.109 ± 2.9  [measured]
95% of 20000 draws fell between 0.6286 and 2.348
A few answers are extreme, so use this range and not the ±

```

To get the plain numbers out:

```python
>>> mass = tm.measured(5, "kg", 0.1)
>>> mass.magnitude, mass.u, mass.unit
(5.0, 0.1, 'kg')

```

## 6. Formulas with limits

Most formulas only hold over some range. Write the range down once and tallymark checks it every
time:

```python
>>> @tm.model(valid={"speed": (0, 30, "m/s")}, source="drag table, low speed")
... def drag(speed):
...     return 0.5 * 1.2 * speed**2
>>> drag(tm.measured(10, "m/s", 1))
60 ± 12 m²/s²  [cited]
>>> drag(tm.measured(40, "m/s", 1))
960 ± 48 m²/s²  [cited, extrapolated]

```

"extrapolated" stays on everything worked out from that result. Add `strict=True` to
`@tm.model` to stop with an error instead. Ranges can be one-sided, with `None` for the open side,
and a list such as `["steel", "copper"]` allows only those choices.

## 7. Asking a number questions

```python
>>> length = tm.measured(1.200, "m", 0.002, source="ruler")
>>> period = tm.measured(2.20, "s", 0.05, source="stopwatch")
>>> g = 4 * tm.pi**2 * length / period**2
>>> tm.budget(g)
Where the uncertainty comes from
  period   99.9%  ± 0.44 m/s²
  length    0.1%  ± 0.016 m/s²

>>> tm.agree(g, tm.exact(9.81, "m/s^2"))
They agree: the difference is -0.02 ± 0.45 m/s², 0.0 standard uncertainties

```

- `tm.budget(x)`: which input to measure better.
- `tm.explain(x)`: the formula, every input and where each came from.
- `tm.agree(a, b)`: whether two numbers agree within their uncertainties.

## 8. Reports and checking them

```python
tm.report(g, title="Gravity from a pendulum").save("pendulum.html")
```

This makes one web page with the result, the uncertainty, every step and every source. It needs
no internet and opens in any browser. Inside it is the data, so anyone can check it:

```text
tallymark verify pendulum.html
```

| Exit code | Meaning |
| --- | --- |
| 0 | everything was checked and nothing is wrong |
| 1 | something is wrong |
| 2 | the file could not be read |
| 3 | nothing is wrong, but something could not be checked |

A pass means the page matches its data and the arithmetic gives the same answers again. It does
not show who made the page, that the formulas were the right ones, or that the sources are
correct. Someone who edits a report on purpose can recompute its hash.

## 9. Numbers from documents

If a number comes from a text, HTML, CSV or Markdown file, tallymark can look the quote up and
refuse it if the quote is missing or says something different:

```python
revenue = tm.cited(
    1.2,
    "million USD",
    source="2025 annual report",
    quote="Revenue was $1.2 million in 2025",
    document="report.txt",
)
```

It reads the words around the number: multiples such as "million" or a table headed "(in
thousands)", currencies, units, minus signs written as brackets, and a stated ±. What the document
does not say is kept as a note and shown in the report. To check the quotes again later:

```text
tallymark verify pendulum.html --document report.txt
```

It does not read PDFs. Save the page as text or HTML first.

## 10. With an AI assistant

tallymark can run as an MCP server. The assistant then has to cite a quote for each number and do
its arithmetic through tallymark, and you can check its answer:

```text
tallymark serve --documents C:/work/filings --output C:/work/reports
tallymark check-text answer.txt C:/work/reports/answer.html
```

Setup for different programs is in [docs/ai-tools.md](docs/ai-tools.md). What it can and cannot
prevent is in [docs/threats.md](docs/threats.md). In our one small test it did not make the model
more accurate. It made the answer checkable.

## 11. When something looks wrong

| You see | Why | What to do |
| --- | --- | --- |
| Nothing printed | a bare expression in a `.py` file | wrap it in `print(...)` |
| `± ?` | an input has no stated uncertainty, or the formula is flat there | give the uncertainty, or try `tm.monte_carlo` |
| `± at least` | the formula curves too much for the usual ± | use `tm.monte_carlo` |
| `UnitError` | units that can't be combined, or a plain number added to a value with a unit | give the number a unit with `tm.exact(9.81, "m/s^2")` |
| `[extrapolated]` | a formula was used outside its stated range | check the range, or find a formula that covers it |
| `SourceError` | the quote is not in the document, or gives another number | copy the quote exactly, with the words around the number |
| `RecordError` | a report file is damaged or was changed | ask for the original |

Exact definitions of everything are in [SPEC.md](SPEC.md).
