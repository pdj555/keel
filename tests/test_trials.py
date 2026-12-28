"""Trials: a sampled agent's bad draw must not fail the gate, a real break must.

The simulations are seeded, so they are exact regression tests of the gate's
false-alarm and detection rates, not flaky estimates.
"""

import itertools
import random
from math import comb

import pytest

import keel
from keel import stats
from keel.cli import main


def flaky(rates, trials, rng):
    """Evaluate an agent whose case i passes with probability rates[i]."""
    suite = keel.Suite("flaky")
    suite.check(lambda case, result: result.output == "ok", name="ok")
    cases = [keel.Case(i, name=f"c{i}") for i in range(len(rates))]
    return suite.evaluate(cases, lambda i: "ok" if rng.random() < rates[i] else "no", trials=trials)


def alarm_rate(before, after, trials, runs=200):
    alarms = 0
    for seed in range(runs):
        rng = random.Random(seed)
        diff = keel.compare(flaky(before, trials, rng), flaky(after, trials, rng))
        alarms += not diff.ok
    return alarms / runs


_rng = random.Random(0)
RATES = [_rng.uniform(0.8, 1.0) for _ in range(20)]  # 20 cases passing 80-100%


def test_single_runs_cry_wolf_on_an_unchanged_sampled_agent():
    # Why trials exist: one run against one run flags most unchanged agents.
    assert alarm_rate(RATES, RATES, trials=1) > 0.7


def test_trials_hold_false_alarms_under_alpha():
    assert alarm_rate(RATES, RATES, trials=10) <= 0.05


def test_trials_catch_one_broken_case_the_average_barely_shows():
    before = [*RATES[:3], 0.95, *RATES[4:]]
    after = [*RATES[:3], 0.30, *RATES[4:]]
    assert alarm_rate(before, after, trials=20) >= 0.95


def test_trials_catch_a_drop_spread_across_every_case():
    assert alarm_rate(RATES, [r - 0.15 for r in RATES], trials=10) >= 0.9


def test_regression_names_the_case_and_its_checks():
    suite = keel.Suite("s")
    suite.check(lambda case, result: result.output != "wrong", name="correct")
    cases = [keel.Case("reset", name="reset"), keel.Case("cancel", name="cancel")]
    before = suite.evaluate(cases, lambda q: "right", trials=10)
    after = suite.evaluate(cases, lambda q: "wrong" if q == "reset" else "right", trials=10)
    diff = keel.compare(before, after)
    assert not diff.ok
    assert diff.alpha == 0.05
    assert diff.regressions[0].startswith("reset: 10/10 -> 0/10, p=")
    assert diff.regressions[0].endswith(" (correct 0/10)")
    assert "family-wise alpha" in diff.to_markdown()
    back = keel.compare(after, before)
    assert back.ok and back.improvements


def test_trials_report_counts_runs_and_pass_hat_k():
    suite = keel.Suite("s")
    suite.check(lambda case, result: result.output, name="ok")
    draws = iter([True, False, True, True, True, True])
    report = suite.evaluate([keel.Case("a"), keel.Case("b")], lambda q: next(draws), trials=3)
    assert report.n == 2 and report.trials == 3 and len(report.cases) == 6
    assert report.pass_rate == 5 / 6
    assert report.pass_hat_k == 0.5
    assert report.summary() == ("s: 83% of runs pass (2 cases x 3 trials, pass^3 50%, score 0.83)")
    row = report.to_dict()["cases"][0]
    assert (row["label"], row["passed"], row["trials"], row["passes"]) == ("case[0]", False, 3, 2)
    assert row["outcomes"][0]["passes"] == 2
    assert report.failures() == [("case[0]", "ok", "failed 1/3 trials")]


def test_single_run_baseline_format_is_unchanged():
    suite = keel.Suite("s")
    suite.check(lambda case, result: True, name="ok")
    row = suite.evaluate([keel.Case("a")], lambda q: q).to_dict()["cases"][0]
    assert set(row) == {"label", "passed", "score", "outcomes"}


def test_a_crash_is_a_failed_run_even_if_every_check_passes():
    suite = keel.Suite("s")
    suite.check(lambda case, result: True, name="vacuous")

    def boom(q):
        raise RuntimeError("down")

    report = suite.evaluate([keel.Case("q")], boom, trials=2)
    assert report.pass_rate == 0.0
    assert report.failures() == [("case[0]", "crash", "failed 2/2 trials; crashed: RuntimeError: down")]


def test_removed_cases_still_always_fail():
    suite = keel.Suite("s")
    suite.check(lambda case, result: True, name="ok")
    before = suite.evaluate([keel.Case("a", name="a"), keel.Case("b", name="b")], str, trials=5)
    after = suite.evaluate([keel.Case("a", name="a")], str, trials=5)
    assert keel.compare(before, after).regressions == ["b: removed"]


def test_trials_must_be_a_positive_integer():
    suite = keel.Suite("s")
    suite.check(lambda case, result: True, name="ok")
    for bad in (0, -1, 2.0, True):
        with pytest.raises(ValueError, match="trials"):
            suite.evaluate([keel.Case("q")], str, trials=bad)


def test_fisher_tail_is_exact():
    # 10/10 passes before, 3/10 after: P = C(13,3) C(7,7) / C(20,10).
    p, p_min = stats.tail([stats.stratum((10, 10), (3, 10))], lower=True)
    assert p == pytest.approx(comb(13, 3) / comb(20, 10), rel=1e-12)
    assert p_min == p  # 3 is the fewest passes these margins allow
    assert stats.tail([stats.stratum((10, 10), (10, 10))], lower=True) == (1.0, 1.0)


def test_stratified_tail_matches_brute_force():
    rng = random.Random(7)
    for _ in range(50):
        strata = []
        for _ in range(3):
            nb, na = rng.randint(1, 5), rng.randint(1, 5)
            strata.append(stats.stratum((rng.randint(0, nb), nb), (rng.randint(0, na), na)))
        supports = [
            [
                (x, comb(k, x) * comb(t - k, n - x) / comb(t, n))
                for x in range(max(0, k - (t - n)), min(n, k) + 1)
            ]
            for _, n, k, t in strata
        ]
        observed = sum(s[0] for s in strata)
        for lower in (True, False):
            want = 0.0
            for combo in itertools.product(*supports):
                total = sum(x for x, _ in combo)
                if (total <= observed) if lower else (total >= observed):
                    prob = 1.0
                    for _, w in combo:
                        prob *= w
                    want += prob
            assert stats.tail(strata, lower=lower)[0] == pytest.approx(want, abs=1e-12)


def test_tarone_ignores_tests_that_cannot_reach_significance():
    assert stats.tarone([], 0.05) == 0.05
    assert stats.tarone([0.001, 1.0, 1.0, 1.0], 0.05) == 0.05
    assert stats.tarone([0.001, 0.001, 0.5], 0.05) == 0.025


def test_cli_trials(tmp_path, capsys):
    suite_file = tmp_path / "suite.py"
    suite_file.write_text(
        "import keel\n"
        "suite = keel.Suite('s')\n"
        "suite.check(lambda case, result: True, name='ok')\n"
        "cases = [keel.Case('q')]\n"
        "agent = str\n"
    )
    baseline = str(tmp_path / "b.json")
    assert main(["run", str(suite_file), "--baseline", baseline, "--trials", "4"]) == 0
    assert main(["run", str(suite_file), "--baseline", baseline, "--trials", "4"]) == 0
    assert "1 cases x 4 trials" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["run", str(suite_file), "--trials", "0"])


def _passes(counts, trials):
    """A run whose cases passed the given number of trials."""
    left = list(counts)
    suite = keel.Suite("s")
    suite.check(lambda case, result: result.output, name="ok")

    def agent(i):
        left[i] -= 1
        return left[i] >= 0

    return suite.evaluate([keel.Case(i, name=f"c{i}") for i in range(len(counts))], agent, trials=trials)


def test_one_case_that_breaks_in_a_steady_suite_is_caught_with_three_trials():
    diff = keel.compare(_passes([3] * 20, 3), _passes([0] + [3] * 19, 3))
    assert [line.split(",")[0] for line in diff.regressions] == ["c0: 3/3 -> 0/3"]


@pytest.mark.parametrize("rate", [0.5, 0.8, 0.95])
def test_one_unsteady_case_in_a_steady_suite_stays_under_alpha(rate):
    """The exact chance that an unchanged agent fails the gate, over every possible pair of runs."""
    n = 10
    chance = [comb(n, k) * rate**k * (1 - rate) ** (n - k) for k in range(n + 1)]
    runs = [_passes([k] + [n] * 4, n) for k in range(n + 1)]
    alarms = sum(
        chance[before] * chance[after]
        for before in range(n + 1)
        for after in range(before)
        if not keel.compare(runs[before], runs[after]).ok
    )
    assert alarms <= 0.05


def test_trials_too_few_to_show_a_break_are_refused():
    with pytest.raises(ValueError, match=r"2 trials are too few .* Use 3 or more"):
        keel.compare(_passes([2], 2), _passes([0], 2))
    with pytest.raises(ValueError, match="Use 5 or more"):
        keel.compare(_passes([4], 4), _passes([0], 4), alpha=0.01)


def test_a_bigger_baseline_catches_more_with_the_same_runs_per_build():
    before = [*RATES[:3], 0.95, *RATES[4:]]
    after = [*RATES[:3], 0.50, *RATES[4:]]

    def caught(baseline_trials):
        found = 0
        for seed in range(200):
            rng = random.Random(seed)
            diff = keel.compare(flaky(before, baseline_trials, rng), flaky(after, 10, rng))
            found += any(line.startswith("c3:") for line in diff.regressions)
        return found / 200

    assert caught(50) >= caught(10) + 0.15


def _alarms(rate, before, after):
    """For each count a baseline can have: its chance, and how often an unchanged agent then fails.

    One case passes at `rate` and four always pass. Exact, over every possible pair of runs."""

    def chance(k, n):
        return comb(n, k) * rate**k * (1 - rate) ** (n - k)

    runs = [_passes([k] + [after] * 4, after) for k in range(after + 1)]
    for b in range(before + 1):
        baseline = _passes([b] + [before] * 4, before)
        yield (
            chance(b, before),
            sum(chance(a, after) for a, run in enumerate(runs) if not keel.compare(baseline, run).ok),
        )


@pytest.mark.parametrize(("before", "after"), [(30, 10), (50, 5), (10, 30)])
@pytest.mark.parametrize("rate", [0.5, 0.8, 0.95])
def test_unequal_trials_stay_under_alpha(before, after, rate):
    """The exact chance that an unchanged agent fails the gate."""
    assert sum(p * alarm for p, alarm in _alarms(rate, before, after)) <= 0.05


def test_too_few_trials_on_either_side_are_refused():
    for before, after in ((30, 2), (2, 30)):
        with pytest.raises(ValueError, match="2 trials are too few"):
            keel.compare(_passes([before], before), _passes([after], after))
