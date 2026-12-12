"""Keep everyday arithmetic cheap. The limit in the plan is 30 microseconds."""

import statistics
import time

import pytest

import tallymark as tm

X, Y = tm.measured(1.2, "m", 0.002), tm.measured(2.2, "s", 0.05)


@pytest.mark.parametrize(
    "operation",
    [lambda: X * Y, lambda: X / Y, lambda: X + X, lambda: 2 * X, lambda: X**2],
    ids=["multiply", "divide", "add", "scale", "square"],
)
def test_one_operation(operation):
    times = []
    for _ in range(3000):
        start = time.perf_counter()
        operation()
        times.append(time.perf_counter() - start)
    # The fastest tenth, so a busy machine does not fail the test.
    assert statistics.quantiles(times, n=10)[0] < 30e-6
