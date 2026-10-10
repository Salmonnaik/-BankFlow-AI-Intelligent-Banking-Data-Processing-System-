"""
Unit tests for PaymentsAnomalyDetector (Member 2 component).
Tests cover:
- P-N10: Completed payment without a corresponding Bank-Txn entry
- P-N11: Pending payment older than 30 days (boundary: exactly 30 vs 31 days)
- P-N12: Payment amount significantly higher than historical average
- P-N13: Multiple payments to the same recipient within a short timeframe
- P-N14: Payment to an unverified or first-time beneficiary
- Normal clean records (zero false positives)
- Missing external dependencies (safely skipped, no false positives)
- Empty inputs and missing columns
- Mixed batches
"""

import pytest
import pandas as pd
from datetime import date
from src.anomaly_detection.payments_anomaly_detector import PaymentsAnomalyDetector


@pytest.fixture
def clean_payment_row():
    return {
        "payment_id": "PAY1001",
        "account_number": "ACC-999",
        "payment_date": "2024-03-15",
        "payment_method": "bank transfer",
        "amount": 500.00,
        "currency": "EUR",
        "payment_status": "completed",
        "ifsc_code": "UTIB0001234"
    }


def test_clean_payment_no_anomalies(clean_payment_row):
    """Normal record with all dependencies satisfied should have zero warnings."""
    detector = PaymentsAnomalyDetector(
        reference_date=date(2024, 3, 15),
        bank_txns_lookup={("ACC-999", "2024-03-15", 500.00)},
        historical_averages={"ACC-999": 500.00},
        verified_beneficiaries={"ACC-999": {"UTIB0001234"}}
    )
    result = detector.detect_anomalies([clean_payment_row])
    assert result.total_records == 1
    assert len(result.warnings) == 0


def test_empty_and_missing_inputs():
    """Empty datasets and missing inputs return gracefully with zero errors."""
    detector = PaymentsAnomalyDetector()
    assert detector.detect_anomalies([]).total_records == 0
    assert detector.detect_anomalies(pd.DataFrame()).total_records == 0
    assert detector.detect_anomalies(None).total_records == 0


def test_p_n10_unmatched_completed_payment(clean_payment_row):
    """P-N10 flags completed payments without matching Bank-Txns."""
    detector = PaymentsAnomalyDetector(
        reference_date=date(2024, 3, 15),
        bank_txns_lookup={("ACC-999", "2024-03-15", 999.00)}  # Mismatched amount
    )
    res = detector.detect_anomalies([clean_payment_row])
    assert len(res.warnings) == 1
    assert res.warnings[0].error_code == "P-N10_UNMATCHED_COMPLETED_PAYMENT"


def test_p_n11_pending_stale_boundary(clean_payment_row):
    """P-N11 boundary condition: exactly 30 days is NOT stale; 31 days IS stale."""
    ref = date(2024, 4, 15)  # Reference date
    detector = PaymentsAnomalyDetector(reference_date=ref, pending_stale_days=30)

    # Exactly 30 days old: 2024-03-16 to 2024-04-15 = 30 days -> Not stale
    row_30_days = clean_payment_row.copy()
    row_30_days["payment_status"] = "pending"
    row_30_days["payment_date"] = "2024-03-16"
    res_30 = detector.detect_anomalies([row_30_days])
    assert len(res_30.warnings) == 0

    # Exactly 31 days old: 2024-03-15 to 2024-04-15 = 31 days -> Flagged
    row_31_days = clean_payment_row.copy()
    row_31_days["payment_status"] = "pending"
    row_31_days["payment_date"] = "2024-03-15"
    res_31 = detector.detect_anomalies([row_31_days])
    assert len(res_31.warnings) == 1
    assert res_31.warnings[0].error_code == "P-N11_STALE_PENDING_PAYMENT"


def test_p_n12_amount_spike(clean_payment_row):
    """P-N12 flags payments significantly exceeding historical average."""
    detector = PaymentsAnomalyDetector(
        historical_averages={"ACC-999": 100.00},
        amount_multiplier_threshold=3.0
    )
    # Row amount is 500.00 > 300.00 (3x 100.00) -> Flagged
    res = detector.detect_anomalies([clean_payment_row])
    assert len(res.warnings) == 1
    assert res.warnings[0].error_code == "P-N12_UNUSUAL_AMOUNT_SPIKE"


def test_p_n13_velocity_spike(clean_payment_row):
    """P-N13 flags multiple payments to the same recipient in a short window."""
    detector = PaymentsAnomalyDetector(
        velocity_window_days=1,
        velocity_count_threshold=2
    )
    row1 = clean_payment_row.copy()
    row1["payment_id"] = "PAY-1"
    row1["payment_date"] = "2024-03-15"

    row2 = clean_payment_row.copy()
    row2["payment_id"] = "PAY-2"
    row2["payment_date"] = "2024-03-15"  # Same account and recipient on same day

    res = detector.detect_anomalies([row1, row2])
    n13_warnings = [w for w in res.warnings if w.error_code == "P-N13_PAYMENT_VELOCITY_SPIKE"]
    assert len(n13_warnings) == 2  # Flagged on both occurrences in cluster


def test_p_n14_unverified_beneficiary(clean_payment_row):
    """P-N14 flags payments made to unverified payees."""
    detector = PaymentsAnomalyDetector(
        verified_beneficiaries={"ACC-999": {"HDFC0009999"}}  # UTIB0001234 is not verified
    )
    res = detector.detect_anomalies([clean_payment_row])
    assert len(res.warnings) == 1
    assert res.warnings[0].error_code == "P-N14_UNVERIFIED_BENEFICIARY"


def test_missing_dependencies_safely_skipped(clean_payment_row):
    """When dependencies are None, checks are reported unavailable and no false alarms are raised."""
    detector = PaymentsAnomalyDetector(
        reference_date=date(2024, 3, 15),
        bank_txns_lookup=None,
        historical_averages=None,
        verified_beneficiaries=None
    )
    res = detector.detect_anomalies([clean_payment_row])
    assert len(res.warnings) == 0
    assert len(detector.unavailable_checks) == 3


def test_mixed_batch(clean_payment_row):
    """Mixed batch with a normal row and an anomalous row."""
    detector = PaymentsAnomalyDetector(
        reference_date=date(2024, 4, 20),
        pending_stale_days=30
    )
    normal_row = clean_payment_row.copy()
    normal_row["payment_id"] = "NORM"
    normal_row["payment_status"] = "completed"

    stale_row = clean_payment_row.copy()
    stale_row["payment_id"] = "STALE"
    stale_row["payment_status"] = "pending"
    stale_row["payment_date"] = "2024-03-01"  # > 30 days pending

    res = detector.detect_anomalies([normal_row, stale_row])
    assert res.total_records == 2
    assert len(res.warnings) == 1
    assert res.warnings[0].row_index == 1