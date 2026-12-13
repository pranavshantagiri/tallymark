# Changelog

## 0.3.0 (unreleased)

- Tools for AI assistants over MCP: `tallymark serve` and `tallymark check-text`.
- The curve check works the calculation out again at 32 places instead of nudging inputs up and
  down, so odd curves such as `x**3` at 0 are noticed. Dividing by something that could be zero
  always counts as incomplete.
- Rounding left over when effects cancel is judged against what the uncertainty would have been
  without cancelling, so a reading near zero no longer loses its uncertainty.
- `monte_carlo` leaves out up to 5% of draws that have no answer and says how many, and says when
  the `+/-` means little because a few answers are extreme.
- Quotes: "except per share data", `US$` and `HK$`, `$5 to $10 million`, `5.2bn`, `10k users`,
  cubic and square units, `5.0 m ± 0.2 m`, table files read cell by cell, and web pages with tags
  left open.
- `x ** 0` has no unit.
- Sharp curves are detected for the whole calculation, so an uncertain result is no longer shown as
  certain.
- Quotes are read with the text around them in the document, and far more kinds of mismatch are
  refused.
- `agree` no longer depends on the units used.
- Loops no longer take exponentially long to print.
- `verify` catches wrong arithmetic next to very large numbers, and has an exit code for "not
  everything was checked".

## 0.2.0 (unreleased)

- `report` makes a self-contained web page.
- `verify`, and the `tallymark verify` command, check one.
- `cited` can look a quote up in a text or HTML file.
- A fourth lesson.

## 0.1.0 (unreleased)

- Values with a unit, uncertainty, basis and source.
- Arithmetic and common functions that keep all of it.
- `explain`, `budget`, `agree` and `monte_carlo`.
- `@tm.model` for formulas with limits.
- Three lessons.
