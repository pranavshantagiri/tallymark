"""Score answers against the key.

    python bench/score.py answers.json

answers.json maps each question number to a number. An answer is right if it is within 0.5% of the
key, or within half a unit of the second decimal place.
"""

import json
import pathlib
import sys

KEY = json.loads((pathlib.Path(__file__).parent / "key.json").read_text(encoding="utf-8"))


def right(answer, key):
    return isinstance(answer, int | float) and abs(answer - key) <= max(0.005 * abs(key), 0.005)


if __name__ == "__main__":
    answers = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    wrong = [(n, answers.get(n), k) for n, k in KEY.items() if not right(answers.get(n), k)]
    print(f"{len(KEY) - len(wrong)} of {len(KEY)} right")
    for n, got, key in wrong:
        print(f"  question {n}: answered {got}, correct is {key:.4g}")
