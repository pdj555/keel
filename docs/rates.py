"""The error rates on the trials page: 2,000 seeded simulations of each change.

    python docs/rates.py        # about 15 seconds

Uses the simulated agent from tests/test_trials.py.
"""

from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import keel

sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))
from test_trials import RATES, flaky

RUNS = 2000
CHANGES = {
    "nothing changed": (RATES, RATES),
    "every case passes 15 points less often": (RATES, [r - 0.15 for r in RATES]),
    "one case falls from 95% to 30%": (
        [*RATES[:3], 0.95, *RATES[4:]],
        [*RATES[:3], 0.30, *RATES[4:]],
    ),
}


def failures(change: str, trials: int, seeds: range) -> int:
    """How many simulated comparisons failed the gate."""
    before, after = CHANGES[change]
    count = 0
    for seed in seeds:
        rng = random.Random(seed)  # noqa: S311 - a simulation, not a secret
        count += not keel.compare(flaky(before, trials, rng), flaky(after, trials, rng)).ok
    return count


if __name__ == "__main__":
    blocks = [range(start, start + 100) for start in range(0, RUNS, 100)]
    with ProcessPoolExecutor() as pool:
        for change in CHANGES:
            for trials in (1, 10, 20):
                jobs = [pool.submit(failures, change, trials, block) for block in blocks]
                rate = sum(job.result() for job in jobs) / RUNS
                print(f"{change}, {trials} per case: fails {rate:.1%}")
