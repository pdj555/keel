"""Synthetic work sample: an unchanged average hides a new agent failure.

Run with Python 3.10+. Exit 1 is expected: the regression gate blocks the change.
No model, network access, API key, or third-party dependency is needed.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import keel


def evidence() -> dict[str, Any]:
    suite = keel.Suite("support-agent")

    @suite.check
    def on_topic(case, result):
        return keel.contains(result.text, case.expected)

    cases = [
        keel.Case("reset", name="password-reset", expected="reset password"),
        keel.Case("cancel", name="cancel-plan", expected="cancel plan"),
    ]
    before = suite.evaluate(cases, lambda query: "Open settings to reset password.")
    after = suite.evaluate(cases, lambda query: "Open billing to cancel plan.")
    diff = keel.compare(before, after)
    return {
        "baseline": before.to_dict(),
        "current": after.to_dict(),
        "gate_ok": diff.ok,
        "regressions": diff.regressions,
        "improvements": diff.improvements,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print reproducible evidence as JSON")
    args = parser.parse_args()
    facts = evidence()
    if args.json:
        print(json.dumps(facts, indent=2))
    else:
        print(f"Baseline pass rate: {facts['baseline']['pass_rate']:.0%}")
        print(f"Current pass rate:  {facts['current']['pass_rate']:.0%}")
        print("Regression gate: " + ("PASS" if facts["gate_ok"] else "FAIL"))
        for regression in facts["regressions"]:
            print(f"- {regression}")
    return 0 if facts["gate_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
