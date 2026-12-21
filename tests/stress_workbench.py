"""Force the ordinary eight-second A8H deadline to expire during a history open."""

import os
import time
import unittest
from contextlib import contextmanager
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from tests import test_workbench


def stress():
    history = test_workbench.rehearsal.History
    original = history._database
    delay = []

    @contextmanager
    def held_open(owner):
        with original(owner) as connection:
            # Hold the first connection before returning it to the caller.
            if not delay:
                start = time.perf_counter()
                time.sleep(8.15)
                delay.append(time.perf_counter() - start)
            yield connection

    case = test_workbench.WorkbenchTests("test_tabs_and_exercises")
    suite = unittest.TestSuite([case])
    result = unittest.TestResult()
    with (
        patch.object(history, "_database", held_open),
        patch.dict(os.environ, ADAM_TEST_DIAGNOSTICS="1"),
    ):
        suite.run(result)
    assert not result.errors and len(result.failures) == 1, result.errors or result.failures
    # Only the exact expected deadline failure can pass. A failed restoration,
    # missing signal, leaked journal or premature cleanup must still fail.
    failed, trace = result.failures[0]
    assert failed is case and len(delay) == 1 and delay[0] >= 8.15
    for marker in (
        "Missed 8000 ms deadline",
        "history open",
        "deadline",
        "draining",
        "history transaction",
        "history commit",
        "history closed",
        "delivered",
        "restored",
    ):
        _, match, trace = trace.partition(marker)
        assert match, f"Expected {marker} in {result.failures[0][1]}"
    print(
        f"Expected 8 s failure preserved after {delay[0]:.3f} s hold. Verified cleanup and recovery."
    )


if __name__ == "__main__":
    stress()
