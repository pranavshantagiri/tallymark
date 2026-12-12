# Use tallymark with an AI assistant

An AI assistant can read a document and write a convincing number that is not in it. With
tallymark connected, it has to give a receipt for each number, and you can check them.

It did not make a model more accurate in [our one small test](../bench/RESULTS.md), where the model was
already right every time. What you get is an answer you can check, at the cost of more time and tokens.

## Connect it

Install the extra part, from the tallymark folder:

```text
pip install ".[agent]"
```

Any program that supports MCP can start the server. Most are configured with something like this:

```json
{
  "mcpServers": {
    "tallymark": {
      "command": "tallymark",
      "args": ["serve", "--documents", "C:/work/filings", "--output", "C:/work/reports"]
    }
  }
}
```

The assistant can read text and HTML files in the `--documents` folder and nothing else. It can
only write new reports to the `--output` folder. Leave `--output` out and it can't write at all.

## What it can do

| Tool | Purpose |
| --- | --- |
| `list_documents`, `read_document` | see what there is |
| `cite` | a receipt for a number in a document. The quote has to be there |
| `compute` | arithmetic on receipts, such as `(R2 - R1) / R1` |
| `estimate` | a receipt for a guess, labelled as one |
| `explain` | how a number was worked out |
| `check_text` | find numbers in an answer that have no receipt or don't match |
| `save_report` | a page with every quote and step, for you to read |

## Check the answer yourself

Don't rely on the assistant to check its own work. Save its answer as a text file and run:

```text
tallymark check-text answer.txt report.html
tallymark verify report.html --document filing.txt
```

Then read the quotes in the report. tallymark can tell that a number is in the document. It can't
tell that it is the right year or the right line.

[threats.md](threats.md) lists what is prevented, what is only detected, and what is neither.
