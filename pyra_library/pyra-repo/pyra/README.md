# PYRA (scrapped)

> **Status: scrapped on 11 December 2026.** Kept public as a record. No more work is planned here.
> The useful part became [tallymark](https://github.com/pranavshantagiri/tallymark).

## Why PYRA existed

PYRA was built for the NASA Space Apps 2026 challenge on spacecraft fire safety. Fire behaves
differently without gravity, and there are few experiments to learn from. PYRA was meant to show
what NASA's microgravity fire data says about a cabin, how close the nearest evidence is, and
where there is no evidence at all. It was also a way to learn: a Python library with a simple fire
playground for students.

## Why it was scrapped

- It solved a very narrow problem that few people have.
- The evidence was never finished: 4 of 23 sources had been filled in, and none had been signed off
  by a person.
- It had no real flame solver, only a simple oxygen model. The planned Rust core and the space
  simulations were never built.

## What carried on

The best idea had nothing to do with fire: a number should keep its unit, its uncertainty and its
source, and a formula should say when it is used outside its limits. That is what
[tallymark](https://github.com/pranavshantagiri/tallymark) does.

This branch also holds the hackathon team's app. The
[team repository](https://github.com/maitriramkumar08-ui/nasa-hackthon-flames-in-freefall-) belongs
to the team and is separate from this decision.

Everything below describes PYRA as it was. Don't use it for real safety decisions.

---

**Predictive Hazard & Reliability Atlas** is an educational and professional Python library for
spacecraft and habitat fire-safety work. Its goal is to make experimental evidence easier to
organize, inspect and compare, while keeping the assumptions and limits visible.

PYRA provides reusable building blocks for evidence provenance, units and uncertainty, heat-release
calculations, investigation data review, scenario matching, model comparison, reports and simple
interactive demonstrations. It is designed to support learning and research workflows—from a
first Python experiment to structured analysis—not to replace expert review or validated safety
engineering tools.

## What PYRA can and cannot say

Results are labelled Measured, Derived, Simulated, Scenario or Interpretation. PYRA does not make
unqualified fire-safety predictions or certify a design. A comparison or score applies only to the
cases, sources and assumptions supplied to it; it is not proof of general reliability.

This project is pre-alpha. Investigation-specific readers and external simulator integrations
depend on verified source formats and validation evidence. The software is not endorsed or adopted
by NASA or any programme named in its materials.

## A first calculation

```python
import pyrakit as pk

hrr = pk.heat_release(
    0.21, 0.20, 0.01, 13_100_000,
    source_ref="doi:10.0000/example|synthetic",
)
print(hrr.value, hrr.unit, hrr.status.name)   # 1310 W DERIVED
```

For a local visual demo, run `pyra simulate --window`. For machine-readable output, run
`pyra simulate --steps 20`; it prints JSON and does not open a window.

For an explicitly simplified run that returns a summary and can save its results, use
`pk.run_fire_test(...)`. `run.show()` opens its graph and `run.save("fire_run.json")` saves inputs,
assumptions, and the trace. This remains an educational oxygen-balance model, not a flame solver.
For classroom examples, `pyrakit.edu.decay_activity()` returns a fictional trace labelled as a
concept sketch.

For the friendly import surface, use `pyrakit`; the complete advanced API remains available
as `pyra` (for example, `from pyrakit.compare import evaluate_model`).

## Install and explore

PYRA is not published on PyPI. Install from a checkout with `pip install -e .`; see
[`docs/installation.md`](docs/installation.md), [`docs/usage.md`](docs/usage.md), and
[`docs/api.md`](docs/api.md). The feature overview is in
[`docs/feature_quick_reference.md`](docs/feature_quick_reference.md), and design details are in
[`docs/architecture.md`](docs/architecture.md). Development conventions are in
[`docs/development.md`](docs/development.md).
