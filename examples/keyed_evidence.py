"""Offline Keel example: preserve key-to-value bindings in extracted tables."""
from collections.abc import Mapping

import keel


def check_keyed_rows(rows, expected, *, key, value):
    """Reject duplicate IDs, missing or unknown IDs, and values on wrong rows."""
    if not isinstance(rows, list):
        return False, "expected a list of rows"
    seen = set()
    for row in rows:
        if not isinstance(row, Mapping) or key not in row or value not in row:
            return False, "row missing key or value"
        identity = row[key]
        if not isinstance(identity, str) or not identity:
            return False, "invalid row key"
        if identity in seen:
            return False, f"duplicate key: {identity}"
        seen.add(identity)
        if identity not in expected:
            return False, f"unexpected key: {identity}"
        if type(row[value]) is not type(expected[identity]) or row[value] != expected[identity]:
            return False, f"value differs for {identity}"
    missing = set(expected) - seen
    if missing:
        return False, "missing keys: " + ", ".join(sorted(missing))
    return True, "every key has the expected value"


def replay():
    suite = keel.Suite("receipt-evidence")
    @suite.check
    def evidence_matches(case, result):
        return check_keyed_rows(result.output, case.expected, key="id", value="as_of")

    good = [
        {"id": "alpha", "as_of": "2030-05-30"},
        {"id": "beta", "as_of": "2030-06-30"},
    ]
    expected = {row["id"]: row["as_of"] for row in good}
    wrong = [
        {"id": "alpha", "as_of": "2030-06-30"},
        {"id": "beta", "as_of": "2030-05-30"},
    ]
    cases = [keel.Case("Extract the two synthetic receipts", name="receipt-values", expected=expected)]
    before = suite.evaluate(cases, lambda _: good)
    after = suite.evaluate(cases, lambda _: wrong)
    old_check_passed = sorted(row["as_of"] for row in wrong) == sorted(expected.values())
    return old_check_passed, keel.compare(before, after)


if __name__ == "__main__":
    aggregate_pass, gate = replay()
    print(f"Unkeyed comparison passed: {aggregate_pass}; Keel gate passed: {gate.ok}")
    print(gate.summary())
    raise SystemExit(0 if aggregate_pass and not gate.ok else 1)
