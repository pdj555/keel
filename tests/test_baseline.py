import pytest

import keel


def build(suite, agent):
    cases = [
        keel.Case("reset my password", expected="reset"),
        keel.Case("cancel my plan", expected="cancel"),
    ]
    return suite.evaluate(cases, agent)


def make_suite():
    suite = keel.Suite("support")

    @suite.check
    def on_topic(case, result):
        return keel.contains(result.text, case.expected)

    @suite.check(name="specific")
    def specific(case, result):
        return keel.not_contains(result.text, ["probably", "not sure"])

    return suite


GOOD = {
    "reset my password": "click reset password in settings",
    "cancel my plan": "open billing and cancel plan",
}


def good_agent(q):
    return GOOD[q.lower()]


def bad_agent(q):
    return "you can probably find that in settings"


def test_compare_flags_regression():
    suite = make_suite()
    base = build(suite, good_agent)
    after = build(suite, bad_agent)
    diff = keel.compare(base, after)
    assert not diff.ok
    assert diff.regressions
    assert diff.score_after < diff.score_before


def test_compare_clean_when_unchanged():
    suite = make_suite()
    base = build(suite, good_agent)
    after = build(suite, good_agent)
    diff = keel.compare(base, after)
    assert diff.ok
    assert not diff.regressions


def test_compare_detects_new_crashes():
    suite = make_suite()
    base = build(suite, good_agent)

    def crasher(q):
        raise ValueError("down")

    after = build(suite, crasher)
    diff = keel.compare(base, after)
    assert not diff.ok
    assert any("crash" in r for r in diff.regressions)


def test_baseline_roundtrip_via_file(tmp_path):
    suite = make_suite()
    base = build(suite, good_agent)
    path = tmp_path / "baseline.json"
    base.save(str(path))
    after = build(suite, bad_agent)
    diff = keel.compare(str(path), after)
    assert not diff.ok


@pytest.mark.parametrize("names", [("reset", "cancel"), ("same", "same"), ("", "")])
@pytest.mark.parametrize("threshold", [0.05, 1.0])
def test_compare_rejects_case_regression_hidden_by_recovery(names, threshold):
    suite = make_suite()
    cases = [
        keel.Case("reset", name=names[0], expected="reset"),
        keel.Case("cancel", name=names[1], expected="cancel"),
    ]
    before = suite.evaluate(cases, lambda q: "reset")
    after = suite.evaluate(cases, lambda q: "cancel")
    assert before.score == after.score
    assert before.by_check() == after.by_check()

    diff = keel.compare(before, after, threshold=threshold)

    assert not diff.ok
    assert any(cases[0].label(0) in r and "on_topic" in r for r in diff.regressions)
    assert diff.improvements


@pytest.mark.parametrize("names", [("first", "second"), ("same", "same")])
@pytest.mark.parametrize("threshold", [0.05, 1.0])
def test_compare_rejects_check_regression_hidden_within_a_case(names, threshold):
    suite = keel.Suite("checks")
    suite.check(lambda case, result: result.output[0], name=names[0])
    suite.check(lambda case, result: result.output[1], name=names[1])
    cases = [keel.Case("lookup", name="lookup"), keel.Case("recovery", name="recovery")]
    before = suite.evaluate(cases, lambda q: (q == "lookup", q != "lookup"))
    after = suite.evaluate(cases, lambda q: (q != "lookup", q == "lookup"))
    assert before.score == after.score
    assert before.pass_rate == after.pass_rate == 0.0
    assert before.by_check() == after.by_check()

    diff = keel.compare(before, after, threshold=threshold)

    assert not diff.ok
    assert any("lookup" in r and names[0] in r for r in diff.regressions)


@pytest.mark.parametrize("threshold, expected_ok", [(0.1, False), (0.125, True), (0.2, True)])
def test_compare_applies_score_threshold_to_individual_cases(threshold, expected_ok):
    suite = keel.Suite("scores")
    suite.check(lambda case, result: result.output, name="quality")
    cases = [keel.Case("a", name="a"), keel.Case("b", name="b")]
    before = suite.evaluate(cases, lambda q: 0.875 if q == "a" else 0.625)
    after = suite.evaluate(cases, lambda q: 0.75)
    assert before.score == after.score == 0.75
    assert before.pass_rate == after.pass_rate == 1.0

    diff = keel.compare(before, after, threshold=threshold)

    assert diff.ok is expected_ok


def test_compare_rejects_removal_of_a_failing_case():
    suite = make_suite()
    before = build(suite, lambda q: "reset")
    after = suite.evaluate([keel.Case("reset my password", expected="reset")], good_agent)

    diff = keel.compare(before, after)

    assert not diff.ok
    assert any("case[1]" in r and "removed" in r for r in diff.regressions)


@pytest.mark.parametrize("include_cases", [True, False])
def test_compare_rejects_removal_of_a_check(include_cases):
    before = build(make_suite(), good_agent).to_dict()
    smaller = keel.Suite("support")
    smaller.check(lambda case, result: keel.contains(result.text, case.expected), name="on_topic")
    after = build(smaller, good_agent).to_dict()
    if not include_cases:
        before.pop("cases")
        after.pop("cases")

    diff = keel.compare(before, after)

    assert not diff.ok
    assert any("specific" in r and "removed" in r for r in diff.regressions)


@pytest.mark.parametrize("include_aggregates", [True, False])
def test_compare_rejects_missing_outcome_even_when_check_still_exists(include_aggregates):
    suite = make_suite()
    before = build(suite, good_agent)
    after = build(suite, good_agent)
    after.cases[0].outcomes.pop()
    assert before.by_check() == after.by_check()
    before, after = before.to_dict(), after.to_dict()
    if not include_aggregates:
        before.pop("by_check")
        after.pop("by_check")

    diff = keel.compare(before, after)

    assert not diff.ok
    assert any("case[0]" in r and "specific" in r and "removed" in r for r in diff.regressions)


def test_compare_rejects_case_score_drop_from_reweighting():
    cases = [keel.Case("a", name="a"), keel.Case("b", name="b")]

    def evaluate(weight):
        suite = keel.Suite("weights")
        suite.check(lambda case, result: case.input == "a", name="first", weight=weight)
        suite.check(lambda case, result: case.input == "b", name="second")
        return suite.evaluate(cases, lambda q: q)

    before, after = evaluate(1), evaluate(3)
    assert before.score == after.score == 0.5
    assert before.by_check() == after.by_check()

    diff = keel.compare(before, after)

    assert not diff.ok
    assert diff.regressions == ["b: score 0.50 -> 0.25"]


def test_compare_matches_named_cases_after_reordering():
    suite = make_suite()
    cases = [
        keel.Case("reset my password", name="reset", expected="reset"),
        keel.Case("cancel my plan", name="cancel", expected="cancel"),
    ]

    def agent(q):
        return "reset"

    before = suite.evaluate(cases, agent)
    after = suite.evaluate(reversed(cases), agent)

    assert keel.compare(before, after).ok


def test_compare_allows_new_passing_cases_and_checks():
    suite = make_suite()
    before = build(suite, good_agent)
    suite.check(lambda case, result: bool(result.text), name="nonempty")
    cases = [
        keel.Case("reset my password", expected="reset"),
        keel.Case("cancel my plan", expected="cancel"),
        keel.Case("reset my password", expected="reset"),
    ]

    assert keel.compare(before, suite.evaluate(cases, good_agent)).ok


def test_alpha_outside_zero_one_is_rejected():
    s = keel.Suite("s")
    s.check(lambda case, result: True, name="ok")
    report = s.evaluate([keel.Case(1)], lambda x: x)
    for alpha in (0, 1, -0.1, 1.5):
        with pytest.raises(ValueError, match="alpha"):
            keel.compare(report, report, alpha=alpha)


def test_one_run_is_never_compared_to_several():
    s = keel.Suite("s")
    s.check(lambda case, result: True, name="ok")
    five = s.evaluate([keel.Case(1)], lambda x: x, trials=5)
    one = s.evaluate([keel.Case(1)], lambda x: x)
    with pytest.raises(ValueError, match="the baseline ran each case 5 times and this run once"):
        keel.compare(five, one)
    with pytest.raises(ValueError, match="the baseline ran each case once and this run 5 times"):
        keel.compare(one, five)


def test_a_drop_of_exactly_the_threshold_is_not_a_regression():
    s = keel.Suite("s")
    s.check(lambda case, result: case.input, name="score")
    before = s.evaluate([keel.Case(1.0, name="a")], lambda x: x)
    after = s.evaluate([keel.Case(0.95, name="a")], lambda x: x)
    assert keel.compare(before, after, threshold=0.05).ok


def scored(**scores):
    suite = keel.Suite("s")
    suite.check(lambda case, result: result.output, name="good")
    return suite.evaluate([keel.Case(k, name=k) for k in scores], scores.get)


@pytest.mark.parametrize("size", [1, 10, 40])
def test_a_new_case_is_named_and_never_fails_the_gate(size):
    steady = {f"c{i}": 1.0 for i in range(size)}
    diff = keel.compare(scored(**steady), scored(**steady, refund=0.0))
    assert diff.ok  # it failed a small suite, through the overall score, and passed a large one in silence
    assert diff.added == diff.to_dict()["added"] == ["refund"]
    assert diff.summary() == "OK: no regressions\nnot in the baseline, so not compared: refund"
    assert "- refund" in diff.to_markdown()


def test_a_new_case_does_not_hide_a_break():
    diff = keel.compare(scored(a=1.0), scored(a=0.0, b=1.0))
    assert diff.regressions == ["a: good broke"]
    assert diff.added == ["b"]


@pytest.mark.parametrize("trials", [1, 10])
def test_a_new_check_is_named_and_never_fails_the_gate(trials):
    def run(**checks):
        suite = keel.Suite("s")
        for name, passes in checks.items():
            suite.check(lambda case, result, passes=passes: passes, name=name)
        return suite.evaluate([keel.Case(i, name=f"c{i}") for i in range(3)], str, trials=trials)

    diff = keel.compare(run(old=True), run(old=True, tone=False))
    assert diff.ok
    assert diff.added == ["check tone"]
    broke = keel.compare(run(old=True), run(old=False, tone=False))
    assert len(broke.regressions) == 3


def test_a_long_list_of_new_cases_is_cut_short():
    diff = keel.compare(scored(a=1.0), scored(a=1.0, **{f"n{i}": 1.0 for i in range(8)}))
    assert diff.summary().endswith("n0, n1, n2, n3, n4 and 3 more")
    assert len(diff.added) == 8


def test_a_baseline_path_can_be_a_path(tmp_path):
    scored(a=1.0).save(tmp_path / "b.json")
    assert keel.compare(tmp_path / "b.json", scored(a=0.0)).regressions == ["a: good broke"]
