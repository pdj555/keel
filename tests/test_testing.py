import pytest

import keel


@pytest.fixture(autouse=True)
def on_a_laptop(monkeypatch):
    monkeypatch.delenv("CI", raising=False)


def make():
    suite = keel.Suite("support")

    @suite.check
    def on_topic(case, result):
        return keel.contains(result.text, case.expected)

    cases = [keel.Case("reset", expected="reset")]
    return suite, cases


def good(q):
    return "click reset"


def bad(q):
    return "no idea"


def test_first_run_bootstraps_baseline_and_passes(tmp_path):
    suite, cases = make()
    base = tmp_path / "b.json"
    # no baseline yet -> should create it and not raise
    keel.assert_no_regression(suite, cases, good, str(base))
    assert base.exists()


def test_regression_raises(tmp_path):
    suite, cases = make()
    base = tmp_path / "b.json"
    keel.assert_no_regression(suite, cases, good, str(base))  # bootstrap on good
    try:
        keel.assert_no_regression(suite, cases, bad, str(base))
    except AssertionError as e:
        assert "regression" in str(e).lower()
        return
    raise AssertionError("expected a regression AssertionError")


def test_no_regression_passes_when_stable(tmp_path):
    suite, cases = make()
    base = tmp_path / "b.json"
    keel.assert_no_regression(suite, cases, good, str(base))
    # same agent again -> stable -> no raise
    keel.assert_no_regression(suite, cases, good, str(base))


def test_update_flag_rewrites_baseline(tmp_path):
    suite, cases = make()
    cases.append(keel.Case("idea", expected="i"))  # both agents get this one right
    base = tmp_path / "b.json"
    keel.assert_no_regression(suite, cases, good, str(base))
    # bad becomes the new accepted baseline when update=True (no raise)
    keel.assert_no_regression(suite, cases, bad, str(base), update=True)
    # now bad is the baseline, so bad no longer regresses
    keel.assert_no_regression(suite, cases, bad, str(base))


def test_gate_rejects_a_case_regression_hidden_by_a_recovery(tmp_path):
    suite, _ = make()
    cases = [
        keel.Case("reset", name="reset", expected="reset"),
        keel.Case("cancel", name="cancel", expected="cancel"),
    ]
    baseline = tmp_path / "baseline.json"
    keel.assert_no_regression(suite, cases, lambda q: "reset", str(baseline))
    original_baseline = baseline.read_text()

    with pytest.raises(AssertionError, match="reset"):
        keel.assert_no_regression(suite, cases, lambda q: "cancel", str(baseline))

    assert baseline.read_text() == original_baseline


def _gate(agent, baseline, *more, **options):
    suite = keel.Suite("s")
    suite.check(lambda case, result: keel.contains(result.text, "ok"), name="ok")
    cases = [keel.Case(name, name=name) for name in ("a", *more)]
    return keel.assert_no_regression(suite, cases, agent, baseline, **options)


def test_a_missing_baseline_fails_in_ci_before_the_agent_is_called(tmp_path, monkeypatch):
    monkeypatch.setenv("CI", "true")
    with pytest.raises(AssertionError, match="nothing was compared"):
        _gate(lambda q: pytest.fail("called"), tmp_path / "b.json")
    assert not (tmp_path / "b.json").exists()
    _gate(lambda q: "ok", tmp_path / "b.json", update=True)
    _gate(lambda q: "ok", tmp_path / "b.json")


def test_the_baseline_can_be_a_path(tmp_path):
    _gate(lambda q: "ok", tmp_path / "new" / "b.json")
    _gate(lambda q: "ok", tmp_path / "new" / "b.json")
    with pytest.raises(AssertionError, match="ok broke"):
        _gate(lambda q: "no", tmp_path / "new" / "b.json")


def test_a_new_case_is_a_warning(tmp_path):
    _gate(lambda q: "ok", tmp_path / "b.json")
    with pytest.warns(UserWarning, match="not in the baseline, so not compared: refund"):
        _gate(lambda q: "ok", tmp_path / "b.json", "refund")


def test_too_few_trials_stop_before_the_agent_is_called(tmp_path):
    with pytest.raises(ValueError, match="too few"):
        _gate(lambda q: pytest.fail("called"), tmp_path / "b.json", trials=2)


def test_a_run_in_which_nothing_works_is_not_saved(tmp_path):
    with pytest.raises(AssertionError, match="no case works"):
        _gate(lambda q: 1 / 0, tmp_path / "b.json")
    assert not (tmp_path / "b.json").exists()
