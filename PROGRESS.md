# Progress and results

What has been built, what has been measured, and what is still missing. This file is updated as
the work goes on. The newest entry in the [log](#log) is at the top.

**Last updated:** 24 December 2026, version 0.3.0 (not released yet)

## Where it stands

| | |
| --- | --- |
| Version | 0.3.0, on GitHub since 24 December 2026. Not on PyPI yet |
| Tests | 527, all passing |
| Code | about 4,400 lines in `src`, 2,500 lines of tests |
| Lessons | 4 notebooks, run as tests |
| Reviews | 2 independent reviews, every finding fixed and kept as a test |
| Tried by real users | **not yet** |

## The plan, phase by phase

The full plan has 40 tasks in 7 phases. Each phase ends with a review.

| Phase | What | Status |
| --- | --- | --- |
| 0. Decide | Name, licence, spec, API on paper, foundations tested | Done |
| 1. Values that remember | Units, uncertainty, basis, history, `explain`, `budget`, notebook display | Done. Checked in JupyterLab, light and dark. Not yet seen in VS Code |
| 2. Formulas that know their limits | `@tm.model`, limits that stick, three lessons, README | Done. Both outside sources read and confirmed (see the log) |
| Gate A. Can people use it? | Five people try it without help | **Not done.** Needs real people |
| 3. First release, 0.1 | Package, clean install, publish | On GitHub. **Not on PyPI yet** |
| 4. Reports you can hand over, 0.2 | HTML report, `tallymark verify`, attack tests, report lesson | Done |
| 5. Numbers from AI agents, 0.3 | MCP server, quote lookup, answer checking, benchmark | Done |
| 6. One direction chosen by users | pandas columns, Excel import, learned limits or report templates | Waiting for Gate A |

## Results

### Is the arithmetic right?

- **Against GTC.** GTC is an independent implementation of the same international standard (the
  GUM). 1,200 random calculations gave the same values and uncertainties in both, including
  correlated inputs and mixed units.
- **Against simulation.** In 2,500 random calculations, each result was compared with 6,000
  random draws of its inputs:

| | Count |
| --- | --- |
| Calculations | 2,500 |
| Warned about, shown as `?` or "at least" | 464 |
| No warning, and the ± within 15% of the simulation | 2,032 |
| No warning, but the ± more than 15% too small | 4. The worst was 1.5 times too small |

Before the second review, one result was 27 times too small with no warning. Dividing by a number
whose uncertainty reaches zero was the cause, and it now always gets a warning.

- **Rounding.** When effects cancel, as in `x - x`, the leftover rounding is recognised and
  removed. It is never confused with a real uncertainty, even for readings close to zero.

### Can reports be saved and checked?

| | Count |
| --- | --- |
| Random calculations, including ones where terms cancel | 4,000 |
| Saved, and `verify` said OK | 3,672 |
| Could not be calculated at all, such as square roots of negatives | 327 |
| Refused with an error instead of saving a wrong page | 1 |

Before the second review, 149 in 1,200 of the cancelling cases could not be saved.

Reports were also attacked on purpose: altered numbers, units, sources and hashes, HTML injected
into names, broken and huge files, loops. Every one either failed cleanly or was reported as a
problem.

### Does quote lookup read documents correctly?

- 60 of 60 real quotes used by an AI model in the benchmark were accepted, with no needless notes.
- 35 tricky cases from the reviews are kept as tests. Among them: "(In millions, except per share
  data)" above a table, which heads most US company filings; `US$` and `HK$`; ranges such as
  "$5 to $10 million"; `5.2bn`; `10k users`; "5 cubic metres"; `5.0 m ± 0.2 m`; cells in CSV
  files; and web pages with tags left open.
- 20,000 unclosed list items in a web page are read in under a second. Before, that took 14 s.

### Does it make an AI model more accurate?

**Not on our test.** Details in [bench/RESULTS.md](bench/RESULTS.md).

| | Without | With tallymark |
| --- | --- | --- |
| Right answers, 30 questions | 30 | 30 |
| Time | 43 s | 114 s |
| Tokens | 63,700 | 83,100 |
| Figures a program can check against the documents | 0 | 60 of 60 |

The test was too easy to tell the two apart. What tallymark added was evidence that can be
checked, at the cost of time and tokens. One run each, one model (Claude Haiku).

### Speed

Measured on a Windows laptop.

| Operation | Time |
| --- | --- |
| Multiply or add two values | 5 µs |
| Square a value | 12 µs |
| Multiply two worked-out values | 21 µs |
| Work out and print a pendulum result | 0.7 ms |
| Make a report of it | 3 ms |
| `monte_carlo`, 20,000 draws | 74 ms |
| Print a sum of 2,500 values | 0.3 s |
| Report on a sum of 2,500 values | 9 s |
| `import tallymark` | 0.9 s, mostly pint |

The plan's limit is 30 µs for one operation. Large chains are slow because the uncertainty
bookkeeping grows with the square of their length.

### Installing

The built package was installed into an empty Python environment. The pendulum example, a report,
and `tallymark verify` all worked there, with only pint and uncertainties as dependencies.

## Reviews

| Round | Findings | Outcome |
| --- | --- | --- |
| 1 | 16: certain-looking results that were not, wrong arithmetic hidden next to huge numbers, loops that hung, quotes accepted that said something else | All fixed. Tests in `tests/test_review.py` |
| 2 | 12 of the 16 confirmed fixed. New ones: uncertainty deleted near zero, odd curves not seen, about 40 ways of misreading documents, invented numbers passing as cited, a network path looked up on Windows, reports that could not be saved | All fixed. Tests in `tests/test_review2.py` |

Nobody but the author has looked at the round 2 fixes yet.

## Known limits

- One number at a time. No arrays or data frames.
- The ± covers the inputs, not errors in the formula itself.
- The curve check samples 32 places. It is a check, not a proof (see the table above).
- Quote lookup is pattern matching on English. It does not read PDFs, and it can miss text hidden by
  a style sheet.
- A receipt shows a number is in a document. It does not show it is the right year, company or
  line. A person still has to read the quotes.
- In AI calculations, fractions such as `4/3` typed in by the model count as estimates. This is
  cautious on purpose.
- A report's hash catches accidental changes only. Someone who edits it on purpose can recompute it.

## Next

1. **Gate A.** Five people try it from the README alone, two of them students and two who already
   do checked calculations. Their notes decide what comes next.
2. Look at the lessons in VS Code. JupyterLab is done.
3. A third review of the round 2 fixes.
4. Publish on PyPI.
5. Phase 6, whichever direction the users ask for.

## Log

### 24 December 2026, on GitHub

- tallymark replaced the older PYRA code in this repository. PYRA was scrapped on 11 December 2026
  and stays readable on the
  [`pyra-archive`](https://github.com/pranavshantagiri/tallymark/tree/pyra-archive) branch.
- All 527 tests passed again on the same Windows laptop before the push.

### 13 December 2026, lesson sources

The two facts the lessons take from outside sources were read in the sources themselves, not in
search summaries:

| Lesson | Claim | Where it is |
| --- | --- | --- |
| 1, pendulum | The small-swing formula holds up to about 20 degrees | D. A. Russell, Penn State, [Oscillation of a "Simple" Pendulum](https://www.acs.psu.edu/drussell/Demos/Pendulum/Pendulum.html): "valid for initial angular displacements of about 20° or less" |
| 3, pipe | Blasius holds for Reynolds numbers 4000 to 100,000 | C. Wassgren, Purdue ME 30800 notes, [Pipe Flows](https://engineering.purdue.edu/~wassgren/teaching/ME30800/NotesAndReading/PipeFlows_Losses_Reading.pdf), eq. 11.30, page 1036 |

The same Purdue notes give laminar flow below 2300 and a transitional range from about 2300 to
4000, as lesson 3 says. Lesson 3 now cites the equation number.

### 13 December 2026, JupyterLab check

- Opened all four lessons in JupyterLab 4.6, in the light and the dark theme. Both are readable.
- Found and fixed a fault: in a notebook, the folded details under a result said "(no name)" and
  "result" instead of the variable names, because the notebook shows values from inside its own
  code. Names are now taken from the notebook's variables. A test runs a real notebook to check.
- Lesson outputs saved again with the names.

### 13 December 2026, later

- Added [GUIDE.md](GUIDE.md), step-by-step instructions whose examples run as tests, and this file.
- Fixed every finding of review 2. Uncertainty is now checked by working each calculation out again
  at 32 places. Dividing by something that could be zero always gets a warning.
- `monte_carlo` skips up to 5% of draws that have no answer, and says when the ± means little.
- Quote lookup reads table exceptions, more currencies, ranges, short multiples, cubic units, CSV
  cells and broken web pages.
- AI tools: invented numbers built from small ones are labelled estimates, units are compared,
  numbers written in words are listed, and file names are checked before anything is looked up.
- Squaring is about 25% faster. Clean install of 0.3.0 tested.

### 13 December 2026, earlier

- Phases 0 to 5 built: values, formulas with limits, four lessons, reports, `verify`, quote
  lookup, the MCP server, and the benchmark.
- Review 1: sixteen faults found and fixed.
