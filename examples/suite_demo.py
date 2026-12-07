"""A runnable suite for the CLI and the GitHub Action.

    keel run examples/suite_demo.py --markdown
    keel run examples/suite_demo.py --baseline /tmp/base.json

Defines the three names the CLI looks for: suite, cases, agent.
"""

import keel

KB = {
    "reset my password": "Go to Settings > Security and click Reset Password.",
    "cancel my plan": "Open Billing and choose Cancel Plan.",
    "change my email": "Settings > Account > Email lets you change and re-verify it.",
}


def agent(query, rec):
    rec.llm(tokens=120, ms=400)
    rec.tool("kb_lookup", ok=True, ms=30)
    return KB.get(query.lower().strip(), "Let me check that for you.")


suite = keel.Suite("support-agent")


@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)


@suite.check(name="no_tool_errors")
def clean(case, result):
    return result.tool_errors == 0


@suite.check(name="not_a_punt", weight=2)
def specific(case, result):
    return keel.not_contains(result.text, ["let me check", "i'm not sure"])


cases = [
    keel.Case("reset my password", expected="reset password"),
    keel.Case("cancel my plan", expected="cancel plan"),
    keel.Case("change my email", expected="email"),
]
