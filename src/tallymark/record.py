"""The saved form of a calculation: plain data that can be checked later."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from uncertainties import ufloat

from tallymark import units
from tallymark.errors import RecordError, TallymarkError
from tallymark.formula import Argument, Call, Check, Choices, Limit, Range, judge
from tallymark.names import resolve
from tallymark.value import BASES, OPERATIONS, Value, _central, _spread, apply, walk

FORMAT = "tallymark/1"
MAX_NODES = 5_000
MAX_TEXT = 10_000
MAX_RESULTS = 100
Json = dict[str, Any]


def to_record(
    values: tuple[Value, ...],
    found: dict[int, str],
    title: str,
    author: str | None = None,
    notes: str | None = None,
) -> Json:
    """Describe values as plain data. The same values always give the same record."""
    history = walk(*values)
    if len(history) > MAX_NODES:
        raise TallymarkError(
            f"this calculation has {len(history)} steps, more than the {MAX_NODES} a report holds"
        )
    names = resolve(history, found)
    number = {id(value): i for i, value in enumerate(history)}

    def pointer(x: Argument) -> Json:
        if isinstance(x, Value):
            return {"node": number[id(x)]}
        if x is None or isinstance(x, bool):
            return {"flag": x}
        return {"text": x} if isinstance(x, str) else {"number": x}

    nodes = []
    for value in history:
        node: Json = {
            "op": value.op,
            "value": value.magnitude,
            "u": None if isinstance(value._mag, float) else _spread(value._mag),
            "u_stated": value.u_stated,
            "unit": units.exact_text(value._unit),
            "name": names.get(id(value)),
            "inputs": [pointer(x) for x in value.inputs],
        }
        if value.is_leaf:
            node |= {
                "basis": value.own_basis,
                "source": value.source,
                "evidence": value.evidence,
            }
        if value.call:
            call = value.call
            node["call"] = {
                "formula": call.formula,
                "source": call.source,
                "arguments": [[k, pointer(v)] for k, v in call.arguments.items()],
                "limits_stated": call.limits_stated,
                "recorded": call.recorded,
                "checks": [
                    {"input": c.input, "limit": _limit_data(c.limit), "verdict": c.verdict}
                    for c in call.checks
                ],
            }
        nodes.append(node)

    from tallymark import __version__

    record: Json = {
        "format": FORMAT,
        "made_with": __version__,
        "title": title,
        "author": author,
        "notes": notes,
        "results": [number[id(value)] for value in values],
        "nodes": nodes,
    }
    record["hash"] = fingerprint(record)
    return record


def _limit_data(limit: Limit) -> Json:
    if isinstance(limit, Choices):
        return {"choices": list(limit.allowed)}
    unit = None if limit.unit is None else units.exact_text(limit.unit)
    return {"low": limit.low, "high": limit.high, "unit": unit}


def canonical(record: Json) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(record: Json) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode()).hexdigest()


# -- reading ----------------------------------------------------------------------------


def parse(text: str) -> Json:
    """Read a record from JSON text. The text may come from anyone, so trust nothing."""

    def no_repeats(pairs: list[tuple[str, Any]]) -> Json:
        data = dict(pairs)
        if len(data) != len(pairs):
            raise RecordError("the report data uses the same key twice")
        return data

    def refuse(word: str) -> None:
        raise RecordError(f"the report data contains {word}")

    try:
        record = json.loads(text, object_pairs_hook=no_repeats, parse_constant=refuse)
    except RecursionError:
        raise RecordError("the report data is nested too deeply") from None
    except ValueError as error:
        if isinstance(error, RecordError):
            raise
        raise RecordError("the report data is not valid JSON") from None
    if not isinstance(record, dict) or not isinstance(record.get("format"), str):
        raise RecordError("this is not a tallymark report")
    if record["format"] != FORMAT:
        raise RecordError(f"this report uses {record['format']!r:.60}, which is not supported")
    return record


class Rebuilt:
    """Values worked out again from a record, with every difference noted."""

    def __init__(self, record: Json) -> None:
        self.problems: list[str] = []
        self.not_recomputed: list[str] = []
        self.values: list[Value] = []
        self.recomputed = 0
        nodes = _get(record, "nodes", list)
        if not 0 < len(nodes) <= MAX_NODES:
            raise RecordError(f"a report must have between 1 and {MAX_NODES} steps")
        for node in nodes:
            if not isinstance(node, dict):
                raise RecordError("a step in the report is damaged")
            self.values.append(self._value(node))
        results = _get(record, "results", list)
        if not 0 < len(results) <= MAX_RESULTS or len(set(map(str, results))) != len(results):
            raise RecordError(f"a report must have between 1 and {MAX_RESULTS} different results")
        self.results = tuple(self._at(i) for i in results)
        self.title = _text(record, "title") or ""
        self.author = _text(record, "author")
        self.notes = _text(record, "notes")

    def _at(self, index: Any) -> Value:
        if type(index) is not int or not 0 <= index < len(self.values):
            raise RecordError("a step in the report refers to a step that does not come before it")
        return self.values[index]

    def _point(self, data: Any) -> Argument:
        if isinstance(data, dict) and len(data) == 1:
            ((kind, x),) = data.items()
            if kind == "node":
                return self._at(x)
            if kind == "number":
                return _float(x)
            if kind == "text" and isinstance(x, str) and len(x) <= MAX_TEXT:
                return x
            if kind == "flag" and (x is None or isinstance(x, bool)):
                return x
        raise RecordError("an input in the report is damaged")

    def _value(self, node: Json) -> Value:
        op = _get(node, "op", str)
        value = _float(node.get("value"))
        u = None if node.get("u") is None else _float(node["u"])
        if u is not None and u < 0:
            raise RecordError("an uncertainty in the report is negative")
        unit_text = _get(node, "unit", str)
        unit = units.parse(unit_text)
        if units.exact_text(unit) != unit_text:
            raise RecordError(f"the unit {unit_text!r} is not written in the standard way")
        stated = _get(node, "u_stated", bool)
        name = _text(node, "name")
        inputs = tuple(self._point(x) for x in _get(node, "inputs", list))
        label = name or f"step {len(self.values) + 1}"

        if op == "leaf":
            basis = _get(node, "basis", str)
            if basis not in BASES or inputs:
                raise RecordError(f"{label} is damaged")
            if not stated and u is not None:
                raise RecordError(f"{label} has an uncertainty that is marked as not stated")
            return Value(
                ufloat(value, u) if u else value,
                unit,
                op,
                own_basis=basis,
                u_stated=stated,
                source=_text(node, "source"),
                name=name,
                evidence=_evidence(node.get("evidence")),
            )

        if op == "formula":
            result = self._formula(node, inputs, label)
        elif op in OPERATIONS:
            numbers = tuple(x for x in inputs if isinstance(x, Value | float))
            wanted = 2 if op in ("+", "-", "*", "/", "**") else 1
            if len(inputs) != wanted or len(numbers) != wanted:
                raise RecordError(f"{label} has the wrong kind of input")
            try:
                if op in ("to", "neg", "abs") and not isinstance(numbers[0], Value):
                    raise RecordError(f"{label} has the wrong kind of input")
                result = apply(op, numbers, unit)
            except RecordError:
                raise
            except TallymarkError as error:
                self.problems.append(f"{label} can't be worked out: {error}")
                result = Value(value, unit, op, numbers)
        else:
            raise RecordError(f"{label} uses an unknown step, {op!r:.40}")
        result.name = name
        self._compare(label, result, value, u, unit, stated)
        self.recomputed += op != "formula"
        return result

    def _formula(self, node: Json, inputs: tuple[Argument, ...], label: str) -> Value:
        data = _get(node, "call", dict)
        formula, source = _text(data, "formula"), _text(data, "source")
        recorded = _get(data, "recorded", bool)
        arguments: dict[str, Argument] = {}
        for pair in _get(data, "arguments", list):
            if not isinstance(pair, list) or len(pair) != 2 or _short(pair[0]) in arguments:
                raise RecordError(f"an input of {formula} is damaged")
            arguments[pair[0]] = self._point(pair[1])
        if not formula or len(inputs) != int(recorded):
            raise RecordError(f"{label} is damaged")
        checks = []
        for item in _get(data, "checks", list):
            if not isinstance(item, dict) or _text(item, "input") not in arguments:
                raise RecordError(f"a limit of {formula} is damaged")
            name = item["input"]
            try:
                check = judge(name, _limit(_get(item, "limit", dict)), arguments[name])
            except TypeError:
                raise RecordError(f"a limit of {formula} is damaged") from None
            if check.verdict != item.get("verdict"):
                self.problems.append(
                    f"{formula}: {name} is recorded as {item.get('verdict')!r:.20} but is "
                    f"{check.verdict}"
                )
            checks.append(check)
        stated = _get(data, "limits_stated", bool)
        if checks and not stated:
            raise RecordError(f"{formula} has limits but says it has none")
        call = Call(formula, source, arguments, stated, tuple(checks), recorded)
        basis = "cited" if source else "assumed"
        if recorded:
            inner = inputs[0]
            if not isinstance(inner, Value):
                raise RecordError(f"{label} is damaged")
            return Value(inner._mag, inner._unit, "formula", (inner,), own_basis=basis, call=call)
        self.not_recomputed.append(formula)
        uncertain = any(isinstance(a, Value) and a.u != 0 for a in arguments.values())
        return Value(
            _float(node["value"]),
            units.PLAIN,
            "formula",
            own_basis=basis,
            u_stated=not uncertain,
            call=call,
        )

    def _compare(
        self,
        label: str,
        result: Value,
        value: float,
        u: float | None,
        unit: Any,
        stated: bool,
    ) -> None:
        if result._unit != unit:
            self.problems.append(
                f"{label} is recorded in {units.text(unit) or 'no unit'} but works out in "
                f"{result.unit or 'no unit'}"
            )
            return
        dust = _dust(result)
        again_u = _spread(result._mag)
        if not _near(result.magnitude, value, dust):
            self.problems.append(
                f"{label} is recorded as {value:.10g} but works out as {result.magnitude:.10g}"
            )
        elif not _near(again_u, u or 0.0, dust if again_u < 1e-9 * abs(value) else 0.0):
            self.problems.append(
                f"{label} has a recorded uncertainty of {u or 0:.6g} but it works out as "
                f"{again_u:.6g}"
            )
        elif result.u_stated != stated:
            self.problems.append(f"{label} is wrong about whether its uncertainty is known")


def _dust(result: Value) -> float:
    """What rounding may leave behind in one step, in the unit of the result."""
    if result.op in ("+", "-"):
        sizes = []
        for x in result.inputs:
            if isinstance(x, Value):
                same = x._unit.dimensionality == result._unit.dimensionality
                offset = units.is_offset(x._unit) or units.is_offset(result._unit)
                sizes.append(abs(_central(x._mag_in(result._unit)) if same and not offset else 0.0))
            else:
                sizes.append(abs(x))
        return 1e-13 * max(sizes)
    return 1e-13 if result.op in ("sin", "cos", "tan", "log", "log10") else 0.0


def _near(a: float, b: float, dust: float) -> bool:
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b)) + dust


def _limit(data: Json) -> Limit:
    if "choices" in data:
        choices = _get(data, "choices", list)
        return Choices(tuple(_short(c) for c in choices))
    low, high = (None if data.get(k) is None else _float(data[k]) for k in ("low", "high"))
    if low is None and high is None:
        raise RecordError("a limit in the report is empty")
    unit = _text(data, "unit")
    return Range(low, high, None if unit is None else units.parse(unit))


def _get(data: Json, key: str, kind: type) -> Any:
    if type(data.get(key)) is not kind:
        raise RecordError(f"the report is damaged: {key!r} is missing or has the wrong type")
    return data[key]


def _short(x: Any) -> str:
    if not isinstance(x, str) or len(x) > MAX_TEXT:
        raise RecordError("some text in the report is damaged or too long")
    return x


def _text(data: Json, key: str) -> str | None:
    return None if data.get(key) is None else _short(data[key])


def _float(x: Any) -> float:
    if isinstance(x, bool) or not isinstance(x, int | float):
        raise RecordError("a number in the report is damaged")
    try:
        number = float(x)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise RecordError("a number in the report is too large")
    return number


def _evidence(data: Any) -> Json | None:
    if data is None:
        return None
    keys = {"quote": str, "document": str, "sha256": str, "line": int, "notes": list}
    if not isinstance(data, dict) or set(data) != set(keys):
        raise RecordError("the evidence for a source is damaged")
    for key, kind in keys.items():
        _get(data, key, kind)
    for text in (data["quote"], data["document"], data["sha256"], *data["notes"]):
        _short(text)
    return data


__all__ = ["FORMAT", "Check", "Rebuilt", "canonical", "fingerprint", "parse", "to_record"]
