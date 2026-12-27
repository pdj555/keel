"""Drop-in CI gate.

This is the adoption hook. A team adds one function call to their existing pytest
suite and a regression can no longer merge. The first run on your machine saves
the baseline and passes. Every run after that compares against it and fails the test on a
regression, with the diff printed.

    # test_agent.py
    import keel
    from my_app import suite, cases, agent

    def test_agent_does_not_regress():
        keel.assert_no_regression(suite, cases, agent, "tests/agent_baseline.json")

Update the baseline intentionally when a change is a real improvement:

    KEEL_UPDATE_BASELINE=1 pytest

For a sampled agent, pass `trials=10` so one bad draw cannot fail the test.
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Iterable

from .baseline import NOTHING_WORKS, check_power, compare, unprotected
from .core import Case
from .report import Report
from .suite import Suite


def assert_no_regression(
    suite: Suite,
    cases: Iterable[Case],
    agent,
    baseline: str | os.PathLike[str],
    *,
    threshold: float = 0.05,
    trials: int = 1,
    alpha: float = 0.05,
    concurrency: int = 1,
    timeout: float | None = None,
    update: bool | None = None,
) -> Report:
    """Fail a test if the agent regressed. Works in pytest or any test runner.

    If the baseline file does not exist, this run is saved as the baseline and
    the test passes. Commit that file. In CI, where `CI` is set, a missing
    baseline fails the test, because nothing was compared.

    Args:
        suite: The suite to run.
        cases: The cases to run.
        agent: The agent under test.
        baseline: Path of the baseline file.
        threshold: With one run per case, the score drop that counts as a
            regression.
        trials: Runs per case.
        alpha: With trials, the most often an unchanged agent may fail the gate.
        concurrency: Agent calls at once.
        timeout: Seconds before a call counts as a crash.
        update: Replace the baseline with this run. Defaults to whether
            `KEEL_UPDATE_BASELINE` is set.

    Raises:
        AssertionError: Something regressed, CI has no baseline, or no case works in
            the run to save. The message says which.

    Example:
        def test_agent_did_not_regress():
            keel.assert_no_regression(suite, cases, agent, "agent_baseline.json", trials=10)
    """
    if update is None:
        update = _is_set("KEEL_UPDATE_BASELINE")

    check_power(trials, alpha)  # before paying for the run
    exists = os.path.exists(baseline)
    if not (exists or update) and _is_set("CI"):
        raise AssertionError(
            f"no baseline at {os.fspath(baseline)}, so nothing was compared. "
            "Run this test once on your machine and commit the file it writes"
        )
    report = suite.evaluate(cases, agent, trials=trials, concurrency=concurrency, timeout=timeout)

    if update or not exists:
        if len(unprotected(report)) == report.n:
            raise AssertionError(f"{NOTHING_WORKS}:\n{report.to_markdown()}")
        os.makedirs(os.path.dirname(baseline) or ".", exist_ok=True)
        report.save(baseline)
        return report

    diff = compare(baseline, report, threshold=threshold, alpha=alpha)
    if not diff.ok:
        raise AssertionError("keel detected a regression:\n" + diff.to_markdown())
    if diff.added:
        warnings.warn(f"keel: {diff.summary().splitlines()[-1]}", stacklevel=2)
    return report


def _is_set(name: str) -> bool:
    return os.environ.get(name, "") not in ("", "0", "false", "False")
