from decimal import Decimal

from app.services.ml import TxRow, detect_anomalies, predict_duration
from app.services.validation import map_columns, mask_account, validate_row

GOOD = {"transaction_id": "T1", "account_number": "1234567890", "amount": "10.50", "currency": "USD",
        "transaction_timestamp": "2026-09-01T10:00:00+00:00", "transaction_type": "credit"}


def row(**over):
    return validate_row({**GOOD, **over}, 1, set())


def test_valid_row():
    r = row()
    assert r.valid and r.amount == Decimal("10.50")


def test_amount_is_decimal_not_float():
    assert row(amount="0.1").amount == Decimal("0.1")


def test_currency_case_suggestion():
    r = row(currency="usd")
    assert not r.valid
    s = r.issues[0].suggestion
    assert s.value == "USD" and s.method == "format_normalization"


def test_currency_symbol_reference_lookup():
    assert row(currency="$").issues[0].suggestion.method == "reference_lookup"


def test_type_fuzzy_match():
    s = row(transaction_type="debbit").issues[0].suggestion
    assert s.value == "debit" and s.method == "fuzzy_match" and s.confidence < 0.9


def test_amount_with_separator_and_garbage():
    assert row(amount="1,250.75").issues[0].suggestion.value == "1250.75"
    r = row(amount="abc")
    assert r.issues[0].code == "INVALID_AMOUNT" and r.issues[0].suggestion is None


def test_negative_and_zero_amount_rejected():
    assert row(amount="-5").issues[0].code == "AMOUNT_NOT_POSITIVE"
    assert row(amount="0").issues[0].code == "AMOUNT_NOT_POSITIVE"


def test_nan_amount_rejected():
    assert not row(amount="NaN").valid and not row(amount="Infinity").valid


def test_timestamp_normalised():
    s = row(transaction_timestamp="15/09/2026 10:30:00").issues[0].suggestion
    assert s.value.startswith("2026-09-15T10:30:00")


def test_future_timestamp():
    assert row(transaction_timestamp="2999-01-01T00:00:00+00:00").issues[0].code == "FUTURE_TIMESTAMP"


def test_duplicate_id():
    r = validate_row(GOOD, 2, {"T1"})
    assert r.issues[0].code == "DUPLICATE_TRANSACTION_ID"


def test_missing_fields():
    r = validate_row({}, 1, set())
    assert {i.field for i in r.issues} == set(GOOD)


def test_mask_account():
    assert mask_account("1234567890") == "XXXXXX7890"


def test_column_aliases():
    m, missing = map_columns(["Txn ID", "Account No", "AMT", "CCY", "Date", "Type"])
    assert not missing and m["transaction_id"] == "Txn ID"
    _, missing = map_columns(["id", "foo"])
    assert "amount" in missing


def _txs(amounts):
    from datetime import datetime, timezone
    return [TxRow(i, f"T{i}", f"{1000000 + i % 20}", Decimal(str(a)), datetime(2026, 9, 1, 10, i % 50, tzinfo=timezone.utc), "credit")
            for i, a in enumerate(amounts)]


def test_anomaly_isolation_forest_flags_outlier():
    amounts = [100 + (i % 7) * 5 for i in range(80)] + [5_000_000]
    results, method = detect_anomalies(_txs(amounts))
    assert method == "isolation_forest"
    assert any(a.row_number == 80 and a.anomaly_type == "unusual_amount" for a in results)


def test_anomaly_small_file_uses_zscore():
    results, method = detect_anomalies(_txs([100, 102, 98, 101, 99, 103, 100, 9_000_000]))
    assert method == "robust_zscore" and any(a.row_number == 7 for a in results)


def test_too_few_rows_no_detection():
    assert detect_anomalies(_txs([1, 2, 3])) == ([], "none")


def test_duration_fallback_is_flagged():
    est = predict_duration(1024, "csv", [])
    assert est.is_fallback and est.version == "heuristic-v1"


def test_duration_trained_model():
    hist = [(i * 1_000_000, "csv", 1 + i * 2.0) for i in range(1, 15)]
    est = predict_duration(5_000_000, "csv", hist)
    assert not est.is_fallback and abs(est.seconds - 11.0) < 0.5
