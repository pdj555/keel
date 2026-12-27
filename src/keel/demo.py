"""The 30-second demo: an unchanged average hides a new agent failure.

    keel demo           # exits 1: the gate caught the regression
    keel demo --json    # the same evidence as JSON

Two cases, one check, two versions of an agent. Both versions pass one case of
two, so the pass rate stays at 50%. A dashboard of averages calls that a wash.
keel compares every case against the baseline and fails the gate, because
`password-reset` broke. No model, network access, API key or dependency.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from .baseline import compare
from .checks import contains
from .core import Case
from .suite import Suite


def evidence() -> dict[str, Any]:
    """Run the demo and return what a reviewer needs to check the claim."""
    suite = Suite("support-agent")

    @suite.check
    def on_topic(case, result):
        return contains(result.text, case.expected)

    cases = [
        Case("reset", name="password-reset", expected="reset password"),
        Case("cancel", name="cancel-plan", expected="cancel plan"),
    ]
    before = suite.evaluate(cases, lambda query: "Open settings to reset password.")
    after = suite.evaluate(cases, lambda query: "Open billing to cancel plan.")
    diff = compare(before, after)
    return {
        "summary": diff.summary(),
        "baseline": before.to_dict(),
        "current": after.to_dict(),
        "gate_ok": diff.ok,
        "regressions": diff.regressions,
        "improvements": diff.improvements,
    }


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="print reproducible evidence as JSON")


def run(args: argparse.Namespace) -> int:
    facts = evidence()
    if args.json:
        print(json.dumps(facts, indent=2))
    else:
        before, after = facts["baseline"], facts["current"]
        print("Two versions of a scripted agent, run on the same two cases.\n")
        print(f"  {'':16}before  after")
        for was, now in zip(before["cases"], after["cases"], strict=True):
            words = ["passes" if case["passed"] else "fails" for case in (was, now)]
            print(f"  {was['label']:16}{words[0]:8}{words[1]}")
        print(f"  {'pass rate':16}{before['pass_rate']:<8.0%}{after['pass_rate']:.0%}")
        print("\nThe average did not move. keel compares each case:\n")
        print(facts["summary"])
        print("next: try it on your agent with `keel init`")
    return 0 if facts["gate_ok"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="keel demo", description="See the gate catch a hidden regression.")
    add_arguments(parser)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
