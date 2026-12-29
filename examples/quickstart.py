"""keel quickstart: catch an agent regression before your users do.

Run it:  python examples/quickstart.py

No API keys. The "agent" here is a fake so the demo is deterministic, but the
agent signature (input -> output, with a Recorder for tool calls) is exactly what
you would use wrapping a real LangChain / LangGraph / OpenAI agent.
"""

import keel

# ---- a stand-in "support agent" -----------------------------------------
# v1 is good. v2 is the kind of "small change" that quietly breaks things:
# it drops the knowledge-base lookup, so answers get vaguer and a tool errors out.

KB = {
    "reset my password": "Go to Settings > Security and click Reset Password.",
    "cancel my plan": "Open Billing and choose Cancel Plan. You keep access until period end.",
    "change my email": "Settings > Account > Email lets you change and re-verify it.",
}


def agent_v1(query, rec):
    rec.llm(tokens=120, ms=400)
    rec.tool("kb_lookup", ok=True, ms=30)
    answer = KB.get(query.lower().strip(), "Let me check that for you.")
    return answer


def agent_v2(query, rec):
    rec.llm(tokens=120, ms=400)
    rec.tool("kb_lookup", ok=False, detail="lookup skipped after refactor", ms=5)
    # regression: ignores the KB, returns a generic answer
    return "You can probably find that in your account settings."


# ---- the eval suite ------------------------------------------------------
suite = keel.Suite("support-agent")


@suite.check
def on_topic(case, result):
    return keel.contains(result.text, case.expected)


@suite.check(name="no_tool_errors")
def clean_tools(case, result):
    return result.tool_errors == 0


@suite.check(name="not_a_punt", weight=2)
def specific(case, result):
    # punting phrases mean the agent dodged instead of answering
    return keel.not_contains(result.text, ["probably", "let me check", "i'm not sure"])


cases = [
    keel.Case("reset my password", expected="reset password"),
    keel.Case("cancel my plan", expected="cancel plan"),
    keel.Case("change my email", expected="email"),
]


def main():
    # 1. Evaluate the good version and lock it in as the baseline.
    base = suite.evaluate(cases, agent_v1)
    print(base.summary())
    base.save("baseline.json")

    print("\n--- make a 'small' refactor (agent_v2) and re-check ---\n")

    # 2. Evaluate the changed version and diff it against the baseline.
    after = suite.evaluate(cases, agent_v2)
    print(after.summary())

    diff = keel.compare("baseline.json", after)
    print("\n" + diff.to_markdown())

    # 3. This is your CI gate. A real regression fails the build.
    if not diff.ok:
        print("\nCI would FAIL here. The refactor regressed the agent.")


if __name__ == "__main__":
    main()
