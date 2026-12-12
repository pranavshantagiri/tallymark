# Changelog

## 0.3.0 (unreleased)

- Tools for AI assistants over MCP: `tallymark serve` and `tallymark check-text`.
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
