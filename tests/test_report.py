"""Saving, checking and attacking reports. See SPEC.md M12."""

import json
import math
import re

import pytest

import tallymark as tm
from tallymark import cli
from tallymark.record import canonical, fingerprint
from tallymark.report import DATA_CLOSE, DATA_OPEN


@tm.model(valid={"re": (4000, 1e5), "gas": ["air"]}, source="Blasius <b>1913</b>")
def friction(re, gas="air"):
    return 0.316 * re**-0.25


@tm.model()
def opaque(x):
    return x.magnitude * 2


def sample():
    speed = tm.measured(0.1, "m/s", 0.003, source="flow meter", name="speed")
    width = tm.measured(20, "mm", 0.1, source="calipers", name="width")
    viscosity = tm.assumed(1e-6, "m^2/s", 2e-8, source="water", name="viscosity")
    reynolds = speed * width / viscosity
    factor = friction(reynolds)
    drop = (factor * tm.exact(1000, "kg/m^3") * speed**2).to("pascal")
    return drop, reynolds


def save(tmp_path, *values, **options):
    return tm.report(*values, **options).save(tmp_path / "r.html")


def status(path, *documents):
    return {f.name.split(" of ")[0]: f.status for f in tm.verify(path, documents).findings}


GOOD = {"Data": "ok", "Page": "ok", "Arithmetic": "ok", "Sources": "ok"}


# An honest report


def test_an_honest_report_passes(tmp_path):
    assert status(save(tmp_path, *sample(), title="T", author="A", notes="N\n\nM")) == GOOD


@pytest.mark.parametrize(
    "value",
    [
        lambda x, y: x + y - y,
        lambda x, y: -x / y**3,
        lambda x, y: tm.sqrt(x * x) + abs(-y),
        lambda x, y: 2 ** (x / y) + 1,
        lambda x, y: tm.exp(x / y) * tm.log(y / x) * tm.log10(tm.exact(5)),
        lambda x, y: tm.sin(tm.atan(x / y)) * tm.cos(tm.asin(0.5)) * tm.tan(tm.acos(x / x * 0.3)),
        lambda x, y: (x - x) ** 2,
        lambda x, y: (tm.measured(0, "m", 1)) ** 2,
        lambda x, y: x.to("inch") * tm.measured(5, "percent", 1),
        lambda x, y: tm.measured(25, "degC", 0.5) - tm.measured(20, "degC", 0.5),
        lambda x, y: tm.measured(25, "degC").to("degF"),
        lambda x, y: x * 1e300 * 1e-300,
        lambda x, y: tm.exact(3, "million USD") / tm.exact(2, "thousand USD"),
        lambda x, y: 0 - x,
        lambda x, y: 5 / (x / y),
    ],
)
def test_every_operation_can_be_repeated(tmp_path, value):
    x, y = tm.measured(1.1, "m", 0.1), tm.measured(2.3, "m")
    result = value(x, y)
    assert status(save(tmp_path, result)) == GOOD


def test_reports_are_repeatable():
    drop, reynolds = sample()
    assert tm.report(drop, reynolds).html == tm.report(drop, reynolds).html


def test_windows_line_endings_are_fine(tmp_path):
    path = save(tmp_path, *sample())
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert status(path) == GOOD


def test_unrecorded_steps_are_admitted(tmp_path):
    result = opaque(tm.measured(5, "m", 1)) + 1
    found = tm.verify(save(tmp_path, result))
    assert [f.name for f in found.not_checked] == ["Arithmetic"]
    assert "opaque" in str(found)


def test_a_cited_number_without_a_quote_is_not_checked(tmp_path):
    result = tm.cited(5, "m", 0.1, source="a book") * 2
    assert status(save(tmp_path, result))["Source"] == "not checked"


def test_sources(tmp_path):
    document = tmp_path / "d.txt"
    document.write_text("The beam is 5 m long.", encoding="utf-8")
    beam = tm.cited(5, "m", source="d", quote="The beam is 5 m long", document=document)
    path = save(tmp_path, beam * 2)
    assert status(path)["Source"] == "not checked"
    assert status(path, document)["Source"] == "ok"
    document.write_text("The beam is 6 m long.", encoding="utf-8")
    assert status(path, document)["Source"] == "problem"


def test_nothing_claims_to_be_simply_verified(tmp_path):
    path = save(tmp_path, *sample())
    assert "verified" not in str(tm.verify(path)).lower()
    assert "does not show who made" in str(tm.verify(path))
    assert "does not show who made" in path.read_text(encoding="utf-8")


# What a reader sees


def test_the_page_puts_doubts_first():
    html = tm.report(*sample()).html
    first = html.index("Check these first")
    assert first < html.index("How it was worked out")
    assert "outside the valid range" in html
    assert "Assumed: viscosity" in html


def test_a_clean_result_has_no_warning_box():
    x = tm.measured(5, "m", 0.1, source="ruler")
    assert "Check these first" not in tm.report(x * 2).html


def test_the_page_is_self_contained():
    html = tm.report(*sample()).html
    assert not re.search(r"<(img|link|iframe)\b|\bsrc=|@import|url\(", html)
    assert "default-src 'none'" in html


NASTY = "</script><script>alert(1)</script><img src=x onerror=alert(1)>\"'&"


def test_injected_html_is_harmless(tmp_path):
    x = tm.measured(1, "m", 0.1, source=NASTY, name=NASTY)
    y = tm.cited(2, "m", source="javascript:alert(1)")
    result = tm.report(x * y, title=NASTY, author=NASTY, notes=NASTY)
    assert result.html.count("<script") == 1
    assert "<img" not in result.html
    assert 'href="javascript' not in result.html
    path = result.save(tmp_path / "r.html")
    assert status(path)["Page"] == "ok"
    assert result.record["title"] == NASTY


def test_report_rejects_bad_input(tmp_path):
    with pytest.raises(TypeError):
        tm.report()
    with pytest.raises(TypeError):
        tm.report(5)
    with pytest.raises(tm.TallymarkError, match="html"):
        tm.report(tm.exact(1)).save(tmp_path / "r.pdf")


# Attacks


def tamper(path, change, rehash=False):
    """Change the data inside a report, as a careless or dishonest person might."""
    page = path.read_text(encoding="utf-8")
    start = page.index(DATA_OPEN) + len(DATA_OPEN)
    end = page.index(DATA_CLOSE, start)
    record = json.loads(page[start:end])
    change(record)
    if rehash:
        record["hash"] = fingerprint(record)
    data = canonical(record).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    path.write_text(page[:start] + data + page[end:], encoding="utf-8", newline="\n")


def leaf(record, name):
    return next(n for n in record["nodes"] if n["name"] == name)


CHANGES = {
    "value": lambda r: leaf(r, "speed").update(value=0.2),
    "uncertainty": lambda r: leaf(r, "speed").update(u=0.0001),
    "unit": lambda r: leaf(r, "width").update(unit="centimeter"),
    "result": lambda r: r["nodes"][r["results"][0]].update(value=1.0),
    "result uncertainty": lambda r: r["nodes"][r["results"][0]].update(u=0.001),
    "hide missing uncertainty": lambda r: r["nodes"][r["results"][0]].update(u_stated=False),
}


@pytest.mark.parametrize("name", CHANGES)
def test_changed_numbers_are_caught_even_with_a_new_hash(tmp_path, name):
    path = save(tmp_path, *sample())
    tamper(path, CHANGES[name], rehash=True)
    found = status(path)
    assert found["Data"] == "ok"
    assert found["Arithmetic"] == "problem" or found["Page"] == "problem"


@pytest.mark.parametrize(
    "change",
    [
        lambda r: leaf(r, "speed").update(source="a better meter"),
        lambda r: leaf(r, "viscosity").update(basis="measured"),
        lambda r: r.update(title="Other"),
        lambda r: r.update(author="Someone else"),
    ],
)
def test_changed_words_are_caught(tmp_path, change):
    path = save(tmp_path, *sample(), author="Me")
    tamper(path, change)
    assert status(path)["Data"] == "problem"
    path = save(tmp_path, *sample(), author="Me")
    tamper(path, change, rehash=True)
    assert status(path)["Page"] == "problem"


def test_a_removed_warning_is_caught(tmp_path):
    def hide(record):
        for node in record["nodes"]:
            for check in node.get("call", {}).get("checks", []):
                check["verdict"] = "inside"

    path = save(tmp_path, *sample())
    tamper(path, hide, rehash=True)
    assert "outside" in str(tm.verify(path))
    assert status(path)["Arithmetic"] == "problem"


def test_a_changed_page_is_caught(tmp_path):
    for old, new in (
        ("extrapolated", "measured"),
        ("2000", "5000"),
        ("</body>", "<p>x</p></body>"),
    ):
        path = save(tmp_path, *sample())
        page = path.read_text(encoding="utf-8")
        path.write_text(page.replace(old, new, 1), encoding="utf-8", newline="\n")
        assert status(path)["Page"] == "problem"


def test_a_fully_rebuilt_forgery_passes_and_the_wording_allows_for_it(tmp_path):
    """Nothing here can tell who made a report, so the output must not suggest it can."""
    speed = tm.measured(0.9, "m/s", 0.001, source="invented")
    path = save(tmp_path, speed * 2)
    assert status(path) == GOOD
    assert "does not show who made the report" in str(tm.verify(path))


def test_stored_code_is_never_run(tmp_path, monkeypatch):
    path = save(tmp_path, *sample())
    ran = []
    monkeypatch.setattr("builtins.eval", lambda *a, **k: ran.append(a))
    monkeypatch.setattr("builtins.exec", lambda *a, **k: ran.append(a))

    def attack(record):
        leaf(record, "speed")["unit"] = "__import__('os').system('echo hi')"

    tamper(path, attack, rehash=True)
    with pytest.raises(tm.TallymarkError):
        tm.verify(path)
    assert ran == []


DAMAGE = {
    "no nodes": lambda r: r.update(nodes=[]),
    "nodes not a list": lambda r: r.update(nodes={}),
    "node not a dict": lambda r: r["nodes"].__setitem__(0, 5),
    "too many nodes": lambda r: r.update(nodes=r["nodes"] * 5000),
    "no results": lambda r: r.update(results=[]),
    "result out of range": lambda r: r.update(results=[999]),
    "negative result": lambda r: r.update(results=[-1]),
    "boolean result": lambda r: r.update(results=[True]),
    "points forward": lambda r: r["nodes"][-1]["inputs"].__setitem__(0, {"node": 10_000}),
    "points at itself": lambda r: r["nodes"][-1].update(inputs=[{"node": len(r["nodes"]) - 1}]),
    "unknown step": lambda r: r["nodes"][-1].update(op="eval"),
    "private step": lambda r: r["nodes"][-1].update(op="__class__"),
    "too few inputs": lambda r: r["nodes"][-2].update(inputs=[]),
    "too many inputs": lambda r: r["nodes"][-2].update(inputs=r["nodes"][-2]["inputs"] * 3),
    "text input": lambda r: r["nodes"][-2].update(inputs=[{"text": "x"}, {"text": "y"}]),
    "no unit": lambda r: r["nodes"][0].pop("unit"),
    "slow unit": lambda r: r["nodes"][0].update(unit="m**9**9**9"),
    "odd unit": lambda r: r["nodes"][0].update(unit="m"),
    "text value": lambda r: r["nodes"][0].update(value="5"),
    "boolean value": lambda r: r["nodes"][0].update(value=True),
    "huge value": lambda r: r["nodes"][0].update(value=10**400),
    "negative uncertainty": lambda r: r["nodes"][0].update(u=-1),
    "unknown basis": lambda r: r["nodes"][0].update(basis="certain"),
    "number as name": lambda r: r["nodes"][0].update(name=5),
    "huge name": lambda r: r["nodes"][0].update(name="x" * 100_000),
    "odd evidence": lambda r: r["nodes"][0].update(evidence={"quote": "x"}),
    "odd format": lambda r: r.update(format="tallymark/99"),
    "missing call": lambda r: [n.pop("call", None) for n in r["nodes"]],
    "odd limit": lambda r: [
        c.update(limit={"low": "a"})
        for n in r["nodes"]
        for c in n.get("call", {}).get("checks", [])
    ],
}


@pytest.mark.parametrize("name", DAMAGE)
def test_damaged_reports_fail_cleanly(tmp_path, name):
    path = save(tmp_path, *sample())
    tamper(path, DAMAGE[name], rehash=True)
    with pytest.raises(tm.TallymarkError):
        tm.verify(path)
    assert cli.main(["verify", str(path)]) == cli.UNREADABLE


@pytest.mark.parametrize(
    "data",
    [
        "{",
        "[]",
        "5",
        '{"format":"tallymark/1","format":"tallymark/1"}',
        '{"format":"tallymark/1","x":NaN}',
        "[" * 100_000,
        '{"format":5}',
    ],
)
def test_broken_data_fails_cleanly(tmp_path, data):
    path = tmp_path / "r.html"
    path.write_text(DATA_OPEN + data + DATA_CLOSE, encoding="utf-8")
    with pytest.raises(tm.RecordError):
        tm.verify(path)


def test_files_that_are_not_reports(tmp_path):
    for name, content in (("a", b"hello"), ("b", b"\xff\xfe\x00"), ("c", b"")):
        (tmp_path / name).write_bytes(content)
        with pytest.raises(tm.RecordError):
            tm.verify(tmp_path / name)
    with pytest.raises(tm.RecordError):
        tm.verify(tmp_path / "missing")
    with pytest.raises(tm.RecordError):
        tm.verify(tmp_path)


# The command


def test_exit_codes(tmp_path, capsys):
    path = save(tmp_path, *sample())
    assert cli.main(["verify", str(path)]) == 0
    assert "what you see matches the data" in capsys.readouterr().out
    tamper(path, CHANGES["value"])
    assert cli.main(["verify", str(path)]) == 1
    path = save(tmp_path, tm.cited(5, "m", 0.1, source="a book") * 1)
    assert cli.main(["verify", str(path)]) == 0
    assert cli.main(["verify", "--strict", str(path)]) == 1


def test_units_survive_saving(tmp_path):
    for unit in ("m/s^2", "kW*h", "percent", "million USD", "degC", "delta_degC", "m^0.5", "ohm"):
        value = tm.measured(5, unit, 0.1, source="x")
        assert status(save(tmp_path, value)) == GOOD, unit


def test_awkward_numbers_survive_saving(tmp_path):
    for x in (0.1 + 0.2, 1e-300, 1e300, -0.0, math.pi, 123456789.123456789):
        assert status(save(tmp_path, tm.measured(x, "m", abs(x) / 10, source="x") * 1.7)) == GOOD, x
