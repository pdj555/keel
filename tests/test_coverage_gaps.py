"""Coverage gaps: check-result normalization branches in keel/suite.py that no
other test exercises (a check returning a CheckOutcome or a (passed, detail)
tuple, and an invalid return type), the agent-returns-its-own-Result fill-ins,
an agent whose signature cannot be inspected, and the `python -m keel` entry
point. All offline, stdlib agents only.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import keel
from keel import Case, CheckOutcome, Result, Suite

ROOT = Path(__file__).resolve().parent.parent


def _suite_with(check, **kwargs):
    suite = Suite("gap")

    @suite.check(**kwargs)
    def only(case, result):
        return check(case, result)

    return suite


def test_check_returning_check_outcome_is_used_and_reweighted():
    suite = _suite_with(
        lambda case, result: CheckOutcome("inner", True, 0.25, weight=99.0, detail="graded"),
        name="outer", weight=3.0)
    report = suite.evaluate([Case("q")], lambda q: "answer")
    outcome = report.cases[0].outcomes[0]
    assert outcome.passed is True
    assert outcome.score == 0.25
    assert outcome.weight == 3.0  # the suite's weight replaces the outcome's own
    assert outcome.detail == "graded"


def test_check_returning_tuple_carries_detail():
    suite = _suite_with(lambda case, result: (False, "too vague"))
    report = suite.evaluate([Case("q")], lambda q: "answer")
    outcome = report.cases[0].outcomes[0]
    assert outcome.passed is False
    assert outcome.score == 0.0
    assert outcome.detail == "too vague"


def test_check_returning_garbage_type_raises_type_error():
    suite = _suite_with(lambda case, result: "yes")
    with pytest.raises(TypeError, match="return a bool"):
        suite.evaluate([Case("q")], lambda q: "answer")


def test_agent_returning_own_result_inherits_recorder_trace():
    def agent(query, rec):
        rec.llm(tokens=42)
        rec.tool("lookup", ok=True)
        return Result(output="final")

    suite = _suite_with(lambda case, result: result.text == "final")
    report = suite.evaluate([Case("q")], agent)
    result = report.cases[0].result
    assert result.output == "final"
    assert result.tokens == 42
    assert [s.kind for s in result.steps] == ["llm", "tool"]
    assert result.latency_ms >= 0.0
    assert report.cases[0].outcomes[0].passed is True


def test_agent_returning_result_keeps_its_own_trace():
    own = Result(output="x", latency_ms=123.0, tokens=7)

    def agent(query, rec):
        rec.llm(tokens=999)
        return own

    suite = _suite_with(lambda case, result: True)
    result = suite.evaluate([Case("q")], agent).cases[0].result
    assert result.latency_ms == 123.0
    assert result.tokens == 7


class _Uninspectable:
    @property
    def __signature__(self):
        raise ValueError("no signature")

    def __call__(self, query):
        return "plain"


def test_uninspectable_agent_is_called_with_input_only():
    suite = _suite_with(lambda case, result: result.text == "plain")
    report = suite.evaluate([Case("q")], _Uninspectable())
    assert report.cases[0].outcomes[0].passed is True
    assert report.cases[0].result.error is None


def test_python_m_keel_entry_point_prints_help_and_exits_2():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "keel"], capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 2
    assert "keel" in proc.stdout.lower()
