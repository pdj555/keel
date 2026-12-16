from keel import keyed_rows


def test_keyed_rows_checks_selected_fields_and_ignores_order_and_extra_fields():
    expected = {"a": {"amount": 5, "unit": "USD"}, "b": {"amount": 10, "unit": "USD"}}
    rows = [{"id": "b", "amount": 10, "unit": "USD", "note": "ok"}, {"id": "a", "amount": 5, "unit": "USD"}]
    assert keyed_rows(rows, expected, key="id")[0]
    for bad in [
        [rows[0], rows[0]],
        [rows[1]],
        [*rows, {"id": "c", "amount": 5, "unit": "USD"}],
        [{**rows[0], "amount": 5}, {**rows[1], "amount": 10}],
        [{**rows[0], "unit": "EUR"}, rows[1]],
        [{**rows[0], "amount": 10.0}, rows[1]],
        [{"id": "b", "amount": 10}, rows[1]],
        {"id": "a"},
        [None],
    ]:
        assert not keyed_rows(bad, expected, key="id")[0]


def test_rejects_same_number_at_the_wrong_evidence_vintage():
    expected = {"prior": {"amount": 95061955, "source": "2026-11-27"}}
    stale_value = [{"id": "prior", "amount": 95488113, "source": "2026-11-27"}]
    stale_source = [{"id": "prior", "amount": 95061955, "source": "2025-11-28"}]
    assert not keyed_rows(stale_value, expected, key="id")[0]
    assert not keyed_rows(stale_source, expected, key="id")[0]
    assert keyed_rows([{"id": "prior", **expected["prior"]}], expected, key="id")[0]
