"""Drop-in CI gate.

This is the adoption hook. A team adds one function call to their existing pytest
suite and a regression can no longer merge. First run bootstraps the baseline and
passes. Every run after that compares against it and fails the test on a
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
from collections.abc import Iterable

from .baseline import compare
from .core import Case
from .report import Report
from .suite import Suite


def assert_no_regression(
    suite: Suite,
    cases: Iterable[Case],
    agent,
    baseline: str,
    *,
    threshold: float = 0.05,
    trials: int = 1,
    alpha: float = 0.05,
    concurrency: int = 1,
    timeout: float | None = None,
    update: bool | None = None,
) -> Report:
    """Run `suite` over `cases`/`agent` and assert nothing regressed vs `baseline`.

    If the baseline file is missing (first run), or `update` is true, or the env
    var KEEL_UPDATE_BASELINE is set, the current run is written as the new baseline
    and the check passes. Otherwise the run is compared and an AssertionError is
    raised on regression, carrying the diff. With `trials` > 1 each case runs
    that many times and is compared on pass counts at family-wise `alpha`.
    `concurrency` and `timeout` pass through to `Suite.evaluate`.
    """
    if update is None:
        update = os.environ.get("KEEL_UPDATE_BASELINE", "") not in ("", "0", "false", "False")

    report = suite.evaluate(cases, agent, trials=trials, concurrency=concurrency, timeout=timeout)

    if update or not os.path.exists(baseline):
        os.makedirs(os.path.dirname(baseline) or ".", exist_ok=True)
        report.save(baseline)
        return report

    diff = compare(baseline, report, threshold=threshold, alpha=alpha)
    if not diff.ok:
        raise AssertionError("keel detected a regression:\n" + diff.to_markdown())
    return report
