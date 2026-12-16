"""keel: a reliability harness for LLM agents.

Catch breaks, drift, and regressions before they reach production.

Quick start:

    import keel

    suite = keel.Suite("support-agent")

    @suite.check
    def answers(case, result):
        return keel.contains(result.text, case.expected)

    @suite.check(name="no_tool_errors")
    def clean(case, result):
        return result.tool_errors == 0

    cases = [keel.Case("reset my password", expected="reset")]
    report = suite.evaluate(cases, my_agent)
    print(report.summary())

    # lock in today's behavior, then gate future changes on it
    report.save("baseline.json")
    diff = keel.compare("baseline.json", suite.evaluate(cases, my_agent))
    assert diff.ok, diff.summary()
"""

from . import providers
from .baseline import Diff, compare
from .checks import contains, is_json, keyed_rows, not_contains, regex, similarity, within
from .core import Case, CheckOutcome, Recorder, Result, Step
from .judge import llm_judge, parse_score
from .report import CaseReport, Report
from .suite import Suite
from .testing import assert_no_regression

__version__ = "0.3.0"

__all__ = [
    "Suite",
    "Case",
    "Result",
    "Step",
    "Recorder",
    "CheckOutcome",
    "Report",
    "CaseReport",
    "Diff",
    "compare",
    "contains",
    "not_contains",
    "regex",
    "is_json",
    "keyed_rows",
    "within",
    "similarity",
    "llm_judge",
    "providers",
    "parse_score",
    "assert_no_regression",
    "__version__",
]
