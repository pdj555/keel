"""The error rates on the trials page: 2,000 seeded simulations of each change.

Needs no clone, and takes about 20 seconds:

    uv run https://raw.githubusercontent.com/pdj555/keel/main/docs/rates.py

Or `pip install keel-evals`, then run this file.
"""

# /// script
# requires-python = ">=3.10"
# dependencies = ["keel-evals"]
# ///

from __future__ import annotations

import random
from concurrent.futures import ProcessPoolExecutor

import keel

RUNS = 2000
_rng = random.Random(0)  # noqa: S311 - a simulation, not a secret
RATES = [_rng.uniform(0.8, 1.0) for _ in range(20)]  # 20 cases that each pass 80 to 100% of the time
CHANGES = {
    "nothing changed": (RATES, RATES),
    "every case passes 15 points less often": (RATES, [r - 0.15 for r in RATES]),
    "one case falls from 95% to 30%": (
        [*RATES[:3], 0.95, *RATES[4:]],
        [*RATES[:3], 0.30, *RATES[4:]],
    ),
}


def flaky(rates: list[float], trials: int, rng: random.Random) -> keel.Report:
    """Run an agent whose case i passes with probability rates[i]."""
    suite = keel.Suite("flaky")
    suite.check(lambda case, result: result.output == "ok", name="ok")
    cases = [keel.Case(i, name=f"c{i}") for i in range(len(rates))]
    return suite.evaluate(cases, lambda i: "ok" if rng.random() < rates[i] else "no", trials=trials)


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
