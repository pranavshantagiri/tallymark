"""What people read: text, explanations and notebook output."""

import tallymark as tm


def pendulum():
    L = tm.measured(1.200, "m", 0.002, source="ruler, bench 3", name="L")
    T = tm.measured(2.20, "s", 0.05, source="stopwatch", name="T")
    return 4 * tm.pi**2 * L / T**2


def test_the_example_everyone_sees_first():
    g = pendulum()
    assert str(g) == "9.79 ± 0.45 m/s²  [measured]"
    assert [(s.name, round(s.percent, 1)) for s in tm.budget(g).shares] == [
        ("T", 99.9),
        ("L", 0.1),
    ]


def test_explanation():
    g = pendulum()
    assert str(tm.explain(g)) == (
        "g = 9.79 ± 0.45 m/s²\n"
        "\n"
        "How\n"
        "  g = 4 × π² × L / T²\n"
        "\n"
        "Inputs\n"
        "  π = 3.14159265359  exact  mathematical constant\n"
        "  L = 1.2000 ± 0.0020 m  measured  ruler, bench 3\n"
        "  T = 2.200 ± 0.050 s  measured  stopwatch\n"
        "\n"
        "Basis: measured"
    )


def test_variable_names_are_found():
    width = tm.measured(2, "m", 0.1)
    height = tm.measured(3, "m", 0.1)
    area = width * height
    volume = area * tm.measured(4, "m", 0.1)
    text = str(tm.explain(volume))
    assert "area = width × height = 6.00" in text
    assert "volume = area × (4.00 ± 0.10 m)" in text
    assert {s.name for s in tm.budget(volume).shares} == {"width", "height", "4.00 ± 0.10 m"}


def test_brackets_keep_the_meaning():
    a, b, c = (tm.measured(x, "", 0.1) for x in (2, 3, 4))
    cases = {
        "r = (a + b) × c": (a + b) * c,
        "r = a + b × c": a + b * c,
        "r = a - (b - c)": a - (b - c),
        "r = a / (b × c)": a / (b * c),
        "r = a / (b / c)": a / (b / c),
        "r = (a × b)²": (a * b) ** 2,
        "r = (a²)²": (a**2) ** 2,
        "r = -a": -a,
        "r = (-a)²": (-a) ** 2,
        "r = -a²": -(a**2),
        "r = sqrt(a + b)": tm.sqrt(a + b),
        "r = a⁻²": a**-2,
        "r = a^0.5": a**0.5,
        "r = a^b": a**b,
        "r = a × (-2)": a * -2,
    }
    for expected, r in cases.items():
        assert f"  {expected}\n" in str(tm.explain(r))


def test_what_is_missing_is_listed():
    guess = tm.assumed(5, "m")
    text = str(tm.explain(guess * 2))
    assert "no source given" in text
    assert "Uncertainty not known for: guess" in text
    assert "Can't be ranked" in str(tm.budget(guess * 2))


def test_two_values_with_one_name_stay_apart():
    a, b = tm.measured(1, "m", 0.1, name="x"), tm.measured(2, "m", 0.1, name="x")
    assert [s.name for s in tm.budget(a + b).shares] == ["x", "x (2)"]


def test_numbers_are_readable():
    cases = {
        "5 m": tm.exact(5, "m"),
        "1234567.89 USD": tm.exact(1234567.89, "USD"),
        "0.3": tm.exact(0.1) + tm.exact(0.2),
        "(1.500 ± 0.020)×10⁻⁹ m": tm.measured(1.5e-9, "m", 2e-11),
        "0.1 ± 5.0 m": tm.measured(0.1, "m", 5),
        "25.00 ± 0.50 °C": tm.measured(25, "degC", 0.5),
        "5.0 ± 1.0 %": tm.measured(5, "percent", 1),
    }
    for expected, value in cases.items():
        assert value.text == expected


def test_format():
    g = pendulum()
    assert f"{g:.1f}" == "9.8 ± 0.4 m/s²"
    assert f"{g}" == str(g)


def test_notebook_output_is_escaped():
    nasty = "<script>alert(1)</script>"
    value = tm.measured(1, "m", 0.1, source=nasty, name=nasty) * 2
    for html in (
        value._repr_html_(),
        tm.explain(value)._repr_html_(),
        tm.budget(value)._repr_html_(),
    ):
        assert "<script" not in html
        assert "&lt;script" in html


def test_explain_and_budget_reject_plain_numbers():
    import pytest

    for f in (tm.explain, tm.budget):
        with pytest.raises(TypeError, match="tm.measured"):
            f(5)


def test_notebook_details_use_the_notebook_names(tmp_path):
    import nbformat
    from nbclient import NotebookClient

    code = (
        "import tallymark as tm\n"
        'L = tm.measured(1.2, "m", 0.002)\n'
        'T = tm.measured(2.2, "s", 0.05)\n'
        "g = 4 * tm.pi**2 * L / T**2\n"
        "g"
    )
    notebook = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(code)])
    NotebookClient(notebook, timeout=120, resources={"metadata": {"path": str(tmp_path)}}).execute()
    html = notebook.cells[0].outputs[0]["data"]["text/html"]
    assert "g = 4 × π² × L / T²" in html
    assert "(no name)" not in html
