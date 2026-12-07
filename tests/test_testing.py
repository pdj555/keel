import pytest

import keel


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
