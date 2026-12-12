# Does tallymark make an AI model more accurate?

**Not on this test.** The model was right every time without it.

| | Without | With tallymark |
| --- | --- | --- |
| Right answers | 30 of 30 | 30 of 30 |
| Time | 43 s | 114 s |
| Tokens | 63,700 | 83,100 |
| Figures a program can check against the documents | 0 | 60 of 60 cited figures |
| Arithmetic a program can repeat | 0 | all of it |

Both runs read the restated figures correctly and were not fooled by the old ones.

## What this does and does not show

- The documents are short, clean and invented, and the questions are clear. This test was too easy
  to tell the two apart. It says nothing about long or messy documents.
- It was one run each, with one model (Claude Haiku), on 13 December 2026.
- The model without tallymark also said where its figures came from. Those notes looked right, but a
  person would have to check them by hand.
- The model with tallymark was told to use it for every number. Whether a model would do so unasked
  was not tested.

So the claim tallymark can make is narrower than accuracy: the answer comes with evidence that can be
checked. That costs time and tokens.

## Repeat it

`make.py` writes the documents, questions and key. Give a model `questions.txt` and `documents/`, keep
`key.json` away from it, and run `python bench/score.py answers.json`. The key is calculated without
tallymark.
