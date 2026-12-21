"""Check the eight-second A8H deadline under slow history opens and commits."""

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
    def held_open(owner, **options):
        with original(owner, **options) as connection:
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


def delayed_commits():
    """Reproduce slow history at a fixed cost per transaction, keeping real commits."""
    history = test_workbench.rehearsal.History
    original = history._database
    delays = []

    @contextmanager
    def slow_commit(owner, **options):
        with original(owner, **options) as db:
            yield db
            if db.in_transaction:
                start = time.perf_counter()
                time.sleep(1.01)
                delays.append(time.perf_counter() - start)

    case = test_workbench.WorkbenchTests("test_tabs_and_exercises")
    with patch.object(history, "_database", slow_commit):
        # The original eight independent records miss 8 s even without I/O.
        # Both passes must still save both baselines and each panel edit.
        result = unittest.TestResult()
        unittest.TestSuite([case]).run(result)
    assert result.testsRun == 1 and result.wasSuccessful(), result.errors or result.failures
    assert len(delays) == 6 and min(delays) >= 1.01, delays
    print(f"Six real commits with {sum(delays):.3f} s added delay met the 8 s deadline.")


if __name__ == "__main__":
    stress()
    delayed_commits()
