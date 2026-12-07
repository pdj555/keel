import keel
from keel.judge import parse_score


def test_parse_score_scales():
    assert parse_score("0.8") == 0.8
    assert parse_score("Score: 0.42 out of 1") == 0.42
    assert parse_score("7/10") == 0.7          # 0..10 scale
    assert parse_score("85") == 0.85           # 0..100 scale
    assert parse_score("no number here") == 0.0
    assert parse_score("1.0") == 1.0
    assert parse_score("3.5") == 0.35          # treated as 0..10


def test_llm_judge_passes_and_fails_with_fake_model():
    # Deterministic fake grader keyed on a token only the good answer contains.
    # expected is left None so the reference does not leak into the prompt.
    def model(prompt):
        return "0.9" if "passphrase" in prompt.lower() else "0.2"

    judge = keel.llm_judge(model, rubric="answers the question", passing=0.7)
    suite = keel.Suite("j")
    suite.check(judge, name="quality")

    good = suite.evaluate([keel.Case("help")], lambda q: "rotate your passphrase")
    bad = suite.evaluate([keel.Case("help")], lambda q: "i dunno")

    assert good.pass_rate == 1.0
    assert bad.pass_rate == 0.0


def test_llm_judge_handles_model_errors_gracefully():
    def model(prompt):
        raise RuntimeError("api down")

    judge = keel.llm_judge(model, rubric="x")
    suite = keel.Suite("j")
    suite.check(judge, name="quality")
    report = suite.evaluate([keel.Case("q")], lambda q: "out")
    assert report.pass_rate == 0.0
    assert "error" in report.failures()[0][2]
