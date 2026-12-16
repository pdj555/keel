import importlib.util
from pathlib import Path

import keel

spec = importlib.util.spec_from_file_location(
    "keyed_evidence",
    Path(__file__).resolve().parents[1] / "examples/keyed_evidence.py",
)
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def test_swapped_rows_pass_the_old_check_but_fail_keel():
    old_pass, gate = demo.replay()
    assert old_pass and not gate.ok


def test_distinguishes_valid_rows_from_wrong_bindings():
    good = [{"id": "a", "date": "2030-01-01"}, {"id": "b", "date": "2030-02-01"}]
    expected = {"a": {"date": "2030-01-01"}, "b": {"date": "2030-02-01"}}

    def check(rows):
        return keel.keyed_rows(rows, expected)[0]

    assert check(good[::-1])
    assert not check(good[:1])
    assert not check([good[0], good[0]])
    assert not check([good[0], {"id": "c", "date": good[1]["date"]}])


def test_same_pattern_works_on_numeric_reconciliation_rows():
    good = [{"id": "rent", "amount": 100}, {"id": "utilities", "amount": 50}]

    def check(rows):
        return keel.keyed_rows(rows, {"rent": {"amount": 100}, "utilities": {"amount": 50}})[0]

    assert check(good)
    assert not check([{"id": "rent", "amount": 50}, {"id": "utilities", "amount": 100}])
