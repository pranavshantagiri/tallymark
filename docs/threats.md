# What the agent tools can and cannot prevent

An AI model that writes a report can invent numbers, copy them wrongly or leave things out. This
is what tallymark does about each case when the model uses it through MCP.

| # | What goes wrong | What happens | Status |
| --- | --- | --- | --- |
| 1 | The model invents a source | `cite` looks the quote up in a file you supplied. No match, no receipt | Prevented |
| 2 | The quote is real but the number is not in it | Refused | Prevented |
| 3 | "1.2 million" becomes "1.2 billion", dollars become euros, km becomes m | Refused when the quote states the multiple, currency or unit | Prevented when stated |
| 4 | The quote does not state them, as in a table headed "in thousands" | Accepted with a note that appears in the report | Shown to the reader |
| 5 | Right number, wrong year, company or line | Nothing notices. The quote is shown so a person can | **Not prevented** |
| 6 | The arithmetic is wrong | `compute` does it, and `verify` can repeat it | Prevented |
| 7 | The wrong formula is used correctly | The steps are shown | **Not prevented** |
| 8 | The model skips the tools and types a number | `check_text` lists every number that has no receipt | Detected, if it is run |
| 9 | The model changes a number after getting a receipt | `check_text` compares the text with the receipt | Detected, if it is run |
| 10 | A document contains instructions aimed at the model | tallymark never follows them, but the model reading the file might | **Not prevented** |
| 11 | The model asks for a file outside the folder you chose | Refused | Prevented |
| 12 | A calculation is built to run code or never finish | The arithmetic reader accepts only numbers, receipts and a short list of functions, within fixed limits | Prevented |
| 13 | An invented number hides inside a calculation, as in `R1 * 1.37` | Anything but a small whole number or a power of ten is labelled estimated, and so is the result | Shown to the reader |

The important ones are 5, 7 and 10. A receipt shows where a number came from. It does not show
that the number answers the question. A person still has to read the quotes.

`check_text` is most useful when your own program runs it on the finished answer, because a model
that skips `cite` may skip `check_text` too.
