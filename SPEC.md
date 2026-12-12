# tallymark specification

What each idea means, including the awkward cases. If the code and this file disagree, one of
them has a bug. Every rule has an example with an expected result.

## Terms

**Value**: one number with a unit, an uncertainty (maybe unknown), a basis, a source and the
steps that produced it. Values never change after they are made.

**Leaf**: a Value somebody entered. Everything else is **derived**.

**Uncertainty** always means one standard uncertainty.

## M1. Exact numbers

Plain Python numbers used in arithmetic are exact. So are `tm.pi`, `tm.e` and anything made
with `tm.exact`. Exact numbers never weaken a result's basis and contribute no uncertainty.

    2 * tm.measured(3, "m", 0.1)          basis: measured

## M2. Basis

How a number is known, strongest first:

    exact, measured, cited, assumed, estimated

A derived value keeps the set of every basis it depends on. `.basis` is the weakest one and
`.bases` is the full set.

    measured * assumed                    .basis == "assumed"
                                          .bases == {"measured", "assumed"}

`cited` requires a source. The others accept one; a missing source is listed as missing.

## M3. Extrapolation is a flag, not a basis

When a formula is used outside its limits the result carries a warning. Everything calculated
from that result carries it too. The basis does not change.

## M4. Unknown uncertainty is not zero

    tm.measured(5, "m")                   .u is None
    tm.measured(5, "m", 0)                .u == 0

If some inputs have no stated uncertainty, the result's uncertainty covers only the rest. It is
displayed as "at least", `.u_complete` is False, and `.missing_uncertainty` names the inputs.

## M5. Limits and uncertainty

For an input with limits, where `x` is the central value and `u` its standard uncertainty:

| Verdict | Condition |
| --- | --- |
| outside | `x` is beyond a limit |
| borderline | `x` is within the limits but `x - 2u` or `x + 2u` is not |
| inside | everything else |
| unknown | the input is `None`, so it could not be checked |

If the uncertainty of `x` is not known, only the central value is checked, and the message says
so. Limits are inclusive. `outside`, `borderline` and `unknown` each add a warning. Only `outside`
counts as extrapolated.

## M6. Identity

A leaf is the same measurement everywhere it is used.

    x - x                                 0 with uncertainty 0
    a = measured(5, "m", 0.1)
    b = measured(5, "m", 0.1)
    a - b                                 0 with uncertainty 0.1414

## M7. Leaving tallymark

`float(value)` raises an error, because it would silently drop the receipts. Use
`value.magnitude`. `math.sqrt(value)` fails for the same reason; use `tm.sqrt`.

## M8. Comparison

`<`, `<=`, `>`, `>=`, `==` and `bool()` use the central value after converting units. Ordering
two incompatible units raises; `==` between them is False. Values are not hashable.

To ask whether two numbers agree given their uncertainties, use `tm.agree(a, b)`. It compares
the difference with `k` standard uncertainties (default 2), keeping correlations. If either
uncertainty is incomplete the answer is `None`, meaning "cannot tell".

## M9. Temperatures

Celsius and Fahrenheit readings can be subtracted and converted. Adding two of them or
multiplying one raises an error that says to convert to kelvin.

## M10. Functions

`exp`, `log`, `log10` and the inverse trig functions need a dimensionless input. `sin`, `cos`
and `tan` accept an angle or a dimensionless number, read as radians. Percentages are converted
first, so `exp` of 5 percent is `exp(0.05)`.

## M11. One number at a time

Arrays, lists and complex numbers raise an error saying they are not supported.
Values that are not finite (`nan`, `inf`) are refused, both as input and as a result.

## M12. What verifying proves

| Check | Proves | Does not prove |
| --- | --- | --- |
| Data and Page | The data matches its hash and the visible page matches the data | Who wrote it. Someone can edit a report and recompute the hash |
| Arithmetic | The arithmetic gives the same answers again, and the limits give the same verdicts | That the formula was the right one |
| Sources | The quoted text and number are in the supplied document | That the document is correct or relevant |

Formulas whose steps were not recorded are reported as "not checked". A page made by another
version of tallymark is not checked either. `verify` never runs code from a report. No output says
just "verified".

Exit codes of `tallymark verify`: 0 everything was checked and nothing is wrong, 1 something is
wrong, 2 the file could not be read, 3 nothing is wrong but something was not checked.

A report that `verify` would not accept is never saved. Reports hold up to 5000 steps.

### Looking up a quote

The number is read where it stands in the document, with the words around it. It is refused if the
document gives another number, multiple, currency, unit or uncertainty there. What the document
simply does not say is noted instead, and the notes appear in the report. "(in thousands)" above a
table applies to rows of figures, not to sentences.

This is pattern matching on English text. It can miss things, such as text hidden by a style sheet.

## M13. Sharp curves

Uncertainty is propagated to first order, along slopes. Where a formula is level or sharply curved
that gives an answer that is too small, or zero.

So each result is also worked out again with its inputs moved to 32 places spread over their
uncertainty. If the answers spread more than 10% wider than the slopes predict, or some have no
answer, the result counts as incomplete: it is shown as "at least", or as `?` when the usual method
gives practically nothing. `.curvature` holds the spread that was found.

Dividing by something less than 4 standard uncertainties from zero always counts as incomplete,
because a few answers are then enormous and no `+/-` describes them.

    tm.measured(0, "m", 1) ** 2           0 +/- ? m^2
    tm.sin(tm.measured(90, "degree", 5))  1 +/- ?

This is a check at 32 places, not a proof. In 2500 random calculations, 4 results without a warning
had a stated uncertainty more than 15% too small. The worst should have been 1.5 times as large.

`tm.monte_carlo(value)` gives a second opinion by drawing inputs from normal distributions. It
leaves out draws that have no answer and says how many, up to 5%. When a few answers are so extreme
that the `+/-` means little, it says to use the 95% range.

## M14. Formulas

`@tm.model` marks a function as a formula.

    @tm.model(valid={"reynolds": (4e3, 1e5)}, source="Blasius")
    def friction_factor(reynolds):
        return 0.316 * reynolds ** -0.25

- A range is `(low, high)` or `(low, high, "unit")`. `None` leaves a side open.
- A list or set means allowed choices.
- A name in `valid` that is not an argument raises when the function is defined.
- `valid={}` raises. Leave `valid` out if no limits are known; the report then says
  "limits not stated".
- If a range has a unit, a plain number raises, because its unit is unknown.
- A formula with a source adds basis `cited`. Without one it adds `assumed`.
- The formula's own accuracy is never part of the `+/-`. Reports say so.
- Arguments without limits are listed as not checked.
- `strict=True` raises instead of warning when an input is outside.
- If the function returns a plain number its steps were not recorded. Uncertainty then counts
  as missing if any input was uncertain.
- Values inside lists, tuples, sets and dictionaries count as inputs. Values inside other objects,
  or used without being passed in, are not seen if the function returns a plain number.

## M15. Turns and hertz

Converting between a turning speed such as rpm and hertz raises, because one turn per second could
mean 1 Hz or 2π radians per second. Logarithmic units such as dBm are refused.

## Not included

Arrays, data frames, spreadsheets, PDF documents, currency conversion, user accounts and any
network access.
