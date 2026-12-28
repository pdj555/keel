"""The error rates on the trials page, from seeded simulations.

Needs no clone, and takes about a minute:

    uv run https://raw.githubusercontent.com/pdj555/keel/main/docs/rates.py

Or clone the repository, `pip install .`, then run this file.
"""

# /// script
# requires-python = ">=3.10"
# dependencies = ["keel-evals @ https://github.com/pdj555/keel/archive/main.tar.gz"]
# ///

from __future__ import annotations

import random
from concurrent.futures import ProcessPoolExecutor

import keel

RUNS = 2000
BASELINES, BUILDS = 400, 100  # the second table: many builds, each compared to one saved baseline
SIZES = ((1, 1), (10, 10), (20, 20), (50, 10))  # runs per case: in the baseline, in each build
_rng = random.Random(0)  # noqa: S311 - a simulation, not a secret
RATES = [_rng.uniform(0.8, 1.0) for _ in range(20)]  # 20 cases that each pass 80 to 100% of the time
CHANGES = {
    "nothing changed": (RATES, RATES),
    "every case passes 15 points less often": (RATES, [r - 0.15 for r in RATES]),
    "one case falls from 95% to 50%": (
        [*RATES[:3], 0.95, *RATES[4:]],
        [*RATES[:3], 0.50, *RATES[4:]],
    ),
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


def failures(change: str, saved: int, trials: int, seeds: range) -> int:
    """How many simulated comparisons failed the gate."""
    before, after = CHANGES[change]
    count = 0
    for seed in seeds:
        rng = random.Random(seed)  # noqa: S311 - a simulation, not a secret
        count += not keel.compare(flaky(before, saved, rng), flaky(after, trials, rng)).ok
    return count


def unlucky(saved: int, trials: int, seeds: range) -> int:
    """How many saved baselines fail an agent that has not changed on over a fifth of its builds."""
    rng = random.Random(seeds.start)  # noqa: S311 - a simulation, not a secret
    builds = [flaky(RATES, trials, rng).to_dict() for _ in range(BUILDS)]
    count = 0
    for _ in seeds:
        baseline = flaky(RATES, saved, rng).to_dict()
        count += sum(not keel.compare(baseline, build).ok for build in builds) > BUILDS / 5
    return count


def blocks(total: int, size: int) -> list[range]:
    return [range(start, start + size) for start in range(0, total, size)]


if __name__ == "__main__":
    with ProcessPoolExecutor() as pool:
        for change in CHANGES:
            for saved, trials in SIZES:
                jobs = [pool.submit(failures, change, saved, trials, block) for block in blocks(RUNS, 100)]
                rate = sum(job.result() for job in jobs) / RUNS
                print(f"{change}, {saved} in the baseline, {trials} per build: fails {rate:.1%}")
        for saved, trials in SIZES[1:]:
            jobs = [pool.submit(unlucky, saved, trials, block) for block in blocks(BASELINES, 20)]
            rate = sum(job.result() for job in jobs) / BASELINES
            print(f"{saved} in the baseline, {trials} per build: {rate:.1%} of baselines are unlucky")
