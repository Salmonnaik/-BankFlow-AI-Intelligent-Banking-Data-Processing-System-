"""
Unit tests for RatesAnomalyDetector (Member 2 component).
Tests cover:
- R-N8: Sell rate greater than buy rate (order independence tested both buy-first and sell-first)
- R-N9: Stale rate older than 7 days (boundary: exactly 7 vs 8 days)
- R-N10: Exchange rate deviation > 5% from previous day (boundary: exactly 5% vs 5.1%)
- R-N11: Missing rate for commonly traded currency pairs
- R-N12: Buy-sell spread > 2 standard deviations from the norm
- Normal clean records (zero false positives)
- Missing external dependencies (safely skipped, no false positives)
- Empty inputs and missing columns
- Mixed batches
"""

import pytest
import pandas as pd
from datetime import date
from src.anomaly_detection.rates_anomaly_detector import RatesAnomalyDetector


@pytest.fixture
def clean_rate_row():
    return {
        "rate_id": "RATE-001",
        "currency_pair": "USD/EUR",
        "rate_date": "2024-03-15",
        "exchange_rate": 1.0850,
        "rate_type": "buy"
    }


def test_clean_rate_no_anomalies(clean_rate_row):
    """Normal record with all dependencies satisfied has zero warnings."""
    detector = RatesAnomalyDetector(
        reference_date=date(2024, 3, 15),
        previous_day_rates={("USD/EUR", "buy"): 1.0850},
        commonly_traded_pairs={"USD/EUR"}
    )
    result = detector.detect_anomalies([clean_rate_row])
    assert result.total_records == 1
    assert len(result.warnings) == 0


def test_empty_and_missing_inputs():
    """Empty datasets and missing inputs return gracefully."""
    detector = RatesAnomalyDetector()
    assert detector.detect_anomalies([]).total_records == 0
    assert detector.detect_anomalies(pd.DataFrame()).total_records == 0
    assert detector.detect_anomalies(None).total_records == 0


def test_r_n8_inverted_spread_order_independence(clean_rate_row):
    """R-N8 flags inverted spreads (sell > buy) regardless of row order."""
    detector = RatesAnomalyDetector(reference_date=date(2024, 3, 15))

    # Buy row first, then sell row
    buy_row = clean_rate_row.copy()
    buy_row["rate_id"] = "B1"
    buy_row["exchange_rate"] = 80.0
    buy_row["rate_type"] = "buy"

    sell_row = clean_rate_row.copy()
    sell_row["rate_id"] = "S1"
    sell_row["exchange_rate"] = 85.0  # sell (85) > buy (80)
    sell_row["rate_type"] = "sell"

    res_buy_first = detector.detect_anomalies([buy_row, sell_row])
    n8_warns1 = [w for w in res_buy_first.warnings if w.error_code == "R-N8_INVERTED_SPREAD"]
    assert len(n8_warns1) == 2

    # Sell row first, then buy row
    res_sell_first = detector.detect_anomalies([sell_row, buy_row])
    n8_warns2 = [w for w in res_sell_first.warnings if w.error_code == "R-N8_INVERTED_SPREAD"]
    assert len(n8_warns2) == 2


def test_r_n9_stale_rate_boundary(clean_rate_row):
    """R-N9 boundary: exactly 7 days is NOT stale; 8 days IS stale."""
    ref = date(2024, 3, 23)
    detector = RatesAnomalyDetector(reference_date=ref, stale_days_threshold=7)

    # Exactly 7 days: 2024-03-16 to 2024-03-23 = 7 days -> Not stale
    row_7_days = clean_rate_row.copy()
    row_7_days["rate_date"] = "2024-03-16"
    assert len(detector.detect_anomalies([row_7_days]).warnings) == 0

    # Exactly 8 days: 2024-03-15 to 2024-03-23 = 8 days -> Stale
    row_8_days = clean_rate_row.copy()
    row_8_days["rate_date"] = "2024-03-15"
    res_8 = detector.detect_anomalies([row_8_days])
    assert len(res_8.warnings) == 1
    assert res_8.warnings[0].error_code == "R-N9_STALE_RATE"


def test_r_n10_exchange_rate_spike_boundary(clean_rate_row):
    """R-N10 boundary: exactly 5% change is NOT a spike; > 5% IS a spike."""
    prev_rate = 100.0
    detector = RatesAnomalyDetector(
        reference_date=date(2024, 3, 15),
        previous_day_rates={("USD/EUR", "buy"): prev_rate},
        spike_deviation_threshold=0.05
    )

    # Exactly 5% change: 105.0 -> Not a spike (<= 0.05)
    row_5pct = clean_rate_row.copy()
    row_5pct["exchange_rate"] = 105.0
    assert len(detector.detect_anomalies([row_5pct]).warnings) == 0

    # Greater than 5%: 105.1 -> Spike anomaly (> 0.05)
    row_spike = clean_rate_row.copy()
    row_spike["exchange_rate"] = 105.1
    res_spike = detector.detect_anomalies([row_spike])
    assert len(res_spike.warnings) == 1
    assert res_spike.warnings[0].error_code == "R-N10_EXCHANGE_RATE_SPIKE"


def test_r_n11_missing_commonly_traded_pair(clean_rate_row):
    """R-N11 flags missing commonly traded currency pairs."""
    detector = RatesAnomalyDetector(
        reference_date=date(2024, 3, 15),
        commonly_traded_pairs={"USD/EUR", "USD/INR", "GBP/USD"}
    )
    # Batch only contains USD/EUR; USD/INR and GBP/USD are missing
    res = detector.detect_anomalies([clean_rate_row])
    n11_warns = [w for w in res.warnings if w.error_code == "R-N11_MISSING_COMMONLY_TRADED_PAIR"]
    assert len(n11_warns) == 2
    missing_codes = {w.value for w in n11_warns}
    assert missing_codes == {"USD/INR", "GBP/USD"}


def test_r_n12_spread_statistical_outlier(clean_rate_row):
    """R-N12 flags buy-sell spreads > 2 standard deviations from the norm."""
    detector = RatesAnomalyDetector(
        reference_date=date(2024, 3, 15),
        historical_spread_stats={
            "USD/EUR": (0.01, 0.005)  # mean=0.01, std=0.005. Threshold = 0.01 + 2*(0.005) = 0.02
        },
        spread_std_multiplier=2.0
    )

    buy_quote = clean_rate_row.copy()
    buy_quote["rate_id"] = "R-BUY"
    buy_quote["rate_type"] = "buy"
    buy_quote["exchange_rate"] = 1.0850

    # Spread = 1.0850 - 1.0500 = 0.0350 > 0.02 -> Spread anomaly
    sell_quote = clean_rate_row.copy()
    sell_quote["rate_id"] = "R-SELL"
    sell_quote["rate_type"] = "sell"
    sell_quote["exchange_rate"] = 1.0500

    res = detector.detect_anomalies([buy_quote, sell_quote])
    n12_warns = [w for w in res.warnings if w.error_code == "R-N12_SPREAD_DEVIATION"]
    assert len(n12_warns) == 2


def test_missing_dependencies_safely_skipped(clean_rate_row):
    """When dependencies are None, checks are reported unavailable and no false alarms are raised."""
    detector = RatesAnomalyDetector(
        reference_date=date(2024, 3, 15),
        previous_day_rates=None,
        commonly_traded_pairs=None,
        historical_spread_stats=None
    )
    res = detector.detect_anomalies([clean_rate_row])
    assert len(res.warnings) == 0
    assert len(detector.unavailable_checks) == 3


def test_mixed_batch(clean_rate_row):
    """Mixed batch with a normal row and an anomalous row."""
    ref = date(2024, 3, 25)
    detector = RatesAnomalyDetector(reference_date=ref, stale_days_threshold=7)

    fresh_row = clean_rate_row.copy()
    fresh_row["rate_id"] = "FRESH"
    fresh_row["rate_date"] = "2024-03-24"  # 1 day old

    stale_row = clean_rate_row.copy()
    stale_row["rate_id"] = "STALE"
    stale_row["rate_date"] = "2024-03-10"  # 15 days old

    res = detector.detect_anomalies([fresh_row, stale_row])
    assert res.total_records == 2
    assert len(res.warnings) == 1
    assert res.warnings[0].row_index == 1