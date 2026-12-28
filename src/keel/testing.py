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

For a sampled agent, pass `trials=10` so one bad draw cannot fail the test. Add
`baseline_trials=50` to catch smaller falls at the same cost per run.
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Iterable

from .baseline import NOTHING_WORKS, _load, check_trials, compare, count, trials_in, unprotected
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
    baseline_trials: int | None = None,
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
        baseline_trials: Runs per case when this run is saved as the baseline.
            Defaults to `trials`. More make every later comparison sharper. A
            baseline you already have keeps its size until you update it.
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
            keel.assert_no_regression(
                suite, cases, agent, "agent_baseline.json", trials=10, baseline_trials=50
            )
    """
    if update is None:
        update = _is_set("KEEL_UPDATE_BASELINE")

    if baseline_trials is None:
        baseline_trials = trials
    check_trials(baseline_trials, trials, alpha)
    exists = os.path.exists(baseline)
    saves = update or not exists
    if not (exists or update) and _is_set("CI"):
        raise AssertionError(
            f"no baseline at {os.fspath(baseline)}, so nothing was compared. "
            "Run this test once on your machine and commit the file it writes"
        )
    before = None if saves else _load(baseline)
    if before is not None:  # say what is wrong before paying for the run
        held = trials_in(before)
        check_trials(held, trials, alpha)
        if held < baseline_trials:
            warnings.warn(
                f"keel: {os.fspath(baseline)} has {count(held, 'trial')} per case, not {baseline_trials}. "
                "Save it again with KEEL_UPDATE_BASELINE=1",
                stacklevel=2,
            )
    report = suite.evaluate(
        cases,
        agent,
        trials=baseline_trials if saves else trials,
        concurrency=concurrency,
        timeout=timeout,
    )

    if before is None:
        if len(unprotected(report)) == report.n:
            raise AssertionError(f"{NOTHING_WORKS}:\n{report.to_markdown()}")
        os.makedirs(os.path.dirname(baseline) or ".", exist_ok=True)
        report.save(baseline)
        return report

    diff = compare(before, report, threshold=threshold, alpha=alpha)
    if not diff.ok:
        raise AssertionError("keel detected a regression:\n" + diff.to_markdown())
    if diff.added:
        warnings.warn(f"keel: {diff.summary().splitlines()[-1]}", stacklevel=2)
    return report


def _is_set(name: str) -> bool:
    return os.environ.get(name, "") not in ("", "0", "false", "False")
