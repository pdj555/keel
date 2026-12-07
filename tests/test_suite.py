import keel


def make_suite():
    suite = keel.Suite("t")

    @suite.check
    def echoes(case, result):
        return keel.contains(result.text, case.expected)

    @suite.check(name="weighted", weight=2)
    def long_enough(case, result):
        return len(result.text) >= 3

    return suite


def test_evaluate_plain_output_agent():
    suite = make_suite()
    cases = [keel.Case("x", expected="hello")]
    report = suite.evaluate(cases, lambda q: "hello world")
    assert report.n == 1
    assert report.pass_rate == 1.0
    assert report.cases[0].passed


def test_recorder_agent_tool_errors_are_visible():
    suite = keel.Suite("t")

    @suite.check(name="clean")
    def clean(case, result):
        return result.tool_errors == 0

    def agent(q, rec):
        rec.tool("db", ok=False)
        return "ok"

    report = suite.evaluate([keel.Case("q")], agent)
    assert report.pass_rate == 0.0
    assert report.cases[0].result.tool_errors == 1


def test_crashing_agent_does_not_crash_harness():
    suite = make_suite()

    def boom(q):
        raise RuntimeError("kaboom")

    report = suite.evaluate([keel.Case("q", expected="hello")], boom)
    assert report.crashes == 1
    assert report.cases[0].result.crashed
    assert report.pass_rate == 0.0


def test_weighted_score_is_not_a_flat_average():
    suite = keel.Suite("t")

    @suite.check(name="cheap", weight=1)
    def cheap(case, result):
        return False  # fails

    @suite.check(name="heavy", weight=3)
    def heavy(case, result):
        return True  # passes, weighted 3x

    report = suite.evaluate([keel.Case("q")], lambda q: "out")
    # weighted score = (0*1 + 1*3) / 4 = 0.75
    assert abs(report.cases[0].score - 0.75) < 1e-9


def test_empty_suite_raises():
    suite = keel.Suite("empty")
    try:
        suite.evaluate([keel.Case("q")], lambda q: "x")
    except ValueError:
        return
    raise AssertionError("expected ValueError for a suite with no checks")
