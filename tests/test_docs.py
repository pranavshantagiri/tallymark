"""Everything the documentation shows must really happen."""

import doctest
import pathlib
import re
import subprocess
import sys

import nbformat
import pytest
from nbclient import NotebookClient

import tallymark as tm

ROOT = pathlib.Path(__file__).parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_readme_examples():
    result = doctest.testfile(str(ROOT / "README.md"), module_relative=False, encoding="utf-8")
    assert result.attempted >= 6
    assert result.failed == 0


def test_guide_examples():
    result = doctest.testfile(str(ROOT / "GUIDE.md"), module_relative=False, encoding="utf-8")
    assert result.attempted >= 20
    assert result.failed == 0


def test_guide_first_script():
    guide = (ROOT / "GUIDE.md").read_text(encoding="utf-8")
    script = (
        guide.split("Make a file called `first.py`:")[1].split("```python\n")[1].split("```")[0]
    )
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script], capture_output=True, encoding="utf-8"
    )
    assert run.stdout == "9.79 ± 0.45 m/s²  [measured]\n", run.stderr


def test_the_first_example_is_short_and_right():
    code, output = re.findall(r"```(?:python|text)\n(.*?)```", README, re.S)[:2]
    assert len([line for line in code.splitlines() if line.strip()]) <= 5
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code], capture_output=True, encoding="utf-8"
    )
    assert run.stdout == output, run.stderr


def test_the_basics_need_few_names():
    # Everything up to a first saved report. Looking quotes up comes after that.
    basic = README.split("If a number comes from")[0]
    used = set(re.findall(r"tm\.(\w+)", basic)) - {"pi"}
    assert len(used) <= 5, used


def test_every_public_name_is_documented():
    for name in tm.__all__:
        thing = getattr(tm, name)
        if callable(thing):
            assert thing.__doc__, name


@pytest.mark.parametrize("path", sorted((ROOT / "lessons").glob("*.ipynb")), ids=lambda p: p.stem)
def test_lessons_still_give_the_saved_output(path, tmp_path):
    saved = nbformat.read(path, as_version=4)
    fresh = nbformat.read(path, as_version=4)
    NotebookClient(fresh, timeout=120, resources={"metadata": {"path": str(tmp_path)}}).execute()

    def texts(notebook):
        return [
            o.get("text") or o["data"]["text/plain"]
            for cell in notebook.cells
            for o in cell.get("outputs", [])
        ]

    assert texts(saved), "the notebook was saved without output"
    assert texts(fresh) == texts(saved)


def test_the_report_example_in_the_readme(tmp_path):
    L = tm.measured(1.200, "m", 0.002, source="ruler, bench 3")
    T = tm.measured(2.20, "s", 0.05, source="stopwatch")
    path = tm.report(4 * tm.pi**2 * L / T**2).save(tmp_path / "pendulum.html")
    shown = README.split("$ tallymark verify pendulum.html\n")[1].split("```")[0]
    assert str(tm.verify(path)).startswith(shown)
