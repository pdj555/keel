import keel
from keel.core import Recorder, Result, Step


def test_result_trace_properties():
    r = Result(
        output="hi",
        steps=[
            Step("tool", "a", ok=True),
            Step("tool", "b", ok=False),
            Step("llm", "gpt", ok=True),
        ],
    )
    assert r.tool_calls == 2
    assert r.tool_errors == 1
    assert not r.crashed
    assert r.text == "hi"


def test_result_text_coerces_non_strings():
    assert Result(output={"a": 1}).text == "{'a': 1}"


def test_recorder_accumulates_steps_and_tokens():
    rec = Recorder()
    rec.llm(tokens=100)
    rec.tool("search", ok=True)
    rec.note("cache hit")
    assert rec.tokens == 100
    assert len(rec.steps) == 3


def test_checkoutcome_score_defaults_from_pass():
    assert keel.CheckOutcome("x", passed=True).score == 1.0
    assert keel.CheckOutcome("x", passed=False).score == 0.0
    # explicit partial score is preserved and clamped
    assert keel.CheckOutcome("x", passed=True, score=0.4).score == 0.4
    assert keel.CheckOutcome("x", passed=True, score=9).score == 1.0
    # an explicit zero is a zero, even on a pass (a lenient threshold, say)
    assert keel.CheckOutcome("x", passed=True, score=0.0).score == 0.0
