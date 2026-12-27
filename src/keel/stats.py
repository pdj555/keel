"""Exact tests for pass counts, so a sampled agent's bad draw is not a regression.

A case that passed 9 of 10 trials yesterday and 8 of 10 today has not shown it
got worse. One that went 10 of 10 to 3 of 10 has. These tests say which, using
only the standard library.

Each case is a 2x2 table: passes and failures, before and after. Conditioned on
its margins, the after-pass count is hypergeometric when nothing changed, so a
case gets Fisher's exact test. A drop spread thinly across many cases gets the
exact stratified test: the sum of the cases' counts, whose null distribution is
the convolution of their hypergeometrics. Tarone's correction then controls the
family-wise error: the chance that an unchanged agent fails the gate at all is at
most alpha, however many cases there are. Cases that cannot reach significance
at the corrected level (always passing, always failing) cost nothing.
"""

from __future__ import annotations

from math import comb

# One case: (after passes, after trials, passes before + after, trials before + after).
Stratum = tuple[int, int, int, int]


def stratum(before: tuple[int, int], after: tuple[int, int]) -> Stratum:
    """Build a table from (passes, trials) before and after."""
    (kb, nb), (ka, na) = before, after
    return ka, na, kb + ka, nb + na


def fewest_trials(alpha: float) -> int:
    """The fewest trials at which always passing before and never passing now is significant."""
    n = 1
    while 1 / comb(2 * n, n) > alpha:
        n += 1
    return n


def tail(strata: list[Stratum], *, lower: bool) -> tuple[float, float]:
    """One-sided exact p-value of the summed after-passes, and the smallest
    p-value these margins could produce (for Tarone's correction).

    `lower=True` tests for fewer passes after (a regression), `False` for more.
    """
    lo, dist = 0, [1.0]
    for _, n, k, total in strata:
        first = max(0, k - (total - n))
        pmf = [comb(k, x) * comb(total - k, n - x) / comb(total, n) for x in range(first, min(n, k) + 1)]
        lo += first
        if len(pmf) > 1:  # a table with fixed outcome only shifts the sum
            out = [0.0] * (len(dist) + len(pmf) - 1)
            for i, a in enumerate(dist):
                for j, b in enumerate(pmf):
                    out[i + j] += a * b
            dist = out
    at = sum(s[0] for s in strata) - lo
    if lower:
        return min(1.0, sum(dist[: at + 1])), dist[0]
    return min(1.0, sum(dist[at:])), dist[-1]


def tarone(min_ps: list[float], alpha: float) -> float:
    """The per-test level that keeps the family-wise error at or below `alpha`.

    Bonferroni divides alpha by every test. Tarone divides it by k, the smallest
    count with at most k tests able to reach alpha/k at all. Discrete tests whose
    margins rule out significance are not counted.
    """
    for k in range(1, len(min_ps) + 1):
        if sum(p <= alpha / k for p in min_ps) <= k:
            return alpha / k
    return alpha
