"""Offline Keel example: preserve key-to-value bindings in extracted tables."""

import keel


def replay():
    suite = keel.Suite("receipt-evidence")

    @suite.check
    def evidence_matches(case, result):
        return keel.keyed_rows(result.output, case.expected)

    good = [
        {"id": "alpha", "as_of": "2030-05-30"},
        {"id": "beta", "as_of": "2030-06-30"},
    ]
    expected = {row["id"]: {"as_of": row["as_of"]} for row in good}
    wrong = [
        {"id": "alpha", "as_of": "2030-06-30"},
        {"id": "beta", "as_of": "2030-05-30"},
    ]
    cases = [keel.Case("Extract the two synthetic receipts", name="receipt-values", expected=expected)]
    before = suite.evaluate(cases, lambda _: good)
    after = suite.evaluate(cases, lambda _: wrong)
    dates = sorted(row["as_of"] for row in expected.values())
    old_check_passed = sorted(row["as_of"] for row in wrong) == dates
    return old_check_passed, keel.compare(before, after)


if __name__ == "__main__":
    aggregate_pass, gate = replay()
    print(f"Unkeyed comparison passed: {aggregate_pass}; Keel gate passed: {gate.ok}")
    print(gate.summary())
    raise SystemExit(0 if aggregate_pass and not gate.ok else 1)
